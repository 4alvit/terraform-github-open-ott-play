"""Reject Actions policy drift without touching the network."""

import importlib.util
import os
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "check_actions_policies",
    Path(__file__).resolve().parents[1] / "scripts" / "check_actions_policies.py")
checker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checker)


class FakeGitHub:
    """Serve canned endpoint responses and remember what was requested."""

    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def __call__(self, endpoint):
        self.calls.append(endpoint)
        if endpoint not in self.responses:
            raise KeyError(endpoint)
        return self.responses[endpoint]


class FakeResponse:
    """Minimal urlopen context manager returning a fixed body."""

    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *exception):
        return False

    def read(self, size):
        return self.payload


def policy(identifier, include, events, enforcement="active"):
    return {
        "id": identifier,
        "name": "policy {}".format(identifier),
        "enforcement": enforcement,
        "conditions": {"workflow_path": {"include": include, "exclude": []}},
        "rules": [{"type": "restrict_action_events",
                   "parameters": {"allowed_events": list(events)}}],
    }


class DeclaredEventsTests(unittest.TestCase):
    def test_parses_mapping_list_and_scalar_forms(self):
        mapping = "name: ci\non:\n  pull_request_target:\n    types: [opened]\n  schedule:\n    - cron: '0 0 * * *'\njobs: {}\n"
        self.assertEqual(checker.declared_events(mapping), {"pull_request_target", "schedule"})
        self.assertEqual(checker.declared_events("'on': [push, pull_request_target]\n"),
                         {"push", "pull_request_target"})
        self.assertEqual(checker.declared_events('on: pull_request_target\n'),
                         {"pull_request_target"})
        self.assertEqual(checker.declared_events('"on":\n  push: {}\n'), {"push"})

    def test_ignores_nested_keys_and_files_without_triggers(self):
        nested = "on:\n  pull_request_target:\n    branches: [main]\njobs: {}\n"
        self.assertEqual(checker.declared_events(nested), {"pull_request_target"})
        self.assertEqual(checker.declared_events("name: only\njobs: {}\n"), set())
        self.assertEqual(checker.declared_events("# on: push\nname: x\n"), set())


class EvaluateTests(unittest.TestCase):
    def setUp(self):
        self.workflows = {
            "auto-approve.yml": {"pull_request_target", "workflow_dispatch"},
            "ci.yml": {"pull_request"},
        }

    def test_matching_policy_has_no_findings(self):
        covered = [policy(7, [".github/workflows/auto-approve.yml"],
                          {"pull_request_target", "workflow_dispatch", "push"})]
        self.assertEqual(checker.evaluate("o/r", self.workflows, covered), [])

    def test_uncovered_trigger_is_reported(self):
        findings = checker.evaluate("o/r", self.workflows, [])
        self.assertEqual(findings, [
            "o/r: .github/workflows/auto-approve.yml triggers pull_request_target "
            "but no Actions policy covers it"])

    def test_missing_allowed_event_is_reported(self):
        covered = [policy(7, [".github/workflows/auto-approve.yml"], {"pull_request_target"})]
        findings = checker.evaluate("o/r", self.workflows, covered)
        self.assertIn("does not allow workflow_dispatch", findings[0])

    def test_inactive_policy_is_reported(self):
        covered = [policy(7, [".github/workflows/auto-approve.yml"],
                          {"pull_request_target", "workflow_dispatch"}, enforcement="disabled")]
        self.assertIn("o/r: policy 7 is not active",
                      checker.evaluate("o/r", self.workflows, covered))

    def test_stale_and_unrelated_paths_are_reported(self):
        stale = [policy(7, [".github/workflows/removed.yml"], {"pull_request_target"})]
        self.assertIn("covers .github/workflows/removed.yml but no workflow file matches",
                      " ".join(checker.evaluate("o/r", self.workflows, stale)))
        unrelated = [policy(8, [".github/workflows/ci.yml"], {"pull_request"})]
        self.assertIn("which does not trigger pull_request_target",
                      " ".join(checker.evaluate("o/r", self.workflows, unrelated)))

    def test_policy_without_event_rule_is_reported(self):
        inert = policy(9, [".github/workflows/auto-approve.yml"], set())
        inert["rules"] = []
        self.assertIn("without a restrict_action_events rule",
                      " ".join(checker.evaluate("o/r", self.workflows, [inert])))

    def test_wildcard_path_covers_workflow(self):
        covered = [policy(7, [".github/workflows/*.yml"],
                          {"pull_request_target", "workflow_dispatch"})]
        self.assertEqual(checker.evaluate("o/r", self.workflows, covered), [])


class RepositoryAccessTests(unittest.TestCase):
    def test_policy_details_are_fetched_when_the_listing_is_trimmed(self):
        read = FakeGitHub({
            "repos/o/r/actions/policies?has_parents=true&per_page=100":
                {"total_count": 1, "policies": [{"id": 5, "name": "p"}]},
            "repos/o/r/actions/policies/5": policy(5, [".github/workflows/a.yml"], {"push"}),
        })
        self.assertEqual(checker.repository_policies(read, "o/r")[0]["id"], 5)

    def test_missing_administration_access_is_not_reported_as_clean(self):
        def deny(endpoint):
            raise urllib.error.HTTPError(endpoint, 403, "Forbidden", {}, None)
        with self.assertRaisesRegex(checker.PolicyAccessError, "administration access"):
            checker.repository_policies(deny, "o/r")

    def test_check_owner_skips_archived_repositories(self):
        read = FakeGitHub({
            "users/o/repos?per_page=100&page=1": [
                {"full_name": "o/live", "default_branch": "main"},
                {"full_name": "o/old", "default_branch": "main", "archived": True},
            ],
            "repos/o/live/contents/.github/workflows?ref=main": [
                {"name": "auto-approve.yml", "type": "file"}],
            "repos/o/live/actions/policies?has_parents=true&per_page=100":
                {"total_count": 0, "policies": []},
        })
        read_text = FakeGitHub({
            "repos/o/live/contents/.github/workflows/auto-approve.yml?ref=main":
                "on:\n  pull_request_target:\n    types: [opened]\n",
        })
        checked, required, problems = checker.check_owner(read, read_text, "o")
        self.assertEqual((checked, required), (1, 1))
        self.assertEqual(len(problems), 1)
        self.assertNotIn("repos/o/old", " ".join(read.calls))

    def test_empty_workflow_directory_is_not_an_error(self):
        def read(endpoint):
            raise urllib.error.HTTPError(endpoint, 404, "Not Found", {}, None)
        self.assertEqual(checker.workflow_events(read, None, "o/r", "main"), {})


class EntryPointTests(unittest.TestCase):
    def test_missing_token_fails_loudly(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(checker.main(["--owner", "o"]), 2)

    def test_unreachable_github_is_not_reported_as_clean(self):
        with patch.dict(os.environ, {"GH_TOKEN": "t"}), \
                patch.object(checker.urllib.request, "urlopen",
                             side_effect=urllib.error.URLError("timeout")), \
                patch.object(checker.time, "sleep"):
            self.assertEqual(checker.main(["--owner", "o"]), 2)

    def test_transient_failure_is_retried(self):
        responses = iter([urllib.error.URLError("timeout"), FakeResponse(b"{}")])

        def open_once(request, timeout):
            value = next(responses)
            if isinstance(value, Exception):
                raise value
            return value

        with patch.object(checker.urllib.request, "urlopen", side_effect=open_once), \
                patch.object(checker.time, "sleep"):
            self.assertEqual(checker.make_reader("t")("users/o/repos"), {})


if __name__ == "__main__":
    unittest.main()
