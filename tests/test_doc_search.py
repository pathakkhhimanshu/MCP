import pytest

from app.tools.doc_search import doc_search


@pytest.mark.asyncio
async def test_doc_search_finds_keyword_with_context(tmp_path):
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    guide = docs_dir / "guide.md"
    guide.write_text(
        "first line\nsecond line\nauth token here\nfourth line\nfifth line\n",
        encoding="utf-8",
    )

    result = await doc_search(str(docs_dir), ["auth", "token"])

    assert "## Doc Search Results" in result
    assert "guide.md" in result
    assert "auth token here" in result


@pytest.mark.asyncio
async def test_doc_search_honors_extension_filter(tmp_path):
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "guide.md").write_text("needle", encoding="utf-8")
    (docs_dir / "notes.txt").write_text("needle", encoding="utf-8")

    result = await doc_search(str(docs_dir), ["needle"], file_extension_filter=".md")

    assert "guide.md" in result
    assert "notes.txt" not in result


@pytest.mark.asyncio
async def test_doc_search_returns_missing_path_error(tmp_path):
    missing_dir = tmp_path / "missing"

    result = await doc_search(str(missing_dir), ["needle"])

    assert result.startswith("ERROR: Docs path does not exist:")
