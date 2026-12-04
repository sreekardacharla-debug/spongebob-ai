from datetime import datetime
from fnmatch import fnmatchcase
from pathlib import Path
import os
import shutil
import tempfile


class ProjectSnapshot:
    """Create and restore Last-Known-Good project snapshots."""

    EXCLUDED_DIR_NAMES = {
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
        ".kube",
        ".docker",
        ".npm",
    }
    EXCLUDED_FILE_NAMES = {
        ".env",
        ".npmrc",
        ".pypirc",
        ".netrc",
        "credentials",
        "id_rsa",
        "id_ed25519",
    }
    EXCLUDED_GLOBS = {
        ".env.*",
        "*.pem",
        "*.key",
        "*.p12",
        "*.pfx",
    }
    EXCLUDED_NAMES = EXCLUDED_DIR_NAMES | EXCLUDED_FILE_NAMES
    EXCLUDED_PATTERNS = EXCLUDED_NAMES | EXCLUDED_GLOBS

    def __init__(self, project_root: str):
        self.project_root = Path(project_root).expanduser().resolve()
        self.snapshot_root = (
            self.project_root.parent / ".spongebob_snapshots"
        ).resolve()

    def _is_safe_snapshot_path(self, snapshot: Path) -> bool:
        try:
            snapshot.relative_to(self.snapshot_root)
            return snapshot != self.snapshot_root
        except ValueError:
            return False

    @classmethod
    def _is_excluded(cls, name: str) -> bool:
        normalized = name.lower()
        return (
            normalized in {item.lower() for item in cls.EXCLUDED_NAMES}
            or any(
                fnmatchcase(normalized, pattern.lower())
                for pattern in cls.EXCLUDED_GLOBS
            )
        )

    @staticmethod
    def _remove_path(path: Path) -> None:
        if path.is_symlink() or not path.is_dir():
            path.unlink(missing_ok=True)
        else:
            shutil.rmtree(path)

    def create(self) -> str:
        """Create a snapshot without copying secrets, caches, or dependency trees."""
        if not self.project_root.exists():
            raise FileNotFoundError("Project directory does not exist.")
        if not self.project_root.is_dir():
            raise NotADirectoryError("Project root is not a directory.")

        self.snapshot_root.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        snapshot_path = self.snapshot_root / timestamp

        shutil.copytree(
            self.project_root,
            snapshot_path,
            symlinks=True,
            ignore=shutil.ignore_patterns(*self.EXCLUDED_PATTERNS),
        )
        return str(snapshot_path)

    @staticmethod
    def _copy_entry(source: Path, destination: Path) -> None:
        """Copy one excluded entry without dereferencing a symlink."""
        if source.is_symlink():
            destination.symlink_to(
                source.readlink(),
                target_is_directory=source.is_dir(),
            )
        elif source.is_dir():
            shutil.copytree(source, destination, symlinks=True)
        else:
            shutil.copy2(source, destination, follow_symlinks=False)

    def _remove_excluded_from_staging(self, staging: Path) -> None:
        """Strip private material from older snapshots before restoring them."""
        for current, dirs, files in os.walk(staging, topdown=True, followlinks=False):
            current_path = Path(current)
            for name in list(dirs):
                if self._is_excluded(name):
                    self._remove_path(current_path / name)
                    dirs.remove(name)
            for name in files:
                if self._is_excluded(name):
                    self._remove_path(current_path / name)

    def _preserve_current_excluded(self, staging: Path) -> None:
        """Carry forward excluded local files/directories at every depth."""
        if not self.project_root.exists():
            return

        for current, dirs, files in os.walk(
            self.project_root,
            topdown=True,
            followlinks=False,
        ):
            current_path = Path(current)
            relative_dir = current_path.relative_to(self.project_root)

            for name in list(dirs):
                source = current_path / name
                if self._is_excluded(name):
                    relative = relative_dir / name
                    destination = staging / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    if destination.exists() or destination.is_symlink():
                        self._remove_path(destination)
                    self._copy_entry(source, destination)
                    dirs.remove(name)

            for name in files:
                if not self._is_excluded(name):
                    continue
                source = current_path / name
                relative = relative_dir / name
                destination = staging / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                if destination.exists() or destination.is_symlink():
                    self._remove_path(destination)
                self._copy_entry(source, destination)

    def restore(self, snapshot_path: str) -> None:
        """
        Restore project code while preserving current local-only data.

        A replacement is staged beside the project and swapped into place.
        If the swap fails, the original directory is put back.
        """
        snapshot = Path(snapshot_path).expanduser().resolve()
        if not self._is_safe_snapshot_path(snapshot):
            raise PermissionError(
                "Snapshot path is outside the allowed snapshot directory."
            )
        if not snapshot.exists():
            raise FileNotFoundError("Snapshot does not exist.")
        if not snapshot.is_dir():
            raise NotADirectoryError("Snapshot is not a directory.")
        if not self.project_root.parent.exists():
            raise FileNotFoundError("Project parent directory does not exist.")

        parent = self.project_root.parent
        staging = Path(tempfile.mkdtemp(
            prefix=f".{self.project_root.name}.restore-",
            dir=parent,
        ))
        backup = None

        try:
            shutil.copytree(snapshot, staging, dirs_exist_ok=True, symlinks=True)
            # Older snapshots may contain secrets excluded by newer versions.
            self._remove_excluded_from_staging(staging)
            self._preserve_current_excluded(staging)

            if self.project_root.exists():
                backup = Path(tempfile.mkdtemp(
                    prefix=f".{self.project_root.name}.backup-",
                    dir=parent,
                ))
                backup.rmdir()
                self.project_root.rename(backup)

            try:
                staging.rename(self.project_root)
            except Exception:
                if backup is not None and backup.exists():
                    backup.rename(self.project_root)
                    backup = None
                raise

            if backup is not None and backup.exists():
                shutil.rmtree(backup)
                backup = None
        finally:
            if staging.exists():
                shutil.rmtree(staging)
            if backup is not None and backup.exists():
                # Keep backup if rollback itself could not complete.
                pass

    def list_snapshots(self) -> list[str]:
        """Return available snapshots, newest first."""
        if not self.snapshot_root.exists():
            return []
        snapshots = sorted(
            (item for item in self.snapshot_root.iterdir() if item.is_dir()),
            key=lambda path: path.name,
            reverse=True,
        )
        return [str(snapshot) for snapshot in snapshots]
