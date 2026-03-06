import * as fs from "fs";
import * as path from "path";

const IGNORED_DIRS = new Set([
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
]);

const IGNORED_EXTENSIONS = new Set([
  ".exe", ".dll", ".so", ".dylib", ".bin",
  ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".svg",
  ".mp4", ".mp3", ".wav", ".avi",
  ".zip", ".tar", ".gz", ".rar", ".7z",
  ".pdf", ".docx", ".xlsx",
  ".lock",
]);

const MAX_FILE_SIZE_BYTES = 500 * 1024; // 500 KB cap per file

interface FileEntry {
  relativePath: string;
  content: string;
  sizeBytes: number;
}

interface RepoReadResult {
  repoPath: string;
  totalFiles: number;
  skippedFiles: number;
  files: FileEntry[];
  tree: string;
}

function buildTree(dirPath: string, prefix: string = "", isRoot: boolean = true): string {
  const entries = fs.readdirSync(dirPath, { withFileTypes: true });
  const filtered = entries.filter((e) => !IGNORED_DIRS.has(e.name));
  let lines: string[] = [];

  filtered.forEach((entry, index) => {
    const isLast = index === filtered.length - 1;
    const connector = isLast ? "└── " : "├── ";
    lines.push(`${prefix}${connector}${entry.name}`);

    if (entry.isDirectory()) {
      const subPrefix = prefix + (isLast ? "    " : "│   ");
      const subEntryPath = path.join(dirPath, entry.name);
      lines.push(buildTree(subEntryPath, subPrefix, false));
    }
  });

  return lines.join("\n");
}

function collectFiles(
  dirPath: string,
  rootPath: string,
  results: FileEntry[],
  skipped: { count: number }
): void {
  let entries: fs.Dirent[];
  try {
    entries = fs.readdirSync(dirPath, { withFileTypes: true });
  } catch {
    return;
  }

  for (const entry of entries) {
    const fullPath = path.join(dirPath, entry.name);

    if (entry.isDirectory()) {
      if (!IGNORED_DIRS.has(entry.name)) {
        collectFiles(fullPath, rootPath, results, skipped);
      }
      continue;
    }

    if (entry.isFile()) {
      const ext = path.extname(entry.name).toLowerCase();
      if (IGNORED_EXTENSIONS.has(ext)) {
        skipped.count++;
        continue;
      }

      let stat: fs.Stats;
      try {
        stat = fs.statSync(fullPath);
      } catch {
        skipped.count++;
        continue;
      }

      if (stat.size > MAX_FILE_SIZE_BYTES) {
        skipped.count++;
        continue;
      }

      let content: string;
      try {
        content = fs.readFileSync(fullPath, "utf-8");
      } catch {
        skipped.count++;
        continue;
      }

      // Normalize path separators for display (use forward slashes in output)
      const relativePath = path.relative(rootPath, fullPath).replace(/\\/g, "/");
      results.push({ relativePath, content, sizeBytes: stat.size });
    }
  }
}

export function repoReaderTool() {
  return {
    name: "github_repo_reader",
    description:
      "Recursively reads all source files in a local repository directory. " +
      "Automatically ignores `.git`, `node_modules`, binary files, and large files (>500KB). " +
      "Returns a directory tree and the full content of each readable file.",
    inputSchema: {
      type: "object",
      properties: {
        repo_path: {
          type: "string",
          description:
            "Absolute path to the local repository root. " +
            "Windows example: C:\\Users\\YourName\\Projects\\my-repo",
        },
        max_files: {
          type: "number",
          description: "Maximum number of files to return (default: 100, max: 500).",
        },
      },
      required: ["repo_path"],
    },
    async handler(args: { repo_path: string; max_files?: number }): Promise<string> {
      const repoPath = path.resolve(args.repo_path);
      const maxFiles = Math.min(args.max_files ?? 100, 500);

      if (!fs.existsSync(repoPath)) {
        return `ERROR: Path does not exist: ${repoPath}`;
      }

      const stat = fs.statSync(repoPath);
      if (!stat.isDirectory()) {
        return `ERROR: Path is not a directory: ${repoPath}`;
      }

      const tree = buildTree(repoPath);
      const files: FileEntry[] = [];
      const skipped = { count: 0 };

      collectFiles(repoPath, repoPath, files, skipped);

      const limitedFiles = files.slice(0, maxFiles);
      if (files.length > maxFiles) {
        skipped.count += files.length - maxFiles;
      }

      const result: RepoReadResult = {
        repoPath,
        totalFiles: limitedFiles.length,
        skippedFiles: skipped.count,
        files: limitedFiles,
        tree,
      };

      const sections: string[] = [
        `# Repository: ${path.basename(repoPath)}`,
        `**Path:** ${result.repoPath}`,
        `**Files Read:** ${result.totalFiles}  |  **Skipped:** ${result.skippedFiles}`,
        `\n## Directory Tree\n\`\`\`\n${result.tree}\n\`\`\``,
        `\n## File Contents`,
      ];

      for (const file of result.files) {
        const ext = path.extname(file.relativePath).slice(1) || "txt";
        sections.push(
          `\n### ${file.relativePath}\n` +
          `*Size: ${(file.sizeBytes / 1024).toFixed(1)} KB*\n` +
          `\`\`\`${ext}\n${file.content}\n\`\`\``
        );
      }

      return sections.join("\n");
    },
  };
}
