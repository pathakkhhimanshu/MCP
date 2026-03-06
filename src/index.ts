#!/usr/bin/env node
/**
 * AI Dev Assistant - MCP Server
 * ------------------------------------------------------------
 * A production-ready Model Context Protocol server that bridges
 * Claude Desktop with your local Windows 10 development environment.
 *
 * Tools:
 *   1. github_repo_reader   - Recursively read local repos
 *   2. code_executor        - Run Python / Node.js snippets
 *   3. doc_search           - Keyword search across local docs
 *   4. terminal_commander   - Safe CMD/PowerShell execution
 */

import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import {
  CallToolRequestSchema,
  ListToolsRequestSchema,
  McpError,
  ErrorCode,
} from "@modelcontextprotocol/sdk/types.js";

import { repoReaderTool } from "./tools/repoReader.js";
import { codeExecutorTool } from "./tools/codeExecutor.js";
import { docSearchTool } from "./tools/docSearch.js";
import { terminalCommanderTool } from "./tools/terminalCommander.js";

// Tool Registry ------------------------------------------------------------

const tools = [
  repoReaderTool(),
  codeExecutorTool(),
  docSearchTool(),
  terminalCommanderTool(),
];

const toolMap = new Map(tools.map((t) => [t.name, t]));

// Server Setup -------------------------------------------------------------

const server = new Server(
  {
    name: "ai-dev-assistant",
    version: "1.0.0",
  },
  {
    capabilities: {
      tools: {},
    },
  }
);

// List Tools Handler -------------------------------------------------------

server.setRequestHandler(ListToolsRequestSchema, async () => {
  return {
    tools: tools.map((tool) => ({
      name: tool.name,
      description: tool.description,
      inputSchema: tool.inputSchema,
    })),
  };
});

// Call Tool Handler --------------------------------------------------------

server.setRequestHandler(CallToolRequestSchema, async (request) => {
  const { name, arguments: args } = request.params;

  const tool = toolMap.get(name);
  if (!tool) {
    throw new McpError(
      ErrorCode.MethodNotFound,
      `Tool not found: '${name}'. Available tools: ${[...toolMap.keys()].join(", ")}`
    );
  }

  try {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const result = await tool.handler(args as any);
    return {
      content: [
        {
          type: "text",
          text: result,
        },
      ],
    };
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    console.error(`[ai-dev-assistant] Error in tool '${name}':`, message);
    throw new McpError(
      ErrorCode.InternalError,
      `Tool '${name}' failed: ${message}`
    );
  }
});

// Startup ------------------------------------------------------------------

async function main(): Promise<void> {
  const transport = new StdioServerTransport();
  await server.connect(transport);

  // Log to stderr only (stdout is reserved for MCP protocol messages)
  console.error(
    `[ai-dev-assistant] MCP Server v1.0.0 running on stdio.\n` +
      `[ai-dev-assistant] Registered tools: ${tools.map((t) => t.name).join(", ")}`
  );
}

main().catch((error) => {
  console.error("[ai-dev-assistant] Fatal error:", error);
  process.exit(1);
});
