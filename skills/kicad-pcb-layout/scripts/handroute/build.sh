#!/bin/bash
# Rebuild the board from the base copy by running the chain of block scripts (place_*.py, route_*.py, pour.py, ...).
#   build.sh <work folder> <board file name.kicad_pcb> script1.py script2.py ...
# The work folder holds base.kicad_pcb (the base copy, never written) and rt0/ with the project's .kicad_pro,
# .kicad_dru and project libraries. Each run copies base -> rt0/<board> and runs the scripts in order; the first
# failing script stops the build. Then DRC (--refill-zones) + dump + summary.
set -e
WD="$1"; BRD="$2"; shift 2
cd "$WD"
KI="${KICAD_BIN:-$LOCALAPPDATA/Programs/KiCad/10.0/bin}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cp base.kicad_pcb "rt0/$BRD"
for s in "$@"; do
  echo "== $s"
  "$KI/python.exe" "$s" "rt0/$BRD" 2>&1 | grep -v "duplicate image\|memory leak" || exit 1
done
"$KI/kicad-cli.exe" pcb drc --format json --severity-all --schematic-parity --refill-zones -o drc.json "rt0/$BRD" >/dev/null 2>&1 || true
"$KI/python.exe" "$HERE/dump.py" "rt0/$BRD" dump.json
python "$HERE/drc_sum.py" drc.json dump.json
