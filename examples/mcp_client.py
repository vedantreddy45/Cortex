"""Launch the installed MCP server and preview a user turn without saving."""

import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    # Pass only this integration's settings, never the entire parent environment.
    names = ("URL", "USERNAME", "PASSWORD", "PROFILE", "KEY", "CA_FILE")
    env = {
        key: os.environ[key]
        for key in ("CORTEX_" + name for name in names)
        if key in os.environ
    }
    env.setdefault("CORTEX_PROFILE", "practice")
    command = Path(sys.executable).with_name(
        "cortex-mcp.exe" if os.name == "nt" else "cortex-mcp"
    )
    settings = StdioServerParameters(command=str(command), env=env)
    async with (
        stdio_client(settings) as (reader, writer),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        catalog = await session.list_tools()
        print("Available tools:", ", ".join(tool.name for tool in catalog.tools))
        # Tool discovery and invocation are distinct operations. A dry run
        # exercises both while leaving the target notebook unchanged.
        result = await session.call_tool(
            "observe", {"text": "I study Python.", "dry_run": True}
        )
        if result.isError:
            raise RuntimeError("Preview failed. Check your Cortex connection.")
        print("Preview:", result.structuredContent)


if __name__ == "__main__":
    asyncio.run(main())
