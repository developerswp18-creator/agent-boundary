// Generates src/lib/capabilities.generated.ts from docs/product/capability-status.json.
// The narrative site can therefore never claim more than the repository's recorded status.
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const src = resolve(here, "../../../docs/product/capability-status.json");
const out = resolve(here, "../src/lib/capabilities.generated.ts");
const data = JSON.parse(readFileSync(src, "utf8"));
const allowed = new Set(["planned", "in progress", "backend verified"]);
for (const m of data.modules) {
  if (!allowed.has(m.status)) throw new Error(`invalid status for module ${m.id}: ${m.status}`);
}
writeFileSync(
  out,
  `// GENERATED from docs/product/capability-status.json. Do not edit.\n` +
    `export const CAPABILITIES = ${JSON.stringify(data.modules, null, 2)} as const;\n` +
    `export const CAPABILITIES_UPDATED = ${JSON.stringify(data.updated)};\n`,
);
console.log(`generated ${data.modules.length} capabilities`);
