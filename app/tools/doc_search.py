import logging
import pathlib
import os
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, ValidationError, field_validator

logger = logging.getLogger(__name__)

SEARCHABLE_EXTENSIONS = {
    ".md", ".txt", ".rst", ".adoc",
    ".html", ".htm",
    ".json", ".yaml", ".yml", ".toml",
    ".ts", ".tsx", ".js", ".jsx",
    ".py", ".go", ".java", ".cs", ".rb", ".php",
    ".sh", ".bat", ".ps1",
    ".css", ".scss", ".less",
    ".xml", ".csv", ".env.example",
}

MAX_FILE_SIZE_BYTES_DOC = 200 * 1024  # 200 KB
MAX_RESULTS = 50
CONTEXT_LINES = 3

class DocSearchInput(BaseModel):
    docs_path: str = Field(..., description="Path to the directory containing documents to search.")
    keywords: List[str] = Field(..., min_length=1, description="List of keywords to search for.")
    case_sensitive: bool = Field(False, description="Whether the search should be case-sensitive.")
    file_extension_filter: Optional[str] = Field(None, description="Optional file extension filter (e.g., '.md').")

    @field_validator("docs_path")
    @classmethod
    def validate_docs_path(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("docs_path cannot be empty.")
        return value

    @field_validator("keywords")
    @classmethod
    def validate_keywords(cls, value: List[str]) -> List[str]:
        if not value or any(not kw.strip() for kw in value):
            raise ValueError("keywords must contain at least one non-empty string.")
        return value

def search_file_for_keywords(file_path: pathlib.Path, keywords: List[str], case_sensitive: bool) -> List[Dict[str, Any]]:
    try:
        content = file_path.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        return []

    lines = content.splitlines()
    matches = []

    for i, line in enumerate(lines):
        check_line = line if case_sensitive else line.lower()
        all_match = all(
            kw in check_line if case_sensitive else kw.lower() in check_line
            for kw in keywords
        )

        if all_match:
            start = max(0, i - CONTEXT_LINES)
            end = min(len(lines) - 1, i + CONTEXT_LINES)

            matches.append({
                'file': str(file_path),
                'line_number': i + 1,
                'line': line.rstrip(),
                'context_before': [lines[j].rstrip() for j in range(start, i)],
                'context_after': [lines[j].rstrip() for j in range(i + 1, end + 1)],
            })

    return matches

def walk_directory(dir_path: pathlib.Path) -> List[pathlib.Path]:
    files = []
    for root, dirs, filenames in os.walk(dir_path):
        # Remove ignored dirs
        dirs[:] = [d for d in dirs if d not in {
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
        }]

        for filename in filenames:
            file_path = pathlib.Path(root) / filename
            ext = file_path.suffix.lower()
            if ext in SEARCHABLE_EXTENSIONS:
                try:
                    if file_path.stat().st_size <= MAX_FILE_SIZE_BYTES_DOC:
                        files.append(file_path)
                except OSError:
                    pass
    return files

async def doc_search(docs_path: str, keywords: List[str], case_sensitive: Optional[bool] = False, file_extension_filter: Optional[str] = None) -> str:
    """
    Searches all documents in a local `docs/` folder (or any directory) for one or more keywords.
    Supports case-insensitive multi-keyword search across markdown, text, JSON, YAML, code, and other text files.
    Returns matching lines with surrounding context.
    Searchable extensions: .md, .txt, .rst, .html, .json, .yaml, .ts, .js, .py, .sh, .bat, .ps1, and more.
    """
    logger.info("Starting doc_search for %s with keywords=%s", docs_path, keywords)

    try:
        validated = DocSearchInput(docs_path=docs_path, keywords=keywords, case_sensitive=case_sensitive or False, file_extension_filter=file_extension_filter)

        docs_path_resolved = pathlib.Path(validated.docs_path).resolve()

        if not docs_path_resolved.exists():
            return f"ERROR: Docs path does not exist: {docs_path_resolved}"
        if not docs_path_resolved.is_dir():
            return f"ERROR: Path is not a directory: {docs_path_resolved}"

        files = walk_directory(docs_path_resolved)

        if validated.file_extension_filter:
            ext = validated.file_extension_filter.lower()
            if not ext.startswith('.'):
                ext = '.' + ext
            files = [f for f in files if f.suffix.lower() == ext]

        if not files:
            return f"No searchable files found in: {docs_path_resolved}"

        results = []
        total_matches = 0

        for file in files:
            matches = search_file_for_keywords(file, validated.keywords, validated.case_sensitive)
            if matches:
                match_count = len(matches)
                results.append({
                    'file': file.relative_to(docs_path_resolved).as_posix(),
                    'match_count': match_count,
                    'matches': matches,
                })
                total_matches += match_count
                if total_matches >= MAX_RESULTS:
                    break

        if not results:
            return (
                "## Doc Search Results\n" +
                f"**Query:** `{ ' AND '.join(validated.keywords) }`  |  **Directory:** {docs_path_resolved}\n\n" +
                f"No matches found across {len(files)} files."
            )

        sections = [
            "## Doc Search Results",
            f"**Query:** `{ ' AND '.join(validated.keywords) }`  |  **Case Sensitive:** {validated.case_sensitive}",
            f"**Directory:** {docs_path_resolved}",
            f"**Files searched:** {len(files)}  |  **Files with matches:** {len(results)}  |  **Total matches:** {total_matches}{ ' (capped)' if total_matches >= MAX_RESULTS else '' }",
        ]

        for result in results:
            sections.append(f"\n### 📄 {result['file']}  *({result['match_count']} match{'es' if result['match_count'] != 1 else ''})*")

            for match in result['matches']:
                context_lines = []

                for i, line in enumerate(match['context_before']):
                    line_num = match['line_number'] - len(match['context_before']) + i
                    context_lines.append(f"  {line_num:4} │ {line}")

                context_lines.append(f"▶ {match['line_number']:4} │ {match['line']}")

                for i, line in enumerate(match['context_after']):
                    line_num = match['line_number'] + i + 1
                    context_lines.append(f"  {line_num:4} │ {line}")

                sections.append(f"```\n{chr(10).join(context_lines)}\n```")

        return "\n".join(sections)
    except ValidationError as e:
        return f"ERROR: Input validation failed: {e}"
    except Exception as e:
        logger.error("Error in doc_search: %s", e)
        return f"ERROR: {e}"
