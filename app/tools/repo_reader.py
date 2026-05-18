import logging
import pathlib
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, ValidationError, field_validator

logger = logging.getLogger(__name__)

IGNORED_DIRS = {
    ".git",
    "node_modules",
    ".next",
    "dist",
    "build",
    "__pycache__",
    ".venv",
    "venv",
    ".idea",
    ".vscode",
    "coverage",
}

IGNORED_EXTENSIONS = {
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".bin",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".bmp",
    ".ico",
    ".svg",
    ".mp4",
    ".mp3",
    ".wav",
    ".avi",
    ".zip",
    ".tar",
    ".gz",
    ".rar",
    ".7z",
    ".pdf",
    ".docx",
    ".xlsx",
    ".lock",
}

MAX_FILE_SIZE_BYTES = 500 * 1024  # 500 KB cap per file


class RepoReaderInput(BaseModel):
    repo_path: str = Field(
        ..., description="Absolute path to the local repository root."
    )
    max_files: Optional[int] = Field(
        100,
        ge=1,
        le=500,
        description="Maximum number of files to return (default: 100, max: 500).",
    )

    @field_validator("repo_path")
    @classmethod
    def validate_repo_path(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("repo_path cannot be empty.")
        return value


def build_tree(dir_path: pathlib.Path, prefix: str = "") -> str:
    """Build a simple directory tree listing for a repository path."""
    try:
        entries = [e for e in dir_path.iterdir() if e.name not in IGNORED_DIRS]
        entries.sort(key=lambda entry: entry.name)
    except OSError:
        logger.warning("Unable to read directory tree at %s", dir_path)
        return ""

    lines: List[str] = []
    for index, entry in enumerate(entries):
        is_last = index == len(entries) - 1
        connector = "└── " if is_last else "├── "
        lines.append(f"{prefix}{connector}{entry.name}")

        if entry.is_dir():
            sub_prefix = prefix + ("    " if is_last else "│   ")
            lines.append(build_tree(entry, sub_prefix))

    return "\n".join(lines)


def collect_files(
    dir_path: pathlib.Path,
    root_path: pathlib.Path,
    results: List[Dict[str, Any]],
    skipped: Dict[str, int],
) -> None:
    """Recursively collect file contents while skipping ignored paths and large files."""
    try:
        entries = list(dir_path.iterdir())
    except OSError:
        logger.warning("Unable to read directory entries at %s", dir_path)
        return

    for entry in entries:
        if entry.is_dir():
            if entry.name not in IGNORED_DIRS:
                collect_files(entry, root_path, results, skipped)
            continue

        if not entry.is_file():
            continue

        ext = entry.suffix.lower()
        if ext in IGNORED_EXTENSIONS:
            skipped["count"] += 1
            continue

        try:
            stat = entry.stat()
        except OSError:
            skipped["count"] += 1
            continue

        if stat.st_size > MAX_FILE_SIZE_BYTES:
            skipped["count"] += 1
            continue

        try:
            content = entry.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            skipped["count"] += 1
            continue

        relative_path = entry.relative_to(root_path).as_posix()
        results.append(
            {
                "relative_path": relative_path,
                "content": content,
                "size_bytes": stat.st_size,
            }
        )


async def github_repo_reader(repo_path: str, max_files: Optional[int] = 100) -> str:
    """Read repository files and return a Markdown-formatted summary.

    Args:
        repo_path: Absolute path to the local repository root.
        max_files: Maximum number of files to return.

    Returns:
        A Markdown-formatted string containing the repository tree and file contents,
        or an error message if validation or I/O fails.
    """
    logger.info("Starting github_repo_reader for %s with max_files=%s", repo_path, max_files)

    try:
        validated = RepoReaderInput(repo_path=repo_path, max_files=max_files)
        repo_dir = pathlib.Path(validated.repo_path).resolve()

        if not repo_dir.exists():
            logger.warning("Repository path does not exist: %s", repo_dir)
            return f"ERROR: Path does not exist: {repo_dir}"

        if not repo_dir.is_dir():
            logger.warning("Repository path is not a directory: %s", repo_dir)
            return f"ERROR: Path is not a directory: {repo_dir}"

        tree = build_tree(repo_dir)
        files: List[Dict[str, Any]] = []
        skipped: Dict[str, int] = {"count": 0}

        collect_files(repo_dir, repo_dir, files, skipped)

        limited_files = files[: validated.max_files]
        if len(files) > validated.max_files:
            skipped["count"] += len(files) - validated.max_files

        sections = [
            f"# Repository: {repo_dir.name}",
            f"**Path:** {repo_dir}",
            f"**Files Read:** {len(limited_files)}  |  **Skipped:** {skipped['count']}",
            "\n## Directory Tree\n```\n" + tree + "\n```",
            "\n## File Contents",
        ]

        for file_entry in limited_files:
            ext = pathlib.Path(file_entry["relative_path"]).suffix[1:] or "txt"
            size_kb = file_entry["size_bytes"] / 1024
            sections.append(
                f"\n### {file_entry['relative_path']}\n"
                + f"*Size: {size_kb:.1f} KB*\n"
                + f"```{ext}\n{file_entry['content']}\n```"
            )

        logger.info(
            "Completed github_repo_reader: returned %s files, skipped %s files",
            len(limited_files),
            skipped["count"],
        )
        return "\n".join(sections)
    except ValidationError as exc:
        logger.error("Validation failed for github_repo_reader: %s", exc)
        return f"ERROR: Invalid input - {exc}"
    except Exception as exc:
        logger.exception("Unhandled error in github_repo_reader")
        return f"ERROR: {exc}"
