#!/usr/bin/env python3
"""Create or update the repository Actions policies that the workflows require.

GitHub blocks ``pull_request_target`` in public repositories unless an applicable
Actions event policy allows it, and the API has no Terraform resource for those
policies. This tool derives one active policy per ``pull_request_target`` workflow
from its ``on`` block -- the same source ``check_actions_policies.py`` verifies --
and creates or updates it so the policy allows exactly the declared events.

It only manages the policies it names ``Event allowlist for <file>``. It never
deletes a policy and never rewrites another one; the drift check stays the
authority on anything else. Without ``--apply`` it prints the plan and writes
nothing.
"""

import argparse
import importlib.util
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

CHECKER = importlib.util.spec_from_file_location(
    "check_actions_policies",
    Path(__file__).resolve().with_name("check_actions_policies.py"))
checker = importlib.util.module_from_spec(CHECKER)
CHECKER.loader.exec_module(checker)

POLICY_PREFIX = "Event allowlist for "


def make_writer(token, api_root=checker.API_ROOT):
    """Build a writer that sends one authenticated, bounded JSON request per call."""

    def write(method, endpoint, payload):
        request = urllib.request.Request(
            api_root + "/" + endpoint.lstrip("/"),
            data=json.dumps(payload).encode("utf-8"),
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": "Bearer " + token,
                "Content-Type": "application/json",
                "User-Agent": "actions-policy-apply",
                "X-GitHub-Api-Version": checker.API_VERSION,
            })
        try:
            with urllib.request.urlopen(request, timeout=checker.TIMEOUT) as response:
                raw = response.read(checker.MAX_BYTES + 1)
        except urllib.error.HTTPError as error:
            raise checker.PolicyAccessError("GitHub rejected {} {}: {}".format(
                method, endpoint,
                error.read()[:200].decode("utf-8", "replace"))) from error
        except urllib.error.URLError as error:
            raise checker.ReadError(
                "GitHub request failed for {}".format(endpoint)) from error
        if len(raw) > checker.MAX_BYTES:
            raise ValueError("GitHub answer to {} exceeds its bound".format(endpoint))

    return write


def desired_policies(workflows):
    """Return path to declared events for every pull_request_target workflow."""
    return {checker.WORKFLOW_DIR + name: sorted(events)
            for name, events in workflows.items() if "pull_request_target" in events}


def policy_body(path, events):
    """Return the active policy that allows exactly the events a workflow declares."""
    return {
        "name": POLICY_PREFIX + path.rsplit("/", 1)[-1],
        "enforcement": "active",
        "conditions": {"workflow_path": {"include": [path], "exclude": []}},
        "rules": [{"type": checker.POLICY_RULE,
                   "parameters": {"allowed_events": list(events)}}],
    }


def apply_policies(repository, workflows, policies, write=None):
    """Return the changes for one repository, writing them when a writer is given."""
    owned = {policy.get("name"): policy for policy in policies
             if policy.get("source_type") == "Repository"}
    changes = []
    for path, events in sorted(desired_policies(workflows).items()):
        body = policy_body(path, events)
        current = owned.get(body["name"])
        if current and current.get("enforcement") == "active" \
                and checker.policy_allowed_events(current) == set(events):
            continue
        if not current:
            if write:
                write("POST", "repos/{}/actions/policies".format(repository), body)
            changes.append("create {}".format(path))
            continue
        if write:
            write("PUT", "repos/{}/actions/policies/{}".format(
                repository, current.get("id")), body)
        changes.append("update {} (policy {})".format(path, current.get("id")))
    return changes


def check_repository(repository, branch, read, read_text, write=None):
    """Apply one repository's policies and return its remaining drift findings."""
    workflows = checker.workflow_events(read, read_text, repository, branch)
    changes = apply_policies(repository, workflows,
                             checker.repository_policies(read, repository), write)
    if not write:
        return changes, []
    return changes, checker.evaluate(
        repository, workflows, checker.repository_policies(read, repository))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", action="append", required=True,
                        help="Account or organization whose repositories are checked; repeatable")
    parser.add_argument("--repo", action="append", default=[],
                        help="Restrict the check to owner/name; repeatable")
    parser.add_argument("--apply", action="store_true",
                        help="Write the policies; without it only the plan is printed")
    arguments = parser.parse_args(argv)

    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        print("Applying Actions policies needs GH_TOKEN or GITHUB_TOKEN with repository "
              "administration access.", file=sys.stderr)
        return 2

    read = checker.make_reader(token)
    read_text = checker.make_text_reader(token)
    write = make_writer(token) if arguments.apply else None
    wanted = {name.lower() for name in arguments.repo}
    problems = []
    changed = 0
    try:
        selected = [(repository, branch)
                    for owner in arguments.owner
                    for repository, branch in checker.list_repositories(read, owner)
                    if not wanted or repository.lower() in wanted]
        if not selected:
            raise ValueError("no repository matched {}".format(", ".join(arguments.repo)))
        for repository, branch in selected:
            changes, findings = check_repository(repository, branch, read, read_text, write)
            for change in changes:
                print("{}: {}".format(repository, change))
            changed += len(changes)
            problems.extend(findings)
    except (checker.PolicyAccessError, checker.ReadError, ValueError) as error:
        print("Actions policy application could not run: {}".format(error), file=sys.stderr)
        return 2

    for problem in problems:
        print(problem)
    action = "Applied" if arguments.apply else "Planned"
    print("{} {} changes; {} findings.".format(action, changed, len(problems)))
    if not arguments.apply and changed:
        print("Run with --apply to create or update these policies.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
