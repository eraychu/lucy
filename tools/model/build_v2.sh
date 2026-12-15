#!/usr/bin/env bash
# Build Lucy v2 (and the v2 ink variant) end to end: textures -> Blender build -> copy into the Unity project.
#   bash tools/model/build_v2.sh            (writes model/lucy_v2/lucy_v2.vrm, copies to LucyUnitySpike)
# The original model/lucy.vrm is only read. Backups: backups/model_2026-12-15/.
set -euo pipefail
J="C:/Users/Eraychu/Jarvis"
B="/c/Program Files/Blender Foundation/Blender 5.3/blender.exe"
cd "$J"
python tools/model/make_textures.py "$J/model/lucy_v2/tex"
python tools/model/design_shoulder.py "$J/model/lucy_v2/tex"
"$B" -b --python tools/model/build_lucy_v2.py -- "$J/model/lucy.vrm" "$J/model/lucy_v2/lucy_v2.vrm" "$J/model/lucy_v2/tex" \
  > model/lucy_v2/blender_build.out 2>&1 || true
if grep -qE "Traceback|RuntimeError" model/lucy_v2/blender_build.out; then
  grep -E -A8 "Traceback" model/lucy_v2/blender_build.out | head -30; exit 1
fi
grep -E "^V2 (export|scar|brow)" model/lucy_v2/blender_build.out
cp -p model/lucy_v2/lucy_v2.vrm "C:/Users/Eraychu/LucyUnitySpike/Assets/LucyModel/lucy_v2.vrm"
echo "copied to Unity: Assets/LucyModel/lucy_v2.vrm"
# ink variant: v2 + tattoos and piercings (tools/model/ink_lucy.py)
"$B" -b --python tools/model/build_lucy_v2.py -- "$J/model/lucy.vrm" "$J/model/lucy_v2/lucy_v2_ink.vrm" "$J/model/lucy_v2/tex" ink \
  > model/lucy_v2/blender_build_ink.out 2>&1 || true
if grep -qE "Traceback|RuntimeError" model/lucy_v2/blender_build_ink.out; then
  grep -E -A8 "Traceback" model/lucy_v2/blender_build_ink.out | head -30; exit 1
fi
grep -E "^V2 (export|ink painted)" model/lucy_v2/blender_build_ink.out
cp -p model/lucy_v2/lucy_v2_ink.vrm "C:/Users/Eraychu/LucyUnitySpike/Assets/LucyModel/lucy_v2_ink.vrm"
echo "copied to Unity: Assets/LucyModel/lucy_v2_ink.vrm"
