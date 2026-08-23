# CI/CD pipelines

There are two independent GitHub Actions pipelines. Both authenticate to AWS
with **GitHub OIDC** — no long-lived access keys are stored anywhere in the
repository or in GitHub secrets. Each workflow assumes an IAM role via
`secrets.GHA_ROLE_ARN` and receives short-lived credentials for that run only.
The AWS region comes from the `AWS_REGION` repository variable.

## terraform-site.yml — infrastructure

Triggers on changes under `infra/**` or `modules/**`.

- On a pull request it runs `terraform init` and `terraform plan`.
- On a push to `main` it runs `init`, `plan`, and `apply`.

It uses a concurrency group named `tf-state` so that only one run can touch
Terraform state at a time. Two concurrent applies against the same state is
the failure this prevents.

There is no separate `terraform fmt` or `terraform validate` gate in CI. The
plan step is the only quality gate on the infrastructure side.

## deploy-site.yaml — website content

Triggers only on changes under `my_personal_site/**`.

It runs `aws s3 sync ./my_personal_site … --delete` and then issues a
CloudFront invalidation so the edge caches pick up the new files.

Note the `--delete` flag: files removed from the repository are removed from
the bucket. Anything placed under `my_personal_site/` is published publicly,
because the whole directory is synced verbatim.

## Why the split matters

Content deploys and infrastructure deploys are fully decoupled. Editing a page
of HTML never triggers a Terraform run, and changing a Terraform module never
triggers an S3 sync. This keeps the blast radius of a typo small: a bad HTML
edit cannot damage infrastructure, and a bad module edit cannot silently
publish half a website.

## State backend

Terraform state lives in **Terraform Cloud**, not in an S3 backend —
organisation `franklin-org`, workspace `mini-site`. Runs therefore need
`TF_TOKEN_app_terraform_io` set in order to authenticate to the backend.
