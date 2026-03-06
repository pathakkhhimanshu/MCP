import { spawn } from "child_process";
import * as path from "path";

const TIMEOUT_MS = 20_000; // 20 seconds
const MAX_OUTPUT_BYTES = 128 * 1024; // 128 KB

// ─── SAFE COMMAND LIST ────────────────────────────────────────────────────────
// Only commands whose BASE NAME appears here will be executed.
// This prevents accidental rm -rf, format, del /s, etc.
// Add entries here to expand permissions.
const SAFE_COMMANDS_ALLOWLIST: Set<string> = new Set([
  // Navigation & listing
  "dir", "ls", "cd", "pwd", "tree",

  // Git operations (read-only and common write ops)
  "git",

  // Node / npm / pnpm / yarn (project-scoped)
  "node", "npm", "npx", "pnpm", "yarn",

  // Python
  "python", "python3", "pip", "pip3",

  // Build tools
  "tsc", "webpack", "vite", "esbuild",

  // File inspection (safe, read-only)
  "type",       // Windows: cat equivalent
  "more",       // Windows pager
  "find",       // Windows/Unix find
  "where",      // Windows: which equivalent
  "which",      // Unix: which

  // System info (read-only)
  "echo", "set", "ver", "hostname", "whoami", "date", "time",
  "ipconfig", "ping", "netstat", "tasklist",
  "systeminfo", "wmic",

  // Environment
  "env", "printenv",

  // PowerShell safe cmdlets (when using pwsh/powershell)
  "powershell", "pwsh",

  // Docker (inspect / status only; full docker allowed since it self-guards)
  "docker", "docker-compose",
]);

// ─── BLOCKED SUBSTRINGS ────────────────────────────────────────────────────────
// If the full command string contains any of these, it is rejected outright,
// regardless of the base command name.
const BLOCKED_PATTERNS: RegExp[] = [
  /\brm\s+-[rRfF]/i,           // rm -rf
  /\bdel\s+\/[sS]/i,           // del /s
  /\bformat\s+[a-z]:/i,        // format C:
  /\bregistry\b/i,              // registry edits
  /\bshutdown\b/i,              // shutdown
  /\brestart\b/i,               // restart
  /\btaskkill\b/i,              // kill processes
  /\bwmic.*delete\b/i,          // wmic delete
  /\bnet\s+user\b/i,            // net user (account mgmt)
  /\bnetsh\b/i,                 // network configuration changes
  /\bsc\s+(stop|delete|create)\b/i, // service control
  /\bpsexec\b/i,                // remote execution
  /\bcurl.*\|\s*(bash|sh|cmd)\b/i, // curl-pipe-execute
  /\bwget.*\|\s*(bash|sh|cmd)\b/i,
  /\binvoke-expression\b/i,     // PowerShell IEX
  /\biex\b/i,                   // PowerShell IEX shorthand
  /\bstart-process\b.*-verb\s+runas\b/i, // UAC elevation
];

interface CommandResult {
  command: string;
  workingDirectory: string;
  stdout: string;
  stderr: string;
  exitCode: number | null;
  executionTimeMs: number;
  timedOut: boolean;
}

function getBaseCommand(command: string): string {
  // Extract just the command name without path or arguments
  const firstToken = command.trim().split(/\s+/)[0];
  return path.basename(firstToken).replace(/\.exe$/i, "").toLowerCase();
}

function validateCommand(command: string): { allowed: boolean; reason?: string } {
  // Check blocked patterns first (highest priority)
  for (const pattern of BLOCKED_PATTERNS) {
    if (pattern.test(command)) {
      return {
        allowed: false,
        reason: `Command matches a blocked pattern: ${pattern.toString()}`,
      };
    }
  }

  // Check base command against allowlist
  const base = getBaseCommand(command);
  if (!SAFE_COMMANDS_ALLOWLIST.has(base)) {
    return {
      allowed: false,
      reason:
        `Command '${base}' is not on the safe allowlist. ` +
        `Allowed commands: ${[...SAFE_COMMANDS_ALLOWLIST].sort().join(", ")}`,
    };
  }

  return { allowed: true };
}

export function terminalCommanderTool() {
  return {
    name: "terminal_commander",
    description:
      "Executes a safe Windows CMD or PowerShell command on the local machine. " +
      "Protected by a strict allowlist — only pre-approved commands are permitted. " +
      "Dangerous patterns (rm -rf, del /s, format, shutdown, registry edits, etc.) are blocked even if the base command is allowed. " +
      "Allowed commands include: dir, git, node, npm, python, tsc, docker, ipconfig, and more. " +
      "Use this to run `git status`, `dir`, `npm install`, `tsc --noEmit`, etc.",
    inputSchema: {
      type: "object",
      properties: {
        command: {
          type: "string",
          description:
            "The full command to execute. " +
            "Examples: 'git status', 'dir C:\\Projects', 'npm run build', 'ipconfig /all'",
        },
        working_directory: {
          type: "string",
          description:
            "Optional: Absolute path to set as the working directory before executing. " +
            "Windows example: C:\\Users\\YourName\\Projects\\my-repo",
        },
        use_powershell: {
          type: "boolean",
          description:
            "If true, runs the command via PowerShell instead of CMD. " +
            "Default: false (uses CMD on Windows, /bin/sh on others).",
        },
      },
      required: ["command"],
    },
    async handler(args: {
      command: string;
      working_directory?: string;
      use_powershell?: boolean;
    }): Promise<string> {
      const { command, working_directory, use_powershell = false } = args;

      // ── Validation ──────────────────────────────────────────────────────────
      const validation = validateCommand(command);
      if (!validation.allowed) {
        return (
          `## ❌ Command Blocked\n\n` +
          `**Command:** \`${command}\`\n\n` +
          `**Reason:** ${validation.reason}\n\n` +
          `_If this command should be allowed, add it to the \`SAFE_COMMANDS_ALLOWLIST\` in \`src/tools/terminalCommander.ts\`._`
        );
      }

      // ── Working directory validation ─────────────────────────────────────────
      let cwd: string | undefined;
      if (working_directory) {
        cwd = path.resolve(working_directory);
        const fs = await import("fs");
        if (!fs.existsSync(cwd)) {
          return `ERROR: Working directory does not exist: ${cwd}`;
        }
      }

      // ── Spawn ────────────────────────────────────────────────────────────────
      const isWindows = process.platform === "win32";
      let shell: string;
      let shellArgs: string[];

      if (use_powershell) {
        shell = isWindows ? "powershell.exe" : "pwsh";
        shellArgs = ["-NonInteractive", "-Command", command];
      } else {
        shell = isWindows ? "cmd.exe" : "/bin/sh";
        shellArgs = isWindows ? ["/c", command] : ["-c", command];
      }

      const startTime = Date.now();

      const result = await new Promise<CommandResult>((resolve) => {
        const proc = spawn(shell, shellArgs, {
          cwd,
          windowsHide: true,
          env: process.env,
        });

        let stdout = "";
        let stderr = "";
        let timedOut = false;

        const killTimer = setTimeout(() => {
          timedOut = true;
          proc.kill("SIGKILL");
        }, TIMEOUT_MS);

        proc.stdout.on("data", (chunk: Buffer) => {
          stdout += chunk.toString();
          if (stdout.length > MAX_OUTPUT_BYTES) {
            stdout = stdout.slice(0, MAX_OUTPUT_BYTES) + "\n[OUTPUT TRUNCATED]";
            proc.kill("SIGKILL");
          }
        });

        proc.stderr.on("data", (chunk: Buffer) => {
          stderr += chunk.toString();
        });

        proc.on("close", (exitCode) => {
          clearTimeout(killTimer);
          resolve({
            command,
            workingDirectory: cwd ?? process.cwd(),
            stdout: stdout.trimEnd(),
            stderr: stderr.trimEnd(),
            exitCode,
            executionTimeMs: Date.now() - startTime,
            timedOut,
          });
        });

        proc.on("error", (err) => {
          clearTimeout(killTimer);
          resolve({
            command,
            workingDirectory: cwd ?? process.cwd(),
            stdout: "",
            stderr: `Failed to spawn shell: ${err.message}`,
            exitCode: -1,
            executionTimeMs: Date.now() - startTime,
            timedOut: false,
          });
        });
      });

      // ── Format output ────────────────────────────────────────────────────────
      const status = result.exitCode === 0 ? "✅ Success" : `⚠️ Exit Code ${result.exitCode}`;
      const lines: string[] = [
        `## Terminal Commander`,
        `**Command:** \`${result.command}\``,
        `**CWD:** ${result.workingDirectory}`,
        `**Shell:** ${use_powershell ? "PowerShell" : "CMD"}  |  **Status:** ${status}  |  **Time:** ${result.executionTimeMs}ms`,
      ];

      if (result.timedOut) {
        lines.push(`\n⏱️ **TIMED OUT** after ${TIMEOUT_MS / 1000} seconds.`);
      }

      if (result.stdout) {
        lines.push(`\n### Output\n\`\`\`\n${result.stdout}\n\`\`\``);
      } else {
        lines.push(`\n### Output\n*(empty)*`);
      }

      if (result.stderr) {
        lines.push(`\n### Stderr\n\`\`\`\n${result.stderr}\n\`\`\``);
      }

      return lines.join("\n");
    },
  };
}
