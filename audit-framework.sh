#!/usr/bin/env bash
# Fails unless a built WebRTC.framework has what an app needs from this build and nothing that it must not have.
#   audit-framework.sh <path to WebRTC.framework>
set -euo pipefail

# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
fail() {
  echo "audit: $*" >&2
  exit 1
}
binary="$1/WebRTC"

# Captured first: `nm | grep -q` under pipefail can fail on SIGPIPE.
exported="$(nm -gU "$binary")"
imported="$(nm -u "$binary")"
texts="$(strings - "$binary")" # "-": the whole file, not only its string sections
for class in RTCFrameCryptor RTCFrameCryptorKeyProvider RTCVideoEncoderSimulcast RTCVideoEncoderH264; do
  grep -q "_OBJC_CLASS_\\\$_$class\$" <<< "$exported" || fail "the class $class is missing"
done
# Hardware video only: VideoToolbox is there, a software H.264 encoder is not.
grep -q '_VTCompressionSessionCreate' <<< "$imported" || fail "no VideoToolbox encoder"
! grep -qiE 'openh264|x264' <<< "$texts" || fail "a software H.264 encoder is linked"
# The frame cryptor's key derivation must be public, because its default (PBKDF2) is for passwords.
grep -q 'RTCKeyDerivationAlgorithmHKDF' "$1/Headers/RTCFrameCryptorKeyProvider.h" || fail "HKDF is not in the public headers"
# A slice that needs a newer iOS than the app would not load there.
minos="$(vtool -show-build "$binary" | awk '$1 == "minos" {print $2; exit}')"
[ -n "$minos" ] || fail "no minimum iOS version"
[ "$(printf '%s\n%s\n' "$minos" "$IOS_DEPLOYMENT_TARGET" | sort -V | tail -1)" = "$IOS_DEPLOYMENT_TARGET" ] ||
  fail "the minimum iOS version $minos is higher than $IOS_DEPLOYMENT_TARGET"
echo "audit ok: $1 (minimum iOS $minos)"
