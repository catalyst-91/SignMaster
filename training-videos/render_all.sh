#!/bin/bash
set -e
cd "$(dirname "$0")"
S=${MOTION_REEL:?set MOTION_REEL to the motion-reel skill folder}
for f in ${FILMS:-how-it-works pair-players cloud-setup publish-content venues-screens engage-people run-safely}; do
  for fm in 16x9 9x16; do
    node $S/scripts/render.mjs --film $f --format $fm --video-only 2>&1 | grep -v "frames " | tail -2
  done
  node $S/scripts/mix.mjs $f 2>&1 | tail -3
  node $S/scripts/render.mjs --film $f --poster 2>&1 | tail -1
  node $S/scripts/render.mjs --film $f --poster --format 9x16 2>&1 | tail -1
  echo "DONE $f"
done
echo ALLDONE
