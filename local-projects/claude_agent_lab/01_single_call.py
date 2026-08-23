"""STEP 01 — One request, one response.

Run:  python 01_single_call.py
      python 01_single_call.py --show-thinking
      python 01_single_call.py "your own question"

What to notice:

  * `client.messages.create()` is the whole API. Tool use, RAG, agents, MCP —
    everything later in this lab is still this one endpoint with more fields
    filled in. There is no separate "agents API" to graduate to.

  * `response.content` is a LIST OF TYPED BLOCKS, not a string. Text, thinking,
    and tool-use blocks all arrive in that list. `content[0].text` works right
    up until the first block is a thinking block, and then it crashes.

  * The answer to the default question will be confidently wrong, or an honest
    "I don't know". That is the point of this step: the model has never seen
    this repository. Everything from step 02 onwards is about fixing that.
"""

import sys

import common
from common import MODEL, log

QUESTION = (
    "In Franklin's personal-website repository, why does the root Terraform "
    "configuration declare a second AWS provider aliased to us-east-1?"
)


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    show_thinking = "--show-thinking" in sys.argv
    question = " ".join(args) or QUESTION

    common.banner("01", "A single call", "the shape of the API, and why an ungrounded answer is a guess")

    client = common.make_client()
    meter = common.Meter()

    log(f"\nmodel   : {MODEL}")
    log(f"question: {question}\n")

    with common.api_errors():
        response = client.messages.create(
            model=MODEL,
            max_tokens=16000,
            # A system prompt sets standing behaviour. It is not a message and
            # does not belong in the messages list.
            system=(
                "You are a precise technical assistant. If you do not actually "
                "know something, say so plainly instead of guessing."
            ),
            messages=[{"role": "user", "content": question}],
            # Two tuning knobs, spread in as kwargs:
            #
            #   thinking -- on Claude Opus 5 adaptive thinking is ON by default;
            #     what is off is *showing* it, so ask for a summary to read it.
            #   effort   -- how much thinking and how many tokens Claude spends:
            #     low | medium | high | xhigh | max. Default is high.
            #
            # Neither exists on every model, which is why they come from
            # common.py: it asks the Models API what MODEL supports and returns
            # an empty dict when the answer is "not this one". See common.py.
            **common.thinking_options(show_thinking),
            **common.effort_options(),
        )

    meter.add(response)

    # Iterate the blocks by type. This is the habit to build.
    for block in response.content:
        if block.type == "thinking" and block.thinking:
            log("--- thinking (summarised) " + "-" * 46)
            log(block.thinking)
            log("-" * 72 + "\n")
        elif block.type == "text":
            print(block.text)

    log(f"\nstop_reason: {response.stop_reason}")
    meter.report("(step 01)")
    log(
        "\nThe model has no access to the repository, so any specific detail in "
        "\nthat answer is inference. Step 02 gives it a way to go and look."
    )


if __name__ == "__main__":
    main()
