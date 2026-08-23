# Claude Agent Lab 🧪

Five runnable steps that build up from a single API call to a working AI agent
with **RAG** and **MCP**. Each step is a standalone script of roughly a hundred
lines, adds exactly one concept, and prints enough to show you what changed.

This is the learning project. Once it makes sense, the same pieces get pointed
at real content in the **Portfolio Concierge** project.

```
01  a single call ........... the shape of the API, and why an ungrounded answer is a guess
02  a manual tool loop ...... how an agent actually runs, written by hand
03  RAG ..................... grounding an answer in your own data
04  MCP ..................... tools discovered from a separate, reusable process
05  the agent ............... all of it, with the model deciding the control flow
```

The corpus everything is retrieved from is `corpus/` — five short documents
about this repository's own AWS setup. That is deliberate: you can check every
answer against what you know is true, which is much harder with a generic
sample dataset.

---

## The three ideas, in one paragraph each

**RAG (retrieval-augmented generation)** — search your own data, paste what you
found into the prompt, then ask the question. That is the entire concept. There
is no RAG API parameter and no framework requirement; step 03 does it in one
ordinary API call. Note that the Claude API has **no embeddings endpoint** —
generation and retrieval are separate concerns, so this lab uses Claude for the
first and a local Ollama model for the second.

**MCP (Model Context Protocol)** — a standard for exposing tools from one
process and discovering them from another, over JSON-RPC. It is not an AI
feature and Claude does not speak it. The client asks an MCP server what tools
it has, converts the answer into ordinary Claude tool definitions, and runs the
normal tool loop. The value is entirely on your side of the wire: the server in
step 04 is a separate, reusable process that also drops straight into Claude
Code (see below) with no changes.

**Agent** — a loop where the *model* decides what happens next, instead of you.
Step 03's pipeline always does exactly one search with exactly the user's words.
Step 05 can search twice with different phrasings, notice the results are thin,
read a whole document instead, then answer — and there is no branch in the code
for any of that. That flexibility is the whole benefit and the whole risk, which
is why bounded iterations and logged tool calls are in the code from the start.

---

## Setup

```bash
cd local-projects/claude_agent_lab

python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

**Credentials.** Either an API key from
[console.anthropic.com](https://console.anthropic.com/settings/keys):

```bash
export ANTHROPIC_API_KEY=sk-ant-...
```

…or `ant auth login`, which stores a profile the SDK finds automatically. The
SDK checks `ANTHROPIC_API_KEY` → `ANTHROPIC_AUTH_TOKEN` → the active `ant`
profile, so an unset environment variable does not necessarily mean you have no
credentials. Every script prints this reminder rather than a stack trace if it
cannot find any.

**Embeddings (optional but recommended).** Steps 03–05 embed the corpus. If
Ollama is running they use `nomic-embed-text` — which you already have from the
`local_docs_ai` project:

```bash
ollama pull nomic-embed-text     # only if it is missing
```

If Ollama is not running, they silently fall back to a pure-Python TF-IDF
implementation with no dependencies. That fallback is genuinely worse, and
seeing *how* it is worse is part of step 03.

**Cost.** Everything here is small — short prompts, a handful of calls per step.
A full pass through all five steps should land well under a dollar at Claude
Opus 5 rates. To iterate more cheaply:

```bash
LAB_MODEL=claude-haiku-4-5 python 03_rag_single_call.py
```

---

## The steps

Run them in order. Each one's docstring explains what to look for; this table
is the summary.

### `01_single_call.py`

```bash
python 01_single_call.py
python 01_single_call.py --show-thinking
```

One request, one response. The key detail is that `response.content` is a **list
of typed blocks**, not a string — text, thinking, and tool-use blocks all arrive
in it, so `content[0].text` breaks the moment thinking or tools are switched on.

The answer will be a confident guess, because the model has never seen this
repository. That is the problem the rest of the lab solves.

Also worth knowing: on Claude Opus 5 **thinking is on by default**. What is off
is *displaying* it — hence `--show-thinking`.

### `02_manual_tool_loop.py`

```bash
python 02_manual_tool_loop.py
```

The agent loop, written out by hand: send tools → Claude asks for one → you run
it locally → you feed the result back → repeat until `stop_reason == "end_turn"`.
Every agent framework in existence is a wrapper around this. Writing it once
stops them looking like magic.

Three rules the script calls out, all easy to get wrong: append the *whole*
`response.content` (not just the text), match every `tool_result` to its
`tool_use_id`, and return parallel tool results in a *single* user message.

The tools are naive on purpose — they read whole documents. Note the token
total at the end.

### `03_rag_single_call.py`

```bash
python 03_rag_single_call.py
LAB_EMBEDDINGS=tfidf python 03_rag_single_call.py    # watch it get worse
```

Retrieve, then ask — one API call, no loop. Compare the input token count with
step 02: same question, same corpus, a fraction of the context.

Run it with the TF-IDF embedder and ask something phrased in words that do not
literally appear in the corpus. When the answer degrades, notice that Claude did
nothing wrong — retrieval handed it the wrong passages. **In a RAG system, most
"the model is dumb" bugs are retrieval bugs.**

You can also drive retrieval on its own, with no API key and no cost:

```bash
python retrieval.py "why does the certificate need us-east-1?"
```

### `04_mcp_server.py` + `04_mcp_client.py`

```bash
python 04_mcp_client.py --inspect     # discovery only, no API call
python 04_mcp_client.py
```

The server exposes step 03's retrieval as three MCP tools. The client launches
it as a subprocess, performs the handshake, discovers the tools, and bridges
them into Claude tool definitions with `async_mcp_tool`.

Start with `--inspect`. The tool names, descriptions and JSON Schemas that print
were generated from the server's **function signatures and docstrings** — which
is why those docstrings are written as instructions to the model rather than as
notes to yourself.

⚠️ **The stdout rule.** stdio-transport MCP servers speak JSON-RPC over stdout.
One stray `print()` corrupts the stream and the client dies on a parse error.
All diagnostics go to stderr — that is what `common.log()` is for.

### `05_agent.py`

```bash
python 05_agent.py                    # interactive
python 05_agent.py "one question"
```

Everything assembled: MCP tools plus a locally-defined tool, the SDK's tool
runner driving the loop, and conversation history carried across turns so
follow-up questions work.

Two things to read closely. **History mirroring** — the runner keeps its message
list internally and does not hand it back, so the code rebuilds the history as
messages go past; that mirrored list is what gives the next turn its memory.
And **`save_note`**, a plain Python function turned into a tool by a decorator,
sitting in the same flat list as the MCP tools. Claude cannot tell them apart.
Tools are tools.

Try this sequence to see the agent do something a fixed pipeline cannot:

```
> what stops CI from escalating its own privileges?
> and how does that interact with the doc AI lambda?
> save that as a note called 'iam recap'
```

The second question is meaningless without the first — that is memory. The third
hits a tool with a side effect, which is where the safety question starts.

---

## Bonus: plug the MCP server into Claude Code

This is the payoff of the standard, and the fastest way to make MCP click. Create
`.mcp.json` in the repository root:

```json
{
  "mcpServers": {
    "portfolio-docs": {
      "command": "/home/franklin/claude/personal-website/local-projects/claude_agent_lab/venv/bin/python",
      "args": ["/home/franklin/claude/personal-website/local-projects/claude_agent_lab/04_mcp_server.py"]
    }
  }
}
```

Restart Claude Code and run `/mcp` to confirm it connected. You now have
`search_docs`, `list_documents` and `read_document` available in your editor —
the same three tools, the same unchanged server process, a completely different
client. Nothing in `04_mcp_server.py` knows or cares which one is calling.

---

## What is deliberately left out

So you know these exist rather than discovering them by surprise:

| Not here | Why, and where it would go |
|---|---|
| A vector database | With 14 chunks, a Python loop over cosine similarity is instant. Chroma or pgvector replaces `Index.search()` and nothing else — it is an indexing optimisation, not a concept. |
| LangChain / LlamaIndex | They would hide precisely the mechanics this lab exists to show. Worth adopting *after* you can write the loop yourself. |
| Streaming | Everything here blocks until the full response arrives. Real chat UIs stream; add it once the concepts are solid. |
| Prompt caching | Would cut the cost of a repeated system prompt and tool list by ~90%. Matters when the same prefix is sent over and over — not in a five-script lab. |
| Reranking, hybrid search, query rewriting | The next real improvements to retrieval quality, once naive top-k is not good enough. |
| Any deployment | This runs locally. Making it a hosted endpoint is a separate concern — see the note below. |

## Why this is not under `my_personal_site/`

`my_personal_site/` is `aws s3 sync --delete`'d to CloudFront by
`deploy-site.yaml`, so **everything in that directory is published publicly**,
and every edit triggers a site deploy. Python source, a `requirements.txt` and a
local virtualenv do not belong there. Code that runs on your own machine lives
under top-level `local-projects/`, next to `local_docs_ai`.

(The repository has two directories called "projects" for exactly this reason:
`local-projects/` is source you run, `my_personal_site/projects/` is web content
served at `/projects/`.)

It also means an agent like this cannot run in the browser: an API key in
client-side JavaScript is a leaked API key. Hosting it would mean putting the
loop behind Lambda + API Gateway and calling *that* from the page — which is
what the "Serverless Dynamic Backend" card on the projects page describes.

## Files

| File | Role |
|---|---|
| `01`–`05_*.py` | The five steps. Read them in order; each is self-contained. |
| `common.py` | Client factory, typed error handling, token/cost meter, stderr logging. |
| `retrieval.py` | Load → chunk → embed → search, longhand. Runnable on its own. |
| `corpus/` | Five documents about this repository's AWS setup. |
| `requirements.txt` | `anthropic[mcp]` and `mcp`. Python 3.10+. |
