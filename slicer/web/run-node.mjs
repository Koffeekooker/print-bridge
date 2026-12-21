// Runs the WebAssembly Mini-Slicer in Node with the same arguments as the native command line tool.
// Files named on the command line (and the profile tree given with --mount) are copied into the
// module's in-memory file system at the same path; the output file is copied back afterwards.
//   node run-node.mjs [--mount DIR] --printer P.json --process Q.json --filament F.json [--set k=v ...] -o OUT MODEL.stl
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const { default: createMiniSlicer } = await import(process.env.MINISLICER_JS || path.join(here, '../build/wasm/minislicer.js'));

let argv = process.argv.slice(2);
const mounts = [];
for (let i = argv.indexOf('--mount'); i >= 0; i = argv.indexOf('--mount')) {
  mounts.push(path.resolve(argv[i + 1]));
  argv.splice(i, 2);
}
const outIdx = argv.findIndex(a => a === '-o' || a === '--output');
const outHost = path.resolve(argv[outIdx + 1]);
argv = argv.map(a => (fs.existsSync(a) && fs.statSync(a).isFile()) ? path.resolve(a) : a);
argv[outIdx + 1] = outHost;
// diagnosis: --dump FILE is written inside the module and copied back like the output
const dumpIdx = argv.indexOf('--dump');
const dumpHost = dumpIdx >= 0 ? path.resolve(argv[dumpIdx + 1]) : null;
if (dumpHost) argv[dumpIdx + 1] = dumpHost;

let done;
const finished = new Promise(r => (done = r));
const t0 = performance.now();
const M = await createMiniSlicer({
  print: s => process.stdout.write(s + '\n'),
  printErr: s => process.stderr.write(s + '\n'),
  onProgress: (p, t) => process.stderr.write(`${p}% ${t}\n`),
  onDone: rc => done(rc),
});
const tInit = performance.now();

function put(host) {
  M.FS.mkdirTree(path.dirname(host));
  M.FS.writeFile(host, fs.readFileSync(host));
}
function putTree(dir) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) putTree(p); else if (e.isFile()) put(p);
  }
}
mounts.forEach(putTree);
argv.forEach(a => { if (path.isAbsolute(a) && a !== outHost && fs.existsSync(a) && fs.statSync(a).isFile()) put(a); });
M.FS.mkdirTree(path.dirname(outHost));
if (dumpHost) M.FS.mkdirTree(path.dirname(dumpHost));

const full = ['minislicer', ...argv];
// 64-bit pointers (Memory64)
const ptrs = full.map(s => BigInt(M.stringToNewUTF8(s)));
const argvPtr = BigInt(M._malloc(8 * ptrs.length));
ptrs.forEach((p, i) => { M.HEAPU64[Number(argvPtr / 8n) + i] = p; });
// Emscripten unrefs its worker threads in Node; keep the event loop alive until onDone.
const keepAlive = setInterval(() => {}, 1000);
if (M._minislicer_start(full.length, argvPtr) !== 0) throw new Error('could not start the slicing thread');
const rc = await finished;
clearInterval(keepAlive);
const t1 = performance.now();
if (rc === 0) fs.writeFileSync(outHost, M.FS.readFile(outHost));
if (rc === 0 && dumpHost) fs.writeFileSync(dumpHost, M.FS.readFile(dumpHost));
process.stderr.write(`wasm: init ${((tInit - t0) / 1000).toFixed(2)} s, slice ${((t1 - tInit) / 1000).toFixed(2)} s, rc ${rc}\n`);
process.exit(rc);
