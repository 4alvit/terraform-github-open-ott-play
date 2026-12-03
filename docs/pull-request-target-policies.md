# Actions event policies

GitHub applies a default Actions policy that blocks the `pull_request_target`
event in public repositories without an applicable event policy. Enforcement
began on December 2, 2026, so this organization needs an explicit policy for every
workflow that keeps the trigger. A blocked workflow does not fail a job: the run
stops before any job is created and records `startup_failure`. On December 3, 2026
that is what happened to the auto-approve, auto-merge and CodeRabbit callers in
all ten repositories.

The policies have no Terraform resource. `scripts/check_actions_policies.py`
compares every workflow `on` block with the live policies during validation, and
`scripts/apply_actions_policies.py` creates or updates the policies from the same
workflow files. The workflows stay the single source of truth: each policy allows
exactly the events its workflow declares, and nothing else.

## Applied policy set

One active repository policy per workflow, named `Event allowlist for <file>`.
Every policy targets a single workflow path and holds one `restrict_action_events`
rule whose `allowed_events` is that workflow's `on` block.

| Repository | `auto-approve.yml` | `auto-merge.yml` | `coderabbit-review.yml` | `automerge-label.yml` |
| --- | --- | --- | --- | --- |
| `.github` | `pull_request`, `pull_request_target` | full set | `pull_request_target`, `workflow_dispatch` | — |
| `ottplay-android` | `pull_request`, `pull_request_target` | full set | `pull_request_target`, `workflow_dispatch` | — |
| `ottplay-control-server` | `pull_request_target` | full set | `pull_request_target`, `workflow_dispatch` | — |
| `ottplay-core` | `pull_request_target` | full set | `pull_request_target`, `workflow_dispatch` | — |
| `ottplay-foss` | `pull_request`, `pull_request_target` | `pull_request_target` | `pull_request_target`, `workflow_dispatch` | — |
| `ottplay-lg` | `pull_request_target` | full set | — | — |
| `ottplay-roku` | `pull_request_target` | full set | — | `pull_request_target` |
| `ottplay-swop` | `pull_request`, `pull_request_target` | `pull_request_target` | `pull_request_target`, `workflow_dispatch` | — |
| `ottplay-web-vitrine` | `pull_request`, `pull_request_target` | `pull_request_target` | `pull_request_target`, `workflow_dispatch` | — |
| `outpace-acestream` | — | full set plus `pull_request_review` | — | — |

The full `auto-merge.yml` set is `check_run`, `pull_request_target`, `schedule`,
`status`, `workflow_dispatch` and `workflow_run`: those extra events keep the
existing check-completion and recovery routes working.

## Applying and verifying

A token with repository administration access reads the policies for the check and
writes them for the application. Without `--apply` the tool prints the plan and
writes nothing.

```sh
GH_TOKEN=... python3 scripts/apply_actions_policies.py --owner open-ott-play
GH_TOKEN=... python3 scripts/apply_actions_policies.py --owner open-ott-play --apply
GH_TOKEN=... python3 scripts/check_actions_policies.py --owner open-ott-play
```

`--repo open-ott-play/ottplay-core` narrows either command to one repository. The
application re-reads the repository after writing and runs the same `evaluate`
check, so it exits non-zero when a policy still does not match its workflow.

## Boundaries

- The tool creates and updates policies and never deletes one.
- It only manages repositories policies named `Event allowlist for <file>`. A
  policy it did not create, or one defined above the repository, is left untouched
  and the drift check stays the judge of it.
- Narrowing a workflow's `on` block is safe to apply; widening it requires the
  policy to allow the new event, which the validation step enforces.
- Removing a policy returns the workflow to the default block. Delete it under the
  repository's **Settings → Actions → Policies** page, or through
  `DELETE /repos/{owner}/{repo}/actions/policies/{policy_id}`.
