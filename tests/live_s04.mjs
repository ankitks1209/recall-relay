// Exercise the same pinned WASM module and query function that the browser loads.
import { readFile } from "node:fs/promises";
import { stdin } from "node:process";
import init from "../assets/relate-1.2.0/relate.js";
import { scoreBatch } from "../assets/live-s04.js";

const engine = new URL("../assets/relate-1.2.0/relate_bg.wasm", import.meta.url);
await init({ module_or_path: await readFile(engine) });
let input = "";
for await (const chunk of stdin) input += chunk;
const { records, batches } = JSON.parse(input);
const results = [];
for (const batch of batches) results.push(await scoreBatch(batch, records));
console.log(JSON.stringify(results));
