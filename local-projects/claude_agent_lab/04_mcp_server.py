"""STEP 04a — An MCP server.

This file is not run directly. It is launched as a subprocess by
`04_mcp_client.py` and by `05_agent.py`, and it can also be launched by Claude
Code or the Claude desktop app (see readme.md).

    python 04_mcp_client.py        # <- start here

WHAT MCP IS

The Model Context Protocol is a standard way for a program to expose tools,
and for any client to discover and call them. It is JSON-RPC over a transport
(here: stdin/stdout of this process).

WHAT MCP IS NOT

It is not an AI feature, and Claude does not "speak MCP". Look at
`04_mcp_client.py`: the client asks this server for its tool list, converts
those definitions into ordinary Claude tool definitions, and from then on it is
exactly the tool loop from step 02. The model never knows the difference.

WHY BOTHER, THEN

Because of what the standard decouples. Before MCP, the tool loop and the tool
implementations lived in the same codebase — your agent's tools were yours
alone. With MCP:

  * This server is reusable. The same process below serves this lab's agent,
    Claude Code, and anything else that speaks MCP — with no code changes.
  * Tools are swappable without touching the agent. Add a tool here and every
    client picks it up on its next connection.
  * Schemas are generated from the function signature and docstring, so the
    description Claude reads and the code that runs cannot drift apart.

THE STDOUT RULE

stdout is the protocol channel. A single stray `print()` to stdout corrupts the
JSON-RPC stream and the client dies with a parse error. Everything diagnostic
must go to stderr — which is exactly what `common.log()` does.
"""

from mcp.server import MCPServer

from common import log
from retrieval import Index, format_hits, load_documents

server = MCPServer(
    name="portfolio-docs",
    instructions=(
        "Search and read internal documentation about Franklin's personal "
        "website: its AWS hosting, CI/CD pipelines, Terraform layout, IAM "
        "guardrails, and the serverless document-AI pipeline."
    ),
)

# Built once, at process start, and reused for every tool call. Embedding the
# corpus takes a moment; doing it per call would make every tool call slow.
log("[mcp server] building the index...")
INDEX = Index()
DOCUMENTS = {doc_id: (title, text) for doc_id, title, text in load_documents()}
log(f"[mcp server] ready: {INDEX.describe()}")


@server.tool()
def search_docs(query: str, k: int = 4) -> str:
    """Search the project's internal documentation by meaning, not keywords.

    Call this whenever a question touches how this project is hosted, built,
    deployed, or secured. Prefer it over answering from memory, and call it
    more than once with different phrasings if the first result set is thin.

    Args:
        query: A natural-language description of what you are looking for.
        k: How many passages to return. Use 3-5 normally, up to 8 when the
           question spans several topics.
    """
    hits = INDEX.search(query, k=max(1, min(k, 8)))
    if not hits:
        return "No passages found."
    log(f"[mcp server] search_docs({query!r}, k={k}) -> {len(hits)} passages")
    return format_hits(hits)


@server.tool()
def list_documents() -> str:
    """List every internal document, by id and title.

    Useful for getting oriented before searching, or when the user asks what
    information is available at all.
    """
    log("[mcp server] list_documents()")
    return "\n".join(f"{doc_id}: {title}" for doc_id, (title, _) in DOCUMENTS.items())


@server.tool()
def read_document(doc_id: str) -> str:
    """Read one internal document in full.

    Use this only when a question needs a whole document — an overview or a
    complete list. For a specific fact, search_docs is far cheaper because it
    returns passages instead of pages.

    Args:
        doc_id: The document id exactly as returned by list_documents.
    """
    if doc_id not in DOCUMENTS:
        # Returned as a normal string, not raised. The model reads this, fixes
        # the argument, and retries -- an exception would just kill the server.
        return f"No document '{doc_id}'. Available ids: {', '.join(DOCUMENTS)}"
    log(f"[mcp server] read_document({doc_id!r})")
    return DOCUMENTS[doc_id][1]


if __name__ == "__main__":
    # stdio transport: this process talks JSON-RPC over stdin/stdout, and the
    # client owns its lifecycle. The other transports (sse, streamable-http)
    # are for servers that run as a network service instead of a subprocess.
    server.run("stdio")
