import asyncio

import pytest

from app.tools import terminal_commander as terminal_commander_module


class FakeProcess:
    def __init__(self, stdout: bytes = b"", stderr: bytes = b"", returncode: int = 0):
        self._stdout = stdout
        self._stderr = stderr
        self.returncode = returncode
        self.kill_called = False
        self.wait_called = False

    async def communicate(self):
        return self._stdout, self._stderr

    async def wait(self):
        self.wait_called = True

    def kill(self):
        self.kill_called = True


@pytest.mark.asyncio
async def test_terminal_commander_blocks_dangerous_command():
    result = await terminal_commander_module.terminal_commander("rm -rf .")

    assert "Command Blocked" in result
    assert "blocked pattern" in result


@pytest.mark.asyncio
async def test_terminal_commander_executes_safe_command(monkeypatch, tmp_path):
    fake_process = FakeProcess(stdout=b"main\n", stderr=b"", returncode=0)

    async def fake_create_subprocess_exec(*args, **kwargs):
        assert kwargs["cwd"] == tmp_path.resolve()
        assert args[0] in {"cmd.exe", "/bin/sh"}
        return fake_process

    monkeypatch.setattr(
        terminal_commander_module.asyncio,
        "create_subprocess_exec",
        fake_create_subprocess_exec,
    )

    result = await terminal_commander_module.terminal_commander(
        "python --version",
        working_directory=str(tmp_path),
    )

    assert "## Terminal Commander" in result
    assert "**Command:** `python --version`" in result
    assert "### Output" in result
    assert "main" in result


@pytest.mark.asyncio
async def test_terminal_commander_times_out(monkeypatch):
    fake_process = FakeProcess(returncode=None)

    async def fake_create_subprocess_exec(*args, **kwargs):
        return fake_process

    async def fake_wait_for(awaitable, timeout):
        awaitable.close()
        raise asyncio.TimeoutError

    monkeypatch.setattr(
        terminal_commander_module.asyncio,
        "create_subprocess_exec",
        fake_create_subprocess_exec,
    )
    monkeypatch.setattr(terminal_commander_module.asyncio, "wait_for", fake_wait_for)

    result = await terminal_commander_module.terminal_commander("python --version")

    assert "TIMED OUT" in result
    assert fake_process.kill_called is True
    assert fake_process.wait_called is True
