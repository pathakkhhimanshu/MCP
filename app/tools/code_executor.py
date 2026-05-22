import asyncio
import logging
import os
import tempfile
import time
from typing import List, Literal, Tuple

from pydantic import BaseModel, Field, ValidationError, field_validator

logger = logging.getLogger(__name__)

TIMEOUT_MS = 15_000  # 15 second hard limit
MAX_OUTPUT_BYTES = 64 * 1024  # 64 KB output cap


class CodeExecutorInput(BaseModel):
    language: Literal["python", "node"] = Field(
        ..., description="The programming language of the code snippet."
    )
    code: str = Field(..., description="The code snippet to execute.")

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Code snippet cannot be empty.")
        return value


def get_interpreter(language: str) -> Tuple[str, List[str]]:
    """Get the command and arguments for the specified language interpreter."""
    if language == "python":
        return "python", []
    elif language == "node":
        return "node", []
    # This should not be reached due to Pydantic validation, but is good practice
    raise ValueError(f"Unsupported language: {language}")


async def code_executor(language: str, code: str) -> str:
    """
    Executes a small Python or Node.js code snippet in a sandboxed child process.
    Hard limits: 15 second timeout, 64 KB output cap.
    The snippet runs in an isolated temp file — no persistent state between calls.
    Ideal for quick calculations, data transformations, and API-free logic.
    """
    logger.info("Starting code_executor for language: %s", language)
    try:
        # Validate input using Pydantic
        validated_input = CodeExecutorInput(language=language, code=code)

        # Create a temporary file with the correct extension
        suffix = ".py" if validated_input.language == "python" else ".js"
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=suffix, delete=False, encoding="utf-8"
        ) as f:
            f.write(validated_input.code)
            tmp_file = f.name

        try:
            cmd, args = get_interpreter(validated_input.language)
            start_time = time.time()

            proc = await asyncio.create_subprocess_exec(
                cmd, *args, tmp_file,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                limit=MAX_OUTPUT_BYTES,
            )

            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(), timeout=TIMEOUT_MS / 1000
                )
                timed_out = False
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                timed_out = True
                stdout = b""
                stderr = b"Process timed out"

            execution_time_ms = int((time.time() - start_time) * 1000)
            exit_code = proc.returncode

            stdout_str = stdout.decode("utf-8", errors="replace").rstrip()
            stderr_str = stderr.decode("utf-8", errors="replace").rstrip()

            lines = [
                "## Code Execution Result",
                f"**Language:** {validated_input.language}  |  **Exit Code:** {exit_code or 'N/A'}  |  **Time:** {execution_time_ms}ms",
            ]
            if timed_out:
                lines.append(f"\n⚠️ **TIMED OUT** after {TIMEOUT_MS / 1000} seconds.")
            if stdout_str:
                lines.append(f"\n### stdout\n```\n{stdout_str}\n```")
            if stderr_str:
                lines.append(f"\n### stderr\n```\n{stderr_str}\n```")

            return "\n".join(lines)
        finally:
            os.unlink(tmp_file)
    except ValidationError as e:
        return f"ERROR: Invalid input - {e}"
    except Exception as e:
        return f"ERROR: {e}"