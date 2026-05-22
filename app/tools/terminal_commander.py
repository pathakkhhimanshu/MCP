import asyncio
import logging
import os
import pathlib
import platform
import re
import time
from typing import Optional, Tuple

from pydantic import BaseModel, Field, ValidationError, field_validator

logger = logging.getLogger(__name__)

TIMEOUT_MS_TERM = 20_000  # 20 seconds
MAX_OUTPUT_BYTES_TERM = 128 * 1024  # 128 KB

SAFE_COMMANDS_ALLOWLIST = {
    # Navigation & listing
    "dir", "ls", "cd", "pwd", "tree",

    # Git operations (read-only and common write ops)
    "git",

    # Node / npm / pnpm / yarn (project-scoped)
    "node", "npm", "npx", "pnpm", "yarn",

    # Python
    "python", "python3", "pip", "pip3",

    # Build tools
    "tsc", "webpack", "vite", "esbuild",

    # File inspection (safe, read-only)
    "type",       # Windows: cat equivalent
    "more",       # Windows pager
    "find",       # Windows/Unix find
    "where",      # Windows: which equivalent
    "which",      # Unix: which

    # System info (read-only)
    "echo", "set", "ver", "hostname", "whoami", "date", "time",
    "ipconfig", "ping", "netstat", "tasklist",
    "systeminfo", "wmic",

    # Environment
    "env", "printenv",

    # PowerShell safe cmdlets (when using pwsh/powershell)
    "powershell", "pwsh",

    # Docker (inspect / status only; full docker allowed since it self-guards)
    "docker", "docker-compose",
}

BLOCKED_PATTERNS = [
    re.compile(r'\brm\s+-[rRfF]', re.I),           # rm -rf
    re.compile(r'\bdel\s+\/[sS]', re.I),           # del /s
    re.compile(r'\bformat\s+[a-z]:', re.I),        # format C:
    re.compile(r'\bregistry\b', re.I),              # registry edits
    re.compile(r'\bshutdown\b', re.I),              # shutdown
    re.compile(r'\brestart\b', re.I),               # restart
    re.compile(r'\btaskkill\b', re.I),              # kill processes
    re.compile(r'\bwmic.*delete\b', re.I),          # wmic delete
    re.compile(r'\bnet\s+user\b', re.I),            # net user (account mgmt)
    re.compile(r'\bnetsh\b', re.I),                 # network configuration changes
    re.compile(r'\bsc\s+(stop|delete|create)\b', re.I), # service control
    re.compile(r'\bpsexec\b', re.I),                # remote execution
    re.compile(r'\bcurl.*\|\s*(bash|sh|cmd)\b', re.I), # curl-pipe-execute
    re.compile(r'\bwget.*\|\s*(bash|sh|cmd)\b', re.I),
    re.compile(r'\binvoke-expression\b', re.I),     # PowerShell IEX
    re.compile(r'\biex\b', re.I),                   # PowerShell IEX shorthand
    re.compile(r'\bstart-process\b.*-verb\s+runas\b', re.I), # UAC elevation
]

class TerminalCommanderInput(BaseModel):
    command: str = Field(..., description="The command to execute.")
    working_directory: Optional[str] = Field(None, description="Optional working directory for the command.")
    use_powershell: bool = Field(False, description="Whether to use PowerShell instead of CMD.")

    @field_validator("command")
    @classmethod
    def validate_command_field(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("command cannot be empty.")
        return value

def get_base_command(command: str) -> str:
    first_token = command.strip().split()[0]
    return pathlib.Path(first_token).name.replace('.exe', '').lower()

def validate_command(command: str) -> Tuple[bool, Optional[str]]:
    # Check blocked patterns first
    for pattern in BLOCKED_PATTERNS:
        if pattern.search(command):
            return False, f"Command matches a blocked pattern: {pattern.pattern}"

    # Check base command against allowlist
    base = get_base_command(command)
    if base not in SAFE_COMMANDS_ALLOWLIST:
        allowed_cmds = sorted(SAFE_COMMANDS_ALLOWLIST)
        return False, f"Command '{base}' is not on the safe allowlist. Allowed commands: {', '.join(allowed_cmds)}"

    return True, None

async def terminal_commander(command: str, working_directory: Optional[str] = None, use_powershell: Optional[bool] = False) -> str:
    """
    Executes a safe Windows CMD or PowerShell command on the local machine.
    Protected by a strict allowlist — only pre-approved commands are permitted.
    Dangerous patterns (rm -rf, del /s, format, shutdown, registry edits, etc.) are blocked even if the base command is allowed.
    Allowed commands include: dir, git, node, npm, python, tsc, docker, ipconfig, and more.
    Use this to run `git status`, `dir`, `npm install`, `tsc --noEmit`, etc.
    """
    logger.info("Starting terminal_commander with command=%s", command)

    try:
        validated = TerminalCommanderInput(command=command, working_directory=working_directory, use_powershell=use_powershell or False)

        # Validation
        allowed, reason = validate_command(validated.command)
        if not allowed:
            return (
                "## ❌ Command Blocked\n\n" +
                f"**Command:** `{validated.command}`\n\n" +
                f"**Reason:** {reason}\n\n" +
                "_If this command should be allowed, add it to the `SAFE_COMMANDS_ALLOWLIST` in `terminal_commander.py`._"
            )

        # Working directory validation
        cwd = None
        if validated.working_directory:
            cwd = pathlib.Path(validated.working_directory).resolve()
            if not cwd.is_dir():
                return f"ERROR: Working directory does not exist or is not a directory: {cwd}"

        # Spawn
        is_windows = platform.system() == "Windows"

        if validated.use_powershell:
            shell = "powershell.exe" if is_windows else "pwsh"
            shell_args = ["-NonInteractive", "-Command", validated.command]
        else:
            shell = "cmd.exe" if is_windows else "/bin/sh"
            shell_args = ["/c", validated.command] if is_windows else ["-c", validated.command]

        start_time = time.time()

        proc = await asyncio.create_subprocess_exec(
            shell, *shell_args,
            cwd=cwd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=os.environ.copy(),
            limit=MAX_OUTPUT_BYTES_TERM
        )

        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=TIMEOUT_MS_TERM / 1000)
            timed_out = False
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            timed_out = True
            stdout = b""
            stderr = b"Timed out after 20 seconds"

        execution_time_ms = int((time.time() - start_time) * 1000)
        exit_code = proc.returncode

        stdout_str = stdout.decode('utf-8', errors='replace').rstrip()
        stderr_str = stderr.decode('utf-8', errors='replace').rstrip()

        if len(stdout_str) > MAX_OUTPUT_BYTES_TERM:
            stdout_str = stdout_str[:MAX_OUTPUT_BYTES_TERM] + "\n[OUTPUT TRUNCATED]"
        if len(stderr_str) > MAX_OUTPUT_BYTES_TERM:
            stderr_str = stderr_str[:MAX_OUTPUT_BYTES_TERM] + "\n[STDERR TRUNCATED]"

        status = "✅ Success" if exit_code == 0 else f"⚠️ Exit Code {exit_code}"
        lines = [
            "## Terminal Commander",
            f"**Command:** `{validated.command}`",
            f"**CWD:** {cwd or os.getcwd()}",
            f"**Shell:** {'PowerShell' if validated.use_powershell else 'CMD'}  |  **Status:** {status}  |  **Time:** {execution_time_ms}ms",
        ]

        if timed_out:
            lines.append(f"\n⏱️ **TIMED OUT** after {TIMEOUT_MS_TERM / 1000} seconds.")

        if stdout_str:
            lines.append(f"\n### Output\n```\n{stdout_str}\n```")
        else:
            lines.append("\n### Output\n*(empty)*")

        if stderr_str:
            lines.append(f"\n### Stderr\n```\n{stderr_str}\n```")

        return "\n".join(lines)
    except ValidationError as e:
        return f"ERROR: Input validation failed: {e}"
    except Exception as e:
        logger.error("Error in terminal_commander: %s", e)
        return f"ERROR: Failed to execute command: {e}"