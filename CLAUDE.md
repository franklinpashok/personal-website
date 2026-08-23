# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository purpose

A personal portfolio site plus the AWS infrastructure that hosts it, all managed as Infrastructure-as-Code, with two side AI projects. Despite the README's "Quick Start" examples (which reference a non-existent `terraform/` and `frontend/` layout), the real layout and conventions are below.

## Layout

- `my_personal_site/` — the static website (plain HTML/CSS/JS, no build step). This directory is synced verbatim to S3.
- `infra/site-setup/` — the **root Terraform configuration**. This is the only place `terraform` is run; it wires the reusable modules together.
- `modules/base/` — reusable Terraform modules consumed by the root config: `static_site`, `document_ai`, `iam_github_oidc`, `route53`.
- `local-projects/` — standalone applications that run on the developer's machine and are **not** published to the website. Nothing here is deployed by CI.
  - `local_docs_ai/` — a fully local RAG app (Streamlit + LangChain + Ollama).
  - `claude_agent_lab/` — a five-step teaching lab building up to a Claude agent with RAG and MCP.
- `.github/workflows/` — two CI pipelines (see below).

Note the two directories named "projects": `local-projects/` is source code that
runs locally, while `my_personal_site/projects/` is published web content served
at `/projects/`. Anything placed under `my_personal_site/` is public.

## Commands

### Terraform (always from `infra/site-setup/`)
```bash
cd infra/site-setup
terraform init      # backend is Terraform Cloud (org "franklin-org", workspace "mini-site")
terraform plan -input=false
terraform apply -input=false
```
State lives in Terraform Cloud, not S3 — `TF_TOKEN_app_terraform_io` must be set to authenticate. There is no separate `terraform fmt`/`validate` gate in CI; CI runs init/plan on PRs and init/plan/apply on push to `main`.

### Local docs AI app
```bash
cd local-projects/local_docs_ai
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
ollama pull mistral-nemo && ollama pull nomic-embed-text   # see readme.md for model options
streamlit run app.py        # serves on http://localhost:8501
```
The active model is set by the `MODEL_NAME` constant near the top of `app.py`.

### Claude agent lab
```bash
cd local-projects/claude_agent_lab
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...   # or: ant auth login
python 01_single_call.py              # then 02, 03, 04_mcp_client, 05_agent
```
Five numbered steps building up to an agent: single call → manual tool loop →
RAG → MCP → agent. `python retrieval.py "<query>"` and
`python 04_mcp_client.py --inspect` both run without credentials or cost. The
model is `claude-opus-5`, overridable with `LAB_MODEL`; embeddings come from
Ollama `nomic-embed-text` with a pure-Python TF-IDF fallback.

### Website
No build/test tooling. To preview locally, serve `my_personal_site/` over HTTP (e.g. `python3 -m http.server` from that directory) — `file://` breaks the navbar because `main.js` fetches `/assets/components/nav.html` via an absolute path.

## Architecture

### Two independent CI/CD pipelines, both auth via GitHub OIDC (no stored AWS keys)
- **`terraform-site.yml`** — triggers on changes under `infra/**` or `modules/**`. Runs `plan` on PRs, `apply` on push to `main`. Uses a `tf-state` concurrency group to serialize state access.
- **`deploy-site.yaml`** — triggers only on changes under `my_personal_site/**`. Runs `aws s3 sync ./my_personal_site … --delete` then invalidates the CloudFront distribution. **Content deploys are decoupled from infra deploys** — editing the website never triggers Terraform and vice versa.

Both assume the same IAM role via `secrets.GHA_ROLE_ARN`. Region comes from the `AWS_REGION` repo variable.

### Static site (`modules/base/static_site`)
Wraps the third-party `SPHTech-Platform/s3-cloudfront-static-site/aws` module: private S3 bucket (AES256, public access blocked) behind CloudFront with Origin Access Control and Origin Shield. ACM certificate validation is handled in `acm.tf`/`dns.tf` against a Route53 zone looked up via `data.aws_route53_zone`. CloudFront requires its ACM cert in `us-east-1`, which is why the root config defines a second `aws.us-east-1` provider alias and threads it into the module.

### Serverless Document AI (`modules/base/document_ai`)
Event-driven pipeline: file uploaded to a private S3 "dropzone" bucket → `s3:ObjectCreated` event → Lambda (`ProcessAIDocument`, Python 3.12) → Amazon Bedrock `converse` with **Claude 3 Haiku** (`anthropic.claude-3-haiku-20240307-v1:0`, region `us-east-1`) to summarize/extract → result written to DynamoDB (`DocumentAnalysisResults`, hash key `DocumentId`). The Lambda source is `template/lambda_function.py`, zipped at plan time by an `archive_file` data source; editing that `.py` re-deploys the function via `source_code_hash`.

### IAM permissions boundary — important constraint
`modules/base/iam_github_oidc/iam_policy_boundary.tf` defines a `gha-permissions-boundary` policy that all CI-created roles must inherit. Consequences when adding infra:
- **Any new IAM role created via Terraform must attach this permissions boundary**, or `iam:CreateRole` is denied.
- The boundary's allow-list is a ceiling. Services **explicitly denied**: `ec2`, `eks`, `billing`, `account`, `organizations` — do not add resources that require these.
- Lambda execution roles for the Document AI feature must be named with the `serverless_ai_` prefix (see the role name in `document_ai/main.tf`) to satisfy the boundary's role-naming expectations.

## Conventions

- The root `infra/site-setup/main.tf` is the integration point — new infrastructure is added by instantiating a module here with a globally-unique bucket name, not by editing modules in isolation.
- Bucket names are hardcoded in `main.tf` and must be globally unique across AWS.
- Website navigation is injected client-side: every page includes `<div id="navbar-placeholder">` and `main.js` fetches the shared `assets/components/nav.html` into it, then highlights the active tab by URL path. Add nav links in that one shared file, not per-page.
