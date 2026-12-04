// Run the Khronos glTF-Validator on one GLB and print a compact JSON summary (one line).
// Usage: node pipeline/scripts/gltf_validate.mjs model.glb
// Output: {ok, validator, errors, warnings, infos, unsupported_extensions, messages: [{code, severity, message, pointer}]}
// Exit code: 0 no errors, 1 errors, 2 file unreadable.
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const validator = require('gltf-validator');
const SEVERITY = ['error', 'warning', 'info', 'hint'];

const path = process.argv[2];
let bytes;
try {
  bytes = new Uint8Array(readFileSync(path));
} catch (e) {
  console.log(JSON.stringify({ ok: false, error: `cannot read ${path}: ${e.message}` }));
  process.exit(2);
}
const report = await validator.validateBytes(bytes, { uri: path, maxIssues: 200, writeTimestamp: false });
const issues = report.issues;
const messages = issues.messages
  .filter((m) => m.severity <= 1)
  .slice(0, 30)
  .map((m) => ({ code: m.code, severity: SEVERITY[m.severity], message: m.message, pointer: m.pointer }));
const unsupported = issues.messages.filter((m) => m.code === 'UNSUPPORTED_EXTENSION').map((m) => m.message);
console.log(JSON.stringify({
  ok: issues.numErrors === 0,
  validator: report.validatorVersion,
  errors: issues.numErrors,
  warnings: issues.numWarnings,
  infos: issues.numInfos,
  unsupported_extensions: unsupported,
  messages,
}));
process.exit(issues.numErrors === 0 ? 0 : 1);
