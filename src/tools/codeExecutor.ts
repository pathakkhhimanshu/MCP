import { spawn } from "child_process";
import * as fs from "fs";
import * as path from "path";
import * as os from "os";
import * as crypto from "crypto";

type Language = "python" | "node";

interface ExecutionResult {
  language: string;
  stdout: string;
  stderr: string;
  exitCode: number | null;
  executionTimeMs: number;
  timedOut: boolean;
}

const TIMEOUT_MS = 15_000; // 15 second hard limit
const MAX_OUTPUT_BYTES = 64 * 1024; // 64 KB output cap

function getInterpreter(language: Language): { cmd: string; args: string[] } {
  if (language === "python") {
    // Prefer python3 on Linux/Mac, python on Windows
    const winCmd = process.platform === "win32" ? "python" : "python3";
    return { cmd: winCmd, args: [] };
  }
  return { cmd: "node", args: [] };
}

function getTempFilePath(language: Language): string {
  const ext = language === "python" ? ".py" : ".js";
  const id = crypto.randomBytes(8).toString("hex");
  return path.join(os.tmpdir(), `mcp_exec_${id}${ext}`);
}

export function codeExecutorTool() {
  return {
    name: "code_executor",
    description:
      "Executes a small Python or Node.js code snippet in a sandboxed child process. " +
      "Hard limits: 15 second timeout, 64 KB output cap. " +
      "The snippet runs in an isolated temp file — no persistent state between calls. " +
      "Ideal for quick calculations, data transformations, and API-free logic.",
    inputSchema: {
      type: "object",
      properties: {
        language: {
          type: "string",
          enum: ["python", "node"],
          description: "The language runtime to use: 'python' or 'node'.",
        },
        code: {
          type: "string",
          description: "The code snippet to execute. Keep it self-contained.",
        },
      },
      required: ["language", "code"],
    },
    async handler(args: { language: Language; code: string }): Promise<string> {
      const { language, code } = args;
      const tmpFile = getTempFilePath(language);

      try {
        fs.writeFileSync(tmpFile, code, "utf-8");
      } catch (err) {
        return `ERROR: Could not write temp file.\n${String(err)}`;
      }

      const { cmd, args: extraArgs } = getInterpreter(language);
      const startTime = Date.now();

      const result = await new Promise<ExecutionResult>((resolve) => {
        const proc = spawn(cmd, [...extraArgs, tmpFile], {
          timeout: TIMEOUT_MS,
          shell: process.platform === "win32", // Required for Windows PATH resolution
        });

        let stdout = "";
        let stderr = "";
        let timedOut = false;

        const stdoutTimer = setTimeout(() => {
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
          if (stderr.length > MAX_OUTPUT_BYTES) {
            stderr = stderr.slice(0, MAX_OUTPUT_BYTES) + "\n[STDERR TRUNCATED]";
          }
        });

        proc.on("close", (exitCode) => {
          clearTimeout(stdoutTimer);
          resolve({
            language,
            stdout: stdout.trimEnd(),
            stderr: stderr.trimEnd(),
            exitCode,
            executionTimeMs: Date.now() - startTime,
            timedOut,
          });
        });

        proc.on("error", (err) => {
          clearTimeout(stdoutTimer);
          resolve({
            language,
            stdout: "",
            stderr: `Failed to start process: ${err.message}\n\nMake sure '${cmd}' is installed and on your PATH.`,
            exitCode: -1,
            executionTimeMs: Date.now() - startTime,
            timedOut: false,
          });
        });
      });

      // Cleanup temp file
      try {
        fs.unlinkSync(tmpFile);
      } catch {
        // Non-fatal
      }

      const lines: string[] = [
        `## Code Execution Result`,
        `**Language:** ${result.language}  |  **Exit Code:** ${result.exitCode ?? "N/A"}  |  **Time:** ${result.executionTimeMs}ms`,
      ];

      if (result.timedOut) {
        lines.push(`\n⚠️ **TIMED OUT** after ${TIMEOUT_MS / 1000} seconds.`);
      }

      if (result.stdout) {
        lines.push(`\n### stdout\n\`\`\`\n${result.stdout}\n\`\`\``);
      } else {
        lines.push(`\n### stdout\n*(empty)*`);
      }

      if (result.stderr) {
        lines.push(`\n### stderr\n\`\`\`\n${result.stderr}\n\`\`\``);
      }

      return lines.join("\n");
    },
  };
}
