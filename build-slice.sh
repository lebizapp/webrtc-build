#!/usr/bin/env bash
# Step 2: build WebRTC.framework for one slice and pack it with its dSYM into $DIST/<slice>.tar.xz.
#   build-slice.sh device | simulator
set -euo pipefail

# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
SLICE="${1:-}"
case "$SLICE" in device | simulator) ;; *) echo "usage: build-slice.sh device | simulator" >&2; exit 1 ;; esac

use_xcode
"$HERE/verify-source.sh"
# Only Google's history counts for the security merges: a commit of ours with the same title proves nothing.
python3 "$HERE/webrtc_watch.py" check --branch "$WEBRTC_BRANCH_HEAD" --commit "$WEBRTC_COMMIT" ||
  { echo "Refusing to build: not Google's release commit, or without the required security merges." >&2; exit 1; }

JOBS="${JOBS:-$(sysctl -n hw.ncpu)}"
OUT="out/ios-$SLICE"
cd "$SRC"
disk "$MIN_GB_COMPILE" "the compile"
echo "== $SLICE (arm64), $JOBS jobs, $(($(sysctl -n hw.memsize) / 1073741824)) GB RAM"
gn gen "$OUT" --args="$(printf '%s ' "${COMMON_ARGS[@]}") target_environment=\"$SLICE\" target_cpu=\"arm64\""
# siso keeps compiler errors in siso_output, not on the console; -k 0 collects all of them in one run.
autoninja -C "$OUT" -j "$JOBS" -k 0 framework_objc || {
  echo "== compiler errors"
  grep -aE -A6 'error:|fatal error|undefined symbol|ld64.lld' "$OUT/siso_output" | cut -c1-400 | head -150
  exit 1
}
disk "$MIN_GB_PACK" "the packing"
echo "build output: $(du -sk "$OUT" | awk '{printf "%.1f", $1 / 1048576}') GB"

FRAMEWORK="$OUT/WebRTC.framework"
"$HERE/audit-framework.sh" "$FRAMEWORK"
cp "$HERE/PrivacyInfo.xcprivacy" "$FRAMEWORK/PrivacyInfo.xcprivacy"

STAGE="$DIST/$SLICE"
mkdir -p "$STAGE"
cp -R "$FRAMEWORK" "$OUT/WebRTC.dSYM" LICENSE "$STAGE/"
# LICENSE.md: every library that GN links into this framework, with its license. Google's script fails for one it does not know.
python3 tools_webrtc/libs/generate_licenses.py --target //sdk:framework_objc "$STAGE" "$OUT"
echo "licenses: $(sed -n 's/^# //p' "$STAGE/LICENSE.md" | tr '\n' ' ')"
{
  echo "slice=$SLICE"
  echo "recipe_commit=$(recipe_commit)"
  echo "webrtc_commit=$WEBRTC_COMMIT"
  echo "source_commit=$FORK_COMMIT"
  echo "livekit_cryptor_commit=$LK_COMMIT"
  echo "gn_args=${COMMON_ARGS[*]}"
  echo "toolchain=$TOOLCHAIN"
} > "$STAGE/slice.env"
tar -C "$DIST" -cJf "$DIST/$SLICE.tar.xz" "$SLICE"
shasum -a 256 "$DIST/$SLICE.tar.xz"
