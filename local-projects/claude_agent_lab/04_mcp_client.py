"""STEP 04b — Connecting an MCP server to Claude.

Run:  python 04_mcp_client.py
      python 04_mcp_client.py --inspect        # tool discovery only, no API call
      python 04_mcp_client.py "your question"

This step joins the two halves of the lab. `04_mcp_server.py` exposes the
retrieval from step 03 as MCP tools; here we discover them and hand them to
Claude using the loop from step 02 — except the SDK writes the loop for us.

The sequence:

    1. Launch the server as a subprocess (stdio transport).
    2. `initialize()` — the protocol handshake.
    3. `list_tools()` — discovery. Note what comes back: names, descriptions,
       and JSON Schemas, generated from the server's function signatures and
       docstrings. Run with --inspect to read them.
    4. `async_mcp_tool(t, session)` — wrap each MCP tool as a Claude tool. This
       is the whole bridge: an adapter, about a dozen lines inside the SDK.
    5. `tool_runner(...)` — the SDK's implementation of step 02's loop.

Everything is async here, because the MCP session is. Note the one API wrinkle:
`tool_runner()` itself is NOT awaited — it returns a runner object, which you
then iterate with `async for`.
"""

import asyncio
import json
import sys
import textwrap
from pathlib import Path

from anthropic.lib.tools.mcp import async_mcp_tool
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import common
from common import MODEL, log

QUESTION = (
    "What stops a GitHub Actions workflow in this repo from granting itself "
    "administrator permissions?"
)

SERVER_SCRIPT = str(Path(__file__).parent / "04_mcp_server.py")

SYSTEM = """\
You answer questions about this project using the MCP tools available to you.
Search before answering. Cite the source label of each passage you rely on,
like [04-iam-guardrails#2]. If the tools turn up nothing relevant, say so."""


async def main() -> None:
    inspect_only = "--inspect" in sys.argv
    question = " ".join(a for a in sys.argv[1:] if not a.startswith("--")) or QUESTION

    common.banner("04", "MCP", "discovering tools from a separate process, then using them normally")

    # 1. Launch the server. `sys.executable` is this venv's python, so the
    #    subprocess gets the same installed packages.
    params = StdioServerParameters(command=sys.executable, args=[SERVER_SCRIPT])

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            # 2. Handshake: version negotiation and capability exchange.
            init = await session.initialize()
            log(f"\nconnected to MCP server: {init.server_info.name} "
                f"(MCP protocol {init.protocol_version})")

            # 3. Discovery. The client did not need to know these in advance.
            tools_result = await session.list_tools()
            log(f"discovered {len(tools_result.tools)} tools:\n")
            for tool in tools_result.tools:
                schema = tool.input_schema or {}
                params_ = ", ".join(schema.get("properties", {}))
                log(f"  - {tool.name}({params_})")
                if inspect_only:
                    log(textwrap.indent(
                        "description:\n"
                        + textwrap.indent((tool.description or "").strip(), "  ")
                        + "\ninput_schema:\n"
                        + textwrap.indent(json.dumps(schema, indent=2), "  "),
                        "      ",
                    ))
                    log("")

            if inspect_only:
                log("Those descriptions and schemas were generated from the "
                    "\nserver's docstrings and type hints. Claude sees exactly "
                    "\nthis -- which is why the docstrings there are written as "
                    "\ninstructions rather than as notes to yourself.")
                return

            # 4. Bridge MCP tools -> Claude tools.
            claude_tools = [async_mcp_tool(t, session) for t in tools_result.tools]

            client = common.make_async_client()
            meter = common.Meter()

            log(f"\nquestion: {question}\n")

            # 5. The runner is step 02's loop, maintained by the SDK: it calls
            #    the API, executes any requested tools, feeds results back, and
            #    stops when Claude stops asking. `max_iterations` is the same
            #    safety bound we wrote by hand.
            #
            #    NOT awaited -- tool_runner() returns the runner itself.
            runner = client.beta.messages.tool_runner(
                model=MODEL,
                max_tokens=16000,
                max_iterations=8,
                system=SYSTEM,
                tools=claude_tools,
                messages=[{"role": "user", "content": question}],
                output_config={"effort": "medium"},
            )

            final = None
            with common.api_errors():
                async for message in runner:
                    final = message
                    meter.add(message)
                    for block in message.content:
                        if block.type == "tool_use":
                            log(f"[claude] calls {block.name}({block.input})")
                    log(f"[turn] stop_reason={message.stop_reason}")

            log("")
            print(common.text_of(final))
            meter.report("(step 04 — MCP tools via the tool runner)")

            log(
                "\nThe model was never told these tools came from MCP. It saw"
                "\nordinary tool definitions. MCP's value is on your side of the"
                "\nwire: that server is a separate, reusable process. Plug it"
                "\ninto Claude Code with the .mcp.json in readme.md and you get"
                "\nthe same three tools in your editor, unchanged."
            )


if __name__ == "__main__":
    asyncio.run(main())
