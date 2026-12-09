"""Check the published drill against forward lot tracing directly from the CSVs."""
import csv
import json
import random
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from html.parser import HTMLParser
from itertools import combinations, product

import relate
from recall_relay import TRACE, load_fixture, request_scenarios
from shipment_view import FIXTURES, OUTPUT, render


class DrillData(HTMLParser):
    def __init__(self):
        super().__init__()
        self.reading = False
        self.payload = ""

    def handle_starttag(self, tag, attrs):
        self.reading = tag == "script" and dict(attrs).get("id") == "rounds"

    def handle_endtag(self, tag):
        if tag == "script":
            self.reading = False

    def handle_data(self, data):
        if self.reading:
            self.payload += data


def csv_rows(name, folder=FIXTURES):
    with (folder / name).open(newline="", encoding="utf-8") as src:
        return list(csv.DictReader(src))


def expected_statuses(receipts, production, shipping, known):
    # Work forward through the production register. A missing answer admits both
    # inputs. Each line is settled only if every reachable receipt has one status.
    lots = {r["lot"]: {r["flagged"] == "yes"} for r in receipts}
    for row in production:
        yes, no = lots[row["yes_input"]], lots[row["no_input"]]
        ticket = row["ticket"]
        if ticket in known:
            lots[row["output"]] = yes if known[ticket] else no
        else:
            lots[row["output"]] = yes | no
    return {line: lots[batch] for line, batch in shipping.items()}


class PlayableDrill(unittest.TestCase):
    def test_generated_single_and_pair_scores_against_forward_tracing(self):
        rng = random.Random(203)
        for index in range(20):
            # Cover the supported sizes, flagged and clear receipts, shared ancestors,
            # direct shipments and pairs of answers that select the same input.
            tickets = [f"T{i}" for i in range(2 + index % 5)]
            receipts = [{"lot": "red", "flagged": "yes"}, {"lot": "blue", "flagged": "no"}]
            lots = ["red", "blue"]
            production = []
            for ticket in tickets:
                batch = f"lot-{ticket}"
                production.append({"ticket": ticket, "output": batch,
                                   "yes_input": rng.choice(lots), "no_input": rng.choice(lots)})
                lots.append(batch)
            shipping = {f"S{i}": rng.choice(lots) for i in range(10)}
            files = {"receiving": receipts, "production": production,
                     "shipping": [{"shipment": s, "lot": lot} for s, lot in shipping.items()]}
            with self.subTest(case=index), TemporaryDirectory() as tmp, closing(relate.connect()) as db:
                for name, rows in files.items():
                    with (Path(tmp) / f"{name}.csv").open("w", newline="") as stream:
                        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                        writer.writeheader()
                        writer.writerows(rows)
                load_fixture(db, Path(tmp))
                options = request_scenarios(db, db.execute(TRACE).fetchall(), (1, 2))
                scores = {r["pair"]: r["minimum"] for r in options}
                initial = expected_statuses(receipts, production, shipping, {})
                expected = {}
                for pair in [(t,) for t in tickets] + list(combinations(tickets, 2)):
                    settled = []
                    for answers in product((False, True), repeat=len(pair)):
                        known = dict(zip(pair, answers))
                        observed = expected_statuses(receipts, production, shipping, known)
                        settled.append(sum(len(initial[s]) == 2 and len(observed[s]) == 1
                                           for s in shipping))
                    expected[pair] = min(settled)
                self.assertEqual(scores, expected)

    def test_spice_outcomes_match_independent_csv_trace(self):
        self.check_published_outcomes(FIXTURES, OUTPUT, expected_count=36)

    def test_cocoa_outcomes_match_independent_csv_trace(self):
        folder = FIXTURES.parent / "examples" / "cocoa-packing"
        self.check_published_outcomes(folder, OUTPUT.with_name("cocoa-packing.html"), expected_count=64)

    def check_published_outcomes(self, folder, output, expected_count):
        page = render(folder)
        self.assertEqual(output.read_text(encoding="utf-8"), page)
        parsed = DrillData()
        parsed.feed(page)
        rounds = json.loads(parsed.payload)
        receipts = csv_rows("receiving.csv", folder)
        production = csv_rows("production.csv", folder)
        shipping = {r["shipment"]: r["lot"] for r in csv_rows("shipping.csv", folder)}
        [correction] = csv_rows("shipping-correction.csv", folder)
        tickets = sorted(r["ticket"] for r in production)
        self.assertEqual(set(rounds), {"before", "after"})
        checked = 0
        for register in ("before", "after"):
            if register == "after":
                self.assertEqual(shipping[correction["shipment"]], correction["previous_lot"])
                shipping[correction["shipment"]] = correction["lot"]
            initial = expected_statuses(receipts, production, shipping, {})
            options = rounds[register]["options"]
            self.assertEqual([tuple(o["pair"]) for o in options], list(combinations(tickets, 2)))
            singles = rounds[register]["singles"]
            self.assertEqual({ticket: row["pair"] for ticket, row in singles.items()},
                             {ticket: [ticket] for ticket in tickets})
            for option in [*options, *singles.values()]:
                counts = []
                self.assertCountEqual([tuple(c["answers"]) for c in option["cases"]],
                                      list(product((False, True), repeat=len(option["pair"]))))
                for case in option["cases"]:
                    with self.subTest(register=register, pair=option["pair"], answers=case["answers"]):
                        known = dict(zip(option["pair"], case["answers"], strict=True))
                        statuses = expected_statuses(receipts, production, shipping, known)
                        for key, possible in (("linked", {True}), ("ruled_out", {False}),
                                              ("unknown", {True, False})):
                            expected = [s for s in shipping if len(initial[s]) > 1 and statuses[s] == possible]
                            self.assertCountEqual(case[key], expected)
                        settled = sum(len(initial[s]) > 1 and len(statuses[s]) == 1 for s in shipping)
                        self.assertEqual(case["settled"], settled)
                        counts.append(settled)
                        checked += 1
                self.assertEqual(option["minimum"], min(counts))
        self.assertEqual(checked, expected_count)

    def test_every_proof_path_and_cited_row_matches_the_csvs(self):
        parsed = DrillData()
        parsed.feed(render())
        receipts = {r["lot"]: (n, r) for n, r in enumerate(csv_rows("receiving.csv"), 2)}
        steps = {r["output"]: (n, r) for n, r in enumerate(csv_rows("production.csv"), 2)}
        shipping = {r["shipment"]: (f"shipping.csv:{n}", r["lot"])
                    for n, r in enumerate(csv_rows("shipping.csv"), 2)}
        [correction] = csv_rows("shipping-correction.csv")
        tickets = sorted(r["ticket"] for _, r in steps.values())
        proofs = 0
        for register, data in json.loads(parsed.payload).items():
            if register == "after":
                shipping[correction["shipment"]] = ("shipping-correction.csv:2", correction["lot"])
            book = data["proof"]
            self.assertCountEqual([tuple(w["answers"][t] for t in tickets) for w in book["worlds"]],
                                  list(product((False, True), repeat=len(tickets))))
            for w in book["worlds"]:
                self.assertEqual(set(w["routes"]), set(shipping))
                for line, (source, batch) in shipping.items():
                    path = book["paths"][w["routes"][line]]
                    with self.subTest(register=register, answers=w["answers"], line=line):
                        lots, edge_tickets, edge_answers, records = [batch], [], [], []
                        while lots[-1] in steps:
                            n, row = steps[lots[-1]]
                            answer = w["answers"][row["ticket"]]
                            lots.append(row["yes_input"] if answer else row["no_input"])
                            edge_tickets.append(row["ticket"])
                            edge_answers.append(answer)
                            records.append(f"production.csv:{n}")
                        n, receipt = receipts[lots[-1]]
                        self.assertEqual(path, {
                            "shipment": line, "source": source, "receipt": f"receiving.csv:{n}",
                            "flagged": receipt["flagged"] == "yes", "lots": lots[::-1],
                            "tickets": edge_tickets[::-1], "answers": edge_answers[::-1],
                            "records": records[::-1],
                        })
            for option in data["options"]:
                for case in option["cases"]:
                    recovered = dict(zip(option["pair"], case["answers"], strict=True))
                    compatible = [w for w in book["worlds"] if recovered.items() <= w["answers"].items()]
                    self.assertEqual(len(compatible), 2 ** (len(tickets) - len(recovered)))
                    for status, expected in (("unknown", {True, False}), ("linked", {True}),
                                             ("ruled_out", {False})):
                        for line in case[status]:
                            self.assertEqual({book["paths"][w["routes"][line]]["flagged"]
                                              for w in compatible}, expected)
                            proofs += 1
        self.assertEqual(proofs, 168)
