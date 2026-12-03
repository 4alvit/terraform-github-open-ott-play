#!/usr/bin/env python3
"""Create or update the repository Actions policies that the workflows require.

GitHub blocks ``pull_request_target`` in public repositories unless an applicable
Actions event policy allows it, and the API has no Terraform resource for those
policies. This tool derives the required policy set from the workflow ``on``
blocks -- the same source ``check_actions_policies.py`` verifies -- and creates or
updates one active policy per ``pull_request_target`` workflow whose allowed
events are exactly the events that workflow declares.

The tool only creates and updates policies. It never deletes one, and it stops on
a policy it did not create instead of guessing. Without ``--apply`` it prints the
plan and writes nothing.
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
API_VERSION = checker.API_VERSION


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
                "X-GitHub-Api-Version": API_VERSION,
            })
        try:
            with urllib.request.urlopen(request, timeout=checker.TIMEOUT) as response:
                raw = response.read(checker.MAX_BYTES + 1)
        except urllib.error.HTTPError as error:
            raise checker.PolicyAccessError(
                "GitHub rejected {} {}: {} {}".format(method, endpoint, error.code,
                                                     error.read()[:200].decode("utf-8", "replace"))) from error
        except urllib.error.URLError as error:
            raise checker.ReadError(
                "GitHub request failed for {}".format(endpoint)) from error
        if len(raw) > checker.MAX_BYTES:
            raise ValueError("GitHub response for {} exceeds its bound".format(endpoint))
        return json.loads(raw) if raw else {}

    return write


def desired_policies(workflows):
    """Return the workflow path to declared events for every pull_request_target workflow."""
    return {checker.WORKFLOW_DIR + name: sorted(events)
            for name, events in workflows.items() if "pull_request_target" in events}


def policy_body(path, events):
    """Build the active policy body that allows exactly the events a workflow declares."""
    return {
        "name": POLICY_PREFIX + path.rsplit("/", 1)[-1],
        "enforcement": "active",
        "conditions": {"workflow_path": {"include": [path], "exclude": []}},
        "rules": [{"type": checker.POLICY_RULE,
                   "parameters": {"allowed_events": list(events)}}],
    }


def is_current(policy, path, events):
    """Report whether a policy already allows exactly the events a workflow declares."""
    return (policy.get("enforcement") == "active"
            and checker.policy_paths(policy) == [path]
            and checker.policy_allowed_events(policy) == set(events))


def apply_policies(repository, workflows, policies, write=None):
    """Return the changes and the findings for one repository, writing when asked."""
    changes = []
    findings = []
    desired = desired_policies(workflows)
    existing = {}
    for policy in policies:
        identifier = policy.get("id", "unknown")
        paths = checker.policy_paths(policy)
        if policy.get("source_type") != "Repository":
            if set(paths) & set(desired):
                findings.append(
                    "{}: policy {} is defined above the repository; change it where it "
                    "is declared".format(repository, identifier))
            continue
        if len(paths) == 1 and paths[0] in desired:
            existing.setdefault(paths[0], []).append(policy)
            continue
        findings.append(
            "{}: policy {} covers {}; review and remove it by hand".format(
                repository, identifier, ", ".join(paths) or "every workflow"))

    for path, events in sorted(desired.items()):
        body = policy_body(path, events)
        candidates = existing.get(path) or []
        if len(candidates) > 1:
            findings.append("{}: {} policies cover {}; consolidate them by hand".format(
                repository, len(candidates), path))
            continue
        if candidates and is_current(candidates[0], path, events):
            continue
        if candidates:
            identifier = candidates[0].get("id")
            if write:
                write("PUT", "repos/{}/actions/policies/{}".format(repository, identifier), body)
            changes.append("update {} (policy {})".format(path, identifier))
        else:
            if write:
                write("POST", "repos/{}/actions/policies".format(repository), body)
            changes.append("create {}".format(path))
    return changes, findings


def check_repository(repository, branch, read, read_text, write=None):
    """Compare one repository with its workflow triggers and return its outcome."""
    workflows = checker.workflow_events(read, read_text, repository, branch)
    policies = checker.repository_policies(read, repository)
    changes, findings = apply_policies(repository, workflows, policies, write)
    if write:
        findings = findings + checker.evaluate(
            repository, workflows, checker.repository_policies(read, repository))
    return changes, findings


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
        for owner in arguments.owner:
            repositories = checker.list_repositories(read, owner)
            missing = wanted - {repository.lower() for repository, _ in repositories}
            if wanted and missing:
                raise ValueError("{} does not own {}".format(owner, ", ".join(sorted(missing))))
            for repository, branch in repositories:
                if wanted and repository.lower() not in wanted:
                    continue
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
