import init, { RelateDb } from "./relate-1.2.0/relate.js";

let db;

function query(statement, params = {}) {
  const result = JSON.parse(db.execute(statement, JSON.stringify(params)));
  if (result.error) throw new Error(result.error);
  return result.rows;
}

function loadShippingGraph(records) {
  const rows = filename => Object.entries(records)
    .filter(([source]) => source.startsWith(filename + ":"))
    .map(([source, row]) => ({ ...row, source }));
  const steps = rows("production.csv");
  query("UNWIND $rows AS row CREATE (:Lot {id:row.lot, source:row.source, flagged:row.flagged = 'yes'})",
    { rows: rows("receiving.csv") });
  query("UNWIND $rows AS row CREATE (:Lot {id:row.output})", { rows: steps });
  const inputs = steps.flatMap(row => [true, false].map(answer => ({
    ticket: row.ticket, output: row.output, input: answer ? row.yes_input : row.no_input, answer
  })));
  query(`UNWIND $rows AS row MATCH (a:Lot {id:row.input}), (b:Lot {id:row.output})
         CREATE (a)-[:INPUT {ticket:row.ticket, answer:row.answer}]->(b)`, { rows: inputs });
  query(`UNWIND $rows AS row MATCH (b:Lot {id:row.lot})
         CREATE (b)-[:SHIPPED]->(:Shipment {id:row.shipment})`, { rows: rows("shipping.csv") });
}

function ticketRequests(tickets) {
  // An empty request measures what was already settled before retrieving a ticket.
  const requests = [{ pair: "baseline", first: "", second: "", firstYes: false, secondYes: false }];
  for (const [index, first] of tickets.entries()) {
    for (const second of tickets.slice(index + 1)) {
      for (const firstYes of [false, true]) {
        for (const secondYes of [false, true]) {
          requests.push({ pair: first + "+" + second, first, second, firstYes, secondYes });
        }
      }
    }
  }
  return requests;
}

const scoreQuery = `
UNWIND $requests AS req
MATCH p=(origin:Lot)-[:INPUT*0..6]->(batch:Lot)
MATCH (batch)-[:SHIPPED]->(s:Shipment)
WHERE origin.source IS NOT NULL AND all(r IN relationships(p) WHERE
    (r.ticket <> req.first OR r.answer = req.firstYes) AND
    (r.ticket <> req.second OR r.answer = req.secondYes))
WITH req.pair AS pair, req.firstYes AS a, req.secondYes AS b,
     s.id AS shipment, count(DISTINCT origin.flagged) AS statuses
WITH pair, a, b, count(shipment) AS lines,
     sum(CASE WHEN statuses = 1 THEN 1 ELSE 0 END) AS settled
RETURN pair, min(settled) AS minimum, min(lines) AS lines ORDER BY pair
`;

export async function scoreBatch(batch, records) {
  try {
    if (!db) {
      await init();
      db = new RelateDb();
      loadShippingGraph(records);
    }
    const changed = query(`
      MATCH (:Lot)-[old:SHIPPED]->(s:Shipment {id:'S04'}), (new:Lot {id:$batch})
      DELETE old CREATE (new)-[:SHIPPED]->(s) RETURN s.id AS line`, { batch });
    if (changed.length !== 1) throw new Error("Expected one shipping record for S04");
    const tickets = query("MATCH ()-[r:INPUT]->() RETURN DISTINCT r.ticket AS ticket ORDER BY ticket");
    const results = query(scoreQuery, { requests: ticketRequests(tickets.map(row => row.ticket)) });
    const baseline = results.find(row => row.pair === "baseline");
    if (!baseline) throw new Error("Missing baseline for this shipping graph");
    const scores = results.filter(row => row !== baseline)
      .map(row => ({ pair: row.pair, score: row.minimum - baseline.minimum }));
    const paths = query(`
      MATCH p=(origin:Lot)-[:INPUT*0..6]->(batch:Lot)
      MATCH (batch)-[:SHIPPED]->(:Shipment {id:'S04'})
      WHERE origin.source IS NOT NULL
      RETURN [n IN nodes(p) | n.id] AS lots, origin.flagged AS flagged ORDER BY lots`);
    if (!scores.length || !paths.length) throw new Error("Incomplete graph results");
    return { scores, unresolved: baseline.lines - baseline.minimum, lines: baseline.lines, paths };
  } catch (error) {
    db?.free();
    db = undefined;
    throw error;
  }
}
