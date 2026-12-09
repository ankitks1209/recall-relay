import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import relate
import recall_relay as relay


class TraceMilestone(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = str(Path(tmp.name) / "graph")
        self.db = relate.connect(self.store)
        self.addCleanup(self.db.close)
        self.db.autocommit = False
        relay.load_fixture(self.db, relay.FIXTURES)
        self.db.commit()
        [(self.source, self.change)] = relay.read_rows(
            relay.FIXTURES / "shipping-correction.csv", "shipment previous_lot lot")

    def test_one_shipping_row_changes_the_winner_and_survives_reopen(self):
        before, scores = relay.snapshot(self.db)
        self.assertEqual(scores, {("A", "B"): 4, ("A", "C"): 3, ("B", "C"): 3})
        relay.apply_correction(self.db, self.change, self.source)
        after, scores = relay.snapshot(self.db)
        self.assertEqual(scores, {("A", "B"): 3, ("A", "C"): 4, ("B", "C"): 4})
        changed = [(a, b) for a, b in zip(before, after, strict=True) if a != b]
        self.assertEqual(len(changed), 1)
        old, new = changed[0]
        self.assertEqual((old["shipment"], old["lots"], old["tickets"], old["source"]),
                         ("S04", ["SPICE-17", "PREMIX-4", "BLEND-8"], ["A", "B"], "shipping.csv:5"))
        self.assertEqual((new["shipment"], new["lots"], new["tickets"], new["source"]),
                         ("S04", ["SPICE-17", "BLEND-9"], ["C"], "shipping-correction.csv:2"))
        self.db.commit()
        with closing(relate.connect(self.store, read_only=True)) as reader:
            self.assertEqual(relay.snapshot(reader), (after, scores))

    def test_preview_rollback_restores_evidence(self):
        original = relay.snapshot(self.db)
        relay.apply_correction(self.db, self.change, self.source)
        self.assertNotEqual(relay.snapshot(self.db), original)
        self.db.rollback()
        self.assertEqual(relay.snapshot(self.db), original)

    def test_stale_correction_cannot_retarget_a_shipment(self):
        original = relay.snapshot(self.db)
        with self.assertRaisesRegex(ValueError, "does not match"):
            relay.apply_correction(self.db, {**self.change, "previous_lot": "BLEND-9"}, self.source)
        self.assertEqual(relay.snapshot(self.db), original)

    def test_duplicate_paths_and_already_known_shipments_add_no_gain(self):
        original = relay.snapshot(self.db)[1]
        self.db.execute("""
            MATCH (f:Lot {id:'SPICE-17'}), (p:Lot {id:'PREMIX-4'})
            CREATE (f)-[:INPUT {ticket:'A', answer:true, source:'duplicate'}]->(p)
        """)
        self.db.execute("""
            MATCH (f:Lot {id:'SPICE-17'})
            CREATE (f)-[:SHIPPED {source:'direct'}]->(:Shipment {id:'already-linked'})
        """)
        self.assertEqual(relay.snapshot(self.db)[1], original)


if __name__ == "__main__":
    unittest.main()
