// =====================================================================
//  Mini-Slicer: the phone settings (Lastenheft, version 1.1) and how they map
//  onto OrcaSlicer 2.5.3 parameters. Everything else – layer heights included –
//  comes unchanged from the system profiles. Shared by the slicer and the app.
//
//  A printer = its Orca machine profile, its plate type, the process profiles offered
//  for it and the filament profile Orca uses for each generic filament on that printer.
//
//  Plate type: Orca takes the bed temperature from the filament by plate type
//  (hot_plate_temp for "High Temp Plate", textured_plate_temp, cool_plate_temp …). The Orca
//  window uses the printer's default_bed_type, else "High Temp Plate"
//  (Preset::get_default_bed_type); without it the core stays at "Cool Plate" and takes the
//  wrong temperature (60 instead of 85 °C for PETG on the CORE One). So it is always given.
//  profiles/presets.txt must list every preset named here (make-bundle.py).
// =====================================================================

const GENERIC = ['Generic PLA', 'Generic PLA Silk', 'Generic PETG', 'Generic ABS', 'Generic ASA', 'Generic TPU'];

export const PRINTERS = {
  coreone: {
    label: 'CORE One · 0,4 mm',
    machine: 'Prusa CORE One 0.4 nozzle',
    // bed shown in the viewer (printable_area 250 x 220, printable_height 270)
    bed: { name: 'Prusa CORE One', x: 250, y: 220, z: 270 },
    bedType: 'High Temp Plate',        // no default_bed_type in the profile -> as in the Orca window
    processes: ['0.10mm FAST DETAIL @CORE One 0.4', '0.15mm STRUCTURAL @CORE One 0.4', '0.15mm SPEED @CORE One 0.4',
                '0.20mm STRUCTURAL @CORE One 0.4', '0.20mm SPEED @CORE One 0.4'],
    process: '0.20mm STRUCTURAL @CORE One 0.4',
    filaments: Object.fromEntries(GENERIC.map(f => [f, f + ' @Prusa CORE One'])),
  },
  coreonel_hf: {
    label: 'CORE One L · HF 0,4 mm',
    machine: 'Prusa CORE One L HF 0.4 nozzle',
    bed: { name: 'Prusa CORE One L', x: 300, y: 300, z: 331 },
    bedType: 'High Temp Plate',        // no default_bed_type in the profile -> as in the Orca window
    processes: ['0.15mm SPEED @CORE One L HF 0.4', '0.20mm SPEED @CORE One L HF 0.4', '0.25mm SPEED @CORE One L HF 0.4',
                '0.25mm STRUCTURAL @CORE One L HF 0.4', '0.28mm DRAFT @CORE One L HF 0.4'],
    process: '0.20mm SPEED @CORE One L HF 0.4',
    // Orca 2.5.3 has a Prusa profile for this printer only for PLA; for the others Orca
    // offers its general library profiles (OrcaFilamentLibrary, "@System")
    filaments: {
      'Generic PLA': 'Generic PLA @Prusa CORE One HF 0.4',
      ...Object.fromEntries(GENERIC.slice(1).map(f => [f, f + ' @System'])),
    },
  },
};
export const FILAMENTS = GENERIC;
// Printer display thumbnails, from the printer profiles ("thumbnails", same for both): rendered by the app
export const THUMBNAILS = [[16, 16], [313, 173], [440, 240], [480, 240], [640, 480]];
export const INFILL_PATTERNS = ['crosshatch', 'gyroid', 'adaptivecubic'];
export const BRIM_WIDTHS = [0, 3, 5, 10];        // mm, 0 = no brim; always outer only
export const BRIM_GAPS = [0, 0.1, 0.2];          // mm, brim_object_gap (profiles: 0.1)

/** "0.20mm STRUCTURAL @CORE One 0.4" -> "0.20mm STRUCTURAL" */
export const processLabel = p => p.replace(/\s*@.*$/, '');

export const DEFAULTS = {
  printer: 'coreone',
  process: '',             // '' = the printer's default process
  filament: 'Generic PLA',
  walls: 3,                // 1 – 6 (Arachne)
  brimWidth: 0,            // BRIM_WIDTHS
  brimGap: 0.1,            // BRIM_GAPS
  infill: 15,              // %, 0 – 100
  pattern: 'crosshatch',   // INFILL_PATTERNS
  supports: 'off',         // off | bed (only from the build plate) | everywhere; organic
  overAngle: 45,           // viewer overhang angle, measured from the vertical
};

/** Settings made valid for their printer (unknown printer, process or values -> defaults). */
export function normalize(settings) {
  const s = { ...DEFAULTS, ...settings };
  if (!PRINTERS[s.printer]) s.printer = DEFAULTS.printer;
  const P = PRINTERS[s.printer];
  if (!P.processes.includes(s.process)) s.process = P.process;
  if (!P.filaments[s.filament]) s.filament = DEFAULTS.filament;
  if (!INFILL_PATTERNS.includes(s.pattern)) s.pattern = DEFAULTS.pattern;
  if (!BRIM_WIDTHS.includes(Number(s.brimWidth))) s.brimWidth = DEFAULTS.brimWidth;
  if (!BRIM_GAPS.includes(Number(s.brimGap))) s.brimGap = DEFAULTS.brimGap;
  return s;
}

const num = v => String(Number(Number(v).toFixed(4)));

// Phone settings -> Orca settings ("key=value", like --set on Orca's command line).
// Always all of them, exactly as in the reference tests (slicer-tests/scripts/mini.sh --app).
export function orcaSettings(settings) {
  const s = normalize(settings);
  const sets = [
    `curr_bed_type=${PRINTERS[s.printer].bedType}`,
    `wall_loops=${Math.round(s.walls)}`,
    `brim_type=${s.brimWidth > 0 ? 'outer_only' : 'no_brim'}`,
    `brim_width=${num(s.brimWidth > 0 ? s.brimWidth : 5)}`,
    `brim_object_gap=${num(s.brimGap)}`,
    `sparse_infill_density=${num(s.infill)}%`,
    `sparse_infill_pattern=${s.pattern}`,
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
  const s = normalize(settings);
  const P = PRINTERS[s.printer];
  return { printer: P.machine, process: s.process, filament: P.filaments[s.filament] };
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
