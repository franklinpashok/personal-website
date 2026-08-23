"""STEP 05 — The agent.

Run:  python 05_agent.py                       # interactive
      python 05_agent.py "one-shot question"

Everything the previous four steps built, assembled:

    step 02  the tool loop            -> run by the SDK's tool runner
    step 03  retrieval over your data -> reachable as a tool, not a fixed step
    step 04  MCP                      -> where the tools come from
    new      memory across turns      -> conversation history, mirrored by hand
    new      a local tool alongside   -> MCP tools and native tools mix freely

WHAT MAKES THIS AN AGENT

Not the model, and not the tools. It is that the control flow is decided at
runtime by the model rather than in advance by you. Step 03 always did exactly
one search with exactly the user's words. This version can search twice with
different phrasings, notice the results are thin, read a whole document
instead, then answer — and the code contains no branch for any of that.

That is the trade. You get flexibility you did not have to write; you give up
knowing in advance what will happen, which is why `max_iterations` and the
tool-call logging below are not optional extras.

WHEN NOT TO BUILD ONE

If a fixed pipeline can do the job, build the fixed pipeline. Step 03 is
cheaper, faster, and testable. Reach for an agent when the task genuinely
cannot be specified in advance — and when a wrong answer is recoverable.

TWO THINGS TO WATCH IN THE CODE

  * History mirroring. The runner keeps its own message list internally and
    does not expose it, so to have a *conversation* we rebuild the history as
    we iterate. That is what `generate_tool_call_response()` is for.
  * `save_note` is a plain Python function turned into a tool by a decorator.
    Claude cannot tell it apart from the MCP tools. Tools are tools.
"""

import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path

from anthropic import beta_async_tool
from anthropic.lib.tools.mcp import async_mcp_tool
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import common
from common import MODEL, log

SERVER_SCRIPT = str(Path(__file__).parent / "04_mcp_server.py")
NOTES_FILE = Path(__file__).parent / "agent_notes.md"

MAX_ITERATIONS = 10

SYSTEM = """\
You are a technical assistant for Franklin's personal-website project. You have
tools that search and read the project's internal documentation.

How to work:
- Search before you answer anything about this project. If the first search
  comes back thin or off-target, search again with different wording rather
  than guessing.
- Cite the source label of every passage you rely on, like [04-iam-guardrails#2].
- If the documentation genuinely does not cover something, say so and say what
  would need to be documented. Do not fill the gap from general AWS knowledge
  without flagging that that is what you are doing.
- Be concise. Prefer specifics over hedging."""


# ---------------------------------------------------------------------------
# A local tool, defined right here in the client.
# ---------------------------------------------------------------------------
# @beta_async_tool builds the JSON Schema from the type hints and the tool
# description from the docstring -- the same generation the MCP server did, but
# in-process. Use a local tool when it needs something only this program has
# (its filesystem, its user, its session); use MCP when it should be reusable.


@beta_async_tool
async def save_note(topic: str, note: str) -> str:
    """Append a note to the user's running notes file.

    Call this when the user asks you to remember, note down, or save
    something for later. Do not call it unprompted.

    Args:
        topic: A short heading for the note, a few words.
        note: The note text itself, in markdown.
    """
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    NOTES_FILE.parent.mkdir(parents=True, exist_ok=True)
    with NOTES_FILE.open("a", encoding="utf-8") as handle:
        handle.write(f"\n## {topic}\n_{stamp}_\n\n{note}\n")
    return f"Saved under '{topic}' in {NOTES_FILE.name}."


# A tool with a side effect is where the safety question starts. This one only
# appends to a scratch file, so it runs unattended. If a tool deleted data,
# spent money, or sent a message, it would need a confirmation gate -- either
# inside the function (prompt, and return "user declined") or by inspecting the
# pending tool_use block in the loop below before letting the runner proceed.


async def run_turn(client, tools, history: list, meter) -> list:
    """One user turn: let the agent loop until it has an answer.

    Returns the updated history. The runner does not hand its internal message
    list back, so we mirror it here as messages go past -- that mirrored list
    is what gives the next turn its memory.
    """
    runner = client.beta.messages.tool_runner(
        model=MODEL,
        max_tokens=16000,
        max_iterations=MAX_ITERATIONS,
        system=SYSTEM,
        tools=tools,
        # A copy: we append to `history` while the runner is still iterating,
        # and the runner should not see those appends mid-loop.
        messages=list(history),
        output_config={"effort": "medium"},
    )

    final = None
    async for message in runner:
        final = message
        meter.add(message)

        for block in message.content:
            if block.type == "tool_use":
                args = ", ".join(f"{k}={v!r}" for k, v in block.input.items())
                log(f"  · {block.name}({args})")

        history.append({"role": "assistant", "content": message.content})

        # Cached by the runner -- calling this does not run the tools a second
        # time. Returns None on the final turn, when no tool was requested.
        tool_response = await runner.generate_tool_call_response()
        if tool_response is not None:
            history.append(tool_response)

    if final is None:
        log("  ! the runner produced no message")
        return history
    if final.stop_reason == "max_tokens":
        log("  ! response hit max_tokens and was truncated")
    if final.stop_reason == "tool_use":
        # The runner stopped while Claude still wanted tools -- it hit
        # max_iterations. The answer below is incomplete.
        log(f"  ! stopped at the {MAX_ITERATIONS}-iteration cap")

    print("\n" + common.text_of(final) + "\n")
    return history


async def main() -> None:
    question = " ".join(a for a in sys.argv[1:] if not a.startswith("--"))

    common.banner("05", "The agent", "model-decided control flow, tools from two sources, memory across turns")

    params = StdioServerParameters(command=sys.executable, args=[SERVER_SCRIPT])

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            mcp_tools = (await session.list_tools()).tools

            # MCP tools and the local tool, in one flat list. Claude sees no
            # distinction -- and neither does the runner.
            tools = [async_mcp_tool(t, session) for t in mcp_tools] + [save_note]

            log(f"\ntools: {', '.join(t.name for t in mcp_tools)}, save_note")

            client = common.make_async_client()
            meter = common.Meter()
            history: list = []

            with common.api_errors():
                if question:
                    history.append({"role": "user", "content": question})
                    log(f"\n> {question}")
                    await run_turn(client, tools, history, meter)
                else:
                    log("\nAsk about the project's hosting, CI/CD, Terraform "
                        "layout, IAM boundary, or\nthe document-AI pipeline. "
                        "Ctrl-C or an empty line to quit.\n")
                    log("Try:  what stops CI from escalating its own privileges?")
                    log("      and how does that interact with the doc AI lambda?")
                    log("      save that as a note called 'iam recap'\n")
                    while True:
                        try:
                            user_input = input("> ").strip()
                        except (EOFError, KeyboardInterrupt):
                            break
                        if not user_input:
                            break
                        history.append({"role": "user", "content": user_input})
                        history = await run_turn(client, tools, history, meter)

            meter.report("(step 05 — whole session)")
            log(
                "\nThat is the full picture. Every step used one endpoint,"
                "\nmessages.create, with progressively more of its fields filled"
                "\nin. There was never a separate agent API to move up to."
            )


if __name__ == "__main__":
    asyncio.run(main())
