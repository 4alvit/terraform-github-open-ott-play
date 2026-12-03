# CI orchestration

Quality gate owns pull request and merge queue validation. The release pipeline
owns default branch and nightly checks for applications; validation-only projects
run those events through Quality gate. Callable validators do not launch duplicate
runs. Superseded PR runs are cancelled, and validation jobs have explicit timeouts.

The required CI configuration contracts check CodeQL pin compatibility, validation
triggers, timeouts, and complete gate dependencies. Dependency Review, where present,
blocks the same gate for pull requests and reports other events as not applicable.
Renovate groups CodeQL actions and the related toolkit pins into one reviewed CI update.

Auto-merge verifies strict branch protection for CI gate, requests native GitHub
auto-merge, and exits. GitHub waits for CI, external checks and required reviews.
External check contexts retain their required status and are bound to their source GitHub App. Removing automerge
or converting a PR to draft disables an existing request. The metadata-only workflow
runs from the trusted base without executing PR code. BOT_PAT remains the merger token;
The retained legacy Dependabot approval route uses GITHUB_TOKEN; ordinary reviewed
PR approval uses the bot's BOT_PAT. New dependency PRs come from Renovate and follow
the existing CI and approval policy.

Actions policies that allow `pull_request_target` have no Terraform resource, so
`scripts/check_actions_policies.py` compares every workflow `on` block with the live
repository policies during validation. It fails when a `pull_request_target` workflow has
no covering policy, when a policy does not allow an event the workflow declares, and when a
policy path no longer names a `pull_request_target` workflow. The live comparison reads the
`ACTIONS_POLICY_TOKEN` secret, which needs repository administration read; without that
secret the step is skipped with a warning and the offline drift tests still run in
`scripts/ci.sh`. `scripts/apply_actions_policies.py` creates or updates the same policies
from those files; see [Actions event policies](pull-request-target-policies.md) for the applied set.

