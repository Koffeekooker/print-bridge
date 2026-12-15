// =====================================================================
//  Mini-Slicer: the eight phone settings (Lastenheft, "Einstellungen am Handy")
//  and how they map onto OrcaSlicer 2.5.3 parameters. Everything else comes
//  unchanged from the system profiles. Shared by the slicer worker and the app.
// =====================================================================

export const PRINTER = 'Prusa CORE One 0.4 nozzle';
// Bed shown in the viewer (printable_area 250 x 220, printable_height 270)
export const BED = { name: 'Prusa CORE One', x: 250, y: 220, z: 270 };
export const PROCESSES = {
  STRUCTURAL: '0.20mm STRUCTURAL @CORE One 0.4',
  SPEED: '0.20mm SPEED @CORE One 0.4',
};
export const FILAMENTS = ['Generic PLA', 'Generic PLA Silk', 'Generic PETG', 'Generic ABS', 'Generic ASA', 'Generic TPU'];
const FILAMENT_SUFFIX = ' @Prusa CORE One';
// Printer display thumbnails, from the printer profile ("thumbnails"): rendered by the app
export const THUMBNAILS = [[16, 16], [313, 173], [440, 240], [480, 240], [640, 480]];

// Start values and ranges from the Lastenheft (Etappe 4: ranges as listed there)
export const DEFAULTS = {
  filament: 'Generic PLA',
  process: 'STRUCTURAL',   // STRUCTURAL | SPEED
  firstLayer: 0.2,         // mm, 0.10 – 0.30
  layerHeight: 0.2,        // mm, 0.08 – 0.28 in 0.02 steps
  walls: 3,                // 1 – 6 (Arachne)
  brim: 'off',             // off | outer | outer_inner
  brimWidth: 5,            // mm, 2 – 10
  infill: 15,              // %, 0 – 100, Cross Hatch
  supports: 'off',         // off | bed (only from the build plate) | everywhere; organic
  overAngle: 45,           // viewer overhang angle, measured from the vertical
};

const BRIM = { off: 'no_brim', outer: 'outer_only', outer_inner: 'outer_and_inner' };
const num = v => String(Number(Number(v).toFixed(4)));

// Phone settings -> Orca settings ("key=value", like --set on Orca's command line).
// All eight are always given, exactly as in the reference tests (slicer-tests/scripts/mini.sh --app).
export function orcaSettings(settings) {
  const s = { ...DEFAULTS, ...settings };
  if (!BRIM[s.brim]) throw new Error('brim: ' + s.brim);
  const sets = [
    `initial_layer_print_height=${num(s.firstLayer)}`,
    `layer_height=${num(s.layerHeight)}`,
    `wall_loops=${Math.round(s.walls)}`,
    `brim_type=${BRIM[s.brim]}`,
    `brim_width=${num(s.brimWidth)}`,
    `sparse_infill_density=${num(s.infill)}%`,
    'sparse_infill_pattern=crosshatch',
    `enable_support=${s.supports === 'off' ? 0 : 1}`,
    'support_type=tree(auto)',
    'support_style=organic',
    // Orca measures the threshold from the horizontal, the viewer from the vertical
    `support_threshold_angle=${num(90 - s.overAngle)}`,
  ];
  if (s.supports !== 'off') sets.push(`support_on_build_plate_only=${s.supports === 'bed' ? 1 : 0}`);
  return sets;
}

// Profile names for the three presets (looked up in the bundled profile index)
export function presetNames(settings) {
  const s = { ...DEFAULTS, ...settings };
  if (!PROCESSES[s.process]) throw new Error('process: ' + s.process);
  if (!FILAMENTS.includes(s.filament)) throw new Error('filament: ' + s.filament);
  return { printer: PRINTER, process: PROCESSES[s.process], filament: s.filament + FILAMENT_SUFFIX };
}

// Summary from the end of an Orca G-code: print time, filament, layers
export function parseStats(tail) {
  const get = re => (tail.match(re) || [])[1];
  return {
    time: get(/^; estimated printing time \(normal mode\) = (.+)$/m),
    filamentMm: Number(get(/^; filament used \[mm\] = ([\d.]+)/m)) || null,
    filamentG: Number(get(/^; total filament used \[g\] = ([\d.]+)/m)) || null,
    layers: Number(get(/^; total layers count = (\d+)/m)) || null,
  };
}
