from __future__ import annotations

import ast
import hashlib
import os
import re
from pathlib import Path, PurePosixPath


IGNORED_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox",
    ".next", ".nuxt", "dist", "build", "coverage", ".idea", ".vscode",
    ".spongebob_snapshots", ".aws", ".ssh", ".azure", ".gnupg",
    ".config", ".kube", ".docker", ".npm",
}
IGNORED_FILES = {
    ".env", ".env.local", ".env.development", ".env.production",
    ".npmrc", ".pypirc", ".netrc", "credentials", "id_rsa",
    "id_ed25519", "package-lock.json", "pnpm-lock.yaml", "yarn.lock",
}
IGNORED_SUFFIXES = {
    ".pem", ".key", ".p12", ".pfx", ".sqlite", ".db", ".pyc",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".zip",
    ".gz", ".tar", ".mp4", ".mp3", ".woff", ".woff2",
}
CODE_SUFFIXES = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
    ".java", ".kt", ".go", ".rs", ".cs", ".rb", ".php",
    ".swift", ".scala", ".sql",
}
MAX_FILES = 300
MAX_FILE_BYTES = 256 * 1024
MAX_TOTAL_BYTES = 1536 * 1024
MAX_SYMBOLS_PER_FILE = 40
MAX_IMPORTS_PER_FILE = 30


def _is_ignored(relative: PurePosixPath) -> bool:
    if any(part in IGNORED_DIRS for part in relative.parts):
        return True
    name = relative.name.lower()
    return name in IGNORED_FILES or name.startswith(".env.") or Path(name).suffix.lower() in IGNORED_SUFFIXES


def _python_symbols(source: str) -> tuple[list[str], list[str]]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return [], []
    symbols = []
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if getattr(node, "col_offset", 1) == 0:
                symbols.append(f"{type(node).__name__.replace('Def', '').lower()} {node.name}:{node.lineno}")
        elif isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)
    return sorted(set(symbols))[:MAX_SYMBOLS_PER_FILE], sorted(set(imports))[:MAX_IMPORTS_PER_FILE]


SYMBOL_PATTERNS = (
    re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)", re.M),
    re.compile(r"^\s*(?:export\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)", re.M),
    re.compile(r"^\s*(?:export\s+)?interface\s+([A-Za-z_$][\w$]*)", re.M),
    re.compile(r"^\s*(?:export\s+)?type\s+([A-Za-z_$][\w$]*)\s*=", re.M),
    re.compile(r"^\s*(?:public\s+)?(?:static\s+)?(?:async\s+)?[\w<>\[\], ?]+\s+([A-Za-z_$][\w$]*)\s*\(", re.M),
)
IMPORT_PATTERNS = (
    re.compile(r"^\s*import\s+(?:.+?\s+from\s+)?['\"]([^'\"]+)['\"]", re.M),
    re.compile(r"^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))", re.M),
    re.compile(r"^\s*#include\s+[<\"]([^>\"]+)", re.M),
)


def _extract_symbols(source: str, suffix: str) -> tuple[list[str], list[str]]:
    if suffix == ".py":
        return _python_symbols(source)
    symbols = []
    imports = []
    for pattern in SYMBOL_PATTERNS:
        symbols.extend(pattern.findall(source))
    for pattern in IMPORT_PATTERNS:
        for match in pattern.findall(source):
            imports.extend(part for part in match if part)
    return sorted(set(symbols))[:MAX_SYMBOLS_PER_FILE], sorted(set(imports))[:MAX_IMPORTS_PER_FILE]


def build_repo_map(project_root: str, max_files: int = MAX_FILES) -> dict:
    """
    Build a bounded, secret-aware repository map for planning and code edits.

    This is static inspection only. It does not import or execute project code.
    """
    root = Path(project_root).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise NotADirectoryError(f"Repository root is not a directory: {root}")

    if not isinstance(max_files, int) or isinstance(max_files, bool) or max_files < 1:
        raise ValueError("max_files must be a positive integer.")

    entries = []
    skipped = {"ignored": 0, "oversized": 0, "unreadable": 0}
    total_bytes = 0
    truncated = False
    file_limit = min(max_files, MAX_FILES)

    for current, dirs, names in os.walk(root, followlinks=False):
        current_path = Path(current)
        dirs[:] = [
            name for name in dirs
            if name not in IGNORED_DIRS and not (current_path / name).is_symlink()
        ]
        for name in sorted(names):
            local_path = current_path / name
            if local_path.is_symlink() or not local_path.is_file():
                continue
            relative = PurePosixPath(local_path.relative_to(root).as_posix())
            if _is_ignored(relative):
                skipped["ignored"] += 1
                continue
            suffix = local_path.suffix.lower()
            if suffix not in CODE_SUFFIXES:
                continue
            try:
                size = local_path.stat().st_size
                if size > MAX_FILE_BYTES:
                    skipped["oversized"] += 1
                    continue
                if len(entries) >= file_limit or total_bytes + size > MAX_TOTAL_BYTES:
                    truncated = True
                    break
                raw = local_path.read_bytes()
                source = raw.decode("utf-8", errors="replace")
            except OSError:
                skipped["unreadable"] += 1
                continue

            symbols, imports = _extract_symbols(source, suffix)
            entries.append({
                "path": relative.as_posix(),
                "language": suffix.lstrip("."),
                "lines": source.count("\n") + (1 if source else 0),
                "bytes": size,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "symbols": symbols,
                "imports": imports,
            })
            total_bytes += size
        if truncated:
            break

    entries.sort(key=lambda item: item["path"])
    return {
        "file_count": len(entries),
        "total_bytes": total_bytes,
        "files": entries,
        "skipped": skipped,
        "truncated": truncated,
        "limits": {
            "max_files": file_limit,
            "max_file_bytes": MAX_FILE_BYTES,
            "max_total_bytes": MAX_TOTAL_BYTES,
        },
    }
