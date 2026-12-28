#!/usr/bin/env bash
# Prints what a new pin changes in the source we build: the whole diff between the FORK_COMMIT of an older versions.env and ours,
# and first the changed files that need a crypto review. CI runs it on every change here, after verify-source.sh. It judges
# nothing; it fails only when it cannot compare. A new Google release is about 2 MB of diff, a fix of ours a few lines.
#   pin-diff.sh <older versions.env>
# LiveKit's files are not repeated while they are unmodified, because verify-source.sh checks their SHA-256. A change to one of
# them, ours or theirs, is part of the diff.
set -euo pipefail

# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

# What needs a crypto review: third-party code (DEPS), the frame cryptor and the interface it hangs on, SFrame, DTLS and SRTP,
# the keys, hashes and random numbers under them, and the H.264 and H.265 parsers that decide which bytes of a frame stay clear.
CRYPTO_FILES='^DEPS$|^api/crypto/|RTCFrameCryptor|frame_transformer|sframe|dtls|srtp|^common_video/h26[45]/'
CRYPTO_FILES+='|^rtc_base/(openssl|boringssl|ssl|crypto_random|message_digest|rtc_certificate)'

old="$(sed -n 's/^FORK_COMMIT=//p' "$1")"
[ -n "$old" ] || { echo "no FORK_COMMIT in $1" >&2; exit 1; }
if [ "$old" = "$FORK_COMMIT" ]; then
  echo "The pin does not move: $FORK_COMMIT"
  exit 0
fi

REPO="$(mktemp -d)"
trap 'rm -rf "$REPO"' EXIT
partial_clone "$REPO" "$FORK_URL"
fetch_partial "$REPO" 1 "$old" "$FORK_COMMIT"
compare() { git -C "$REPO" diff --no-color --no-ext-diff --no-textconv --no-renames --text "$@" "$old" "$FORK_COMMIT"; }

names="$(compare --name-only)"
crypto="$(grep -iE "$CRYPTO_FILES" <<< "$names" || true)"

# The diff is text by other people. GitHub reads commands in the log ("::..."), so it must not listen meanwhile.
token="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
if [ -n "${GITHUB_ACTIONS:-}" ]; then
  [ -z "$crypto" ] ||
    echo "::warning title=crypto review::$(wc -l <<< "$crypto" | tr -d ' ') changed file(s) of the pinned source need a crypto review; the job log lists them"
  echo "::stop-commands::$token"
fi
echo "The pin moves from $old to $FORK_COMMIT"
if [ -n "$crypto" ]; then
  echo "These files need a crypto review:"
  awk '{print "  " $0}' <<< "$crypto"
else
  echo "No changed file needs a crypto review"
fi
echo "Changed files: $(wc -l <<< "$names" | tr -d ' ')"
compare --stat=150
compare
[ -z "${GITHUB_ACTIONS:-}" ] || echo "::$token::"
