from datetime import datetime
from pathlib import Path
import shutil
import tempfile


class ProjectSnapshot:
    """Create and restore Last-Known-Good project snapshots."""

    EXCLUDED_NAMES = {
        ".git",
        ".venv",
        "node_modules",
        "__pycache__",
        ".spongebob_snapshots",
        ".env",
    }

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

    def create(self) -> str:
        """Create a snapshot, preserving symlinks rather than following them."""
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
            ignore=shutil.ignore_patterns(*self.EXCLUDED_NAMES),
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

    def restore(self, snapshot_path: str) -> None:
        """
        Restore tracked project content while retaining excluded local data.

        The replacement is staged beside the project and swapped into place.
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

            # These directories/files are deliberately omitted from snapshots.
            # Keep the current versions rather than deleting them during restore.
            if self.project_root.exists():
                for name in self.EXCLUDED_NAMES:
                    source = self.project_root / name
                    destination = staging / name
                    if source.exists() or source.is_symlink():
                        if destination.exists() or destination.is_symlink():
                            if destination.is_dir() and not destination.is_symlink():
                                shutil.rmtree(destination)
                            else:
                                destination.unlink()
                        self._copy_entry(source, destination)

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
                # A backup is retained if rollback itself could not complete.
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
