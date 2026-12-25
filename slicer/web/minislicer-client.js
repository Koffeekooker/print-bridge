// =====================================================================
//  Mini-Slicer for the page: OrcaSlicer 2.5.3 core as WebAssembly.
//  The module is loaded by the page itself; the slicing runs on its own
//  thread and TBB's worker threads (all Web Workers), so the page stays
//  responsive. (A wrapper worker would need nested workers, which the
//  Claude app's browser does not start and which slow TBB down.)
//
//    const r = await slice({ stl, name, settings, thumbnails, multi, onProgress });
//    // thumbnails = [{ w, h, rgba }]: RGBA rows bottom-up, for the printer display
//    // r = { gcode: Uint8Array, stats, seconds }
//    // a printer with several heads: multi = { printer, process, filaments: [profile per head], colours: ['#rrggbb' per head],
//    //   head: for an STL, model3mf + keepLayout: for a prepared 3MF, tower, support: head, or 0 = no supports or Orca's choice (the head that prints the layer anyway),
//    //   primeVolume, supportPart, supportGap0: see multiSettings() in slicer-settings.js }
//    //   r has towerG and rearranged, too; err.collision: parts and prime tower collide
//    cancelSlice();   // the running slice() rejects with err.canceled
// =====================================================================
import createMiniSlicer from './minislicer.js';
import { multiSettings, orcaSettings, presetNames, parseStats } from './slicer-settings.js';

const PROFILES = '/profiles';
let ready = null;   // Promise of { M, index } with the profiles in the module's file system
let job = null;     // callbacks of the running job

export function initSlicer() {
  if (!ready) ready = (async () => {
    const pack = await (await fetch(new URL('profiles.json', import.meta.url))).json();
    const M = await createMiniSlicer({
      onProgress: (p, t) => job?.progress?.(p, t),
      onDone: rc => job?.done(rc),
      print: s => job?.log.push(s),
      printErr: s => job?.log.push(s),
    });
    for (const [file, text] of Object.entries(pack.files)) {
      const p = `${PROFILES}/${file}`;
      M.FS.mkdirTree(p.slice(0, p.lastIndexOf('/')));
      M.FS.writeFile(p, text);
    }
    M.FS.mkdirTree('/work');
    return { M, index: pack.index };
  })();
  return ready;
}

// minislicer_start(argc, argv): strings in the module's memory (64-bit pointers, Memory64)
function start(M, args) {
  const ptrs = args.map(s => BigInt(M.stringToNewUTF8(s)));
  const argv = BigInt(M._malloc(8 * ptrs.length));
  ptrs.forEach((p, i) => { M.HEAPU64[Number(argv / 8n) + i] = p; });
  const rc = M._minislicer_start(args.length, argv);
  M._free(argv); // the job copied its arguments
  ptrs.forEach(p => M._free(p));
  return rc;
}

export async function slice({ stl, name = 'model.stl', settings = {}, threads = 0, thumbnails = [], multi = null, onProgress } = {}) {
  if (job) throw new Error('busy');
  const log = [];
  job = { log };
  try {
    const t0 = performance.now();
    const { M, index } = await initSlicer();
    const names = multi || presetNames(settings);
    const file = n => { if (!index[n]) throw new Error('profile missing: ' + n); return `${PROFILES}/${index[n]}`; };
    // Orca names the object after the file (M486 labels), so keep the user's file name
    const input = '/work/' + name.replace(/[\\/]/g, '_');
    const output = '/work/out.gcode';
    M.FS.writeFile(input, multi?.model3mf || new Uint8Array(stl));
    const args = ['minislicer', '--printer', file(names.printer), '--process', file(names.process),
                  ...(multi?.filaments || [names.filament]).flatMap(f => ['--filament', file(f)])];
    for (const kv of orcaSettings(settings)) args.push('--set', kv);
    if (multi) {
      for (const kv of [...multiSettings(multi), `filament_colour=${multi.colours.join(';')}`]) args.push('--set', kv);
      // 2: keep the layout of the file unless parts and tower collide
      args.push(...(multi.model3mf ? ['--arrange', multi.keepLayout ? '2' : '1'] : ['--filament-id', String(multi.head)]));
    }
    if (threads > 0) args.push('--threads', String(threads));
    const thumbDir = '/work/thumbs';
    if (thumbnails.length) {
      M.FS.mkdirTree(thumbDir);
      for (const { w, h, rgba } of thumbnails) M.FS.writeFile(`${thumbDir}/${w}x${h}.rgba`, rgba);
      args.push('--thumbnails', thumbDir);
    }
    args.push('-o', output, input);
    const rc = await new Promise((resolve, reject) => {
      job.done = resolve;
      job.progress = onProgress;
      if (start(M, args) !== 0) reject(new Error('could not start the slicing thread'));
    });
    M.FS.unlink(input);
    for (const { w, h } of thumbnails) M.FS.unlink(`${thumbDir}/${w}x${h}.rgba`);
    if (rc === 3) throw Object.assign(new Error('canceled'), { canceled: true });
    if (rc === 4) throw Object.assign(new Error(log.filter(l => l.startsWith('error')).join('\n')), { collision: true });
    if (rc !== 0) throw Object.assign(new Error(log.filter(l => l.startsWith('error')).join('\n') || 'slicing failed (' + rc + ')'), { log });
    const gcode = M.FS.readFile(output);
    M.FS.unlink(output);
    const tail = new TextDecoder().decode(gcode.subarray(Math.max(0, gcode.length - (multi ? 200000 : 60000))));
    return { gcode, stats: parseStats(tail), seconds: (performance.now() - t0) / 1000,
             towerG: Number(log.find(l => l.startsWith('tower_g '))?.slice(8)) || 0, rearranged: log.includes('rearranged') };
  } finally {
    job = null;
  }
}

export function cancelSlice() {
  if (job && ready) ready.then(({ M }) => M._minislicer_cancel());
}
