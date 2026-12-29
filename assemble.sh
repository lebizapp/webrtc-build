#!/usr/bin/env bash
# Step 3: make WebRTC.xcframework.zip, WebRTC-dSYMs.tar.xz, webrtc.lock and SHA256SUMS in $DIST/out from the two packed slices
# $DIST/device.tar.xz and $DIST/simulator.tar.xz. It needs no source checkout and runs nothing that the build made.
set -euo pipefail

# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
disk "$MIN_GB_PACK" "the assembly"
use_xcode

OUT="$DIST/out"
[ ! -e "$OUT" ] || { echo "$OUT exists; assemble into a fresh folder." >&2; exit 1; }
mkdir -p "$OUT/dsyms/ios-device" "$OUT/dsyms/ios-simulator"
# Both slices come from this recipe at this commit: the same source and the same GN arguments.
for slice in device simulator; do
  tar -C "$DIST" -xJf "$DIST/$slice.tar.xz" "$slice"
  for expected in "slice=$slice" "recipe_commit=$(recipe_commit)" "webrtc_commit=$WEBRTC_COMMIT" "source_commit=$FORK_COMMIT" \
    "livekit_cryptor_commit=$LK_COMMIT" "gn_args=${COMMON_ARGS[*]}"; do
    grep -qxF "$expected" "$DIST/$slice/slice.env" ||
      { echo "The slice $slice was not built by this recipe: ${expected%%=*} differs" >&2; exit 1; }
  done
  "$HERE/audit-framework.sh" "$DIST/$slice/WebRTC.framework"
  cp -R "$DIST/$slice/WebRTC.dSYM" "$OUT/dsyms/ios-$slice/"
done

xcodebuild -create-xcframework -framework "$DIST/device/WebRTC.framework" -framework "$DIST/simulator/WebRTC.framework" \
  -output "$OUT/WebRTC.xcframework"
cp "$DIST/device/LICENSE" "$HERE/NOTICE" "$HERE/LICENSE-APACHE-2.0" "$OUT/WebRTC.xcframework/"
# One list for both slices. The names below are in every build of ours: a list without them is not complete.
cmp "$DIST/device/LICENSE.md" "$DIST/simulator/LICENSE.md"
for library in abseil-cpp boringssl libsrtp libvpx libyuv opus; do
  grep -qx "# $library" "$DIST/device/LICENSE.md" || { echo "The licenses lack $library." >&2; exit 1; }
done
cp "$DIST/device/LICENSE.md" "$OUT/WebRTC.xcframework/THIRD-PARTY-LICENSES.md"
(cd "$OUT" && ditto -c -k --sequesterRsrc --keepParent WebRTC.xcframework WebRTC.xcframework.zip)
# The debug symbols are several times larger than the binary, so they are not in the zip that every app build downloads.
tar -C "$OUT/dsyms" -cJf "$OUT/WebRTC-dSYMs.tar.xz" ios-device ios-simulator

sha256() { shasum -a 256 "$1" | awk '{print $1}'; }
uuid() { dwarfdump --uuid "$DIST/$1/WebRTC.dSYM" | awk '{print $2}'; }
toolchain() { sed -n 's/^toolchain=//p' "$DIST/$1/slice.env"; }
# Before the lock is written: a command that fails inside `echo "..."` would only leave an empty value.
zip_sha256="$(sha256 "$OUT/WebRTC.xcframework.zip")"
dsyms_sha256="$(sha256 "$OUT/WebRTC-dSYMs.tar.xz")"
uuid_device="$(uuid device)"
uuid_simulator="$(uuid simulator)"
{
  echo "# Written by assemble.sh: what this binary was built from."
  echo "kind = own-build"
  echo "recipe_repo = https://github.com/${GITHUB_REPOSITORY:-local}"
  echo "recipe_commit = $(recipe_commit)"
  echo "webrtc_branch_head = $WEBRTC_BRANCH_HEAD"
  echo "webrtc_commit = $WEBRTC_COMMIT"
  echo "source_repo = ${FORK_URL%.git}"
  echo "source_commit = $FORK_COMMIT"
  echo "depot_tools_commit = $DEPOT_TOOLS_COMMIT"
  echo "livekit_cryptor_commit = $LK_COMMIT"
  echo "gn_args = ${COMMON_ARGS[*]}"
  echo "ios_deployment_target = $IOS_DEPLOYMENT_TARGET"
  echo "toolchain_device = $(toolchain device)"
  echo "toolchain_simulator = $(toolchain simulator)"
  echo "built_at = $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "built_by = ${GITHUB_RUN_ID:+https://github.com/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID}"
  echo "zip_url = PENDING"
  echo "zip_bytes = $(stat -f %z "$OUT/WebRTC.xcframework.zip")"
  echo "zip_sha256 = $zip_sha256"
  echo "dsyms_url = PENDING"
  echo "dsyms_sha256 = $dsyms_sha256"
  echo "dsym_uuid_device = $uuid_device"
  echo "dsym_uuid_simulator = $uuid_simulator"
} > "$OUT/webrtc.lock"
(cd "$OUT" && shasum -a 256 WebRTC.xcframework.zip WebRTC-dSYMs.tar.xz webrtc.lock > SHA256SUMS)
cat "$OUT/webrtc.lock" "$OUT/SHA256SUMS"
