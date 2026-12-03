"""Reject over-broad, duplicated or hand-written policies without network access."""

import contextlib
import io
import unittest
from pathlib import Path
from unittest import mock

from scripts import apply_actions_policies as applier


def policy(identifier, include, events, enforcement="active", source_type="Repository"):
    return {
        "id": identifier,
        "name": "policy {}".format(identifier),
        "enforcement": enforcement,
        "source_type": source_type,
        "conditions": {"workflow_path": {"include": include, "exclude": []}},
        "rules": [{"type": "restrict_action_events",
                   "parameters": {"allowed_events": list(events)}}],
    }


WORKFLOWS = {
    "auto-approve.yml": {"pull_request_target"},
    "ci.yml": {"pull_request", "push"},
}


class DesiredStateTests(unittest.TestCase):
    def test_every_pull_request_target_workflow_gets_its_own_exact_event_set(self):
        self.assertEqual(applier.desired_policies(WORKFLOWS),
                         {".github/workflows/auto-approve.yml": ["pull_request_target"]})

    def test_policy_body_is_active_and_narrow(self):
        body = applier.policy_body(".github/workflows/auto-merge.yml",
                                   ["check_run", "pull_request_target"])
        self.assertEqual(body["name"], "Event allowlist for auto-merge.yml")
        self.assertEqual(body["enforcement"], "active")
        self.assertEqual(body["conditions"]["workflow_path"]["include"],
                         [".github/workflows/auto-merge.yml"])
        self.assertEqual(body["rules"][0]["parameters"]["allowed_events"],
                         ["check_run", "pull_request_target"])


class ApplyTests(unittest.TestCase):
    def test_missing_policy_is_created(self):
        writes = []
        changes, findings = applier.apply_policies(
            "o/r", WORKFLOWS, [], lambda *arguments: writes.append(arguments))
        self.assertEqual(changes, ["create .github/workflows/auto-approve.yml"])
        self.assertEqual(findings, [])
        method, endpoint, _ = writes[0]
        self.assertEqual((method, endpoint), ("POST", "repos/o/r/actions/policies"))

    def test_matching_policy_is_left_alone(self):
        writes = []
        current = [policy(7, [".github/workflows/auto-approve.yml"], {"pull_request_target"})]
        changes, findings = applier.apply_policies(
            "o/r", WORKFLOWS, current, lambda *arguments: writes.append(arguments))
        self.assertEqual((changes, findings, writes), ([], [], []))

    def test_drifted_policy_is_updated_in_place(self):
        writes = []
        current = [policy(7, [".github/workflows/auto-approve.yml"],
                          {"pull_request_target", "workflow_dispatch"})]
        changes, findings = applier.apply_policies(
            "o/r", WORKFLOWS, current, lambda *arguments: writes.append(arguments))
        self.assertEqual(changes, ["update .github/workflows/auto-approve.yml (policy 7)"])
        self.assertEqual(findings, [])
        method, endpoint, body = writes[0]
        self.assertEqual((method, endpoint), ("PUT", "repos/o/r/actions/policies/7"))
        self.assertEqual(body["rules"][0]["parameters"]["allowed_events"],
                         ["pull_request_target"])

    def test_inactive_policy_is_reactivated(self):
        writes = []
        current = [policy(7, [".github/workflows/auto-approve.yml"],
                          {"pull_request_target"}, enforcement="disabled")]
        changes, _ = applier.apply_policies(
            "o/r", WORKFLOWS, current, lambda *arguments: writes.append(arguments))
        self.assertEqual(changes, ["update .github/workflows/auto-approve.yml (policy 7)"])

    def test_inherited_policy_is_reported_not_rewritten(self):
        writes = []
        current = [policy(7, [".github/workflows/auto-approve.yml"],
                          {"pull_request_target"}, source_type="Organization")]
        changes, findings = applier.apply_policies(
            "o/r", WORKFLOWS, current, lambda *arguments: writes.append(arguments))
        self.assertEqual(changes, ["create .github/workflows/auto-approve.yml"])
        self.assertIn("defined above the repository", findings[0])

    def test_stale_hand_written_policy_stops_the_run(self):
        writes = []
        current = [policy(9, [".github/workflows/ci.yml", ".github/workflows/old.yml"],
                          {"push"})]
        changes, findings = applier.apply_policies(
            "o/r", WORKFLOWS, current, lambda *arguments: writes.append(arguments))
        self.assertEqual(changes, ["create .github/workflows/auto-approve.yml"])
        self.assertIn("review and remove it by hand", findings[0])

    def test_duplicate_policies_are_not_guessed_apart(self):
        writes = []
        current = [policy(7, [".github/workflows/auto-approve.yml"], {"pull_request_target"}),
                   policy(8, [".github/workflows/auto-approve.yml"], {"pull_request_target"})]
        changes, findings = applier.apply_policies(
            "o/r", WORKFLOWS, current, lambda *arguments: writes.append(arguments))
        self.assertEqual((changes, writes), ([], []))
        self.assertIn("consolidate them by hand", findings[0])

    def test_plan_without_a_writer_changes_nothing(self):
        changes, findings = applier.apply_policies("o/r", WORKFLOWS, [])
        self.assertEqual(changes, ["create .github/workflows/auto-approve.yml"])
        self.assertEqual(findings, [])


class EntryPointTests(unittest.TestCase):
    def test_missing_token_fails_loudly(self):
        noise = io.StringIO()
        with mock.patch.dict({}, clear=True), contextlib.redirect_stderr(noise):
            self.assertEqual(applier.main(["--owner", "o"]), 2)
        self.assertIn("administration access", noise.getvalue())

    def test_writer_reports_refusal_without_the_token(self):
        class Response:
            def __init__(self):
                self.read = lambda size: b'{"id": 1}'

            def __enter__(self):
                return self

            def __exit__(self, *exception):
                return False

        with mock.patch.object(applier.urllib.request, "urlopen",
                               return_value=Response()) as opened:
            self.assertEqual(applier.make_writer("t")("POST", "repos/o/r/actions/policies",
                                                      {})["id"], 1)
            request = opened.call_args[0][0]
            self.assertEqual(request.get_method(), "POST")
            self.assertEqual(request.get_header("Authorization"), "Bearer t")

    def test_checker_module_is_resolved_beside_this_script(self):
        spec = applier.CHECKER
        self.assertEqual(Path(spec.origin).name, "check_actions_policies.py")
        self.assertIsNotNone(applier.checker.evaluate)


if __name__ == "__main__":
    unittest.main()
