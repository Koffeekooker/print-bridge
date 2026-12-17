// Checks profileBed() of slicer-settings.js (what the app shows as bed temperature) against
// the G-code the slicer writes, for every printer and filament, and that a bed temperature
// typed in on the phone reaches the G-code (M140/M190).
//   node check-bed.mjs [DIR with minislicer.js + profiles.json, default ../build/web]
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const dir = path.resolve(process.argv[2] || path.join(here, '../build/web'));
// slicer-settings.js loads profiles.json with fetch(): serve it from the folder
globalThis.fetch = async url => ({ json: async () => JSON.parse(fs.readFileSync(fileURLToPath(url), 'utf8')) });
const S = await import(pathToFileURL(path.join(dir, 'slicer-settings.js')).href);
const { default: createMiniSlicer } = await import(pathToFileURL(path.join(dir, 'minislicer.js')).href);
const pack = JSON.parse(fs.readFileSync(path.join(dir, 'profiles.json'), 'utf8'));

let done;
const M = await createMiniSlicer({ print: () => {}, printErr: () => {}, onDone: rc => done(rc) });
for (const [file, text] of Object.entries(pack.files)) {
  const p = '/profiles/' + file;
  M.FS.mkdirTree(p.slice(0, p.lastIndexOf('/')));
  M.FS.writeFile(p, text);
}
M.FS.mkdirTree('/work');
M.FS.writeFile('/work/cube20.stl', fs.readFileSync(path.join(process.env.HOME, 'Projekte/slicer-tests/parts/cube20.stl')));
const keepAlive = setInterval(() => {}, 1000);

async function slice(settings) {
  const n = S.presetNames(settings);
  const args = ['minislicer', '--printer', '/profiles/' + pack.index[n.printer], '--process', '/profiles/' + pack.index[n.process],
                '--filament', '/profiles/' + pack.index[n.filament]];
  for (const kv of S.orcaSettings(settings)) args.push('--set', kv);
  args.push('-o', '/work/out.gcode', '/work/cube20.stl');
  const ptrs = args.map(s => BigInt(M.stringToNewUTF8(s)));
  const argv = BigInt(M._malloc(8 * ptrs.length));
  ptrs.forEach((p, i) => { M.HEAPU64[Number(argv / 8n) + i] = p; });
  const rc = await new Promise(r => { done = r; M._minislicer_start(args.length, argv); });
  if (rc) throw new Error('slicing failed ' + rc);
  const g = new TextDecoder().decode(M.FS.readFile('/work/out.gcode'));
  const st = S.parseStats(g.slice(-60000));
  const m = [...g.matchAll(/^M(140|190) [SR](\d+)/gm)].map(x => +x[2]).filter(v => v > 0);
  return { ...st, firstCmd: m[0], laterCmd: m.find((v, i) => i > 0 && v !== m[0]) ?? m[0] };
}

let bad = 0;
for (const printer of Object.keys(S.PRINTERS)) {
  for (const filament of S.FILAMENTS) {
    const want = await S.profileBed({ printer, filament });
    const got = await slice({ printer, filament });
    const ok = want.first === got.bedFirst && want.other === got.bedOther;   // (the start G-code may heat higher first, e.g. ABS)
    bad += ok ? 0 : 1;
    console.log(`${ok ? 'OK    ' : 'FEHLER'} ${printer.padEnd(12)} ${filament.padEnd(17)} Profil ${want.first}/${want.other} °C, G-Code ${got.bedFirst}/${got.bedOther} °C (M140/M190 ${got.firstCmd}, später ${got.laterCmd})`);
    // nozzle: profileNozzle() = what the G-code's settings block says (Lastenheft 1.2)
    const wn = await S.profileNozzle({ printer, filament });
    const okn = wn.first === got.nozzleFirst && wn.other === got.nozzleOther;
    bad += okn ? 0 : 1;
    console.log(`${okn ? 'OK    ' : 'FEHLER'} ${printer.padEnd(12)} ${filament.padEnd(17)} Düse Profil ${wn.first}/${wn.other} °C, G-Code ${got.nozzleFirst}/${got.nozzleOther} °C`);
  }
}
const ov = await slice({ printer: 'coreone', filament: 'Generic PETG', bedFirst: 95, bedOther: 90 });
const ok = ov.bedFirst === 95 && ov.bedOther === 90 && ov.firstCmd === 95 && ov.laterCmd === 90;
bad += ok ? 0 : 1;
console.log(`${ok ? 'OK    ' : 'FEHLER'} von Hand 95/90 °C: G-Code ${ov.bedFirst}/${ov.bedOther} °C, M140/M190 ${ov.firstCmd}, später ${ov.laterCmd}`);
// nozzle temperature typed in on the phone reaches the G-code: settings block and the heating commands
const on = await slice({ printer: 'coreone', filament: 'Generic PETG', nozzleFirst: 255, nozzleOther: 250 });
const gtxt = new TextDecoder().decode(M.FS.readFile('/work/out.gcode'));
const heat = [...gtxt.split('; CONFIG_BLOCK_START')[0].matchAll(/^M10[49] S(\d+)/gm)].map(x => +x[1]);
const okz = on.nozzleFirst === 255 && on.nozzleOther === 250 && heat.includes(255) && heat.includes(250);
bad += okz ? 0 : 1;
console.log(`${okz ? 'OK    ' : 'FEHLER'} Düse von Hand 255/250 °C: G-Code ${on.nozzleFirst}/${on.nozzleOther} °C, M104/M109 ${[...new Set(heat)].join(', ')}`);
clearInterval(keepAlive);
process.exit(bad);
