"""Run a closed, fictional two-ticket recall exercise in embedded Relate."""
import argparse
import csv
from contextlib import closing
from itertools import chain, combinations, product
from pathlib import Path
from tempfile import TemporaryDirectory

import relate


FIXTURES = Path(__file__).with_name("fixtures")
MAX_TICKETS = 6
TRACE = """
MATCH p=(start:Lot {flagged:true})-[:INPUT*0..6]->(batch:Lot)
MATCH (batch)-[d:SHIPPED]->(s:Shipment)
RETURN s.id AS shipment, start.source AS receipt, d.source AS source,
       [n IN nodes(p) | n.id] AS lots,
       [r IN relationships(p) | r.ticket] AS tickets,
       [r IN relationships(p) | r.answer] AS answers,
       [r IN relationships(p) | r.source] AS records
"""


def read_rows(path, columns):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != columns.split():
            raise ValueError(f"{path.name}: expected columns {columns}")
        for row in reader:
            source = f"{path.name}:{reader.line_num}"
            if None in row or any(not value or not value.strip() for value in row.values()):
                raise ValueError(f"{source}: expected a value in every column")
            yield source, row


def read_correction(folder):
    path = folder / "shipping-correction.csv"
    rows = list(read_rows(path, "shipment previous_lot lot"))
    if len(rows) != 1:
        raise ValueError(f"{path.name}: expected exactly one correction, found {len(rows)}")
    return rows[0]


def load_fixture(db, folder):
    lots, tickets, shipments = set(), set(), set()
    for source, row in read_rows(folder / "receiving.csv", "lot flagged"):
        if row["lot"] in lots or row["flagged"] not in {"yes", "no"}:
            raise ValueError(f"{source}: duplicate lot or invalid flag")
        lots.add(row["lot"])
        db.execute("CREATE (:Lot {id:$lot, flagged:$flagged, source:$source})",
                   {"lot": row["lot"], "flagged": row["flagged"] == "yes", "source": source})

    for source, row in read_rows(folder / "production.csv", "ticket output yes_input no_input"):
        if row["output"] in lots or row["ticket"] in tickets:
            raise ValueError(f"{source}: duplicate output lot or ticket")
        if not {row["yes_input"], row["no_input"]} <= lots:
            raise ValueError(f"{source}: both inputs must reference earlier lots")
        lots.add(row["output"])
        tickets.add(row["ticket"])
        if len(tickets) > MAX_TICKETS:
            raise ValueError(f"{source}: drill supports up to {MAX_TICKETS} binary tickets")
        db.execute("CREATE (:Lot {id:$output})", {"output": row["output"]})
        for answer, key in ((True, "yes_input"), (False, "no_input")):
            db.execute("""
                MATCH (i:Lot {id:$input}), (o:Lot {id:$output})
                CREATE (i)-[:INPUT {ticket:$ticket, answer:$answer, source:$source}]->(o)
            """, {"input": row[key], "output": row["output"], "ticket": row["ticket"],
                  "answer": answer, "source": source})

    for source, row in read_rows(folder / "shipping.csv", "shipment lot"):
        if row["shipment"] in shipments or row["lot"] not in lots:
            raise ValueError(f"{source}: duplicate shipment or unknown lot")
        shipments.add(row["shipment"])
        db.execute("""
            MATCH (b:Lot {id:$lot})
            CREATE (b)-[:SHIPPED {source:$source}]->(:Shipment {id:$shipment})
        """, {**row, "source": source})
    if len(tickets) < 2 or not shipments:
        raise ValueError("The drill needs at least two tickets and one shipment")


def apply_correction(db, row, source):
    changed = db.execute("""
        MATCH (old:Lot {id:$previous_lot})-[d:SHIPPED]->(s:Shipment {id:$shipment}),
              (new:Lot {id:$lot})
        DELETE d
        CREATE (new)-[:SHIPPED {source:$source}]->(s)
        RETURN s.id AS shipment
    """, {**row, "source": source}).fetchall()
    if len(changed) != 1:
        raise ValueError(f"{source}: correction does not match a current shipment and known lots")


def request_scenarios(db, paths, sizes):
    tickets = sorted(row["ticket"] for row in db.execute(
        "MATCH ()-[r:INPUT]->() RETURN DISTINCT r.ticket AS ticket").fetchall())
    if not 2 <= len(tickets) <= MAX_TICKETS:
        raise ValueError(f"The drill requires between 2 and {MAX_TICKETS} binary tickets")
    worlds = []
    for values in product((False, True), repeat=len(tickets)):
        answers = dict(zip(tickets, values))
        linked = {p["shipment"] for p in paths
                  if all(answers[t] == a for t, a in zip(p["tickets"], p["answers"]))}
        worlds.append((answers, linked))

    all_linked = [linked for _, linked in worlds]
    uncertain = set.union(*all_linked) - set.intersection(*all_linked)
    scenarios = []
    requests = chain.from_iterable(combinations(tickets, size) for size in sizes)
    for request in requests:
        groups = {}
        for answers, linked in worlds:
            observed = tuple(answers[t] for t in request)
            groups.setdefault(observed, []).append(linked)

        cases = []
        for observed, group in groups.items():
            always_linked = uncertain & set.intersection(*group)
            ruled_out = uncertain - set.union(*group)
            cases.append({
                "answers": observed,
                "linked": sorted(always_linked),
                "ruled_out": sorted(ruled_out),
                "unknown": sorted(uncertain - always_linked - ruled_out),
                "settled": len(always_linked) + len(ruled_out),
            })
        scenarios.append({"pair": request, "cases": cases,
                          "minimum": min(case["settled"] for case in cases)})
    return scenarios


def pair_scenarios(db, paths):
    return request_scenarios(db, paths, (2,))


def score_pairs(db, paths):
    return {entry["pair"]: entry["minimum"] for entry in pair_scenarios(db, paths)}


def snapshot(db):
    paths = db.execute(TRACE).fetchall()
    # Storage traversal order may change on reopen. Compare the actual evidence.
    paths.sort(key=lambda p: (p["shipment"], p["lots"], p["tickets"], p["answers"]))
    return paths, score_pairs(db, paths)


def show(title, state, shipment):
    paths, scores = state
    print(f"\n{title}")
    for pair, score in scores.items():
        print(f"  {'+'.join(pair)}  {score} guaranteed")
    best = max(scores.values())
    print("  Best:", ", ".join("+".join(p) for p, n in scores.items() if n == best))
    for p in paths:
        if p["shipment"] == shipment:
            print("  Trace:", " -> ".join([*p["lots"], shipment]))
            print("  Receipt:", p["receipt"])
            for ticket, answer, record in zip(p["tickets"], p["answers"], p["records"]):
                print(f"  Ticket {ticket} must be {'yes' if answer else 'no'} ({record})")
            print("  Shipping evidence:", p["source"])


def run_demo(store):
    source, change = read_correction(FIXTURES)
    store.mkdir(exist_ok=False)
    with closing(relate.connect(str(store))) as db:
        db.autocommit = False
        load_fixture(db, FIXTURES)
        db.commit()
        original = snapshot(db)
        show("Original shipping register", original, change["shipment"])
        apply_correction(db, change, source)
        preview = snapshot(db)
        db.rollback()
        if snapshot(db) != original:
            raise RuntimeError("Rollback did not restore the original trace and scores")
        print("\nPreview rolled back. Original trace and scores restored.")
        apply_correction(db, change, source)
        db.commit()
    with closing(relate.connect(str(store), read_only=True)) as reopened:
        confirmed = snapshot(reopened)
        if confirmed != preview:
            raise RuntimeError("Reopened trace and scores differ from the correction preview")
        show("Confirmed correction, reopened from disk", confirmed, change["shipment"])


def compare_store(store):
    with closing(relate.connect(str(store), read_only=True)) as db:
        paths = db.execute(TRACE).fetchall()
        print("Request | Guaranteed shipment lines | One worst-case reply")
        for option in request_scenarios(db, paths, (1, 2)):
            request, minimum = option["pair"], option["minimum"]
            worst = next(case for case in option["cases"] if case["settled"] == minimum)
            reply = ", ".join(f"{t}={'yes' if answer else 'no'}"
                              for t, answer in zip(request, worst["answers"], strict=True))
            print(f"{' + '.join(request)} | {minimum} | {reply}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--compare", type=Path, metavar="STORE", help="compare one- and two-ticket guarantees in a saved drill")
    mode.add_argument("--store", type=Path, help="keep the corrected graph in a new directory")
    args = parser.parse_args()
    print("Fictional drill. Scores assume each requested ticket returns a definitive answer.")
    if args.compare:
        if not args.compare.is_dir():
            parser.error("--compare requires an existing Recall Relay store directory")
        try:
            compare_store(args.compare)
        except (relate.Error, ValueError) as error:
            parser.error(f"Could not compare the saved drill: {error}")
    elif args.store:
        if args.store.exists():
            parser.error("--store must be a new directory")
        run_demo(args.store)
    else:
        with TemporaryDirectory() as tmp:
            run_demo(Path(tmp) / "graph")
