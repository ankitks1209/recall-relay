"""Compare the shipped browser engine with the native scorer for each S04 edit."""
import json
from contextlib import closing
from html.parser import HTMLParser
from pathlib import Path
from shutil import which
import subprocess
import unittest

import relate
from recall_relay import FIXTURES, apply_correction, load_fixture, snapshot


class SourceRecords(HTMLParser):
    def handle_starttag(self, tag, attrs):
        self.in_records = tag == "script" and dict(attrs).get("id") == "source-rows"

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_records = False

    def handle_data(self, data):
        if getattr(self, "in_records", False):
            self.records = json.loads(data)


@unittest.skipUnless(which("node"), "Install Node.js 22.12+ to run the browser-engine comparison")
class LiveS04(unittest.TestCase):
    def test_wasm_matches_native_for_each_edit_and_replay(self):
        page = SourceRecords()
        page.feed((FIXTURES.parent / "outputs/shipment-comparison.html").read_text())
        batches = ["BLEND-8", "BLEND-9", "SPICE-18", "BLEND-8"]
        # Perturb another shipment as well: the same S04 choices must now give different scores.
        for move_s01 in (False, True):
            with self.subTest(move_s01=move_s01), closing(relate.connect()) as db:
                records = {k: dict(v) for k, v in page.records.items()}
                load_fixture(db, FIXTURES)
                if move_s01:
                    records["shipping.csv:2"]["lot"] = "BLEND-9"
                    apply_correction(db, {"shipment": "S01", "previous_lot": "BLEND-8",
                                          "lot": "BLEND-9"}, "test edit")
                proc = subprocess.run(
                    ["node", str(Path(__file__).with_name("live_s04.mjs"))],
                    input=json.dumps({"records": records, "batches": batches}),
                    text=True, capture_output=True, timeout=30,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                previous = "BLEND-8"
                for batch, result in zip(batches, json.loads(proc.stdout), strict=True):
                    apply_correction(db, {"shipment": "S04", "previous_lot": previous,
                                          "lot": batch}, "live edit")
                    previous = batch
                    _, scores = snapshot(db)
                    self.assertEqual({row["pair"]: row["score"] for row in result["scores"]},
                                     {"+".join(pair): n for pair, n in scores.items()})
                    self.assertEqual(result["unresolved"], 6 if batch == "SPICE-18" else 7)
                    self.assertEqual(result["lines"], 7)
                    self.assertEqual({p["lots"][-1] for p in result["paths"]}, {batch})
                    if batch == "SPICE-18":
                        self.assertEqual(result["paths"], [{"lots": ["SPICE-18"], "flagged": False}])
