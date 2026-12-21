#!/bin/bash
# Slice the test cases with the Mini-Slicer and compare with the Orca reference.
# usage: mini.sh [--from-gcode] [case...]   (--from-gcode: take Orca's final settings from the reference G-code)
HERE="$(cd "$(dirname "$0")" && pwd)"
TESTS=${TESTS:-$HOME/Projekte/slicer-tests}   # data folder: parts/, reference/, outputs
cd "$TESTS"
export LC_ALL=C
# B: slicer command (default native build; for WebAssembly see print-bridge/slicer/web/run-node.mjs)
# MINIARGS: extra arguments, e.g. "--threads 1"; OUT: output folder (default mini)
B=${B:-$HOME/Projekte/print-bridge/slicer/build/native/minislicer}
PROF=${PROF:-$HOME/Projekte/orca-2.5.3/resources/profiles}
# phone defaults (same as reference.sh)
DEFAULTS="wall_loops=3 brim_type=no_brim brim_width=5 brim_object_gap=0.1 \
sparse_infill_density=15% sparse_infill_pattern=crosshatch enable_support=0 support_type=tree(auto) \
support_style=organic support_threshold_angle=45"
MODE=profiles; [ "$1" = --from-gcode ] && { MODE=gcode; shift; }; [ "$1" = --app ] && { MODE=app; shift; }
CASES=${*:-$(grep -v '^#' ${CASEFILE:-$HERE/cases.txt} | awk -F'|' 'NF>1{gsub(/ /,"",$1); print $1}')}
for c in $CASES; do
  line=$(grep "^$c " ${CASEFILE:-$HERE/cases.txt}); stl=$(echo "$line" | awk -F'|' '{gsub(/ /,"",$2); print $2}')
  ref=$(ls reference/$c/*.gcode); O=${OUT:-mini}; mkdir -p $O/$c; out=$O/$c/$c.gcode
  if [ $MODE = gcode ]; then
    args=(--config-from-gcode "$ref")
  else
    prn=$(echo "$line" | awk -F'|' '{print $3}' | xargs); fil=$(echo "$line" | awk -F'|' '{print $4}' | xargs)
    # same inputs as reference.sh: system printer and filament from the Orca source tree, flattened process
    M=$(python3 "$HOME/Projekte/tools/etappe0/find_profile.py" "$PROF" "$prn")
    F=$(python3 "$HOME/Projekte/tools/etappe0/find_profile.py" "$PROF" "$fil")
    [ -f "reference/$c/cfg/filament.json" ] && F="reference/$c/cfg/filament.json"   # flattened as for the reference
    args=(--printer "$M" --process "reference/$c/cfg/process.json" --filament "$F")
    if [ $MODE = app ]; then # as the app will do it: system process, phone settings as overrides
      proc=$(echo "$line" | awk -F'|' '{print $5}' | xargs); ovr=$(echo "$line" | awk -F'|' '{print $6}')
      P=$(python3 "$HOME/Projekte/tools/etappe0/find_profile.py" "$PROF" "$proc")
      args=(--printer "$M" --process "$P" --filament "$F")
      args+=(--set "curr_bed_type=High Temp Plate")   # as the app (slicer-settings.js, bedType)
      for kv in $DEFAULTS $ovr; do args+=(--set "$kv"); done
    fi
  fi
  t0=$(python3 -c 'import time;print(time.time())')
  $B "${args[@]}" $MINIARGS -o "$out" "parts/$stl" > $O/$c/log.txt 2>&1 || { echo "$c: FAILED"; tail -3 $O/$c/log.txt; continue; }
  t1=$(python3 -c 'import time;print(time.time())')
  printf "%-15s %5.1fs  " $c $(python3 -c "print($t1-$t0)")
  python3 $HERE/compare.py "$ref" "$out" | head -3 | tr '\n' ' '; echo
  [ $MODE != gcode ] && python3 $HERE/cfgdiff.py "$ref" "$out" | head -${CFGLINES:-1}
done
