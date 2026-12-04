from __future__ import annotations

import os
from pathlib import Path


IGNORED_DIRECTORIES = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox",
    ".next", ".nuxt", "dist", "build", "coverage", ".idea", ".vscode",
    ".spongebob_snapshots", ".aws", ".ssh", ".azure", ".gnupg",
    ".config", ".kube", ".docker", ".npm",
}
IGNORED_FILES = {
    ".env", ".env.local", ".env.development", ".env.production",
    ".npmrc", ".pypirc", ".netrc", "credentials", "id_rsa", "id_ed25519",
}
IGNORED_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".sqlite", ".db"}
MAX_PROJECT_FILES = 5000


def inspect_project(project_root: str) -> dict:
    """
    Inspect project structure and technology markers without executing code.

    Secret files, dependency trees, build output, and symlinked paths are
    excluded. Configuration scanning is limited to known non-secret manifests.
    """
    root = Path(project_root).expanduser().resolve()
    if not root.exists():
        raise FileNotFoundError(f"Project root does not exist: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"Project root is not a directory: {root}")

    files = []
    directories = []
    truncated = False

    for current, dirs, names in os.walk(root, followlinks=False):
        current_path = Path(current)
        dirs[:] = [
            name for name in dirs
            if name not in IGNORED_DIRECTORIES
            and not (current_path / name).is_symlink()
        ]
        for name in sorted(names):
            path = current_path / name
            if path.is_symlink() or not path.is_file():
                continue
            relative = path.relative_to(root)
            lowered = path.name.lower()
            if (
                any(part.lower() in IGNORED_DIRECTORIES for part in relative.parts)
                or lowered in IGNORED_FILES
                or lowered.startswith(".env.")
                or path.suffix.lower() in IGNORED_SUFFIXES
            ):
                continue
            files.append(relative.as_posix())
            if len(files) >= MAX_PROJECT_FILES:
                truncated = True
                break
        for name in dirs:
            directories.append((current_path / name).relative_to(root).as_posix())
        if truncated:
            break

    files.sort()
    directories.sort()
    important_files = {
        "package.json", "requirements.txt", "pyproject.toml", "Pipfile",
        "pom.xml", "build.gradle", "build.gradle.kts", "Dockerfile",
        "docker-compose.yml", "docker-compose.yaml", ".gitignore",
        "README.md", "vite.config.js", "vite.config.ts", "next.config.js",
        "next.config.ts", "application.properties", "application.yml",
        "application.yaml", "manage.py",
    }
    detected_files = sorted(
        file for file in files if Path(file).name in important_files
    )
    file_names = {Path(file).name for file in files}
    file_suffixes = {Path(file).suffix.lower() for file in files}

    project_types = []
    if "package.json" in file_names:
        project_types.append("javascript_or_node")
    if (
        "requirements.txt" in file_names or "pyproject.toml" in file_names
        or "Pipfile" in file_names or "manage.py" in file_names or ".py" in file_suffixes
    ):
        project_types.append("python")
    if {"vite.config.js", "vite.config.ts"} & file_names:
        project_types.append("vite")
    if {"next.config.js", "next.config.ts"} & file_names:
        project_types.append("nextjs")
    if ".java" in file_suffixes:
        project_types.append("java")
    if "pom.xml" in file_names:
        project_types.append("maven")
    if {"build.gradle", "build.gradle.kts"} & file_names:
        project_types.append("gradle")

    spring_detected = False
    mysql_detected = False
    postgres_detected = False
    scan_names = {
        "pom.xml", "build.gradle", "build.gradle.kts",
        "application.properties", "application.yml", "application.yaml",
        "docker-compose.yml", "docker-compose.yaml",
    }
    for relative in files:
        path = root / relative
        if path.name not in scan_names:
            continue
        try:
            if path.stat().st_size > 512 * 1024:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore").lower()
        except OSError:
            continue
        if (
            "spring-boot" in text
            or "springframework" in text
            or "spring.datasource" in text
        ):
            spring_detected = True
        if "mysql" in text or "jdbc:mysql" in text:
            mysql_detected = True
        if "postgres" in text or "postgresql" in text or "jdbc:postgresql" in text:
            postgres_detected = True

    if spring_detected:
        project_types.append("spring_boot")
    if mysql_detected:
        project_types.append("mysql")
    if postgres_detected:
        project_types.append("postgresql")
    if {"Dockerfile", "docker-compose.yml", "docker-compose.yaml"} & file_names:
        project_types.append("docker")

    return {
        "project_root": str(root),
        "file_count": len(files),
        "directory_count": len(directories),
        "files": files,
        "directories": directories,
        "important_files": detected_files,
        "detected_project_types": project_types,
        "truncated": truncated,
        "limits": {"max_project_files": MAX_PROJECT_FILES},
    }
