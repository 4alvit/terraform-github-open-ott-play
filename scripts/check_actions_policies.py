#!/usr/bin/env python3
"""Fail when repository Actions policies disagree with the workflow triggers.

The GitHub API cannot express these policies in Terraform, so this checker keeps
them honest: every workflow that declares ``pull_request_target`` must be covered
by an active Actions policy whose ``restrict_action_events`` rule allows every
event that workflow declares, and every policy path must still name a workflow
that triggers ``pull_request_target``. Only reads are performed.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import sys
import time
import urllib.error
import urllib.request

API_ROOT = "https://api.github.com"
API_VERSION = "2026-03-10"
WORKFLOW_DIR = ".github/workflows/"
MAX_BYTES = 262144
TIMEOUT = 30
ATTEMPTS = 3
RETRY_STATUSES = {429, 500, 502, 503, 504}
POLICY_RULE = "restrict_action_events"


class PolicyAccessError(RuntimeError):
    """The token cannot read Actions policies, so drift stays unknown."""


class ReadError(RuntimeError):
    """GitHub did not answer, so drift stays unknown."""


def _get(endpoint, accept, token, api_root=API_ROOT):
    request = urllib.request.Request(api_root + "/" + endpoint.lstrip("/"), headers={
        "Accept": accept,
        "Authorization": "Bearer " + token,
        "User-Agent": "actions-policy-drift-check",
        "X-GitHub-Api-Version": API_VERSION,
    })
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                raw = response.read(MAX_BYTES + 1)
            break
        except urllib.error.HTTPError as error:
            if error.code not in RETRY_STATUSES or attempt == ATTEMPTS:
                raise
        except urllib.error.URLError as error:
            if attempt == ATTEMPTS:
                raise ReadError("GitHub request failed for {}".format(endpoint)) from error
        time.sleep(attempt)
    if len(raw) > MAX_BYTES:
        raise ValueError("GitHub response for {} exceeds its bound".format(endpoint))
    return raw


def make_reader(token, api_root=API_ROOT):
    """Build a JSON reader that sends one authenticated, bounded GET per call."""

    def read(endpoint):
        return json.loads(_get(endpoint, "application/vnd.github+json", token, api_root))

    return read


def make_text_reader(token, api_root=API_ROOT):
    """Build a raw reader for workflow file bodies."""

    def read(endpoint):
        return _get(endpoint, "application/vnd.github.raw", token, api_root).decode("utf-8")

    return read


def read_optional(read, endpoint, missing_ok=True):
    """Return decoded JSON, or None when an optional endpoint does not exist."""
    try:
        return read(endpoint)
    except urllib.error.HTTPError as error:
        if missing_ok and error.code == 404:
            return None
        raise


def declared_events(text):
    """Read the event names a workflow declares under its top-level ``on`` key."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if not line or line[0].isspace() or line.startswith("#"):
            continue
        key, separator, rest = line.partition(":")
        if not separator or key.strip().strip("'\"") != "on":
            continue
        rest = rest.split("#", 1)[0].strip()
        if rest:
            return {part.strip().strip("'\"") for part in rest.strip("[]").split(",") if part.strip()}
        events = set()
        for follow in lines[index + 1:]:
            if not follow.strip() or follow.lstrip().startswith("#"):
                continue
            if not follow[0].isspace():
                break
            if len(follow) - len(follow.lstrip()) > 2:
                continue
            name = follow.strip().split(":", 1)[0].strip().strip("'\"")
            if name:
                events.add(name)
        return events
    return set()


def workflow_events(read, read_text, repository, branch):
    """Map each workflow filename to the events declared in its ``on`` block."""
    listing = read_optional(
        read, "repos/{}/contents/{}?ref={}".format(repository, WORKFLOW_DIR.rstrip("/"), branch))
    events = {}
    for entry in listing or []:
        name = entry.get("name", "")
        if entry.get("type") != "file" or not name.endswith((".yml", ".yaml")):
            continue
        path = WORKFLOW_DIR + name
        events[name] = declared_events(
            read_text("repos/{}/contents/{}?ref={}".format(repository, path, branch)))
    return events


def repository_policies(read, repository):
    """Read every Actions policy for a repository, with conditions and rules."""
    try:
        listing = read("repos/{}/actions/policies?has_parents=true&per_page=100".format(repository))
    except urllib.error.HTTPError as error:
        if error.code in (403, 404):
            raise PolicyAccessError(
                "Token cannot read Actions policies for {}; repository administration "
                "access is required".format(repository)) from error
        raise
    policies = []
    for policy in listing.get("policies") or []:
        if isinstance(policy.get("conditions"), dict) and "rules" in policy:
            policies.append(policy)
            continue
        policies.append(read("repos/{}/actions/policies/{}".format(repository, policy.get("id"))))
    return policies


def policy_paths(policy):
    """Return the workflow paths a policy covers."""
    conditions = policy.get("conditions") or {}
    include = (conditions.get("workflow_path") or {}).get("include") or []
    return [str(path).strip() for path in include]


def policy_allowed_events(policy):
    """Return the allowed trigger events, or None when no event rule restricts them."""
    allowed = None
    for rule in policy.get("rules") or []:
        if rule.get("type") != POLICY_RULE:
            continue
        parameters = rule.get("parameters") or {}
        allowed = (allowed or set()) | set(parameters.get("allowed_events") or [])
    return allowed


def evaluate(repository, workflows, policies):
    """Return the drift findings for one repository."""
    required = {
        WORKFLOW_DIR + name for name, events in workflows.items()
        if "pull_request_target" in events
    }
    problems = []
    for policy in policies:
        identifier = policy.get("id", policy.get("name", "unnamed"))
        if policy.get("enforcement") != "active":
            problems.append("{}: policy {} is not active".format(repository, identifier))
        for path in policy_paths(policy):
            matched = [name for name in workflows if fnmatch.fnmatchcase(WORKFLOW_DIR + name, path)]
            if not matched:
                problems.append(
                    "{}: policy {} covers {} but no workflow file matches".format(
                        repository, identifier, path))
            elif not any("pull_request_target" in workflows[name] for name in matched):
                problems.append(
                    "{}: policy {} covers {} which does not trigger "
                    "pull_request_target".format(repository, identifier, path))

    for path in sorted(required):
        name = path[len(WORKFLOW_DIR):]
        covering = [policy for policy in policies
                    if any(fnmatch.fnmatchcase(path, pattern) for pattern in policy_paths(policy))]
        if not covering:
            problems.append(
                "{}: {} triggers pull_request_target but no Actions policy covers "
                "it".format(repository, path))
            continue
        for policy in covering:
            identifier = policy.get("id", policy.get("name", "unnamed"))
            allowed = policy_allowed_events(policy)
            if allowed is None:
                problems.append(
                    "{}: policy {} covers {} without a {} rule".format(
                        repository, identifier, path, POLICY_RULE))
                continue
            missing = sorted(workflows[name] - allowed)
            if missing:
                problems.append(
                    "{}: policy {} for {} does not allow {}".format(
                        repository, identifier, path, ", ".join(missing)))
    return problems


def list_repositories(read, owner):
    """Return the owner's non-archived repositories as (name, default branch) pairs."""
    repositories = []
    page = 1
    while True:
        batch = read("users/{}/repos?per_page=100&page={}".format(owner, page))
        for repository in batch:
            if repository.get("archived") or repository.get("disabled"):
                continue
            repositories.append(
                (repository["full_name"], repository.get("default_branch") or "main"))
        if len(batch) < 100:
            return repositories
        page += 1


def check_owner(read, read_text, owner, selected=()):
    """Check the selected repositories of an owner and return the findings."""
    wanted = {name.lower() for name in selected}
    repositories = list_repositories(read, owner)
    if wanted:
        missing = wanted - {repository.lower() for repository, _ in repositories}
        if missing:
            raise ValueError("{} does not own {}".format(owner, ", ".join(sorted(missing))))
    problems = []
    checked = 0
    required_files = 0
    for repository, branch in repositories:
        if wanted and repository.lower() not in wanted:
            continue
        checked += 1
        workflows = workflow_events(read, read_text, repository, branch)
        required_files += sum(1 for events in workflows.values() if "pull_request_target" in events)
        problems.extend(evaluate(repository, workflows, repository_policies(read, repository)))
    return checked, required_files, problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", action="append", required=True,
                        help="Account or organization whose repositories are checked; repeatable")
    parser.add_argument("--repo", action="append", default=[],
                        help="Restrict the check to owner/name; repeatable")
    arguments = parser.parse_args(argv)

    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        print("Actions policy drift check needs GH_TOKEN or GITHUB_TOKEN with repository "
              "administration access.", file=sys.stderr)
        return 2

    read = make_reader(token)
    read_text = make_text_reader(token)
    problems = []
    checked = 0
    required_files = 0
    try:
        for owner in arguments.owner:
            owner_checked, owner_files, owner_problems = check_owner(
                read, read_text, owner, arguments.repo)
            checked += owner_checked
            required_files += owner_files
            problems.extend(owner_problems)
    except (PolicyAccessError, ReadError, ValueError) as error:
        print("Actions policy drift check could not run: {}".format(error), file=sys.stderr)
        return 2

    for problem in problems:
        print(problem)
    print("Checked {} repositories with {} pull_request_target workflows; {} findings.".format(
        checked, required_files, len(problems)))
    if problems:
        print("Update the Actions policy so it matches the workflow triggers.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
