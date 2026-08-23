# IAM guardrails and the permissions boundary

The file `modules/base/iam_github_oidc/iam_policy_boundary.tf` defines an IAM
policy called **`gha-permissions-boundary`**. It is a permissions boundary: a
ceiling on what any role that carries it can ever do, no matter how permissive
that role's own policies are.

## Rules that follow from it

- **Every new IAM role created through Terraform must attach this boundary.**
  If it does not, the `iam:CreateRole` call is denied and the apply fails. This
  is deliberate: it stops CI from minting a role more powerful than itself.

- **The boundary's allow-list is a hard ceiling.** These services are
  explicitly denied: `ec2`, `eks`, `billing`, `account`, and `organizations`.
  Any new infrastructure that needs one of them cannot be provisioned through
  this pipeline at all — that is a design decision, not an oversight.

- **Lambda execution roles for the Document AI feature must be named with the
  `serverless_ai_` prefix**, matching the role name used in
  `document_ai/main.tf`. The boundary's naming condition rejects roles that do
  not follow the convention.

## Anti-tampering

Explicit `Deny` statements prevent the GitHub OIDC role from modifying its own
security constraints. It cannot detach or rewrite the boundary policy that
governs it. So a compromised or buggy workflow cannot escalate its own
privileges as a first step toward doing something worse.

## Why this shape

The threat being defended against is privilege escalation inside CI/CD. A
pipeline that can create arbitrary IAM roles is effectively an administrator,
because it can create a role with `*` permissions and assume it. Forcing
boundary inheritance plus blocking self-modification closes that path while
leaving normal infrastructure work unaffected.
