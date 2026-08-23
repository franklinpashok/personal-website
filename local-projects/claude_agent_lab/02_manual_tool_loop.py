"""STEP 02 — Tool use, with the loop written by hand.

Run:  python 02_manual_tool_loop.py
      python 02_manual_tool_loop.py "your own question"

This is the mechanism underneath every agent framework you will ever use. It
is worth writing once by hand so that the frameworks stop looking like magic.

The loop:

    1. Send the conversation plus a list of tool definitions.
    2. If stop_reason == "tool_use", Claude has asked for one or more tools.
    3. Run them yourself, locally. The API never executes your code.
    4. Append the assistant turn, then append the results as a user turn.
    5. Go back to 1. Stop when stop_reason == "end_turn".

Three rules that are easy to get wrong:

  * Append the WHOLE `response.content`, not just the text. It contains the
    tool_use blocks, and dropping them breaks the pairing on the next request.
  * Every tool_result must carry the `tool_use_id` of the request it answers.
  * If Claude asks for several tools at once, return ALL results in a SINGLE
    user message. Splitting them across messages quietly teaches the model to
    stop making parallel calls.

The tools here are deliberately naive: list the documents, read a whole
document. Watch the token count at the end — that is the number step 03 beats.
"""

import sys

import common
from common import MODEL, log
from retrieval import load_documents

QUESTION = (
    "Why does the root Terraform configuration declare a second AWS provider "
    "aliased to us-east-1, and what breaks without it?"
)

MAX_ITERATIONS = 8  # Always bound an agentic loop. Always.

DOCUMENTS = {doc_id: (title, text) for doc_id, title, text in load_documents()}


# ---------------------------------------------------------------------------
# Tool definitions: name, description, JSON Schema. That is all a tool is.
# ---------------------------------------------------------------------------
# The description is not documentation for you -- it is the prompt that decides
# whether Claude calls this tool at all. Say WHEN to use it, not just what it
# does. Recent Opus models reach for tools conservatively, so an explicit
# trigger condition measurably improves the call rate.

TOOLS = [
    {
        "name": "list_documents",
        "description": (
            "List the available internal documents about this project's AWS "
            "infrastructure, CI/CD, and repository conventions. Call this "
            "first, before answering any question about how this project "
            "works, so you know what you can read."
        ),
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "read_document",
        "description": (
            "Read the full text of one internal document. Call this after "
            "list_documents when a document's title looks relevant to the "
            "question. Prefer reading a document over answering from memory."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "doc_id": {
                    "type": "string",
                    "description": "Document id exactly as returned by list_documents.",
                }
            },
            "required": ["doc_id"],
            "additionalProperties": False,
        },
    },
]


def execute_tool(name: str, tool_input: dict) -> tuple[str, bool]:
    """Run a tool locally. Returns (result_text, is_error).

    Note the error path. Returning a readable error with is_error=True lets
    Claude recover -- it will usually correct the argument and retry. Raising
    an exception here just kills your program.
    """
    if name == "list_documents":
        lines = [f"{doc_id}: {title}" for doc_id, (title, _) in DOCUMENTS.items()]
        return "\n".join(lines), False

    if name == "read_document":
        doc_id = tool_input.get("doc_id", "")
        if doc_id not in DOCUMENTS:
            return (
                f"No document with id '{doc_id}'. Valid ids: "
                f"{', '.join(DOCUMENTS)}",
                True,
            )
        return DOCUMENTS[doc_id][1], False

    return f"Unknown tool '{name}'.", True


def main() -> None:
    question = " ".join(a for a in sys.argv[1:] if not a.startswith("--")) or QUESTION

    common.banner("02", "Manual tool loop", "how an agent actually runs: request, execute, feed back, repeat")

    client = common.make_client()
    meter = common.Meter()

    log(f"\nquestion: {question}\n")

    messages = [{"role": "user", "content": question}]
    response = None

    for iteration in range(1, MAX_ITERATIONS + 1):
        with common.api_errors():
            response = client.messages.create(
                model=MODEL,
                max_tokens=16000,
                system=(
                    "You answer questions about this project using the "
                    "provided tools. Read the relevant documents before "
                    "answering, and state which document supports each claim."
                ),
                tools=TOOLS,
                messages=messages,
                output_config={"effort": "medium"},
            )
        meter.add(response)

        log(f"[turn {iteration}] stop_reason={response.stop_reason} "
            f"(+{response.usage.input_tokens:,} in / "
            f"{response.usage.output_tokens:,} out)")

        if response.stop_reason == "end_turn":
            break

        tool_uses = [b for b in response.content if b.type == "tool_use"]
        if not tool_uses:
            break

        # Rule 1: append the entire content list, tool_use blocks included.
        messages.append({"role": "assistant", "content": response.content})

        tool_results = []
        for call in tool_uses:
            result, is_error = execute_tool(call.name, call.input)
            log(f"           -> {call.name}({call.input}) "
                f"{'ERROR' if is_error else f'{len(result):,} chars'}")
            tool_results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": call.id,  # Rule 2: pair by id.
                    "content": result,
                    "is_error": is_error,
                }
            )

        # Rule 3: all results, one message.
        messages.append({"role": "user", "content": tool_results})
    else:
        log(f"\nHit the {MAX_ITERATIONS}-iteration cap without finishing.")

    log("")
    print(common.text_of(response))

    meter.report("(step 02 — naive: reads whole documents)")
    log(
        "\nThis works, and it is already an agent: Claude chose which documents"
        "\nto read, in what order, and when it had enough. But it pulled entire"
        "\nfiles into context to answer one question. Step 03 retrieves only the"
        "\npassages that matter -- compare the input token counts."
    )


if __name__ == "__main__":
    main()
