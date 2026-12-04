from __future__ import annotations

import hashlib
import os
import re
from datetime import timedelta
from pathlib import Path, PurePosixPath


IGNORED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".spongebob_snapshots",
    ".aws",
    ".ssh",
    ".azure",
    ".gnupg",
    ".config",
}
IGNORED_FILES = {
    ".env",
    ".env.local",
    ".env.development",
    ".env.production",
    ".npmrc",
    ".pypirc",
    ".netrc",
    "credentials",
    "id_rsa",
    "id_ed25519",
}
IGNORED_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}
MAX_FILES = 2000
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_TRANSFER_BYTES = 64 * 1024 * 1024
DOMAIN_RE = re.compile(r"^(?:\*\.)?[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$")


def _is_ignored(relative: PurePosixPath) -> bool:
    if any(part in IGNORED_DIRS for part in relative.parts):
        return True
    name = relative.name.lower()
    return (
        name in IGNORED_FILES
        or name.startswith(".env.")
        or Path(name).suffix.lower() in IGNORED_SUFFIXES
    )


def _safe_relative(value: str) -> PurePosixPath:
    path = PurePosixPath(value)
    if (
        path.is_absolute()
        or not path.parts
        or "\\\\" in value
        or "\\x00" in value
        or any(part in {"", ".", ".."} or ":" in part for part in path.parts)
    ):
        raise ValueError(f"Unsafe sandbox-relative path: {value}")
    return path


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class VercelSandboxRunner:
    """
    Execute project commands in an ephemeral Vercel Firecracker microVM.

    The sandbox receives only a filtered copy of the workspace. Network
    egress is denied by default; optional egress must be an explicit domain
    allow-list. Vercel credentials are used by the host SDK and are never
    copied into the sandbox environment.
    """

    def __init__(
        self,
        workspace: str,
        timeout: int = 60,
        allowed_domains: list[str] | None = None,
        sandbox_module=None,
        network_policy_type=None,
    ):
        self.workspace = Path(workspace).expanduser().resolve()
        self.timeout = timeout
        self.allowed_domains = allowed_domains or []
        self._sandbox_module = sandbox_module
        self._network_policy_type = network_policy_type

    def _load_sdk(self):
        if self._sandbox_module is not None and self._network_policy_type is not None:
            return self._sandbox_module, self._network_policy_type
        try:
            from vercel.sandbox import NetworkPolicy
            from vercel.sandbox import sync as sandbox
        except ImportError as exc:
            raise RuntimeError(
                "Vercel Sandbox SDK is missing. Install requirements.txt "
                "and retry (pip install vercel)."
            ) from exc
        return sandbox, NetworkPolicy

    def _network_policy(self, policy_type):
        if not self.allowed_domains:
            return policy_type.deny_all()
        domains = {}
        for domain in self.allowed_domains:
            normalized = domain.strip().lower()
            wildcard = normalized.startswith("*.")
            hostname = normalized[2:] if wildcard else normalized
            labels = hostname.split(".")
            valid_labels = all(
                1 <= len(label) <= 63
                and re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", label)
                for label in labels
            )
            if not DOMAIN_RE.fullmatch(normalized) or not valid_labels:
                raise ValueError(f"Invalid sandbox egress domain: {domain}")
            domains[normalized] = ()
        return policy_type.custom(allow=domains)

    def _local_files(self):
        files: dict[str, bytes] = {}
        total = 0
        count = 0

        for current, dirs, names in os.walk(self.workspace, followlinks=False):
            current_path = Path(current)
            dirs[:] = [
                name for name in dirs
                if name not in IGNORED_DIRS
                and not (current_path / name).is_symlink()
            ]
            for name in names:
                local_path = current_path / name
                if local_path.is_symlink() or not local_path.is_file():
                    continue
                relative = PurePosixPath(local_path.relative_to(self.workspace).as_posix())
                if _is_ignored(relative):
                    continue
                size = local_path.stat().st_size
                if size > MAX_FILE_BYTES:
                    continue
                if count >= MAX_FILES or total + size > MAX_TRANSFER_BYTES:
                    raise ValueError("Workspace exceeds the sandbox upload limit.")
                data = local_path.read_bytes()
                files[relative.as_posix()] = data
                count += 1
                total += len(data)

        return files

    def _upload(self, box, files: dict[str, bytes]) -> None:
        box.fs.mkdir("workspace", recursive=True)
        for relative, data in files.items():
            parent = PurePosixPath(relative).parent
            if str(parent) != ".":
                box.fs.mkdir(f"workspace/{parent.as_posix()}", recursive=True)
            box.fs.write_bytes(f"workspace/{relative}", data)

    def _remote_files(self, box):
        files = {}
        pending = ["workspace"]
        total = 0

        while pending:
            directory = pending.pop()
            for entry in box.fs.listdir(directory):
                name = PurePosixPath(entry.path).name
                relative_text = f"{directory.removeprefix('workspace').strip('/')}/{name}".strip("/")
                relative = _safe_relative(relative_text)
                if _is_ignored(relative):
                    continue

                kind = getattr(entry.kind, "value", entry.kind)
                if kind == "directory":
                    pending.append(f"workspace/{relative.as_posix()}")
                elif kind == "file":
                    data = box.fs.read_bytes(f"workspace/{relative.as_posix()}")
                    if len(data) > MAX_FILE_BYTES:
                        continue
                    total += len(data)
                    if total > MAX_TRANSFER_BYTES or len(files) >= MAX_FILES:
                        raise ValueError("Sandbox output exceeds the download limit.")
                    files[relative.as_posix()] = data
                # Symlinks and special files are intentionally never copied back.

        return files

    def _sync_back(self, remote_files, original_files):
        changed = []
        conflicts = []
        for relative, data in remote_files.items():
            if original_files.get(relative) == data:
                continue

            safe_relative = _safe_relative(relative)
            target = self.workspace.joinpath(*safe_relative.parts)

            # Refuse symlinks in every existing path component.
            current = self.workspace
            unsafe = False
            for part in safe_relative.parts:
                current = current / part
                if current.is_symlink():
                    unsafe = True
                    break
            if unsafe:
                conflicts.append(relative)
                continue

            before = original_files.get(relative)
            if target.exists():
                if not target.is_file() or before is None:
                    conflicts.append(relative)
                    continue
                if _digest(target.read_bytes()) != _digest(before):
                    conflicts.append(relative)
                    continue
            elif before is not None:
                conflicts.append(relative)
                continue

            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + ".spongebob-tmp")
            temporary.write_bytes(data)
            temporary.replace(target)
            changed.append(relative)

        return changed, conflicts

    @staticmethod
    def _argv(command: str | list[str]) -> list[str]:
        if isinstance(command, str):
            import shlex
            argv = shlex.split(command)
        elif isinstance(command, list) and all(isinstance(part, str) and part for part in command):
            argv = list(command)
        else:
            raise ValueError("command must be a non-empty string or argv list.")
        if not argv:
            raise ValueError("command cannot be empty.")
        return argv

    def run(
        self,
        command: str | list[str],
        setup_command: str | list[str] | None = None,
    ) -> dict:
        if not self.workspace.exists() or not self.workspace.is_dir():
            raise NotADirectoryError(f"Sandbox workspace does not exist: {self.workspace}")
        if not isinstance(self.timeout, int) or isinstance(self.timeout, bool) or not 1 <= self.timeout <= 300:
            raise ValueError("Sandbox timeout must be between 1 and 300 seconds.")

        argv = self._argv(command)
        setup_argv = self._argv(setup_command) if setup_command else None

        sandbox, network_policy_type = self._load_sdk()
        original_files = self._local_files()
        policy = self._network_policy(network_policy_type)

        with sandbox.create_sandbox(
            network_policy=policy,
            execution_time_limit=timedelta(seconds=self.timeout),
            persistent=False,
        ) as box:
            self._upload(box, original_files)
            setup_result = None
            if setup_argv:
                setup_result = box.run_command(
                    setup_argv[0],
                    setup_argv[1:],
                    cwd="/vercel/sandbox/workspace",
                    kill_after=self.timeout,
                    capture_output=True,
                    check=False,
                )

            if setup_result is not None and setup_result.returncode != 0:
                result = setup_result
            else:
                result = box.run_command(
                    argv[0],
                    argv[1:],
                    cwd="/vercel/sandbox/workspace",
                    kill_after=self.timeout,
                    capture_output=True,
                    check=False,
                )
            remote_files = self._remote_files(box)
            changed, conflicts = self._sync_back(remote_files, original_files)

        setup_failed = setup_result is not None and setup_result.returncode != 0
        return {
            "command": argv,
            "setup_command": setup_argv,
            "setup_return_code": setup_result.returncode if setup_result else None,
            "setup_stdout": (setup_result.stdout or b"").decode("utf-8", errors="replace") if setup_result else "",
            "setup_stderr": (setup_result.stderr or b"").decode("utf-8", errors="replace") if setup_result else "",
            "return_code": result.returncode,
            "stdout": (result.stdout or b"").decode("utf-8", errors="replace"),
            "stderr": (result.stderr or b"").decode("utf-8", errors="replace"),
            "success": not setup_failed and result.returncode == 0,
            "backend": "vercel-sandbox",
            "network": "deny-all" if not self.allowed_domains else "allow-list",
            "files_changed": changed,
            "sync_conflicts": conflicts,
        }
