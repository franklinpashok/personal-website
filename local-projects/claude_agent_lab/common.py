"""Shared plumbing for the lab.

Read this file once, then forget it. Every numbered step imports from here so
that the steps themselves stay short and each one shows exactly one new idea.

Nothing in here is Claude-specific cleverness — it is a client factory, an
error handler, and a token meter.
"""

from __future__ import annotations

import contextlib
import os
import sys

# ---------------------------------------------------------------------------
# Model choice
# ---------------------------------------------------------------------------
# Override with:  LAB_MODEL=claude-haiku-4-5 python 01_single_call.py
MODEL = os.environ.get("LAB_MODEL", "claude-opus-5")

# List price in USD per million tokens, for the cost estimates printed below.
# These are Claude Opus 5 rates; if you change LAB_MODEL, change these too or
# just read the token counts and ignore the dollar figure.
PRICE_PER_MTOK_IN = 5.00
PRICE_PER_MTOK_OUT = 25.00


SETUP_HELP = """
No Claude API credentials found.

Pick one:

  1. An API key from https://console.anthropic.com/settings/keys

         export ANTHROPIC_API_KEY=sk-ant-...

  2. Or log in with the `ant` CLI, which stores a profile under
     ~/.config/anthropic/ that the SDK picks up automatically:

         ant auth login

The SDK resolves credentials in this order and takes the first match:
ANTHROPIC_API_KEY -> ANTHROPIC_AUTH_TOKEN -> the active `ant auth login`
profile. So an unset ANTHROPIC_API_KEY does not necessarily mean you have no
credentials -- run `ant auth status` to see what is active.
""".strip()


def log(*parts: object) -> None:
    """Print to stderr.

    Why stderr and not stdout? Step 04 turns this code into an MCP server that
    speaks JSON-RPC over stdout. A stray print() to stdout corrupts that
    protocol stream and the client fails with a parse error. Getting into the
    habit of logging to stderr now saves you that debugging session later.
    """
    print(*parts, file=sys.stderr, flush=True)


def banner(step: str, title: str, teaches: str) -> None:
    log()
    log("=" * 72)
    log(f"  STEP {step}  {title}")
    log(f"  teaches: {teaches}")
    log("=" * 72)


def make_client():
    """A plain, zero-argument client. Credentials come from the environment."""
    import anthropic

    try:
        return anthropic.Anthropic()
    except Exception:
        sys.exit("\n" + SETUP_HELP + "\n")


def make_async_client():
    """Async twin of make_client(). Steps 04 and 05 need it, because the MCP
    client session is async and the tool bridge has to await it."""
    import anthropic

    try:
        return anthropic.AsyncAnthropic()
    except Exception:
        sys.exit("\n" + SETUP_HELP + "\n")


# ---------------------------------------------------------------------------
# What does this model actually accept?
# ---------------------------------------------------------------------------
# `effort` and adaptive thinking are not universal. They exist on the current
# frontier family (Opus 5, Sonnet 5, Fable 5, the 4.6+ line) and are rejected
# with a 400 -- "This model does not support the effort parameter" -- on older
# or smaller models such as Haiku 4.5. So `LAB_MODEL=claude-haiku-4-5` used to
# crash every step.
#
# Rather than keep a list of model names in your head and let it rot, ask the
# Models API. `client.models.retrieve()` returns a `capabilities` object; it is
# a plain GET, costs no tokens, and we do it once per process.

_CAPS_CACHE: dict[str, object] = {}


def capabilities():
    """The `capabilities` object for MODEL, or None if we could not ask.

    Returning None on failure is deliberate: an offline or unauthenticated run
    should not die here, it should die at the actual message call with the
    credential help text.
    """
    if MODEL not in _CAPS_CACHE:
        import anthropic

        try:
            _CAPS_CACHE[MODEL] = anthropic.Anthropic().models.retrieve(MODEL).capabilities
        except Exception:
            _CAPS_CACHE[MODEL] = None
    return _CAPS_CACHE[MODEL]


def effort_options(level: str = "medium") -> dict:
    """`output_config` kwargs, or {} if this model has no effort knob.

    Spread into the request:  client.messages.create(..., **effort_options())
    """
    caps = capabilities()
    if caps and caps.effort and caps.effort.supported:
        return {"output_config": {"effort": level}}
    return {}


def thinking_options(show_thinking: bool = False) -> dict:
    """`thinking` kwargs, or {} if this model has no adaptive thinking.

    On Claude Opus 5 thinking is ON by default, so omitting the parameter is
    the same as asking for adaptive. What is off by default is *showing* it:
    display is "omitted", so thinking blocks arrive with empty text.
    """
    caps = capabilities()
    if caps and caps.thinking and caps.thinking.types.adaptive.supported:
        return {
            "thinking": {
                "type": "adaptive",
                "display": "summarized" if show_thinking else "omitted",
            }
        }
    if show_thinking:
        log(f"note: {MODEL} does not support adaptive thinking -- ignoring --show-thinking")
    return {}


@contextlib.contextmanager
def api_errors():
    """Turn the two most common failures into readable messages.

    The SDK raises a typed exception per failure class, so you can react
    differently to "your key is wrong" than to "the network blipped". Catching
    one broad exception type loses that distinction -- 429 and 503 are worth
    retrying, 401 and 400 never are.
    """
    import anthropic

    try:
        yield
    except anthropic.AuthenticationError:
        sys.exit("\n" + SETUP_HELP + "\n")
    except anthropic.APIConnectionError as exc:
        sys.exit(f"\nCould not reach the Claude API: {exc}\n")
    except anthropic.RateLimitError as exc:
        retry_after = exc.response.headers.get("retry-after", "?")
        sys.exit(f"\nRate limited. Retry after {retry_after}s.\n")


class Meter:
    """Adds up token usage across however many API calls a step makes.

    The point of this class is the comparison in steps 02 vs 03: the same
    question answered by reading whole documents versus by retrieving a few
    chunks. The token counts make the difference concrete instead of a claim.
    """

    def __init__(self) -> None:
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.cache_read = 0

    def add(self, response) -> None:
        usage = response.usage
        self.calls += 1
        self.input_tokens += usage.input_tokens
        self.output_tokens += usage.output_tokens
        self.cache_read += getattr(usage, "cache_read_input_tokens", 0) or 0

    @property
    def cost(self) -> float:
        return (
            self.input_tokens / 1_000_000 * PRICE_PER_MTOK_IN
            + self.output_tokens / 1_000_000 * PRICE_PER_MTOK_OUT
        )

    def report(self, label: str = "") -> None:
        log()
        log(f"--- token usage {label} ".ljust(72, "-"))
        log(f"  API calls        : {self.calls}")
        log(f"  input tokens     : {self.input_tokens:,}")
        log(f"  output tokens    : {self.output_tokens:,}")
        if self.cache_read:
            log(f"  cache read       : {self.cache_read:,}")
        log(f"  estimated cost   : ${self.cost:.4f}")


def text_of(response) -> str:
    """Pull the plain text out of a response.

    `response.content` is a *list of typed blocks*, not a string. Depending on
    the request it can hold text, thinking, tool_use, and server-tool result
    blocks interleaved. Always check `.type` before touching `.text` -- indexing
    content[0].text blindly is the single most common way to crash against this
    API the first time thinking or tool use gets switched on.
    """
    return "\n".join(b.text for b in response.content if b.type == "text").strip()
