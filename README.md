# Personal Cloud Portfolio (Infrastructure as Code)

![Build Status](https://img.shields.io/badge/build-passing-brightgreen)
![Terraform](https://img.shields.io/badge/terraform-v1.5+-623CE4)
![AWS](https://img.shields.io/badge/AWS-S3%20%7C%20CloudFront-orange)

## 📖 Overview

This repository contains the source code and infrastructure automation for my personal professional portfolio.

The project demonstrates a **Serverless**, **Cloud-Native** approach to static site hosting. Instead of using manual uploads, this project treats the website as a full software lifecycle artifact—provisioned via **Terraform**, secured via **OIDC**, and deployed via **GitHub Actions**.

## 🏗️ Architecture

The infrastructure is designed for high availability, security, and low latency globally.

* **Storage:** A **private** S3 bucket with AES256 encryption and all four public
  access block settings enabled. S3 static website hosting is deliberately *not*
  used — that feature requires a public bucket. The bucket is an origin only.
* **CDN:** AWS CloudFront for edge caching and SSL termination, with **Origin
  Shield** enabled so cache misses from many edge locations collapse into a
  single origin request instead of a stampede.
* **Region:** `eu-central-1`, with a second provider aliased to `us-east-1` for
  the CloudFront certificate.
* **Security:**
    * **OAC (Origin Access Control):** Restricts S3 access solely to the CloudFront distribution.
    * **Identity Federation:** No long-lived IAM users are created. Authentication allows GitHub Actions to assume roles directly.

## 🚀 CI/CD & Automation

Deployment is fully automated using **GitHub Actions**, adhering to GitOps principles.

### Secure Authentication Workflow:
Unlike traditional setups that store long-lived **Access Keys (AK)** and **Secret Keys (SK)** in GitHub Secrets, this pipeline uses **OpenID Connect (OIDC)**:

1.  **Trust Relationship:** AWS trusts the GitHub OIDC Provider for this specific repository.
2.  **Short-Lived Credentials:** During the pipeline run, GitHub requests a temporary token. AWS validates this against the OIDC provider and returns **short-lived credentials** valid only for the duration of the job.
3.  **Terraform Execution:** These temporary credentials are used to run `terraform plan` and `terraform apply`, ensuring that even if the runner is compromised, there are no permanent keys to steal.

### Two independent pipelines

Infrastructure and content are deployed by **separate workflows**, triggered by
different paths. Editing a page of HTML never runs Terraform, and changing a
Terraform module never syncs the website. This keeps the blast radius of a
mistake small.

**`terraform-site.yml`** — triggered by changes under `infra/**` or `modules/**`:

1.  **Checkout Code.**
2.  **Authenticate via OIDC:** assumes the AWS IAM role in `secrets.GHA_ROLE_ARN`.
3.  **Terraform Init & Plan:** on pull requests, plan only — it is the merge gate.
4.  **Terraform Apply:** on push to `main`.

A `tf-state` concurrency group serialises these runs, so two applies can never
touch the state at the same time.

**`deploy-site.yaml`** — triggered by changes under `my_personal_site/**`:

1.  **Checkout Code.**
2.  **Authenticate via OIDC.**
3.  **Content Sync:** `aws s3 sync ./my_personal_site … --delete` to the bucket.
4.  **Cache Invalidation:** invalidates the CloudFront distribution so the edge
    serves the new files immediately.

Note the `--delete`: files removed from the repository are removed from the
bucket, and everything under `my_personal_site/` is published publicly.

## 🛡️ Security & Governance

This repository enforces strict governance rules to simulate a production-grade enterprise environment:

* **Zero Trust Storage:** * The S3 bucket has **Block Public Access** enabled (all 4 settings set to `true`). 
    * Access is granted *only* to the CloudFront Service Principal via a strict Bucket Policy.
* **Transport Security:**
    * **TLS:** An ACM certificate, DNS-validated against the Route53 hosted zone.
      CloudFront requires its certificate in `us-east-1`, which is why the root
      configuration declares a second AWS provider aliased to that region.
    * **WAF:** The `static_site` module accepts a `web_acl_id`, but it is
      currently **commented out** in `infra/site-setup/main.tf` — no web ACL is
      attached to the distribution today. Uncommenting it is the remaining step.
* **Branch Protection:**
    * The `main` branch is **locked**. Direct pushes are blocked.
    * Pull Requests (PRs) require at least **1 peer review** approval.
    * **Status Checks:** Terraform Plan must pass successfully before merging.
* **Secret Management:**
    * State lives in **Terraform Cloud** (organisation `franklin-org`, workspace
      `mini-site`), never in Git. Runs authenticate with `TF_TOKEN_app_terraform_io`.
    * Sensitive variable files (`.tfvars`) are strictly ignored via `.gitignore`.
    * GitHub Actions use **OIDC** for short-lived AWS credentials (no hardcoded keys).

## 🧩 Projects in this repository

The repository holds three kinds of thing: the infrastructure, the website, and
a set of standalone applications. Two directories are called "projects", and the
distinction between them matters:

* **`my_personal_site/projects/`** — web content. Published to S3 + CloudFront
  and served at `/projects/`. Everything here is public.
* **`local-projects/`** — source code that runs on a developer's machine. Never
  deployed, never published, not touched by CI.

| Project | Location | Stack | Status |
|---|---|---|---|
| **Personal Cloud Portfolio** | `infra/`, `modules/`, `my_personal_site/` | Terraform, S3, CloudFront, GitHub OIDC | Live |
| **Serverless Document AI** | `modules/base/document_ai/` | Lambda (Python 3.12), Amazon Bedrock, DynamoDB, S3 events | Live |
| **Primary 5 Practice Quiz** | `my_personal_site/projects/primary5-quiz/` | Vanilla JS, Fetch API, Open Trivia DB | Live |
| **Local Secure Doc Analyst** | `local-projects/local_docs_ai/` | Streamlit, LangChain, Ollama, ChromaDB | Local only |
| **Claude Agent Lab** | `local-projects/claude_agent_lab/` | Anthropic SDK, MCP, RAG, Ollama embeddings | Local only |

### 🧪 Claude Agent Lab

A five-step teaching lab that builds up from a single API call to a working AI
agent, adding one concept per step. Written to make **RAG** and **MCP** concrete
rather than abstract — each step is a standalone script of roughly a hundred
lines that prints enough to show what changed.

```
01  a single call ......  the shape of the API, and why an ungrounded answer is a guess
02  a manual tool loop .  how an agent actually runs, written by hand
03  RAG ................  grounding an answer in your own data
04  MCP ................  tools discovered from a separate, reusable process
05  the agent ..........  all of it, with the model deciding the control flow
```

The corpus it retrieves over is five documents describing *this repository's*
own AWS setup, so every answer can be checked against something known to be
true. The MCP server built in step 04 is a standalone process — it also plugs
straight into Claude Code as an MCP server with no changes.

```bash
cd local-projects/claude_agent_lab
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...      # or: ant auth login
python 01_single_call.py
```

Two entry points run with no API key and no cost: `python retrieval.py "<query>"`
and `python 04_mcp_client.py --inspect`. Full walkthrough in
[`local-projects/claude_agent_lab/readme.md`](local-projects/claude_agent_lab/readme.md).

## 🛠️ Local Development

### Prerequisites
* [Terraform](https://www.terraform.io/) v1.5+
* [AWS CLI](https://aws.amazon.com/cli/) configured with an appropriate profile.
* A Terraform Cloud token exported as `TF_TOKEN_app_terraform_io` — state lives
  there, so `init` cannot authenticate without it.

### Quick Start

1.  **Clone the repository:**
    ```bash
    git clone https://github.com/franklinpashok/personal-website.git
    cd personal-website
    ```

2.  **Initialise Terraform.** `infra/site-setup/` is the root configuration and
    the only directory Terraform is ever run from; it wires together the
    reusable modules in `modules/base/`.
    ```bash
    cd infra/site-setup
    terraform init
    ```

3.  **Plan & Apply:**
    ```bash
    terraform plan  -input=false
    terraform apply -input=false
    ```

### Previewing the website locally

The site is plain HTML/CSS/JS with no build step. Serve it over HTTP rather than
opening the files directly — the shared navbar is fetched at runtime by
`main.js` from an absolute path, so `file://` breaks it.

```bash
cd my_personal_site
python3 -m http.server 8000        # then open http://localhost:8000
```

## 📬 Contact

**Franklin Ashok Pulltikurthi**
* **Current Role:** Automation Lead @ TCS Madrid Spain
* **LinkedIn:** [linkedin.com/in/franklin-pulltikurthi-55158535](https://linkedin.com/in/franklin-pulltikurthi-55158535)