// usage: node profiles/gen-presets.mjs "$PWD"   (in slicer/)
// Writes profiles/presets.txt from PRINTERS in web/slicer-settings.js (one source of truth).
import fs from 'node:fs';
const dir = process.argv[2];
const S = await import(dir + '/web/slicer-settings.js');
const out = ['# Presets shipped with the Mini-Slicer (type | Orca preset name), generated from web/slicer-settings.js (PRINTERS)'];
const seen = new Set();
const add = (t, n) => { if (!seen.has(n)) { seen.add(n); out.push(`${t.padEnd(8)} | ${n}`); } };
for (const P of Object.values(S.PRINTERS)) {
  add('machine', P.machine);
  for (const p of P.processes) add('process', p);
  for (const f of Object.values(P.filaments)) add('filament', f);
}
fs.writeFileSync(dir + '/profiles/presets.txt', out.join('\n') + '\n');
console.log(out.length - 1, 'presets');
