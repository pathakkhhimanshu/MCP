import pytest

from app.tools.repo_reader import github_repo_reader


@pytest.mark.asyncio
async def test_repo_reader_returns_tree_and_file_contents(tmp_path):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "app.py").write_text("print('hello')\n", encoding="utf-8")
    nested_dir = repo_dir / "pkg"
    nested_dir.mkdir()
    (nested_dir / "module.py").write_text("VALUE = 1\n", encoding="utf-8")

    result = await github_repo_reader(str(repo_dir), max_files=10)

    assert "# Repository: repo" in result
    assert "app.py" in result
    assert "pkg/module.py" in result
    assert "print('hello')" in result


@pytest.mark.asyncio
async def test_repo_reader_skips_ignored_and_honors_max_files(tmp_path):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "one.py").write_text("one = 1\n", encoding="utf-8")
    (repo_dir / "two.py").write_text("two = 2\n", encoding="utf-8")
    (repo_dir / "image.png").write_bytes(b"png")

    result = await github_repo_reader(str(repo_dir), max_files=1)

    assert "**Files Read:** 1" in result
    assert "**Skipped:** 2" in result
    assert "### image.png" not in result


@pytest.mark.asyncio
async def test_repo_reader_rejects_missing_directory(tmp_path):
    missing_repo = tmp_path / "missing"

    result = await github_repo_reader(str(missing_repo), max_files=10)

    assert result.startswith("ERROR: Path does not exist:")
