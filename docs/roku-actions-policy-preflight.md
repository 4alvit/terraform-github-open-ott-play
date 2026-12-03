# Roku Actions event policy (retired preflight)

GitHub enforced the default public-repository block on `pull_request_target`
on December 2, 2026, where there is no applicable event policy. For Roku, the
reviewed pilot covers two existing metadata-only callers. [GitHub announcement](https://github.blog/changelog/2026-11-02-pull_request_target-blocked-by-default-december-2/)

The read-only preflight that proposed this pilot has been removed. It required a
repository with zero configured Actions policies, including inherited ones, and
that precondition can no longer hold now that the policies exist in every
repository of the organization. The applied set is documented in
[Actions event policies](pull-request-target-policies.md), and
`scripts/check_actions_policies.py` validates it against the workflow triggers
during CI.

The event sets reviewed for the pilot remain the rationale for those policies:

- `.github/workflows/auto-approve.yml` uses `pull_request_target`.
- `.github/workflows/auto-merge.yml` uses `pull_request_target`, `workflow_run`,
  `status`, `check_run`, `schedule` and `workflow_dispatch`. The last five events
  preserve the existing check-completion and recovery paths.

Both callers limit PR target events to same-repository pull requests from
`4alvit`, `californiantiramisu`, `dependabot[bot]` and `renovate[bot]`.
The pinned reusable Toolkit workflows check current GitHub metadata before reviews or
merges.

`ottplay-roku` now holds active policies for `auto-approve.yml`, `auto-merge.yml` and
`automerge-label.yml`. GitHub documents Evaluate mode as Enterprise-only, so the
organization enforces the allowlists with active policies. Review the enforcement
observations with a trusted same-repository PR, including approval, required checks
and label withdrawal. A fork must stay outside the automation's same-repository
scope. [GitHub Actions policies API](https://docs.github.com/en/rest/actions/policies)
