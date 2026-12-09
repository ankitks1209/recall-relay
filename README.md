# Recall Relay

Seven shipments might contain a flagged spice lot. Your team can retrieve two missing production tickets. Which two guarantee the most answers about those shipments, even if the tickets come back with the least helpful combination of answers?

Recall Relay is for a quality lead running a tabletop exercise. In product-tracing pilots, the Institute of Food Technologists found that gaps in the records connecting incoming ingredients to finished products could widen an investigation. This drill lets a trainee practice explaining which shipments the available evidence can settle. [IFT product-tracing pilot report for FDA, p. 100](https://www.fda.gov/files/food/published/PilotProjectsforImprovingProductTracing.pdf#page=100)

## Play the drill

On GitHub, choose **Code → Download ZIP** and extract it, or clone the repository. Open **[index.html](index.html)** from the downloaded folder in your browser. The landing page introduces the exercise and links to both playable cases and the walkthrough. Choose **Play the spice drill** to begin. Both drills run offline with JavaScript enabled. You can also open the [spice drill](outputs/shipment-comparison.html) directly.

1. Read the shipping manifest to see which shipments left each batch. The highlighted line is the one affected by the correction. Read what each ticket can tell you. Choose two to request together.
2. Pick the answers you received, or choose **Try a worst-case outcome**. Compare the guaranteed count with the count settled by those answers. A shipment is **settled** when the evidence either links it to the flagged lot or rules that connection out.
3. Select a shipment number in the results to open its proof. You can also choose a shipment under **Inspect a shipment** and select **Prove it**. Expand **Inspect source rows** to see the records behind each possible origin.
4. Open **What did the second ticket add?** to compare the pair with each ticket alone, holding the replies fixed. In the original register, try A+B with both answers set to yes. Each answer alone leaves S01–S04 open. Together they establish the path from SPICE-17 through PREMIX-4 and BLEND-8 to those four shipments.
5. Select **Apply correction and play again**. One shipping row has changed. Choose a pair, then compare the original and corrected guarantees side by side.

The [61-second narrated walkthrough](outputs/recall-relay-demo.webm) uses captures of the working drill to show the two tickets together, S04’s evidence and the changed recommendation. It ends with output from querying the saved Relate graph. Play the drill first if you want to make your own choice.

## Run a different exercise

Open the [cocoa-packing drill](outputs/cocoa-packing.html). Eight shipments left four batches. A quality lead can ask the group which two records to retrieve and whether the origin of every shipment must be known to settle its flagged-lot status. After playing, inspect P08 and explain why ticket D contributes zero to the guarantee.

To prepare a variation, copy the [cocoa-packing records](examples/cocoa-packing/) into a new folder. Edit the four CSVs and build a separate offline handout after the Python setup below.

~~~sh
cp -R examples/cocoa-packing my-case
.venv/bin/python shipment_view.py --fixtures my-case --output my-case/drill.html
~~~

For example, change the corrected batch in the P05 row to ROAST-1. Rebuild and play again. The correction now gives the A+B and A+C pairs equal guarantees. A malformed row reports its source where available. A failed build preserves the previous handout. Every production ticket in this exercise must list both possible inputs.

## Reproduce the result

Run from the extracted project directory. The commands below use a macOS or Linux shell and Python 3.10 or newer. The pinned dependency is embedded Relate. The offline drill itself requires only a browser.

~~~sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python recall_relay.py
.venv/bin/python shipment_view.py
.venv/bin/python -m unittest -v
~~~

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
