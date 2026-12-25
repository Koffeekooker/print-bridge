// =====================================================================
//  Mini-Slicer: the phone settings (Lastenheft, version 1.1, printers of block 5) and how they map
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
//  profiles/presets.txt lists every preset named here (make-bundle.py); regenerate it with
//  node profiles/gen-presets.mjs "$PWD" after changing PRINTERS.
// =====================================================================

const GENERIC = ['Generic PLA', 'Generic PLA Silk', 'Generic PETG', 'Generic ABS', 'Generic ASA', 'Generic TPU'];
// generic filament -> "<name> <suffix>", with exceptions where Orca has no such profile
const filamentsFor = (suffix, except = {}) => Object.fromEntries(GENERIC.map(f => [f, except[f] || `${f} ${suffix}`]));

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
    // Orca 2.5.3 links only its PLA profile to this printer. PrusaSlicer uses the same HF0.4
    // filament profiles for the CORE One HF and the CORE One L HF, so the L takes Orca's
    // profiles for the CORE One HF 0.4 (PLA Silk and TPU: the CORE One ones, as on the CORE One HF).
    filaments: {
      'Generic PLA': 'Generic PLA @Prusa CORE One HF 0.4',
      'Generic PLA Silk': 'Generic PLA Silk @Prusa CORE One',
      'Generic PETG': 'Generic PETG @Prusa CORE One HF 0.4',
      'Generic ABS': 'Generic ABS @Prusa CORE One HF 0.4',
      'Generic ASA': 'Generic ASA @Prusa CORE One HF 0.4',
      'Generic TPU': 'Generic TPU @Prusa CORE One',
    },
  },
  // Block 5 (20.12.2026): single-tool Prusa printers with PrusaLink, 0.4 mm nozzle each.
  // Processes: those Orca 2.5.3 links to the machine (compatible_printers / _condition), without
  // the ultra-fine, high-flow and soluble ones. Filaments: Orca's profile for that printer if it
  // has one, else Prusa's common "@Prusa" one, else the library's "@System" one (as in Orca).
  miniis: {
    label: 'MINI IS · 0,4 mm',
    machine: 'Prusa MINIIS 0.4 nozzle',
    bed: { name: 'Prusa MINI', x: 180, y: 180, z: 180 },
    bedType: 'High Temp Plate',
    processes: ['0.10mm Speed @MINIIS', '0.15mm Standard @MINIIS', '0.15mm Speed @MINIIS',
                '0.20mm Standard @MINIIS', '0.20mm Speed @MINIIS'],
    process: '0.20mm Standard @MINIIS',
    filaments: filamentsFor('@Prusa MINIIS', { 'Generic PLA Silk': 'Generic PLA Silk @System' }),
    thumbnails: [[16, 16], [220, 124], [200, 240], [640, 480]],
  },
  mk35: {
    label: 'MK3.5 · 0,4 mm',
    machine: 'Prusa MK3.5 0.4 nozzle',
    bed: { name: 'Prusa MK3.5', x: 250, y: 210, z: 210 },
    bedType: 'High Temp Plate',
    processes: ['0.10mm Speed @MK3.5', '0.15mm Standard @MK3.5', '0.15mm Speed @MK3.5',
                '0.20mm Standard @MK3.5', '0.20mm Speed @MK3.5'],
    process: '0.20mm Standard @MK3.5',
    filaments: filamentsFor('@Prusa MK3.5', { 'Generic PLA Silk': 'Generic PLA Silk @System' }),
  },
  // The MK3.9S is not in Orca 2.5.3. In Prusa's own profiles (PrusaResearch 2.5.20) it equals the MK4S
  // except for the model check, so profiles/extra derives it from Orca's MK4S (M862.3 P "MK3.9S").
  mk39s: {
    label: 'MK3.9S · 0,4 mm',
    machine: 'Prusa MK3.9S 0.4 nozzle',
    bed: { name: 'Prusa MK3.9S', x: 250, y: 210, z: 220 },
    bedType: 'High Temp Plate',
    processes: ['0.10mm FAST DETAIL @MK4S 0.4', '0.15mm STRUCTURAL @MK4S 0.4', '0.15mm SPEED @MK4S 0.4',
                '0.20mm STRUCTURAL @MK4S 0.4', '0.20mm SPEED @MK4S 0.4'],
    process: '0.20mm SPEED @MK4S 0.4',
    filaments: filamentsFor('@Prusa MK4S'),
  },
  mk4: {
    label: 'MK4 · 0,4 mm',
    machine: 'Prusa MK4 0.4 nozzle',
    bed: { name: 'Prusa MK4', x: 250, y: 210, z: 220 },
    bedType: 'High Temp Plate',
    processes: ['0.12mm Standard @MK4', '0.16mm Standard @MK4', '0.20mm Standard @MK4',
                '0.24mm Standard @MK4', '0.28mm Standard @MK4'],
    process: '0.20mm Standard @MK4',
    filaments: filamentsFor('@Prusa MK4', { 'Generic PLA Silk': 'Generic PLA Silk @System' }),
  },
  // Klipper. Orca's start G-code calls PRINT_START / PRINT_END: the printer.cfg needs these macros.
  voron0: {
    label: 'Voron 0 · 0,4 mm',
    machine: 'Voron 0.1 0.4 nozzle',
    bed: { name: 'Voron 0', x: 120, y: 120, z: 120 },
    bedType: 'High Temp Plate',
    processes: ['0.12mm Fine @Voron', '0.15mm Optimal @Voron', '0.20mm Standard @Voron',
                '0.24mm Draft @Voron', '0.28mm Extra Draft @Voron'],
    process: '0.20mm Standard @Voron',
    filaments: filamentsFor('@System'),
    thumbnails: [],                    // the profile asks for none
  },
};
export const FILAMENTS = GENERIC;
// Printer display thumbnails ("thumbnails" of the machine profile), rendered by the app. Most Prusa
// printers use these; a printer with other sizes names them in PRINTERS (thumbnails).
export const THUMBNAILS = [[16, 16], [313, 173], [440, 240], [480, 240], [640, 480]];
export const thumbnailSizes = printer => (PRINTERS[printer] || {}).thumbnails || THUMBNAILS;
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
  bedFirst: null,          // °C, bed for the first layer; null = from the filament profile
  bedOther: null,          // °C, bed for the other layers; null = from the filament profile
  nozzleFirst: null,       // °C, nozzle for the first layer; null = from the filament profile
  nozzleOther: null,       // °C, nozzle for the other layers; null = from the filament profile
  top: null,               // top shell layers; null = from the process profile
  bottom: null,            // bottom shell layers; null = from the process profile
};
export const BED_RANGE = [0, 120];   // °C, what may be typed in for the bed
export const NOZZLE_RANGE = [170, 300];  // °C, what may be typed in for the nozzle (Lastenheft 1.2)
export const SHELL_RANGE = [0, 10];  // top / bottom shell layers that may be chosen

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
  for (const [k, [lo, hi]] of [['bedFirst', BED_RANGE], ['bedOther', BED_RANGE], ['nozzleFirst', NOZZLE_RANGE],
                               ['nozzleOther', NOZZLE_RANGE], ['top', SHELL_RANGE], ['bottom', SHELL_RANGE]]) {
    const v = s[k] === null || s[k] === '' ? NaN : Number(s[k]);
    s[k] = Number.isInteger(v) && v >= lo && v <= hi ? v : null;
  }
  return s;
}

const num = v => String(Number(Number(v).toFixed(4)));

/** Printers with several heads (Snapmaker U1, CORE One INDX), described like in the server's /api/info */
export const multiPrinters = async () => (await loadPack()).multi || [];
/** the settings this file sends, for a 3MF: its own values for them are dropped (PROCESS_SET_KEYS of the server) */
export const PROCESS_KEYS = ['wall_loops', 'brim_type', 'brim_width', 'brim_object_gap', 'sparse_infill_density',
  'sparse_infill_pattern', 'enable_support', 'support_type', 'support_style', 'support_threshold_angle',
  'support_on_build_plate_only', 'top_shell_layers', 'top_shell_thickness', 'bottom_shell_layers', 'bottom_shell_thickness'];

/** The choices for a printer with several heads -> Orca settings, the same as multi_sets() of the server.
 *  For a 3MF its own values for these keys are dropped, too.
 *  { tower, primeVolume: mm³ or null = profile, support: head or 0 = Orca's choice, supportPart: 'all' | 'interface', supportGap0 } */
export function multiSettings({ tower, primeVolume = null, support, supportPart = 'all', supportGap0 = false }) {
  const sets = [`enable_prime_tower=${tower ? 1 : 0}`, `support_filament=${supportPart === 'interface' ? 0 : support}`, `support_interface_filament=${support}`];
  if (primeVolume !== null) sets.push(`prime_volume=${num(primeVolume)}`);
  // what OrcaSlicer 2.5.3 recommends for an interface of support material (Tab.cpp)
  if (supportGap0) sets.push('support_top_z_distance=0', 'support_interface_spacing=0', 'support_interface_pattern=rectilinear_interlaced');
  return sets;
}
export const PRIME_VOLUMES = [15, 30, 45, 60, 80];      // mm³ per change of the head
/** Does the filament not weld to the others? Only then supports may touch the model (the same rule as other_material() of the server).
 *  info: the printer (multiPrinters), filament and others: profile names */
export function otherMaterial(info, filament, others) {
  const weld = { PETG: 'PET', PCTG: 'PET', ASA: 'ABS' };
  const family = f => { const k = (info.filament_types?.[f] || '').split(/[-+ \d]/)[0].toUpperCase(); return weld[k] || k; };
  const support = (info.support_filaments || []).includes(filament), own = family(filament);
  return !!own && others.every(f => f !== filament && !!family(f) && (support || family(f) !== own));
}

// Phone settings -> Orca settings ("key=value", like --set on Orca's command line).
// Always all of them, exactly as in the reference tests (slicer-tests/scripts/mini.sh --app).
export function orcaSettings(settings) {
  const s = normalize(settings);
  const sets = [
    `curr_bed_type=${settings.bedType || PRINTERS[s.printer].bedType}`,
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
  // bed temperature typed in on the phone (bedType is always "High Temp Plate" -> hot_plate_temp*)
  if (s.bedFirst !== null) sets.push(`hot_plate_temp_initial_layer=${s.bedFirst}`);
  if (s.bedOther !== null) sets.push(`hot_plate_temp=${s.bedOther}`);
  // nozzle temperature typed in on the phone
  if (s.nozzleFirst !== null) sets.push(`nozzle_temperature_initial_layer=${s.nozzleFirst}`);
  if (s.nozzleOther !== null) sets.push(`nozzle_temperature=${s.nozzleOther}`);
  // shell layers chosen on the phone: exactly that many. Orca would otherwise add layers up to
  // the profile's minimum shell thickness (top 0.7 / bottom 0.5 mm in the Prusa profiles).
  if (s.top !== null) sets.push(`top_shell_layers=${s.top}`, 'top_shell_thickness=0');
  if (s.bottom !== null) sets.push(`bottom_shell_layers=${s.bottom}`, 'bottom_shell_thickness=0');
  return sets;
}

// Profile names for the three presets (looked up in the bundled profile index)
export function presetNames(settings) {
  const s = normalize(settings);
  const P = PRINTERS[s.printer];
  return { printer: P.machine, process: s.process, filament: P.filaments[s.filament] };
}

// ---------- values from the bundled profiles (profiles.json) ----------
// Resolved like Orca's PresetBundle: the parent ("inherits"), then each "include" in order,
// then the preset's own keys on top. Parents are looked up in the preset's own vendor first:
// Prusa and OrcaFilamentLibrary both have templates such as fdm_filament_pla.
let pack = null;
const loadPack = () => (pack ||= fetch(new URL('profiles.json', import.meta.url)).then(r => r.json()).then(pk => {
  pk.byVendor = {};
  for (const [file, text] of Object.entries(pk.files)) {
    const vendor = file.split('/')[0], name = file.includes('/') && JSON.parse(text).name;
    if (name) (pk.byVendor[vendor] ||= {})[name] = file;
  }
  return pk;
}));
function resolvePreset(pk, name, vendor = '', seen = new Set()) {
  const file = pk.byVendor[vendor]?.[name] || pk.index[name];
  if (!file || seen.has(file)) return {};
  seen.add(file);
  const own = JSON.parse(pk.files[file]), v = file.split('/')[0];
  const out = own.inherits ? resolvePreset(pk, own.inherits, v, seen) : {};
  for (const inc of [].concat(own.include || [])) Object.assign(out, resolvePreset(pk, inc, v, seen));
  return Object.assign(out, own);
}
const first = v => Number([].concat(v)[0]);

/** Bed temperatures of the filament profile for this printer: { first, other } in °C. */
export async function profileBed(settings) {
  const s = normalize(settings);
  const f = resolvePreset(await loadPack(), PRINTERS[s.printer].filaments[s.filament]);
  const key = { 'High Temp Plate': 'hot_plate_temp', 'Textured PEI Plate': 'textured_plate_temp',
                'Cool Plate': 'cool_plate_temp' }[PRINTERS[s.printer].bedType] || 'hot_plate_temp';
  return { first: first(f[key + '_initial_layer']), other: first(f[key]) };
}

/** Nozzle temperatures of the filament profile: { first, other } in °C (resolved like profileBed). */
export async function profileNozzle(settings) {
  const s = normalize(settings);
  const f = resolvePreset(await loadPack(), PRINTERS[s.printer].filaments[s.filament]);
  return { first: first(f.nozzle_temperature_initial_layer), other: first(f.nozzle_temperature) };
}

/** Shell layers of the process profile: { top, bottom } as counts, plus the minimum thicknesses in mm. */
export async function profileShells(settings) {
  const s = normalize(settings);
  const p = resolvePreset(await loadPack(), s.process);
  return { top: first(p.top_shell_layers), bottom: first(p.bottom_shell_layers),
           topMm: first(p.top_shell_thickness), bottomMm: first(p.bottom_shell_thickness) };
}

// Summary from the end of an Orca G-code: print time, filament, layers, bed temperatures
export function parseStats(tail) {
  const get = re => (tail.match(re) || [])[1];
  return {
    time: get(/^; estimated printing time \(normal mode\) = (.+)$/m),
    filamentMm: Number((get(/^; filament used \[mm\] = ([\d., ]+)/m) || '').split(',').reduce((a, v) => a + Number(v), 0)) || null,
    filamentG: Number(get(/^; total filament used \[g\] = ([\d.]+)/m)) || null,
    layers: Number(get(/^; total layers count = (\d+)/m)) || null,
    bedFirst: Number(get(/^; hot_plate_temp_initial_layer = (\d+)/m)) || null,
    bedOther: Number(get(/^; hot_plate_temp = (\d+)/m)) || null,
    nozzleFirst: Number(get(/^; nozzle_temperature_initial_layer = (\d+)/m)) || null,
    nozzleOther: Number(get(/^; nozzle_temperature = (\d+)/m)) || null,
  };
}
