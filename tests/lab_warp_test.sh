#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
source tools/lab_warp.sh
log=$(mktemp)
trap 'rm -f "$log"' EXIT
reject() {
  if lab_warp_confirmed "$1" "$2" "$log"; then
    echo "Unexpected confirmation for $1 from line $2" >&2
    exit 1
  fi
}
echo "lab: warping to Large open field (m16): trigger applied" > "$log"
echo "arena2d: havok re-centre (0,-64)" >> "$log"
reject large 1
echo "lab: warp to Large open field (m16) confirmed, player moved 31.6 m" >> "$log"
lab_warp_confirmed large 1 "$log"
reject large 4
reject chapel 1
echo "lab: warping to Chapel area (m13): trigger applied" >> "$log"
reject large 1
echo "lab: WARP DID NOT HAPPEN" >> "$log"
reject chapel 1
echo "lab: warp to Heolstor's arena (m18) confirmed, player moved 30 m" >> "$log"
lab_warp_confirmed heolstor 6 "$log"
echo "lab: Sparring Grounds warp arrival" >> "$log"
reject heolstor 1
echo "lab: warp to Back to the Roundtable confirmed, player moved 30 m" >> "$log"
lab_warp_confirmed roundtable 1 "$log"
