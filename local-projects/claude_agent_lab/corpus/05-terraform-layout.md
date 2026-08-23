# Repository layout and Terraform conventions

## Directories

- `my_personal_site/` — the static website: plain HTML, CSS, and JavaScript
  with no build step. This directory is synced verbatim to S3, so everything
  in it is publicly downloadable.
- `infra/site-setup/` — the **root Terraform configuration**, and the only
  place `terraform` is ever run. It wires the reusable modules together.
- `modules/base/` — the reusable modules the root configuration consumes:
  `static_site`, `document_ai`, `iam_github_oidc`, and `route53`.
- `local-projects/` — standalone applications that run only on the developer's
  machine and are never published to the website. It holds `local_docs_ai`, a
  fully local RAG application built with Streamlit, LangChain, and Ollama, and
  `claude_agent_lab`, a teaching lab for Claude agents.
- `.github/workflows/` — the two CI pipelines.

## Running Terraform

Always from `infra/site-setup/`:

    terraform init
    terraform plan  -input=false
    terraform apply -input=false

Note that the README's "Quick Start" section references a `terraform/` and a
`frontend/` directory. Those do not exist; the layout above is the real one.

## Conventions

New infrastructure is added by **instantiating a module in
`infra/site-setup/main.tf`**, not by editing a module in isolation. The root
configuration is the integration point, and modules stay generic.

Bucket names are hardcoded in `main.tf` and must be globally unique across all
of AWS, because the S3 bucket namespace is shared by every account.

## Website navigation

Navigation is injected on the client side rather than duplicated per page.
Every page contains a `<div id="navbar-placeholder">`, and `main.js` fetches
the shared `assets/components/nav.html` into that div, then highlights the
active tab based on the URL path.

Two consequences:

1. Nav links are added in that one shared file, never page by page.
2. Opening a page via `file://` breaks the navbar, because `main.js` requests
   the component over an absolute path. Previewing the site locally requires
   serving it over HTTP, for example `python3 -m http.server` from inside
   `my_personal_site/`.
