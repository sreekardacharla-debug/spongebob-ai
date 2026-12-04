import os
import shlex
import subprocess

from app.security.capabilities import Capability
from app.security.capability_authorizer import CapabilityAuthorizer
from app.security.capability_request import CapabilityRequest
from app.security.identity import Identity
from app.security.policy_engine import PolicyEngine
from app.security.resources import Resources
from app.tools.vercel_sandbox_runner import VercelSandboxRunner


class TerminalTool:
    """
    Command execution adapter.

    The default backend is Vercel Sandbox (Firecracker microVM). Host command
    execution is a separate, explicit opt-in for trusted local development;
    it is never used as an automatic fallback when the sandbox is unavailable.
    """

    BACKEND_ENV = "SPONGEBOB_EXECUTION_BACKEND"
    HOST_ENABLE_ENV = "SPONGEBOB_ALLOW_UNSANDBOXED_TERMINAL"
    ALLOWED_DOMAINS_ENV = "SPONGEBOB_SANDBOX_ALLOWED_DOMAINS"
    MAX_TIMEOUT_SECONDS = 300

    def __init__(
        self,
        workspace: str,
        identity: Identity | None = None,
        project_id: str = "default",
    ):
        from pathlib import Path

        self.workspace = Path(workspace).expanduser().resolve()
        if identity is None:
            identity = Identity(user_id="owner", principal="owner")

        self.identity = identity
        self.project_id = project_id
        self.resource = Resources.user_project(identity.user_id, project_id)
        self.policy = PolicyEngine()
        self.authorizer = CapabilityAuthorizer(self.policy)

    def _check_capability(self, capability: Capability) -> None:
        request = CapabilityRequest(
            identity=self.identity,
            capability=capability,
            resource=self.resource,
        )
        self.authorizer.check(request)

    def _host_run(self, argv: list[str], timeout: int) -> dict:
        if os.environ.get(self.HOST_ENABLE_ENV) != "1":
            return {
                "command": argv,
                "return_code": None,
                "stdout": "",
                "stderr": (
                    "Host terminal execution is disabled. Set "
                    f"{self.HOST_ENABLE_ENV}=1 only for trusted local development."
                ),
                "success": False,
                "backend": "host-disabled",
            }

        try:
            result = subprocess.run(
                argv,
                shell=False,
                cwd=str(self.workspace),
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            return {
                "command": argv,
                "return_code": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "success": result.returncode == 0,
                "backend": "host",
            }
        except subprocess.TimeoutExpired:
            return {
                "command": argv,
                "return_code": None,
                "stdout": "",
                "stderr": f"Command timed out after {timeout} seconds.",
                "success": False,
                "backend": "host",
            }

    def run(
        self,
        command: str | list[str],
        timeout: int = 60,
        setup_command: str | list[str] | None = None,
    ) -> dict:
        """Run argv in Vercel Sandbox by default; never silently fall back to host."""
        self._check_capability(Capability.TERMINAL_EXECUTE)

        if not isinstance(timeout, int) or isinstance(timeout, bool) or not 1 <= timeout <= self.MAX_TIMEOUT_SECONDS:
            raise ValueError(
                f"timeout must be an integer between 1 and {self.MAX_TIMEOUT_SECONDS} seconds."
            )

        if isinstance(command, str):
            argv = shlex.split(command, posix=(os.name != "nt"))
        elif isinstance(command, list) and all(
            isinstance(part, str) and part for part in command
        ):
            argv = list(command)
        else:
            raise ValueError("command must be a non-empty string or list of arguments.")

        if not argv:
            raise ValueError("command cannot be empty.")
        if not self.workspace.exists() or not self.workspace.is_dir():
            raise NotADirectoryError(
                f"Terminal workspace is not an existing directory: {self.workspace}"
            )

        backend = os.environ.get(self.BACKEND_ENV, "vercel").strip().lower()
        if backend == "host":
            if setup_command:
                return {
                    "command": argv,
                    "return_code": None,
                    "stdout": "",
                    "stderr": "Setup commands are supported only by the Vercel Sandbox backend.",
                    "success": False,
                    "backend": "host",
                }
            return self._host_run(argv, timeout)
        if backend != "vercel":
            return {
                "command": argv,
                "return_code": None,
                "stdout": "",
                "stderr": f"Unsupported execution backend: {backend}",
                "success": False,
                "backend": backend,
            }

        allowed_domains = [
            item.strip()
            for item in os.environ.get(self.ALLOWED_DOMAINS_ENV, "").split(",")
            if item.strip()
        ]
        try:
            return VercelSandboxRunner(
                workspace=str(self.workspace),
                timeout=timeout,
                allowed_domains=allowed_domains,
            ).run(argv, setup_command=setup_command)
        except Exception as exc:
            return {
                "command": argv,
                "return_code": None,
                "stdout": "",
                "stderr": f"Vercel Sandbox execution failed: {exc}",
                "success": False,
                "backend": "vercel-sandbox",
            }
