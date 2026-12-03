"""Exercise the policy applier without touching GitHub."""

import contextlib
import io
import json
import unittest
from unittest import mock

from scripts import apply_actions_policies as applier

WORKFLOWS = {
    "auto-approve.yml": {"pull_request_target"},
    "auto-merge.yml": {"pull_request_target", "workflow_run"},
    "ci.yml": {"pull_request", "push"},
}


def policy(identifier, name, events, enforcement="active", source_type="Repository"):
    return {
        "id": identifier,
        "name": name,
        "enforcement": enforcement,
        "source_type": source_type,
        "rules": [{"type": "restrict_action_events",
                   "parameters": {"allowed_events": list(events)}}],
    }


class PolicyBodyTests(unittest.TestCase):
    def test_only_pull_request_target_workflows_get_a_policy(self):
        self.assertEqual(applier.desired_policies(WORKFLOWS), {
            ".github/workflows/auto-approve.yml": ["pull_request_target"],
            ".github/workflows/auto-merge.yml": ["pull_request_target", "workflow_run"],
        })

    def test_body_is_active_and_narrow(self):
        body = applier.policy_body(".github/workflows/auto-merge.yml", ["pull_request_target"])
        self.assertEqual(body["name"], "Event allowlist for auto-merge.yml")
        self.assertEqual(body["enforcement"], "active")
        self.assertEqual(body["conditions"]["workflow_path"]["include"],
                         [".github/workflows/auto-merge.yml"])
        self.assertEqual(body["rules"][0]["parameters"]["allowed_events"],
                         ["pull_request_target"])


class ApplyTests(unittest.TestCase):
    def apply(self, policies, write=True):
        writes = []
        changes = applier.apply_policies(
            "o/r", WORKFLOWS, policies,
            (lambda *arguments: writes.append(arguments)) if write else None)
        return changes, writes

    def test_missing_policy_is_created(self):
        changes, writes = self.apply([])
        self.assertEqual(changes, ["create .github/workflows/auto-approve.yml",
                                   "create .github/workflows/auto-merge.yml"])
        self.assertEqual([(method, endpoint) for method, endpoint, _ in writes],
                         [("POST", "repos/o/r/actions/policies")] * 2)

    def test_plan_writes_nothing(self):
        self.assertEqual(self.apply([], write=False)[1], [])

    def test_matching_policy_is_left_alone(self):
        current = [policy(7, "Event allowlist for auto-approve.yml", {"pull_request_target"}),
                   policy(8, "Event allowlist for auto-merge.yml",
                          {"pull_request_target", "workflow_run"})]
        self.assertEqual(self.apply(current), ([], []))

    def test_drifted_or_inactive_policy_is_updated_in_place(self):
        for enforcement in ("active", "disabled"):
            with self.subTest(enforcement=enforcement):
                changes, writes = self.apply([
                    policy(7, "Event allowlist for auto-approve.yml",
                           {"pull_request_target", "push"}, enforcement),
                    policy(8, "Event allowlist for auto-merge.yml",
                           {"pull_request_target", "workflow_run"})])
                self.assertEqual(changes,
                                 ["update .github/workflows/auto-approve.yml (policy 7)"])
                method, endpoint, body = writes[0]
                self.assertEqual((method, endpoint), ("PUT", "repos/o/r/actions/policies/7"))
                self.assertEqual(body["rules"][0]["parameters"]["allowed_events"],
                                 ["pull_request_target"])

    def test_policies_it_did_not_create_are_never_rewritten(self):
        current = [policy(9, "Team allowlist", {"pull_request_target"},
                          source_type="Organization"),
                   policy(10, "Hand-written", {"pull_request_target"})]
        changes, writes = self.apply(current)
        self.assertEqual(len(changes), 2)
        self.assertEqual({method for method, _, _ in writes}, {"POST"})


class EntryPointTests(unittest.TestCase):
    def test_missing_token_fails_loudly(self):
        noise = io.StringIO()
        with mock.patch.dict({}, clear=True), contextlib.redirect_stderr(noise):
            self.assertEqual(applier.main(["--owner", "o"]), 2)
        self.assertIn("administration access", noise.getvalue())

    def test_writer_sends_an_authenticated_json_request(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *exception):
                return False

            def read(self, size):
                return b"{}"

        with mock.patch.object(applier.urllib.request, "urlopen",
                               return_value=Response()) as opened:
            applier.make_writer("t")("POST", "repos/o/r/actions/policies", {"name": "p"})
            request = opened.call_args[0][0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "Bearer t")
        self.assertEqual(json.loads(request.data), {"name": "p"})


if __name__ == "__main__":
    unittest.main()
