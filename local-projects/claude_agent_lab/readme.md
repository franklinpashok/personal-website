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

Cheaper models are also less capable *and* accept fewer parameters — Haiku 4.5
has no `effort` knob and no adaptive thinking, and sending either returns a 400.
`common.py` asks the Models API which knobs the configured model supports and
drops the ones it does not, so the steps run on any model; the dollar figure
each step prints is hardcoded to Opus 5 rates, so ignore it when you override.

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

## Learning Notes: The Five Steps Explained 📚

This section summarizes what each step teaches and how they build on each other.

### The Progression: From Guessing to Intelligence

| Step | What It Does | Key Insight | Input Tokens | API Calls |
|------|---|---|---|---|
| **01** | Single API call | Claude guesses without data | ~82 | 1 |
| **02** | Manual tool loop | Agent reads full documents | ~3,830 | 3 |
| **03** | RAG retrieval | Retrieve *only* relevant passages | ~1,480 | 1 |
| **04** | Claude controls tools | Claude decides what to search for | ~6,000 | 2+ |
| **05** | Full agent + history | Conversation memory + mixed tools | ~5,800 | 2+ |

**The pattern:** Token count ≠ quality. Step 03 uses fewer tokens than Step 02 but gives better answers. Step 04 uses more tokens because Claude makes intelligent retrieval decisions.

### RAG Explained Simply

**RAG = Retrieval-Augmented Generation.** It's not a framework or an API parameter. It's a pattern:

1. **Retrieve** — Search your own documents for relevant passages (semantic search via embeddings)
2. **Augment** — Paste those passages into the prompt
3. **Generate** — Claude answers based on the grounded context, not general knowledge

**The embedding process:**
- Text is converted to vectors (numbers representing meaning)
- Your question is converted the same way
- The system finds passages with *similar meaning*, not just matching keywords
- Top results are retrieved and passed to Claude

**Key insight:** In Step 03, you asked "why does the certificate need us-east-1?" and found the answer even though the corpus says "CloudFront requires its certificate to live in us-east-1". That's semantic search — it understands meaning, not keywords.

**RAG Limitations:**
- ❌ Cannot analyze code structure or dependencies (treats code as text)
- ❌ Only knows what's in the knowledge base
- ❌ Quality depends entirely on retrieval quality ("garbage in, garbage out")
- ✅ Best for documents, PDFs, Markdown, wikis, manuals
- ✅ Grounds answers in verifiable sources

### MCP Explained: It's Not an API Call

**MCP = Model Context Protocol.** This is a common source of confusion. MCP is **not**:
- ❌ A way to call Claude
- ❌ An AI feature
- ❌ A replacement for the Claude API

**MCP is** a standard for tool discovery between *your processes*. Here's the flow:

```
Your Code  →  Discovers tools from  →  MCP Server (separate process)
                    ↓
         Converts those tools to Claude tool definitions
                    ↓
         Uses them in a regular messages.create() API call
```

**Why it matters:**
- Without MCP: You hardcode tools in your agent code
- With MCP: Tools come from a reusable server that works everywhere (Step 04's server plugs into Claude Code with zero changes)

**The breakthrough:** That same `04_mcp_server.py` runs unchanged in your terminal, in Claude Code, or anywhere else that supports MCP. You don't rewrite the server for each client.

### Step-by-Step Breakdown

#### Step 01 — The Baseline
```bash
python 01_single_call.py
```
- One API call, one response
- Claude has never seen your repository
- Answer is a **confident guess** (the problem the rest solves)
- Key learning: `response.content` is a list of blocks (text, thinking, tool-use), not a string

**Expected output:** An educated guess about why you might need a second AWS provider, grounded in general knowledge of CloudFront.

#### Step 02 — The Agent Loop (Manual)
```bash
python 02_manual_tool_loop.py
```
- Claude is given tools (access to documents)
- Claude decides which tool to call
- You run the tool and feed results back
- Repeat until Claude says "end_turn"
- **All agent frameworks are wrappers around this pattern**

**Key learnings:**
- Always append the *whole* `response.content`, not just the text
- Match every `tool_result` to its `tool_use_id`
- Return parallel results in a *single* user message
- Note the **large token count** (3,830) because it reads whole documents

**Expected output:** Correct answer about the certificate requirement, but Claude had to read entire documents to find it.

#### Step 03 — RAG (Retrieval Only)
```bash
python 03_rag_single_call.py
LAB_EMBEDDINGS=tfidf python 03_rag_single_call.py    # watch it degrade
```
- Retrieve relevant passages locally (no API call yet)
- Paste only those passages into the prompt
- Make **one** API call
- Claude answers based on grounded context

**Key learnings:**
- 62% fewer input tokens than Step 02 (1,480 vs 3,830)
- Same answer quality with less context
- Run with TF-IDF to see how retrieval quality affects answers
- Most "the model is dumb" bugs in RAG systems are actually retrieval bugs

**Expected output:** Same correct answer with citations like `[01-hosting-and-delivery#3]`, and dramatically fewer tokens.

#### Step 04 — MCP Tools (Claude Controls Retrieval)
```bash
python 04_mcp_client.py --inspect     # see the tool schemas
python 04_mcp_client.py               # full run
```
- Server exposes three tools via MCP: `search_docs`, `list_documents`, `read_document`
- Client discovers these tools and converts them to Claude tool definitions
- Claude decides when and how many times to search
- Tools come from a separate, reusable process

**Key learnings:**
- Claude might search twice with different keywords
- MCP is entirely on "your side of the wire" — Claude never speaks MCP directly
- The tool schemas are auto-generated from function signatures and docstrings
- That same server can plug into Claude Code with `.mcp.json` (zero changes)

**Expected output:** Claude makes 2 searches (different phrasings), finding better context than a single fixed search.

#### Step 05 — Full Agent
```bash
python 05_agent.py "How does the permission boundary prevent escalation?"
python 05_agent.py  # interactive mode
```
- Combines MCP tools + local tools (like `save_note`)
- Conversation history carried across turns (follow-ups work)
- Claude runs the full loop, mixing tool calls and responses

**Try this sequence:**
```
> What stops CI from escalating its own privileges?
> And how does that interact with the Document AI lambda?
> Save that as a note called 'iam recap'
```

**Key learnings:**
- Second question is meaningless without the first — that's memory
- `save_note` is a plain Python function turned into a tool by a decorator
- Claude can't tell MCP tools from local tools — they're all just tools
- History mirroring: the code rebuilds message history as it goes, so the next turn has memory

**Expected output:** Three-turn conversation where Claude references earlier answers, then saves a note to `agent_notes.md` (gitignored).

### Common Questions Answered

**Q: Does this need Ollama?**  
A: No. Steps 01-05 all work without Ollama. Steps 03-05 fall back to TF-IDF (pure Python, no dependencies). Answers are noticeably worse, but nothing breaks.

**Q: Why is the corpus 5 markdown files, not my actual Terraform?**  
A: By design. You can verify every answer against what you know is true. If it indexed live Terraform, you'd have no reference to check against. RAG indexes what you give it — it's not a code analyzer.

**Q: Can RAG analyze code?**  
A: RAG treats code as text and finds similar passages. It can't understand structure, dependencies, or execution flow. For code analysis, you'd use different tools (AST parsing, type checking, linters, live inspection).

**Q: How is this different from LangChain?**  
A: LangChain wraps all these concepts. This lab shows the underlying mechanics so frameworks don't look like magic. After this, LangChain is a reasonable optimization.

**Q: Why does every step use `messages.create()`?**  
A: There's no separate "agent API." All five steps use the same Claude API endpoint with progressively richer payloads (more tools, more history, smarter retrieval). You don't move up to a different API.

### Support Scripts: retrieval.py and common.py

These two files are the infrastructure that makes the numbered steps stay focused.

#### retrieval.py — The "R" in RAG (No Cost, No API Key Needed)

This file demonstrates the entire retrieval pipeline in ~300 lines: **LOAD → CHUNK → EMBED → SEARCH**.

**Run it standalone:**
```bash
python retrieval.py                              # default question
python retrieval.py "why does the certificate need us-east-1?"
python retrieval.py "how does CI authenticate to AWS?"
```

**What it does:**
1. **LOAD** — Reads all 5 markdown files from `corpus/`
2. **CHUNK** — Splits them into ~900-character passages with overlap (keeps context together)
3. **EMBED** — Converts each passage to vectors using either Ollama or TF-IDF
4. **SEARCH** — Embeds your question and returns the top 4 most similar passages

**Key insight:** This is completely free and requires no API key. It's what Steps 03, 04, and 05 use under the hood.

**Two embedding backends (compare them!):**
```bash
python retrieval.py "certificate region"          # neural embeddings via Ollama
LAB_EMBEDDINGS=tfidf python retrieval.py "certificate region"  # lexical matching
```

Watch how Ollama finds semantic matches (understands "certificate" + "region" = us-east-1 requirement) while TF-IDF only matches exact words. This teaches why neural embeddings matter.

**Example output:**
```
14 chunks from 5 documents | 768-dimensional vectors | ollama nomic-embed-text

query: why does the certificate need us-east-1?

  0.735  01-hosting-and-delivery#3   [01-hosting-and-delivery] CloudFront requires...
  0.677  02-cicd-pipelines#2         [02-cicd-pipelines] The certificate and...
  0.667  02-cicd-pipelines#3         ...
  0.656  02-cicd-pipelines#1         ...
```

The numbers (0.735, 0.677, etc.) are **relevance scores** on a scale of 0 to 1, calculated using cosine similarity. Higher = more relevant.

**Why this script matters:**
- Lets you debug retrieval quality independently from Claude's API costs
- Shows that most RAG failures are retrieval failures, not model failures
- Auditable — every result includes a citation label (`01-hosting-and-delivery#3`) you can verify by opening the file

#### common.py — Shared Plumbing (Read Once, Then Forget)

Every numbered step imports from `common.py`, keeping the scripts focused on concepts rather than boilerplate. It provides:

**Client factory:**
- `make_client()` — Creates a Claude SDK client with credential error handling
- `make_async_client()` — Async version (needed for MCP in Steps 04-05)

**Model configuration:**
```bash
LAB_MODEL=claude-haiku-4-5 python 03_rag_single_call.py  # override the default
```

**Capability detection:**
- `effort_options()` — Returns effort parameters only if the model supports them
- `thinking_options()` — Returns thinking config only if the model supports it

**Why capability detection matters:** Claude Opus 5 has `effort` and adaptive thinking; Haiku 4.5 doesn't. Rather than maintain a hardcoded list, it asks the Models API once per process.

**Error handling:**
```python
with api_errors():
    # API calls here
```
Catches authentication errors, connection errors, rate limits. Gives readable messages instead of stack traces.

**Token meter:**
```python
meter = Meter()
meter.add(response)
meter.report("(step 03)")
```
Tracks all API calls in a step and prints:
```
API calls        : 2
input tokens     : 5,795
output tokens    : 681
estimated cost   : $0.0460
```

**Response parser:**
```python
text_of(response)  # Safely extract text from response.content
```
`response.content` is a list of typed blocks (text, thinking, tool-use). This handles the extraction without crashing when thinking or tools are enabled.

**Logging to stderr:**
```python
log("message")  # Print to stderr, not stdout
```
Step 04's MCP server speaks JSON-RPC over stdout; a stray `print()` corrupts the protocol stream.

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

---
---

# Appendix — reference

Everything above teaches the concepts. This appendix answers the mechanical
questions: what depends on what, what each script actually does when it runs,
what crosses the network, and how to test the whole lab.

## A. Module dependency map

The numbered scripts are thin. The two unnumbered files hold the machinery, and
**both of them are dependency-free** — `common.py` and `retrieval.py` import
nothing from the numbered steps, which is what lets you run and test them alone.

```
                       corpus/*.md   (5 markdown files, plain data)
                            │
                            ▼
  common.py  ◄────────  retrieval.py
  (client,               (load → chunk → embed → search)
   meter,                      │
   logging)                    │
      │                        │
      ├──────────┬─────────────┼──────────────┬──────────────┐
      ▼          ▼             ▼              ▼              ▼
     01         02            03        04_mcp_server   ── spawned as ──┐
   single    tool loop       RAG        (imports both)    a subprocess  │
    call    (+retrieval)  (+retrieval)                                  │
                                                                        │
                              04_mcp_client  ◄───── JSON-RPC/stdio ─────┤
                              05_agent       ◄───────────────────────────┘
```

Read the important consequence off that diagram: **`04_mcp_client.py` and
`05_agent.py` never import `retrieval.py`.** They reach retrieval only by
launching `04_mcp_server.py` as a subprocess and talking JSON-RPC to it. That
process boundary *is* MCP. Confirm it yourself:

```bash
grep -n "^import\|^from" 05_agent.py     # no `retrieval` anywhere
```

**Reading order — follow dependencies, not numbers:**

| # | File | Why here |
|---|---|---|
| 1 | `common.py` | Every step imports it. Read once, then forget it — it is a client factory, an error handler and a token meter. |
| 2 | `retrieval.py` | The whole of RAG's "R". Steps 03–05 are unreadable until this makes sense. |
| 3 | `corpus/01-hosting-and-delivery.md` | Skim one document so you know what the answers are grounded in. |
| 4 | `01` → `02` → `03` | Each adds one idea to the last. |
| 5 | `04_mcp_server.py` → `04_mcp_client.py` | Server before client: the client's job only makes sense once you have seen what it is discovering. |
| 6 | `05_agent.py` | Assembly, no new primitives. |

## B. Package dependencies

`requirements.txt` is two lines. Everything else in `venv/` is a transitive
dependency pulled in by those two.

| Package | Direct or transitive | Needed by | What it does here |
|---|---|---|---|
| `anthropic>=1.0.0` | direct | 01–05 | The Claude SDK. `Anthropic()` / `AsyncAnthropic()` clients, typed errors, `beta_async_tool`, and the tool runner in step 05. |
| `anthropic[mcp]` extra | direct | 04, 05 | Adds `anthropic.lib.tools.mcp.async_mcp_tool` — the bridge that converts an MCP tool into a Claude tool definition. |
| `mcp>=2.0.0` | direct | 04, 05 | The protocol implementation. `MCPServer` on the server side; `ClientSession` + `stdio_client` on the client side. |
| `httpx2` | transitive (of `anthropic`) | all | HTTP transport for the API calls. |
| `pydantic` | transitive (of `anthropic`, `mcp`) | all | Response model validation. |
| `jsonschema` | transitive (of `mcp`) | 04, 05 | Validates tool-call arguments against the schemas generated from your function signatures. |
| **stdlib only** | — | `retrieval.py` | `json`, `math`, `re`, `urllib`, `collections`, `dataclasses`, `pathlib`. No numpy, no LangChain, no vector DB. |

**Non-Python dependencies:**

| Dependency | Required? | Consequence if missing |
|---|---|---|
| Python **3.10+** | yes | `mcp` requires it; the `X \| None` type syntax in `retrieval.py` needs it. This venv runs 3.12.3. |
| **Ollama** running `nomic-embed-text` | **no** | Steps 03–05 silently fall back to TF-IDF and print a note. Answers get noticeably worse. Not an error. |
| **Claude API credentials** | for 01–05 only | Scripts exit with the `SETUP_HELP` text, not a stack trace. `retrieval.py` and `--inspect` still work. |
| Internet access | for the API call only | Corpus reads are local; Ollama is `localhost`. |

## C. How a step-03 run actually works

The question is a **hardcoded default**, at `03_rag_single_call.py:46`:

```python
QUESTION = (
    "Why does the root Terraform configuration declare a second AWS provider "
    "aliased to us-east-1, and what breaks without it?"
)
```

Line 66 overrides it with anything you pass on the command line, so the constant
only decides what happens when you supply no argument:

```python
question = " ".join(a for a in sys.argv[1:] if not a.startswith("--")) or QUESTION
```

```bash
python 03_rag_single_call.py "how does CI authenticate to AWS?"
```

**Where the answer comes from — the eight things a run does:**

1. `Index()` reads all five files in `corpus/` — plain local markdown.
2. Each document is split on blank lines and packed into ~900-character chunks
   with 150 characters of overlap → **14 chunks**.
3. Every chunk gets a citation label, `doc_id#ordinal`, e.g.
   `01-hosting-and-delivery#3`, and is prefixed with its document title.
4. All 14 chunks are POSTed **in one batch** to `http://localhost:11434/api/embed`
   and come back as 768-dimensional vectors.
5. The question is embedded the same way.
6. `cosine()` scores the question vector against all 14 chunk vectors in a plain
   Python loop. The top **4** win (`TOP_K`).
7. `format_hits()` wraps each winner in a `<passage source="..." relevance="...">`
   tag, and that block is pasted into the user message *above* the question.
8. **One** `client.messages.create()` call. The `SYSTEM` prompt at line 53 orders
   Claude to cite the source label and to refuse rather than fill gaps from
   general knowledge.

So the citation `[01-hosting-and-delivery#3]` in the answer decodes to: chunk 3
of `corpus/01-hosting-and-delivery.md`, which contains the sentence
"**CloudFront requires its certificate to live in `us-east-1`**". You can open
the file and check. That traceability is the entire point of the labels.

**What crosses the network:**

| Stage | Destination | Leaves your machine? |
|---|---|---|
| Load corpus | `corpus/*.md` on disk | No |
| Embed chunks + question | `http://localhost:11434` (Ollama) | No — loopback |
| Generate the answer | `api.anthropic.com` | **Yes** |

Only the final prompt — system prompt + 4 passages + your question — is sent to
Claude. That is the ~1,000 input tokens the meter reports. **Nothing searches the
web.** There is no web-search tool in any of these scripts; the model's only
information about your infrastructure is what retrieval pasted in front of it.

## D. Testing the scripts

### D.1 Tests that cost nothing

No API key, no charges, no network beyond localhost. Run these first — if one
fails, the paid steps will fail too, and this is where you find out cheaply.

```bash
source venv/bin/activate

# 1. Dependencies resolve, and Python is new enough.
#    (`mcp` exposes no __version__, so ask pip rather than the module.)
python -c "import anthropic, mcp; print('anthropic', anthropic.__version__)"
pip show mcp | head -2
python --version                      # must be 3.10+

# 2. Corpus loads and chunks. Expect: 14 chunks from 5 documents.
python -c "from retrieval import build_chunks; c=build_chunks(); \
print(len(c), 'chunks'); print(sorted({x.doc_id for x in c}))"

# 3. Which embedder is live? The line names the embedder outright:
#      768-dimensional  + "ollama nomic-embed-text"  -> Ollama is up
#      611-dimensional  + "tfidf"                    -> fallback in use
#    (TF-IDF's dimension is the corpus vocabulary size, so it moves if you
#     edit corpus/. Read the embedder name, not the number.)
python -c "from retrieval import Index; print(Index().describe())"

# 4. Retrieval end to end, ranked and scored.
python retrieval.py "why does the certificate need us-east-1?"

# 5. See the exact text that would be sent to Claude.
python -c "from retrieval import Index, format_hits; \
print(format_hits(Index().search('why us-east-1?', k=4)))"

# 6. MCP discovery — handshake and tool schemas, no model involved.
python 04_mcp_client.py --inspect
```

Test 6 is the one worth staring at: the tool names, descriptions and JSON
Schemas it prints were generated from the **function signatures and docstrings**
in `04_mcp_server.py`. Nothing was hand-written.

### D.2 Tests that call the API

Each costs a fraction of a cent. Add `LAB_MODEL=claude-haiku-4-5` in front of
any of them to iterate more cheaply (the printed dollar figure is hardcoded to
Opus 5 rates, so ignore it when you override).

| Command | What it exercises | Pass looks like |
|---|---|---|
| `python 01_single_call.py` | Credentials, one request/response, typed content blocks | A fluent answer that is **wrong or vague** — it has never seen your repo. That is the intended result. |
| `python 01_single_call.py --show-thinking` | `thinking_options()` capability probe | Summarized thinking blocks appear. On a model without adaptive thinking you get a `note:` line instead of a 400. |
| `python 02_manual_tool_loop.py` | The hand-written tool loop | Several API calls; tool calls logged; note the large input-token total from reading whole documents. |
| `python 03_rag_single_call.py` | Retrieval + one call | One API call, ~1k input tokens, answer cites `[doc#n]` labels. |
| `python 04_mcp_client.py` | Subprocess server + tool bridge + loop | Same class of answer as 03, but the tools came from another process. |
| `python 05_agent.py "what stops CI from escalating its own privileges?"` | Full agent, model-driven control flow | The model chooses how many searches to run. |

### D.3 Diagnostic tests — make it fail on purpose

These teach more than the passing runs, because they isolate *which component*
is responsible for a bad answer.

```bash
# Degrade retrieval, hold the model constant. Ask in words the corpus
# does not literally use — TF-IDF cannot match them, Ollama can.
LAB_EMBEDDINGS=tfidf python retrieval.py "which region holds the TLS cert"
LAB_EMBEDDINGS=ollama python retrieval.py "which region holds the TLS cert"

# Now the same contrast with the API in play. The answer gets worse and
# Claude did nothing differently — retrieval handed it worse passages.
LAB_EMBEDDINGS=tfidf python 03_rag_single_call.py

# Ask something the corpus cannot answer. The system prompt should make it
# say what is missing rather than invent a number.
python 03_rag_single_call.py "what is the monthly AWS bill?"

# Credential handling: a readable message, not a stack trace.
ANTHROPIC_API_KEY=invalid python 01_single_call.py

# Ollama down: a `note:` line and a TF-IDF fallback, not a crash.
OLLAMA_URL=http://localhost:9 python retrieval.py "anything"
```

The `python 03_rag_single_call.py "what is the monthly AWS bill?"` case is the
sharpest contrast with step 01 — same model, same API, but grounding turns a
confident guess into an honest "the passages do not contain this".

### D.4 Comparisons worth running

The lab's argument is made by differences, not by any single run.

```bash
# RAG removed machinery rather than adding it.
diff 02_manual_tool_loop.py 03_rag_single_call.py

# Token cost of whole documents vs. retrieved passages.
python 02_manual_tool_loop.py 2>&1 | grep "input tokens"
python 03_rag_single_call.py  2>&1 | grep "input tokens"
```

### D.5 Environment variables

Every knob in the lab, in one place.

| Variable | Default | Effect |
|---|---|---|
| `ANTHROPIC_API_KEY` | unset | Credentials. Falls back to `ANTHROPIC_AUTH_TOKEN`, then the active `ant auth login` profile. |
| `LAB_MODEL` | `claude-opus-5` | Which model the steps call. |
| `LAB_EMBEDDINGS` | `auto` | `ollama`, `tfidf`, or `auto` (Ollama if it responds, else TF-IDF). |
| `LAB_EMBED_MODEL` | `nomic-embed-text` | Which Ollama embedding model to use. |
| `OLLAMA_URL` | `http://localhost:11434` | Where to reach Ollama. |

### D.6 Two gotchas that produce confusing failures

**Diagnostics go to stderr, answers go to stdout.** That is deliberate — step
04's server speaks JSON-RPC over stdout, and one stray `print()` corrupts the
stream. So `python 03_rag_single_call.py > out.txt` captures *only the answer*
and the banner still appears on your terminal. Use `2>&1` to capture both.

**Step 05 writes a file.** `save_note` appends to `agent_notes.md` in this
directory (gitignored). It is the only tool in the lab with a side effect, which
is exactly why it is there — every other tool is read-only and safe to let a
model call freely.
