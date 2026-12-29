#!/usr/bin/env bash
# Prints how two WebRTC.xcframework folders differ: files, headers, Info.plist, symbols, load commands, sizes, and whether the code
# is the same byte for byte (same-code.py). It judges nothing.
#   compare-xcframework.sh <old WebRTC.xcframework> <new WebRTC.xcframework>
set -euo pipefail
OLD="$1" NEW="$2"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# diff ends with 1 for "different", which is an answer here, and with 2 for an error.
compare() { # title old-file new-file
  local code=0
  diff -U0 "$2" "$3" > "$TMP/diff" || code=$?
  [ "$code" -le 1 ] || return "$code"
  if [ "$code" -eq 0 ]; then
    echo "$1: the same ($(wc -l < "$2" | tr -d ' ') lines)"
  else
    echo "$1: DIFFERENT, $(grep -c '^-[^-]' "$TMP/diff" || true) only in the old, $(grep -c '^+[^+]' "$TMP/diff" || true) only in the new"
    grep '^[-+][^-+]' "$TMP/diff" | head -60 | sed 's/^/    /'
  fi
}

facts() { # framework folder prefix
  local binary="$1/WebRTC" out="$TMP/$2"
  (cd "$1" && find . -type f ! -path './_CodeSignature/*' | LC_ALL=C sort) > "$out.files"
  (cd "$1" && find Headers Modules PrivacyInfo.xcprivacy -type f -exec shasum -a 256 {} + | LC_ALL=C sort -k2) > "$out.headers"
  plutil -convert xml1 -o "$out.info" "$1/Info.plist"
  nm -gU "$binary" | awk '{print $2, $3}' | LC_ALL=C sort > "$out.exported"
  nm -u "$binary" | LC_ALL=C sort > "$out.imported"
  otool -L "$binary" | tail -n +2 | LC_ALL=C sort > "$out.libraries"
  vtool -show-build "$binary" | awk '/platform|minos|sdk/ {print $1, $2}' > "$out.versions"
  size -m "$binary" | awk '/^Segment/ {print $2, $3}' > "$out.segments"
}

for slice in ios-arm64 ios-arm64-simulator; do
  echo "== $slice"
  facts "$OLD/$slice/WebRTC.framework" old
  facts "$NEW/$slice/WebRTC.framework" new
  compare "files" "$TMP/old.files" "$TMP/new.files"
  compare "headers, module map, privacy manifest (SHA-256)" "$TMP/old.headers" "$TMP/new.headers"
  compare "Info.plist" "$TMP/old.info" "$TMP/new.info"
  compare "exported symbols" "$TMP/old.exported" "$TMP/new.exported"
  compare "imported symbols" "$TMP/old.imported" "$TMP/new.imported"
  compare "linked libraries" "$TMP/old.libraries" "$TMP/new.libraries"
  compare "platform, minimum iOS, SDK" "$TMP/old.versions" "$TMP/new.versions"
  old="$(stat -f %z "$OLD/$slice/WebRTC.framework/WebRTC")"
  new="$(stat -f %z "$NEW/$slice/WebRTC.framework/WebRTC")"
  awk -v old="$old" -v new="$new" 'BEGIN {printf "size: %d -> %d bytes (%+.2f %%)\n", old, new, (new - old) * 100 / old}'
  paste -d' ' "$TMP/old.segments" "$TMP/new.segments" | awk '{print "    " $1, $2, "->", $4}'
  python3 "$HERE/same-code.py" "$OLD/$slice/WebRTC.framework/WebRTC" "$NEW/$slice/WebRTC.framework/WebRTC" || true
done
