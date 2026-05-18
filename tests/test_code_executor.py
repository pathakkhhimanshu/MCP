import asyncio

import pytest

from app.tools import code_executor as code_executor_module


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
async def test_code_executor_returns_stdout_and_stderr(monkeypatch):
    fake_process = FakeProcess(stdout=b"hello", stderr=b"warn", returncode=0)

    async def fake_create_subprocess_exec(*args, **kwargs):
        assert args[0] == "python"
        assert args[-1].endswith(".py")
        return fake_process

    monkeypatch.setattr(
        code_executor_module.asyncio,
        "create_subprocess_exec",
        fake_create_subprocess_exec,
    )

    result = await code_executor_module.code_executor("python", "print('hello')")

    assert "## Code Execution Result" in result
    assert "**Language:** python" in result
    assert "### stdout" in result
    assert "hello" in result
    assert "### stderr" in result
    assert "warn" in result


@pytest.mark.asyncio
async def test_code_executor_times_out_and_kills_process(monkeypatch):
    fake_process = FakeProcess(returncode=None)

    async def fake_create_subprocess_exec(*args, **kwargs):
        return fake_process

    async def fake_wait_for(awaitable, timeout):
        awaitable.close()
        raise asyncio.TimeoutError

    monkeypatch.setattr(
        code_executor_module.asyncio,
        "create_subprocess_exec",
        fake_create_subprocess_exec,
    )
    monkeypatch.setattr(code_executor_module.asyncio, "wait_for", fake_wait_for)

    result = await code_executor_module.code_executor("python", "while True: pass")

    assert "TIMED OUT" in result
    assert fake_process.kill_called is True
    assert fake_process.wait_called is True


@pytest.mark.asyncio
async def test_code_executor_rejects_blank_code():
    result = await code_executor_module.code_executor("python", "   ")

    assert result.startswith("ERROR: Invalid input")
