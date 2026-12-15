import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent
AT = "2026-12-14T10:00:00Z"


class ReconcileTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.inventory = ROOT / "inventory.example.csv"
        self.agents = ROOT / "agents.example.csv"

    def call(self, *args, at=AT):
        return subprocess.run(
            [sys.executable, str(ROOT / "reconcile.py"), str(self.inventory), str(self.agents), "--as-of", at, *args],
            capture_output=True, text=True, timeout=10,
        )

    def replace(self, path, text):
        new = self.folder / path.name
        new.write_text(text, encoding="utf-8")
        return new

    def test_demo_flags_and_deterministic_order(self):
        p = self.call()
        self.assertEqual(p.returncode, 1, p.stderr)
        rows = json.loads(p.stdout)["rows"]
        self.assertEqual([r["device_id"] for r in rows], ["lab-017", "lab-031", "lab-042", "lab-059", "lab-099"])
        self.assertEqual([r["flags"] for r in rows], [
            ["stale_agent", "attribute_conflict"], ["missing_agent"], ["healthy"], ["healthy"], ["unregistered_agent"]
        ])
        self.assertEqual(rows[0]["differing_fields"], ["hostname", "os"])
        self.assertEqual(rows[2]["last_seen_utc"], "2026-12-14T06:00:00+00:00")

    def test_findings_disappear_with_clean_subset(self):
        self.inventory = self.replace(self.inventory, "device_id,hostname,os\nlab-042,laptop-42.example,Windows\n")
        self.agents = self.replace(self.agents, "device_id,hostname,os,last_seen\nlab-042,laptop-42.example,Windows,2026-12-14T06:00:00Z\n")
        p = self.call()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["flag_counts"]["healthy"], 1)

    def test_duplicate_id_never_silently_selected(self):
        raw = self.inventory.read_text()
        self.inventory = self.replace(self.inventory, raw + raw.splitlines()[1] + "\n")
        p = self.call()
        self.assertEqual(p.returncode, 2)
        self.assertIn("duplicate device_id", p.stderr)
        self.assertEqual(p.stdout, "")

    def test_future_sample_and_naive_cutoff_fail(self):
        for at, message in (("2026-12-13T10:00:00Z", "exceeds --as-of"), ("2026-12-14T10:00:00", "UTC offset")):
            with self.subTest(at=at):
                p = self.call(at=at)
                self.assertEqual(p.returncode, 2)
                self.assertIn(message, p.stderr)

    def test_invalid_csv_schema_and_threshold(self):
        p = self.call("--stale-days", "0")
        self.assertEqual(p.returncode, 2)
        self.agents = self.replace(self.agents, "device_id,hostname,os\nlab-001,x,Linux\n")
        p = self.call()
        self.assertEqual(p.returncode, 2)
        self.assertIn("expected columns", p.stderr)

    def test_exercise_stale_and_conflict_are_independent(self):
        original = self.inventory.read_text()
        self.inventory = self.replace(
            self.inventory, original.replace("kiosk-17.example,Linux", "kiosk-replacement.example,Windows")
        )
        for days, flags in (("7", ["stale_agent"]), ("14", ["healthy"])):
            p = self.call("--stale-days", days)
            self.assertEqual(p.returncode, 1)
            self.assertEqual(json.loads(p.stdout)["rows"][0]["flags"], flags)
