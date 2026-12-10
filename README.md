# Recall Relay

A spice lot is flagged after seven shipments have left. Your quality team can recover two missing production tickets before either reply arrives. Which two let you determine the status of the most shipments, even if the answers are the least helpful ones you could get?

**[Play the spice drill](https://ankitks1209.github.io/recall-relay/outputs/shipment-comparison.html)** · [Watch the 61-second walkthrough](https://ankitks1209.github.io/recall-relay/#walkthrough) · [Explore both exercises](https://ankitks1209.github.io/recall-relay/)

Recall Relay is a tabletop exercise for food quality teams. A shipment is *settled* when the records either link it to the flagged lot or rule out that link. In product-tracing pilots, the Institute of Food Technologists found that gaps between incoming ingredients and finished products could widen an investigation. The drill gives trainees practice defending a decision with the underlying records. [IFT product-tracing pilot report, p. 100](https://www.fda.gov/files/food/published/PilotProjectsforImprovingProductTracing.pdf#page=100)

## Follow one shipment

1. In the original spice register, choose **A+B** and set both replies to **yes**. A identifies the ingredient in PREMIX-4. B identifies the premix used for BLEND-8. Open **What did the second ticket add?** to see which shipment decisions needed both records.
2. Select **S04** and expand **Inspect source rows**. Follow SPICE-17 through PREMIX-4 and BLEND-8 to the shipment. Use **Try a worst-case outcome** to see what the pair can guarantee across all definitive replies.
3. Choose **Apply correction and play again**. S04 now ships from BLEND-9. Compare the scores for the two registers. A+B falls from four guaranteed decisions to three. A+C and B+C now tie at four.

To play offline, clone the repository or extract its ZIP, then open [index.html](index.html) in a browser with JavaScript enabled. Both exercises and the [narrated video](outputs/recall-relay-demo.webm) are included. Python is needed to query the saved graph or build a new exercise.

## Change S04 in a live graph

Choose BLEND-8, BLEND-9 or the received lot SPICE-18. On the first run the browser loads the bundled Relate 1.2.0 WebAssembly engine. Each selection rewrites S04’s shipping edge in a tab-local graph, queries the possible receipt paths, and computes the minimum across each pair’s four replies. The empty request measures shipments already settled, which the display subtracts from each guarantee. Selecting SPICE-18 leaves six unresolved shipments and all three pairs guarantee three. [Run the live S04 experiment](https://ankitks1209.github.io/recall-relay/outputs/shipment-comparison.html#live-s04)

For local use, run `python3 -m http.server 8000 --bind 127.0.0.1` from the project root and open `http://127.0.0.1:8000/outputs/shipment-comparison.html#live-s04`. Both scripted drills also work by opening their files directly. The live experiment loads its engine over HTTP. The release includes the unmodified runtime from [@relate/relate-wasm 1.2.0](https://www.npmjs.com/package/@relate/relate-wasm/v/1.2.0) with its license and notices in `assets/relate-1.2.0/`.

## Run a different exercise

Open the [cocoa-packing drill](https://ankitks1209.github.io/recall-relay/outputs/cocoa-packing.html). Eight shipments left four batches. A quality lead can ask the group which two records to retrieve and whether the origin of every shipment must be known to settle its flagged-lot status. After playing, inspect P08 and explain why ticket D contributes zero to the guarantee.

To prepare a variation, copy the [cocoa-packing records](examples/cocoa-packing/) into a new folder. Edit the four CSVs and build a separate offline handout after the Python setup below.

~~~sh
cp -R examples/cocoa-packing my-case
.venv/bin/python shipment_view.py --fixtures my-case --output my-case/drill.html
~~~

For example, change the corrected batch in the P05 row to ROAST-1. Rebuild and play again. The correction now gives the A+B and A+C pairs equal guarantees. A malformed row reports its source where available. A failed build preserves the previous handout. Every production ticket in this exercise must list both possible inputs.

## Reproduce the result

Run these commands from the repository root or the extracted project directory. The commands below use a macOS or Linux shell and Python 3.10 or newer. The Python dependency is `relate-db==1.2.0`. The offline drill itself requires only a browser.

~~~sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python recall_relay.py
.venv/bin/python shipment_view.py
.venv/bin/python -m unittest -v
~~~

With Node.js 22.12 or newer installed, the test suite also compares the actual WebAssembly engine with the Python scorer for all three S04 choices and a second, modified register.

The first script imports the fictional [source records](fixtures/), previews the shipping correction, rolls it back and checks that the original result returns. It then applies the correction, commits it, closes the database, and verifies the result through a new read-only connection. To keep your own corrected store, pass `--store ./my-drill` with a new directory name. The second script rebuilds the standalone drill from a separate in-memory graph.

To check the guarantees independently of the page, compare every single ticket and pair against the saved Relate store. The command opens it read-only and reports an example reply that attains each minimum.

~~~sh
.venv/bin/python recall_relay.py --compare outputs/milestone-1
~~~

In this corrected register A and B each guarantee zero lines, together they guarantee three, and C alone guarantees four. Adding A or B to C can help for particular replies, but the guaranteed count stays at four.

The [bundled directory store](outputs/milestone-1/) already contains the corrected register. To inspect S04 directly, run this from the project root after installation.

~~~sh
.venv/bin/python - <<'PY'
from contextlib import closing
import relate

with closing(relate.connect("outputs/milestone-1", read_only=True)) as db:
    print(db.execute("""
        MATCH (lot:Lot)-[r:SHIPPED]->(:Shipment {id:'S04'})
        RETURN lot.id AS batch, r.source AS evidence
    """).fetchall())
PY
~~~

Expect batch `BLEND-9` and evidence `shipping-correction.csv:2`. Source row numbers throughout the drill include the header.

<details><summary>Answer key and how the guarantee works</summary>

| Shipping register | Lines depending on A and B | Lines depending on C | A+B | A+C | B+C |
|---|---:|---:|---:|---:|---:|
| Original | 4 | 3 | 4 | 3 | 3 |
| Corrected | 3 | 4 | 3 | 4 | 4 |

Each pair score is the minimum number of previously unresolved shipment lines settled across all answers that pair could return. For example, in the original register A+C can settle all seven if A says no. If A says yes, four lines still depend on B. The lower result gives A+C its guarantee of three. After the correction, S04 moves to the route controlled by C. Two pairs tie for first place.

</details>

## Where the graph does the work

The command-line demo uses a Relate directory so the corrected record can be inspected after the process exits. The HTML builder uses an in-memory graph so replaying the fictional cases is repeatable and the saved evidence stays available for comparison. Relate stores lots, conditional production links and shipping links, with CSV row references on the evidence. A variable-length Cypher query follows each possible receiving lot through production to a shipment. Python checks which paths are compatible with the recovered answers and scores each pair by its worst outcome. A shipment counts once even if several paths can reach it. The offline page includes those computed paths, possible answers and source rows. Judges can change a fixture and regenerate it. For example, in a separate copy, change the corrected lot for S04 to the received lot SPICE-18. Rebuild the page, apply the correction and inspect S04. Its receipt and shipping row establish its origin before either ticket arrives. Only the six remaining unresolved lines count toward the guarantee. The correction CSV takes exactly one data row.

## Scope and credits

This is a fictional training exercise. Every production step has one actual input, both candidate inputs are listed, and independent yes/no tickets have equal retrieval cost. You choose two tickets before either answer arrives, and both return a definitive answer. The engine covers two to six tickets. Missing records, incomplete provenance, and live recall decisions require a different evidence model. Practitioner usefulness remains unvalidated.

[Recall Drill](https://devpost.com/software/recall-drill-25dkbj) is related work on prioritizing missing evidence. Recall Relay explores the value of requesting two records together when neither resolves a shared route on its own.

The walkthrough uses ElevenLabs narration supplied by the project owner. The project uses [Relate by Neo4j](https://relatedb.ai/) via the pinned Python package. The fixtures are fictional and were created for this exercise. The spice-sample photograph on the landing page is an AI-generated illustration. The interface was reviewed using the published Impeccable design guidance. OpenAI Codex assisted with the concept, implementation, tests, walkthrough and submission materials. Scoring and shipment explanations use graph queries and deterministic calculations.
