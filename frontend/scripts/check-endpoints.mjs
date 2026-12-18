/* global console, process */
// Fails when a method + path used by src/lib/api/*.ts is not in openapi.json.
// Reads these call forms: call("get", "/x"), api.get/post("/x"), request("/x", { method: "..." }), postForm("/x").
// Template literals are compared with every ${...} and {param} replaced by {}. Prints one line per call found.
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const apiDir = join(root, "src", "lib", "api");
const norm = (path) => path.replace(/\$\{[^}]*\}|\{[^}]*\}/g, "{}").replace(/\?.*$/, "");

const schema = JSON.parse(readFileSync(join(root, "openapi.json"), "utf8"));
const known = new Set();
for (const [path, item] of Object.entries(schema.paths)) {
  for (const method of Object.keys(item)) {
    if (["get", "post", "put", "patch", "delete"].includes(method)) known.add(`${method.toUpperCase()} ${norm(path)}`);
  }
}

const files = readdirSync(apiDir).filter((name) => name.endsWith(".ts") && !name.endsWith(".d.ts") && name !== "typed.ts");
const patterns = [
  { re: /\bcall\(\s*["'](get|post|put|patch|delete)["']\s*,\s*["'`]([^"'`]+)["'`]/g, method: (m) => m[1], path: (m) => m[2] },
  { re: /\bapi\.(get|post)\s*(?:<[^(]*?>)?\(\s*["'`]([^"'`]+)["'`]/g, method: (m) => m[1], path: (m) => m[2] },
  { re: /\brequest\s*(?:<[^(]*?>)?\(\s*["'`]([^"'`]+)["'`]\s*,\s*\{[^}]*?method:\s*["'](GET|POST|PUT|PATCH|DELETE)["']/g, method: (m) => m[2], path: (m) => m[1] },
  { re: /\bpostForm\s*(?:<[^(]*?>)?\(\s*["'`]([^"'`]+)["'`]/g, method: () => "post", path: (m) => m[1] },
];

let calls = 0;
const failures = [];
const used = new Set();
for (const file of files) {
  const text = readFileSync(join(apiDir, file), "utf8");
  for (const { re, method, path } of patterns) {
    for (const match of text.matchAll(re)) {
      calls += 1;
      const key = `${method(match).toUpperCase()} ${norm(path(match))}`;
      used.add(key);
      if (!known.has(key)) failures.push(`${file}: ${key} is not in openapi.json`);
    }
  }
}

console.log(`${calls} calls in ${files.length} files checked against ${known.size} operations in openapi.json`);
const unused = [...known].filter((key) => !used.has(key));
if (unused.length) console.log(`info: no typed caller for ${unused.join(", ")}`);
if (calls === 0) failures.push("no calls found: the script's patterns no longer match the code");
if (failures.length) {
  for (const line of failures) console.error(`FAIL ${line}`);
  process.exit(1);
}
console.log("OK");
