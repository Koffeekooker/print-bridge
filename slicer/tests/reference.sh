# Etappe 1: reference G-codes with the installed OrcaSlicer 2.5.3 (as "An Mac senden" does it)
ORCA=/Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer
HERE="$(cd "$(dirname "$0")" && pwd)"
T=${TESTS:-$HOME/Projekte/slicer-tests}   # data folder: parts/, reference/
PROF="$HOME/Projekte/orca-2.5.3/resources/profiles"
PY="$(brew --prefix python@3.13)/bin/python3.13"
# phone defaults (version 1.1, slicer-settings.js); layer heights come from the process profile
DEFAULTS="wall_loops=3 brim_type=no_brim brim_width=5 brim_object_gap=0.1 \
sparse_infill_density=15% sparse_infill_pattern=crosshatch enable_support=0 support_type=tree(auto) \
support_style=organic support_threshold_angle=45"
# plate type as in the Orca window (no default_bed_type in the Prusa profiles -> High Temp Plate);
# the app always sets it (slicer-settings.js, bedType)
BED="High Temp Plate"
ONLY="$1"
grep -v '^#' "${CASEFILE:-$HERE/cases.txt}" | while IFS='|' read -r name stl prn fil proc ovr; do
  name=$(echo $name); stl=$(echo $stl); prn=$(echo $prn | xargs); fil=$(echo $fil | xargs); proc=$(echo $proc | xargs)
  [ -z "$name" ] && continue; [ -n "$ONLY" ] && [ "$ONLY" != "$name" ] && continue
  O="$T/reference/$name"; rm -rf "$O"; mkdir -p "$O/cfg"
  $PY "$HERE/flatten.py" "$PROF" "$proc" "$O/cfg/process.json" $DEFAULTS $ovr
  M=$(python3 "$HOME/Projekte/tools/etappe0/find_profile.py" "$PROF" "$prn")
  # filament settings (fan speeds etc.) are not taken from the process file by the Orca CLI:
  # flatten the filament with the overrides it owns and load that file
  $PY "$HERE/flatten.py" "$PROF" "$fil" "$O/cfg/filament.json" --only-existing $ovr
  F="$O/cfg/filament.json"
  echo "$ORCA --slice 0 --arrange 1 --orient 0 --export-statistics --outputdir $O --curr-bed-type \"$BED\" --load-settings \"$M;$O/cfg/process.json\" --load-filaments \"$F\" $T/parts/$stl" > "$O/command.txt"
  s=$(date +%s)
  "$ORCA" --slice 0 --arrange 1 --orient 0 --export-statistics --outputdir "$O" --curr-bed-type "$BED" \
    --load-settings "$M;$O/cfg/process.json" --load-filaments "$F" "$T/parts/$stl" > "$O/orca.log" 2>&1
  rc=$?; G="$O/plate_1.gcode"
  if [ -f "$G" ]; then mv "$G" "$O/$name.gcode"; G="$O/$name.gcode"; fi
  printf "%-15s rc=%s %3ss  %s  %s  layers=%s\n" "$name" "$rc" "$(( $(date +%s)-s ))" \
    "$(grep -m1 '^; estimated printing time (normal mode)' "$G" 2>/dev/null | sed 's/.*= //')" \
    "$(grep -m1 '^; filament used \[g\]' "$G" 2>/dev/null | sed 's/.*= //')g" \
    "$(grep -c '^;LAYER_CHANGE' "$G" 2>/dev/null)"
done
