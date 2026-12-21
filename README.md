# terraform-github-open-ott-play

Terraform IaC for the [open-ott-play](https://github.com/open-ott-play) GitHub organization.

<!-- ci-release-process:start -->
## CI and deployment

See [CI and deployment workflow](docs/release-workflow.md) for required checks and local commands. This repository uses validation-only policy; application release channels do not apply.
<!-- ci-release-process:end -->

## Workspace

Remote state in Terraform Cloud (free tier):

| | |
|---|---|
| TFC organization | `open-ott-play` |
| Workspace | `github-open-ott-play-infrastructure` |

## Variables

Set these in Terraform Cloud workspace variables (not in git):

| Variable | Description | Sensitive |
|----------|-------------|-----------|
| `github_token` | GitHub PAT with `repo`, `admin:repo_hook`, `admin:org` scopes | Yes |
| `github_organization` | GitHub org name (default: `open-ott-play`) | No |
| `billing_email` | Optional, currently unused organization billing email (default: `null`) | Yes |

**Do not** put Cloudflare account IDs, API tokens, Worker URLs, or KV namespace IDs in this module. Those belong in the `ottplay-swop` app repo Wrangler config (local / CI secrets only).

## Managed Resources

### Repositories

- `.github` — organization profile repo
- `ottplay-foss` — IPTV/OTT set-top-box player (main project)
- `ottplay-core` — public canonical shared core and independent ES5 client
- `ottplay-android` — public native Android and Android TV application
- `ottplay-lg` — public native SDL application for LG webOS
- `outpace-acestream` — public Rust AceStream engine derived from Outpace under AGPL-3.0-or-later
- `ottplay-swop` — Cloudflare Worker + KV for remote VKB text entry (TV↔phone)
- `ottplay-web-vitrine` — existing public player vitrine, adopted into canonical state
- `ottplay-roku` — existing public BrightScript/SceneGraph client

`terraform-github-open-ott-play` itself lives under the `4alvit` account and is managed outside this module.

`repository-topics.tf` publishes discovery topics for `ottplay-control-server`,
`ottplay-core`, `ottplay-web-vitrine` and `ottplay-android` through
`github_repository_topics`. The resource manages only the topic list, so the
control server's repository settings stay untouched. Topic names are lowercase
and hyphenated, matching the existing topics on the other managed repositories.

`native-repositories.tf` adopts the existing core and Android repositories with
`visibility = "public"` and preserves their repository preferences. Both have
`prevent_destroy` protection. Their history, releases and Android signing secrets
are not recreated or stored in Terraform; signing remains a main-only manual
GitHub Actions workflow with secrets held separately from the published source.

`lg.tf` creates `ottplay-lg` empty (`auto_init = false`) with no license template,
so the native client can retain the imported source's GPL license and notices.
The repository has destruction protection, secret scanning and push protection,
vulnerability alerts, and `bots` team write access. Dependabot security-update
PRs are disabled under the organization-wide Renovate policy; the source bootstrap
must include the appropriate Renovate configuration and verified runner coverage.
Review a saved full plan containing only the four LG resource creations before
applying it to the canonical workspace. Investigate unrelated changes first.

After the source and workflows are published, verify the actual successful CI
contexts and permitted review automation before adding LG's default-branch
review and CI ruleset. Bind checks to GitHub Actions App ID `15368`, preserve the
shared organization-owner exception, and reconcile the unsupported extra-approval
field as described in [public security policy](docs/public-security.md).
This bootstrap does not claim that those branch protections are already active.
Read back the public repository, security settings and bot write permission,
verify private vulnerability reporting separately, and require a fresh full
Terraform plan with no changes after each apply.

`outpace-acestream` is an independent public repository, created empty so the
reviewed Outpace history and its AGPL-3.0-or-later notices can be imported intact.
Terraform protects the repository from destruction, enables secret scanning and
push protection and vulnerability alerts, disables Dependabot security-update PRs, and grants
the existing `bots` team push access. No license template replaces the upstream
license. After its source/CI bootstrap, the default branch requires one current review
and five strict GitHub Actions contexts: `Rust lint`, `Rust test`, `A/B harness
test`, `HLS audio synthetic`, and `acestream identifier hygiene`. Source archive
and release packaging tests run inside the Rust and A/B checks. Branch rules
retain the shared permanent owner exception; published `v*` tags cannot be
rewritten or deleted.

The existing `bots` team has `push` access to `ottplay-core` and `ottplay-android`
to create shared-core artifact update branches and pull requests. These existing
grants are imported, and the core repository's enabled auto-merge is preserved. This uses the
same team access model as FOSS and SWOP.

`roku.tf` adopts the existing Roku repository, vulnerability alerts and Dependabot
security-update setting through the three explicit imports in `imports.tf`, keeping
that update producer disabled. Its repository
preferences remain unchanged. Apply only a saved full plan containing those imports
and creation of the bot team's repository write grant and default-branch ruleset;
investigate any unrelated update, deletion or replacement first. The write grant
precedes the ruleset so the bot can supply its required review.

The Roku policy requires one current approval, resolved conversations and the gate's
own `CI gate` check (publisher app 15368), which fails unless every validator in the
quality gate ran and passed — the BrightScript matrix on both Node versions, the
CodeQL analysis over Actions, JavaScript helpers and Python tools, and the package and
SceneGraph jobs. The matrix checks are named `check-0 / BrightScript and package /
Node …` because they run from the `check-0` caller job, so requiring that name meant
requiring a context nothing produces, and a Node bump would move it again.
It retains the shared organization-owner exception and prevents default-branch
deletion and force pushes. After apply, read back the gate check, bot write
permission and security settings; then require a fresh full plan with no changes.

### Security

Separate security resources cover the profile, FOSS, SWOP and vitrine
repositories:

- Vulnerability alerts (`github_repository_vulnerability_alerts`)
- Disabled Dependabot security-update setting (`github_repository_dependabot_security_updates`); Renovate owns update PRs

The retired `foss-cloudflare-infrastructure` repository and its old security,
ruleset and bot-access bindings are forgotten with `destroy = false`, before
explicit deletion of the archived repository through GitHub. This avoids API
writes to read-only archived child resources and prevents Terraform from
recreating the repository. Its maintained Terraform implementation lives in
[`victron-venus/terraform-cloudflare-inverter-gateway`](https://github.com/victron-venus/terraform-cloudflare-inverter-gateway);
production Access applications, policies and tunnel routes have a separate
operator-managed infrastructure owner. Applying this GitHub configuration does
not deploy those services.
The vitrine's existing disabled Dependabot security updates are preserved.

### Branch Protection Rulesets

Per-repo `Default` rulesets on `~DEFAULT_BRANCH` (admin bypass role id 5):

| Repo | Highlights |
|------|------------|
| `.github` | Signatures, PR reviews, CodeQL `errors` / `high_or_higher` |
| `ottplay-foss` | Signatures, PR reviews, CodeQL `none` / `none`, **required check**: canonical `CI gate` (GitHub Actions app 15368) |
| `ottplay-swop` | Signatures, PR reviews, CodeQL `none` / `none` (add CI contexts later when workflows exist) |

The FOSS `CI gate` requires all configured validators for code changes and accepts
only explicitly proven documentation-only skips. Its CodeQL validator still runs
for documentation changes. Individual nested job contexts are not required because
GitHub omits them when the reusable workflow is intentionally skipped.

Public repositories listed in `release_gate_repositories` also have the additive
release CI gate. Repository
administrators (role ID 5) can explicitly bypass it when merging a pull request;
normal merges still require successful strict CI. Removal of existing
administrator exceptions and new public review rules require verified approval
automation. Android, Core and Vitrine have completed that rollout; additional
repositories remain selected through `public_security_enforcement_repositories`.
This role-based `pull_request` grant stays limited to pull requests and is not
added to archived repositories. Organization owners separately receive permanent
bypass on both review and CI branch rules, including direct updates and history
repair. Release-environment approval policies retain their existing settings.
Immutable release tags have no bypass.

Android, Core and Vitrine now require one current approving review, with the
permanent owner exception. Their shared approval automation and required CI were
verified before activation. Android retains its strict aggregate `CI gate`;
Core retains its eleven app-bound classic checks and Vitrine its existing strict
`CI gate`. An empty optional activation set does not disable these three verified
review rules. Other repositories retain their existing policy.

## Usage

```bash
cp terraform.tfvars.example terraform.tfvars  # local runs only; gitignored
terraform init
terraform plan
terraform apply
```

For normal operation use the Terraform Cloud workspace (VCS-driven or CLI-driven).

### Canonical state and full drift checks

Keep the `cloud {}` block attached to organization `open-ott-play`, workspace
`github-open-ott-play-infrastructure`. An isolated Git worktree still uses that
same canonical state. Do not detach it, copy state into a second owner, or hide
differences with `ignore_changes`.

`imports.tf` adopts the existing core, Android and vitrine repositories, the
vitrine's security settings, the existing bot team, and its access to `.github`,
core, Android and the vitrine. Imports preserve the same remote objects. Review their full
plan together with ordinary resource changes:

```bash
terraform init
terraform plan -out=tfplan
terraform apply tfplan
terraform plan -detailed-exitcode
```

The final unrestricted plan must report no changes (exit code `0`). A targeted
plan is insufficient evidence of a clean workspace. Inspect live inventory too:
an object absent from configuration and state cannot appear as plan drift.
Never commit credentials, private variable files, saved plans, or state files.
For syntax and contract tests without credentials or state access, run
`bash scripts/ci.sh`.

Every managed repository enables `delete_branch_on_merge = true`, including
adopted repositories. This setting lets GitHub remove eligible pull-request head
branches after merge; it does not delete local branches, worktrees or unmerged
work. Branch protection and rulesets still apply. Source changes alone do not
update GitHub: apply through the canonical workspace and verify the live setting.
Retaining an imported `false` value would revert a manual GitHub correction on
the next apply. Mocked policy tests run in `scripts/test-public-security.sh`.

Requires Terraform ≥ 1.15.7.

## Contributions and public security

See [CONTRIBUTING.md](CONTRIBUTING.md) for bug reports, proposed changes and tests,
[SECURITY.md](SECURITY.md) for private vulnerability reports, and
[public security policy](docs/public-security.md) for review requirements,
secret protection and rollout/state ownership. OpenSSF readiness is assessed
for this infrastructure repository separately from the projects it manages.

## Maintenance and verified operation

See the [supported TLS profile](docs/TLS_PROFILE.md), [assessment evidence](docs/openssf-evidence.md), [governance](GOVERNANCE.md), [Code of Conduct](CODE_OF_CONDUCT.md), and [one-year roadmap](ROADMAP.md).

[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/15576/badge)](https://www.bestpractices.dev/projects/15576)

The [disclosed secure-provider profile](docs/SECURE_PROVIDER.md) builds a reviewed patched GitHub provider, validates an isolated source copy and supports a guarded independent local deployment with OpenTofu; production locks and state are not automatically changed. The [engine advisory assessment](docs/OPENTOFU_ADVISORIES.md) is dated and scoped.

### Existing Control Server CI rule

`control-server-import.tf` adopts the existing `Main branch validation` rule
`23684613` into `github_repository_ruleset.control_server_main`. The dedicated
resource requires exactly one approving review for ordinary merges and binds the
literal `CI gate` to GitHub Actions App ID `15368`. Its name, default-branch scope,
permanent owner exception, stale-review dismissal, conversation resolution and
allowed merge methods are preserved. Code Owner review and last-push approval
remain disabled; the one-review correction does not enable either setting.
Do not add this repository to the generic release-gate set as a replacement.

The existing rule was adopted without changing its former zero-review policy.
For the one-review correction, review a saved plan against that canonical state
with only `required_approving_review_count` changing from `0` to `1`; stop on any
unrelated create, update, replacement or deletion. The mock tests exclude the
import and backend; they do not perform state adoption or prove live enforcement.
After a separately approved apply, compare every writable ruleset field through
the GitHub API, including `require_extra_approval_for_unattributed_changes=false`.
The locked provider does not represent that additional field; any provider reset
requires a separately reviewed, rule-scoped correction before acceptance.

### Existing Core qualification contexts

`core-branch-import.tf` adopts the existing classic `ottplay-core:main`
protection into `github_branch_protection_v3.core_main`. It preserves all eleven
required checks and their GitHub App IDs, strict branch freshness, conversation
resolution, and the existing owner/review settings. Only the four scope,
portable, browser-client, and wire-contract context names move to their existing
`check-0 / ...` names from the reusable Quality gate.

Apply this change together with the Core workflow change that removes duplicate
PR triggers from `core.yml`. Main delivery and release qualification keep their
existing workflow IDs and source-bound evidence. Before applying, require a
saved plan containing only this import and four context substitutions, and
confirm successful replacement checks on the exact reviewed source revision.
After applying, compare the full protection response; all other fields must
remain unchanged. The mock tests exclude the import and never access live state.

The released GitHub provider 6.13.0 has an upstream
[duplicate-context update bug](https://github.com/integrations/terraform-provider-github/issues/3420).
Its read operation populates both legacy contexts and publisher-bound checks;
an update then sends duplicate names and GitHub rejects it with HTTP 422.
Do not remove protection, omit publisher IDs, edit state, or set `contexts = []`
(the latter conflicts with `checks` in the provider schema). Until the
[upstream fix](https://github.com/integrations/terraform-provider-github/pull/3585)
is released, use the narrow reconciliation documented in
[the Core protection runbook](docs/core-protection.md), then require a fresh full
Terraform plan showing no drift. Keep Terraform's desired checks authoritative.

## Permanent owner authority

Organization owners have a [permanent branch bypass](docs/public-security.md#permanent-owner-bypass), including direct updates and history repair. Configured review and CI requirements remain for actors without an applicable bypass, and immutable tag rules are unchanged. Terraform must be applied to the canonical state and live rules verified before relying on it.

## Dependency updater cutover

Before applying disabled Dependabot security-update settings, merge the shared
Renovate fleet preset and each affected repository's configuration, then verify
that the appropriate runner processes those repositories. Confirm application
update coverage as well as CI updates, including each project's documented
manual procedures for source-bound locks, exports or compatibility holds.
Keep vulnerability alerts enabled where configured. A CI-only Renovate preset
is not sufficient evidence for disabling the previous application updater.
