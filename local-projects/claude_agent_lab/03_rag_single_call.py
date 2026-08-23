"""STEP 03 — RAG: retrieve first, then ask once.

Run:  python 03_rag_single_call.py
      python 03_rag_single_call.py "your own question"
      LAB_EMBEDDINGS=tfidf python 03_rag_single_call.py     # see it get worse

RAG is a much smaller idea than the acronym suggests:

    search your data -> paste what you found into the prompt -> ask the question

That is it. There is no special API parameter for RAG, no plugin, no framework
requirement. The retrieval half lives in `retrieval.py` and never touches
Claude; the generation half is a single ordinary `messages.create()` call.

What to notice:

  * ONE API call, no loop. Retrieval happened in Python before the call. That
    makes this cheaper, faster, and more predictable than step 02 -- and also
    less flexible, because the model gets no say in what was searched for.

  * Compare the input token count against step 02. Same question, same corpus,
    a fraction of the context, because only four passages were sent instead of
    whole documents.

  * The answer cites `source` labels. Those come from the passage tags built in
    `retrieval.py`, which means you can go and check every claim. Grounding
    without citations is just a nicer-sounding guess.

  * Run it with LAB_EMBEDDINGS=tfidf and ask something phrased in words that do
    not appear in the documents. When the answer degrades, notice that Claude
    did nothing wrong -- retrieval handed it the wrong passages. In a RAG
    system most "the model is dumb" bugs are actually retrieval bugs.

The trade-off this step exposes: retrieval happens once, up front, on the raw
question. If answering needs two different searches, or a search whose wording
depends on what the first one turned up, a fixed pipeline cannot do it. That is
the gap an agent fills -- step 05.
"""

import sys

import common
from common import MODEL, log
from retrieval import Index, format_hits

QUESTION = (
    "Why does the root Terraform configuration declare a second AWS provider "
    "aliased to us-east-1, and what breaks without it?"
)

TOP_K = 4

SYSTEM = """\
You answer questions about a specific software project using only the passages
supplied in the user message.

Rules:
- Ground every claim in the passages. Cite the source label in brackets, like
  [02-cicd-pipelines#3], immediately after the claim it supports.
- If the passages do not contain the answer, say exactly what is missing rather
  than filling the gap from general knowledge.
- Be concise and concrete."""


def main() -> None:
    question = " ".join(a for a in sys.argv[1:] if not a.startswith("--")) or QUESTION

    common.banner("03", "Retrieval-augmented generation", "grounding an answer in your own data, in one call")

    # --- retrieval: pure Python, no API involved --------------------------
    index = Index()
    log(f"\nindex   : {index.describe()}")
    log(f"question: {question}\n")

    hits = index.search(question, k=TOP_K)
    log(f"retrieved top {TOP_K} passages:")
    for score, chunk in hits:
        log(f"  {score:.3f}  {chunk.source}")

    context = format_hits(hits)
    log(f"\ncontext : {len(context):,} characters of passages\n")

    # --- generation: one ordinary call -----------------------------------
    client = common.make_client()
    meter = common.Meter()

    with common.api_errors():
        response = client.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM,
            messages=[
                {
                    "role": "user",
                    # Order matters a little: context first, question last.
                    # It reads more naturally to the model, and it keeps the
                    # stable part of the prompt in front of the volatile part,
                    # which is what prompt caching needs to get a hit.
                    "content": (
                        f"Passages from the project's documentation:\n\n"
                        f"{context}\n\n"
                        f"Question: {question}"
                    ),
                }
            ],
            output_config={"effort": "medium"},
        )

    meter.add(response)
    print(common.text_of(response))

    meter.report("(step 03 — RAG: retrieves passages)")
    log(
        "\nCompare that input token count with step 02's. Same answer quality,"
        "\nless context, one call instead of several."
        "\n"
        "\nBut retrieval ran exactly once, on the question as typed. Step 04"
        "\nhands the search function to Claude as a tool so it can decide what"
        "\nto search for, and how many times."
    )


if __name__ == "__main__":
    main()
