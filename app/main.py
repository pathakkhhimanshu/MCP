#!/usr/bin/env python3
"""
AI Dev Assistant - MCP Server
------------------------------------------------------------
A production-ready Model Context Protocol server that bridges
Claude Desktop with your local Windows 10 development environment.

Tools:
   1. github_repo_reader   - Recursively read local repos
   2. code_executor        - Run Python / Node.js snippets
   3. doc_search           - Keyword search across local docs
   4. terminal_commander   - Safe CMD/PowerShell execution
"""

import asyncio
import logging
import os
import pathlib
import re
import subprocess
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple

from app.tools.repo_reader import github_repo_reader
from app.tools.code_executor import code_executor
from app.tools.doc_search import doc_search
from app.tools.terminal_commander import terminal_commander
from mcp.server import FastMCP

logging.basicConfig(level=logging.INFO)

mcp = FastMCP("ai-dev-assistant")

# Register tools
github_repo_reader = mcp.tool()(github_repo_reader)
code_executor = mcp.tool()(code_executor)
doc_search = mcp.tool()(doc_search)
terminal_commander = mcp.tool()(terminal_commander)



def main() -> None:
    """Start the MCP server using the configured tool set."""
    mcp.run()


if __name__ == "__main__":
    main()