"""Build an offline explanation of the bundled shipping correction."""
import argparse
import csv
import json
from contextlib import closing
from html import escape
from itertools import product
from pathlib import Path
from string import Template
from tempfile import TemporaryDirectory

import relate

from recall_relay import FIXTURES, apply_correction, load_fixture, request_scenarios, read_correction, read_rows


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "outputs" / "shipment-comparison.html"
SHIPMENT_PATHS = """
MATCH p=(receipt:Lot)-[:INPUT*0..6]->(batch:Lot)
MATCH (batch)-[shipping:SHIPPED]->(s:Shipment)
WHERE receipt.source IS NOT NULL
RETURN s.id AS shipment, receipt.flagged AS flagged, receipt.source AS receipt, shipping.source AS source,
       [n IN nodes(p) | n.id] AS lots, [r IN relationships(p) | r.ticket] AS tickets,
       [r IN relationships(p) | r.answer] AS answers, [r IN relationships(p) | r.source] AS records
"""


def route_evidence(paths, tickets):
    """Resolve the graph to one actual receipt path per line for each complete answer set."""
    shipments = {p["shipment"] for p in paths}
    worlds = []
    for values in product((False, True), repeat=len(tickets)):
        answers = dict(zip(tickets, values))
        routes = {}
        for index, path in enumerate(paths):
            if all(answers[t] == a for t, a in zip(path["tickets"], path["answers"], strict=True)):
                line = path["shipment"]
                if line in routes:
                    raise ValueError(f"Ambiguous receipt path for {line} with answers {answers}")
                routes[line] = index
        if routes.keys() != shipments:
            raise ValueError(f"Incomplete receipt paths for answers {answers}")
        worlds.append({"answers": answers, "routes": routes})
    return {"paths": paths, "worlds": worlds}


def comparison(folder):
    source, change = read_correction(folder)
    shipment = change["shipment"]
    with closing(relate.connect()) as db:
        db.autocommit = False
        load_fixture(db, folder)
        db.commit()

        def capture():
            all_paths = db.execute(SHIPMENT_PATHS).fetchall()
            all_paths.sort(key=lambda p: (p["shipment"], not p["flagged"], p["lots"], p["tickets"], p["answers"]))
            paths = [p for p in all_paths if p["shipment"] == shipment]
            if not paths:
                raise ValueError(f"No receiving-to-shipping path for {shipment}")
            requests = request_scenarios(db, [p for p in all_paths if p["flagged"]], (1, 2))
            options = [r for r in requests if len(r["pair"]) == 2]
            singles = {r["pair"][0]: r for r in requests if len(r["pair"]) == 1}
            tickets = sorted({ticket for option in options for ticket in option["pair"]})
            batches = db.execute("""
                MATCH (b:Lot)-[:SHIPPED]->(s:Shipment)
                RETURN b.id AS batch, count(s) AS lines ORDER BY batch
            """).fetchall()
            return paths, options, batches, route_evidence(all_paths, tickets), singles

        before = capture()
        apply_correction(db, change, source)
        after = capture()
        db.rollback()
    return shipment, before, after


def route(path, shipment):
    nodes = [*path["lots"], shipment]
    sources = [path["receipt"], *path["records"], path["source"]]
    conditions = ["Received lot", *(
        f"Ticket {ticket} = {'yes' if answer else 'no'}"
        for ticket, answer in zip(path["tickets"], path["answers"])
    ), "Shipment"]
    return '<ol class="route">' + ''.join(
        f'<li><small>{escape(condition)}</small><b>{escape(node)}</b>'
        f'<code>{escape(source)}</code></li>'
        for condition, node, source in zip(conditions, nodes, sources, strict=True)
    ) + '</ol>'


def register_panel(state, shipment, previous=None):
    paths, options, _, _, _ = state
    scores = {entry["pair"]: entry["minimum"] for entry in options}
    routes = ''.join(route(p, shipment) for p in paths if p["flagged"])
    if not routes:
        routes = "<p>No flagged-lot route in the supplied register.</p>"
    highest = max(scores.values())
    if previous is None:
        cells = ''.join(
            f'<li><span>{escape(" + ".join(pair))}</span><strong>{score}</strong>'
            f'<small>{"Best pair" if score == highest else ""}</small></li>'
            for pair, score in scores.items()
        )
        score_view = f'<ul class="scores">{cells}</ul>'
    else:
        original = {entry["pair"]: entry["minimum"] for entry in previous}
        rows = ''.join(
            f'<tr><th scope="row">{escape(" + ".join(pair))}</th><td>{original[pair]}</td>'
            f'<td><strong>{score}</strong>{" · Best pair" if score == highest else ""}</td></tr>'
            for pair, score in scores.items()
        )
        score_view = ('<table class="comparison" aria-label="Guaranteed shipments by register">'
                      '<thead><tr><th scope="col">Pair</th><th scope="col">Original</th>'
                      f'<th scope="col">Corrected</th></tr></thead><tbody>{rows}</tbody></table>')
    return (f'<div class="potential-route"><h3>Possible flagged-lot route</h3>{routes}</div>'
            '<h3>Shipment lines guaranteed per ticket pair</h3>'
            f'{score_view}'
            '<p class="note">Across the drill, assuming both requested tickets give definitive answers.</p>')


def ticket_outcomes(paths):
    # The final production step has a single binary ticket in this fixture model.
    path = paths[0]
    if not path["tickets"]:
        status = "flagged" if path["flagged"] else "unflagged"
        return ("Direct shipment from a received lot",
                f'<p>{escape(path["shipment"])} shipped directly from {status} lot '
                f'<b>{escape(path["lots"][0])}</b>. The receiving and shipping rows establish '
                f'its origin: <code>{escape(path["receipt"])}</code> and '
                f'<code>{escape(path["source"])}</code>.</p>')
    tickets = {p["tickets"][-1] for p in paths}
    if len(tickets) != 1:
        raise ValueError("Expected one final production ticket for the corrected batch")
    ticket = tickets.pop()
    rows = []
    for answer in (True, False):
        matches = [p for p in paths if p["answers"][-1] == answer]
        if not matches:
            raise ValueError(f"Incomplete alternatives for ticket {ticket}")
        evidence = sorted({(p["lots"][-2], p["records"][-1]) for p in matches})
        flags = {p["flagged"] for p in matches}
        if flags == {True}:
            result = "The shipment is linked to the flagged lot in this drill."
        elif flags == {False}:
            result = "This answer rules out a flagged-lot connection in this drill."
        else:
            result = "An upstream ticket is still needed to determine the connection."
        items = ''.join(f'<p>Input lot <b>{escape(lot)}</b> · <code>{escape(source)}</code></p>'
                        for lot, source in evidence)
        label = "Yes" if answer else "No"
        rows.append(f'<details><summary>If {escape(ticket)} says {label.lower()}</summary>'
                    f'{items}<p>{result}</p></details>')
    return (f"What would ticket {escape(ticket)} establish?",
            f'<p>Explore the two possible answers for the corrected batch, '
            f'<b>{escape(path["lots"][-1])}</b>.</p><div class="answers">{"".join(rows)}</div>')


def render(folder=FIXTURES):
    shipment, before, after = comparison(folder)
    old, new = before[0][0], after[0][0]
    outcome_heading, outcomes = ticket_outcomes(after[0])
    production = list(read_rows(folder / "production.csv", "ticket output yes_input no_input"))
    briefs = ''.join(
        f'<tr><th scope="row">{escape(row["ticket"])}</th><td>{escape(row["output"])}</td>'
        f'<td>{escape(row["yes_input"])}</td><td>{escape(row["no_input"])}</td></tr>'
        for _, row in production
    )
    rounds = {name: {"options": state[1], "batches": state[2], "proof": state[3], "singles": state[4]}
              for name, state in (("before", before), ("after", after))}
    sources = dict(production)
    for filename, columns in (("receiving.csv", "lot flagged"), ("shipping.csv", "shipment lot"),
                              ("shipping-correction.csv", "shipment previous_lot lot")):
        sources.update(read_rows(folder / filename, columns))
    flagged_lots = [row["lot"] for row in sources.values() if row.get("flagged") == "yes"]
    flag_brief = "No received lot is flagged in this register."
    if flagged_lots:
        label = "lot" if len(flagged_lots) == 1 else "lots"
        flag_brief = f'You’re leading a mock recall for {label} <b>{escape(", ".join(flagged_lots))}</b>.'
    template = Template((ROOT / "shipment_view.html").read_text(encoding="utf-8"))
    return template.substitute(
        shipment=escape(shipment), old_lot=escape(old["lots"][-1]), new_lot=escape(new["lots"][-1]),
        old_row=escape(old["source"]), new_row=escape(new["source"]),
        original=register_panel(before, shipment), corrected=register_panel(after, shipment, previous=before[1]),
        outcome_heading=outcome_heading, outcomes=outcomes, briefs=briefs,
        flag_brief=flag_brief,
        live_experiment=(ROOT / "live_s04.html").read_text(encoding="utf-8")
        if folder.resolve() == FIXTURES.resolve() and shipment == "S04" else "",
        source_rows=json.dumps(sources, separators=(",", ":")).replace("<", r"\u003c"),
        drill_data=json.dumps(rounds, separators=(",", ":")).replace("<", r"\u003c"),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=FIXTURES, help="folder containing the four drill CSVs")
    parser.add_argument("--output", type=Path, help="destination for the standalone HTML")
    args = parser.parse_args()
    if args.output is None and args.fixtures.resolve() != FIXTURES.resolve():
        parser.error("choose --output for your custom drill")
    destination = args.output or OUTPUT
    if destination.suffix.lower() != ".html":
        parser.error("--output must name an HTML file")
    try:
        page = render(args.fixtures)
        destination.parent.mkdir(exist_ok=True, parents=True)
        with TemporaryDirectory(dir=destination.parent) as tmp:
            draft = Path(tmp) / "drill.html"
            draft.write_text(page, encoding="utf-8")
            draft.replace(destination)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(2, f"{error}\n")
    print(destination)
