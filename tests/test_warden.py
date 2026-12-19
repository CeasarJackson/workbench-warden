#!/usr/bin/env python3
"""
===============================================================================
Project : Workbench Warden (OpenClaw Challenge Round 2)
Author  : Dr. Ceasar Jackson Jr.
File    : tests/test_warden.py

Purpose
-------
End-to-end tests of the warden CLI in demo mode. Each test builds a fresh demo
machine in a temporary directory and drives the CLI as the agent would, so the
safety properties the write-up claims are checked, not just asserted:
nothing is applied without approval, approvals cannot be replayed onto a
different target, nothing outside the allowed root is touched, and DRY_RUN
changes nothing.

Usage
-----
    python3 -m unittest discover -s tests -v

Exit Codes
----------
0   All tests passed.
1   One or more tests failed.
===============================================================================
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WARDEN = Path(__file__).resolve().parent.parent / "skills" / "workbench-warden" / "bin" / "warden.py"


class WardenDemoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.state = root / "state"
        self.demo = root / "demo"
        self.env = {**os.environ, "WARDEN_MODE": "demo", "NO_COLOR": "1",
                    "WARDEN_STATE_DIR": str(self.state),
                    "WARDEN_DEMO_ROOT": str(self.demo)}
        self.env.pop("DRY_RUN", None)
        self.run_ok("demo-setup")
        self.run_ok("check", "all")
        self.run_ok("propose")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args, **extra_env):
        return subprocess.run([sys.executable, str(WARDEN), *args],
                              env={**self.env, **extra_env},
                              capture_output=True, text=True)

    def run_ok(self, *args, **extra_env):
        res = self.run_cli(*args, **extra_env)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res

    def fixes(self):
        return json.loads((self.state / "proposals.json").read_text())["fixes"]

    def audit_events(self):
        return [json.loads(x)["event"] for x in
                (self.state / "audit.log").read_text().splitlines()]

    def test_checks_find_expected_issues(self):
        findings = json.loads((self.state / "findings.json").read_text())["findings"]
        by_check = {}
        for f in findings:
            by_check[f["check"]] = by_check.get(f["check"], 0) + 1
        self.assertEqual(by_check, {"health": 4, "conda": 2, "kernels": 2, "repo": 5})
        self.assertEqual(len(self.fixes()), 9)  # health findings are advice only

    def test_apply_without_approval_is_refused(self):
        target = Path(self.fixes()[0]["action"]["path"])
        res = self.run_cli("apply", "F1")
        self.assertEqual(res.returncode, 1)
        self.assertTrue(target.exists())
        self.assertIn("apply_refused", self.audit_events())

    def test_approved_fix_removes_target(self):
        target = Path(self.fixes()[0]["action"]["path"])
        self.run_ok("approve", "F1", "--note", "Apply F1")
        self.run_ok("apply", "F1")
        self.assertFalse(target.exists())

    def test_dry_run_changes_nothing(self):
        target = Path(self.fixes()[0]["action"]["path"])
        self.run_ok("approve", "F1", "--note", "Apply F1")
        self.run_ok("apply", "F1", DRY_RUN="1")
        self.assertTrue(target.exists())

    def test_unknown_id_and_empty_note_rejected(self):
        self.assertEqual(self.run_cli("approve", "F99", "--note", "x").returncode, 1)
        self.assertEqual(self.run_cli("approve", "F1", "--note", "  ").returncode, 1)

    def test_approval_does_not_carry_over_after_renumbering(self):
        self.run_ok("approve", "F1", "--note", "Apply F1")
        self.run_ok("apply", "F1")
        self.run_ok("check", "all")
        self.run_ok("propose")  # F1 now names a different target
        second = Path(self.fixes()[0]["action"]["path"])
        self.assertEqual(self.run_cli("apply", "F1").returncode, 1)
        self.assertTrue(second.exists())

    def test_target_outside_allowed_root_is_refused(self):
        outside = Path(self.tmp.name) / "precious.txt"
        outside.write_text("keep me")
        props = json.loads((self.state / "proposals.json").read_text())
        props["fixes"][0]["action"]["path"] = str(outside)  # tampered proposal
        (self.state / "proposals.json").write_text(json.dumps(props))
        self.run_ok("approve", "F1", "--note", "Apply F1")
        self.assertEqual(self.run_cli("apply", "F1").returncode, 1)
        self.assertTrue(outside.exists())

    def test_contradictory_approvals(self):
        for note in ("Do not apply F3", "Apply F4", "Apply F3 and F4", "All"):
            with self.subTest(note=note):
                self.assertEqual(self.run_cli("approve", "F3", "--note", note).returncode, 1)
                self.assertEqual(self.run_cli("apply", "F3").returncode, 1)

    def test_legacy_note_cannot_authorize_apply(self):
        target = Path(self.fixes()[2]["action"]["path"])
        record = {"fix_id": "F3", "path": str(target), "note": "Do not apply F3"}
        (self.state / "approvals.jsonl").write_text(json.dumps(record) + "\n")
        self.assertEqual(self.run_cli("apply", "F3").returncode, 1)
        self.assertTrue(target.exists())
        self.assertIn("apply_refused", self.audit_events())

    def last_event(self):
        return json.loads((self.state / "audit.log").read_text().splitlines()[-1])

    def test_refused_approvals_are_audited(self):
        for fix_id, note, reason in (("F3", "apply F3", "note_not_exact"),
                                     ("F99", "Apply F99", "unknown_fix_id")):
            with self.subTest(note=note):
                self.assertEqual(self.run_cli("approve", fix_id, "--note", note).returncode, 1)
                event = self.last_event()
                self.assertEqual((event["event"], event["fix_id"], event["reason"]),
                                 ("approve_refused", fix_id, reason))
        self.assertFalse((self.state / "approvals.jsonl").exists())
        self.assertIn("refused or blocked: 2", self.run_ok("report").stdout)

    def test_approval_is_single_use(self):
        target = Path(self.fixes()[2]["action"]["path"])
        self.run_ok("approve", "F3", "--note", "Apply F3")
        self.run_ok("apply", "F3", DRY_RUN="1")  # a dry run must not use it up
        self.run_ok("apply", "F3")
        self.run_ok("demo-setup")  # the same id and path come back
        self.assertTrue(target.exists())
        self.assertEqual(self.run_cli("apply", "F3").returncode, 1)
        self.assertTrue(target.exists())
        self.assertEqual(self.last_event()["reason"], "approval_already_used")
        self.run_ok("approve", "F3", "--note", "Apply F3")
        self.run_ok("apply", "F3")
        self.assertFalse(target.exists())

    def test_wrong_wording_is_named_in_the_error(self):
        target = self.fixes()[2]["action"]["path"]
        record = {"fix_id": "F3", "path": target, "note": "go ahead"}
        (self.state / "approvals.jsonl").write_text(json.dumps(record) + "\n")
        res = self.run_cli("apply", "F3")
        self.assertEqual(res.returncode, 1)
        self.assertIn("approval note must be exactly 'Apply F3'", res.stdout + res.stderr)
        self.assertNotIn("no approval record", res.stdout + res.stderr)

    def test_verify_and_report(self):
        self.run_ok("approve", "F3", "--note", "Apply F3")
        self.run_ok("apply", "F3")
        self.assertIn("resolved:", self.run_ok("verify").stdout)
        self.run_ok("log-event", "sandbox_denied", "--detail", "network blocked")
        report = self.run_ok("report").stdout
        self.assertIn("Fixes applied with approval: 1", report)
        self.assertIn("network blocked", report)


class WardenRealModeTest(unittest.TestCase):
    """Real mode against stand-in scripts that mimic the real ones' output."""

    FAKES = {
        "workstation_health_check.sh": 'echo "[t] WARN: Disk 90% full"; echo "[t] OK: FileVault on"',
        "conda_env_cleanup.sh": 'echo "[t] INFO: CMD: conda remove -n x pkg" >&2; echo "DRY=$DRY_RUN CONFIRM=${CONFIRM_REMOVE:-0}" > "$OUT/conda.ran"',
        "prune_jupyter_kernels.sh": 'echo "[t] WARN: DEAD: old -> /nope/python"; echo "args=$*" > "$OUT/kernels.ran"',
        "cleanup_repo.sh": 'echo "[t] OK: nothing to do"',
    }

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        scripts = root / "scripts"
        scripts.mkdir()
        for name, body in self.FAKES.items():
            (scripts / name).write_text("#!/bin/bash\n" + body + "\n")
        self.out = root
        self.env = {**os.environ, "WARDEN_MODE": "real", "NO_COLOR": "1",
                    "WARDEN_STATE_DIR": str(root / "state"),
                    "WARDEN_SCRIPTS_DIR": str(scripts), "WARDEN_BASH": "bash",
                    "OUT": str(root)}
        self.env.pop("DRY_RUN", None)

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args):
        return subprocess.run([sys.executable, str(WARDEN), *args], env=self.env,
                              capture_output=True, text=True)

    def test_real_mode_proposes_one_fix_per_script_with_a_plan(self):
        self.assertEqual(self.cli("check", "all").returncode, 0)
        self.assertEqual(self.cli("propose").returncode, 0)
        fixes = json.loads((self.out / "state" / "proposals.json").read_text())["fixes"]
        self.assertEqual([f["check"] for f in fixes], ["conda", "kernels"])
        # Approve and run kernels only; conda must not run.
        kid = fixes[1]["id"]
        self.assertEqual(self.cli("apply", kid).returncode, 1)
        self.cli("approve", kid, "--note", f"Apply {kid}")
        self.assertEqual(self.cli("apply", kid).returncode, 0)
        self.assertIn("--remove", (self.out / "kernels.ran").read_text())
        self.assertEqual(self.cli("apply", kid).returncode, 1)  # single use
        self.assertFalse((self.out / "conda.ran").exists() and
                         "DRY=0" in (self.out / "conda.ran").read_text())


if __name__ == "__main__":
    unittest.main()
