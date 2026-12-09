import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from shipment_view import FIXTURES, comparison, render


class ShipmentViewTests(unittest.TestCase):
    def test_both_registers_and_the_two_ticket_answers_are_in_the_report(self):
        page = render()
        self.assertIn("Why did S04 change?", page)
        original = page.split('id="original-trace"', 1)[1].split("</section>", 1)[0]
        corrected = page.split('id="corrected-trace"', 1)[1].split("</section>", 1)[0]
        self.assertIn("PREMIX-4", original)
        self.assertIn("shipping.csv:5", original)
        self.assertIn("shipping-correction.csv:2", corrected)
        self.assertNotIn("PREMIX-4", corrected)
        self.assertEqual(original.count("Best pair"), 1)
        self.assertEqual(corrected.count("Best pair"), 2)
        yes, no = page.split("<details>")[1:]
        self.assertIn("SPICE-17", yes)
        self.assertIn("is linked", yes)
        self.assertIn("SPICE-18", no)
        self.assertIn("rules out", no)

    def test_comparison_uses_both_registers_when_shipment_evidence_changes(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "fixtures"
            shutil.copytree(FIXTURES, folder)
            shipping = folder / "shipping.csv"
            with shipping.open("a") as stream:
                stream.write("S08,BLEND-8\n")
            page = render(folder)
        table = page.split('<table class="comparison"', 1)[1].split("</table>", 1)[0]
        self.assertIn('A + B</th><td>5</td><td><strong>4</strong> · Best pair', table)
        self.assertIn('A + C</th><td>3</td><td><strong>4</strong> · Best pair', table)
        self.assertIn('B + C</th><td>3</td><td><strong>4</strong> · Best pair', table)

    def test_direct_receipt_is_inspectable_but_excluded_from_ticket_gain(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "fixtures"
            shutil.copytree(FIXTURES, folder)
            for lot, flagged in (("SPICE-17", True), ("SPICE-18", False)):
                with self.subTest(lot=lot):
                    (folder / "shipping-correction.csv").write_text(
                        f"shipment,previous_lot,lot\nS04,BLEND-8,{lot}\n")
                    page = render(folder)
                    self.assertIn("Direct shipment from a received lot", page)
                    self.assertIn(f"directly from {'flagged' if flagged else 'unflagged'} lot", page)
                    _, _, (_, options, _, proof, _) = comparison(folder)
                    for world in proof["worlds"]:
                        path = proof["paths"][world["routes"]["S04"]]
                        self.assertEqual((path["lots"], path["flagged"], path["source"]),
                                         ([lot], flagged, "shipping-correction.csv:2"))
                    for option in options:
                        for case in option["cases"]:
                            self.assertEqual(case["settled"] + len(case["unknown"]), 6)
                            for key in ("unknown", "linked", "ruled_out"):
                                self.assertNotIn("S04", case[key])

    def test_correction_file_reports_missing_or_extra_rows(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "fixtures"
            shutil.copytree(FIXTURES, folder)
            for count in (0, 2):
                with self.subTest(count=count):
                    (folder / "shipping-correction.csv").write_text(
                        "shipment,previous_lot,lot\n" + "S04,BLEND-8,BLEND-9\n" * count)
                    with self.assertRaisesRegex(ValueError, f"shipping-correction.csv: .*found {count}"):
                        render(folder)

    def test_custom_build_preserves_last_handout_on_bad_record(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "my-case"
            shutil.copytree(FIXTURES.parent / "examples" / "cocoa-packing", folder)
            correction = folder / "shipping-correction.csv"
            correction.write_text("shipment,previous_lot,lot\nP05,ROAST-2,ROAST-1\n")
            handout = folder / "drill.html"
            cmd = [sys.executable, str(FIXTURES.parent / "shipment_view.py"),
                   "--fixtures", str(folder), "--output", str(handout)]
            subprocess.run(cmd, check=True, capture_output=True)
            page = handout.read_text()
            table = page.split('<table class="comparison"', 1)[1].split("</table>", 1)[0]
            self.assertIn("A + B</th><td>5</td><td><strong>5</strong> · Best pair", table)
            self.assertIn("A + C</th><td>4</td><td><strong>5</strong> · Best pair", table)
            correction.write_text("shipment,previous_lot,lot\nP05,ROAST-2,MISSING\n")
            failure = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(failure.returncode, 0)
            self.assertIn("shipping-correction.csv:2", failure.stderr)
            self.assertEqual(handout.read_text(), page)

    def test_reversing_ticket_answers_changes_the_explanation(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "fixtures"
            shutil.copytree(FIXTURES, folder)
            production = folder / "production.csv"
            production.write_text(production.read_text().replace(
                "C,BLEND-9,SPICE-17,SPICE-18", "C,BLEND-9,SPICE-18,SPICE-17"))
            page = render(folder)
        yes, no = page.split("<details>")[1:]
        self.assertIn("SPICE-18", yes)
        self.assertIn("rules out", yes)
        self.assertIn("SPICE-17", no)
        self.assertIn("is linked", no)
