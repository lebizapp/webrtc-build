#!/usr/bin/env bash
# Checks that the source is Google's plus our commits and nothing else: FORK_COMMIT of our public fork is WEBRTC_COMMIT with
# exactly the commits of fork-commits.txt on top, one after another, and the first of them adds LiveKit's files unmodified
# (cryptor-files.sha256). A commit SHA fixes every file and all history below it, so this covers the whole difference to Google.
#   verify-source.sh           the build checkout in $WORK/src (sync.sh and build-slice.sh run it)
#   verify-source.sh --fetch   the pins, in a temporary clone without the other files (a few MB). sync.sh runs it before every
#                              download. It also checks that
#                              - FORK_COMMIT is on FORK_BRANCH: GitHub serves the commits of everybody's forks of this
#                                repository under our URL too, so a SHA alone does not say that it is ours;
#                              - Google has WEBRTC_COMMIT on this release branch: otherwise a commit of ours, pinned as the
#                                base, would be missing in fork-commits.txt and pass as Google's.
#   verify-source.sh --ci      the same for what may be merged. FORK_BRANCH is our release branch, not work in progress; and
#                              LiveKit has the files of cryptor-files.sha256 at LK_COMMIT, on LK_BRANCH: the other modes
#                              compare the list only with our own commit, which the same pull request may have changed
set -euo pipefail

# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

fail() {
  echo "verify-source: $*" >&2
  exit 1
}

MODE="${1:-checkout}"
case "$MODE" in checkout | --fetch | --ci) ;; *) fail "unknown argument $MODE" ;; esac
if [ "$MODE" = "--ci" ] && [ "$FORK_BRANCH" != "lebiz/m$WEBRTC_MILESTONE" ]; then
  fail "FORK_BRANCH is $FORK_BRANCH; on main it must be lebiz/m$WEBRTC_MILESTONE"
fi

# In both read loops, `|| [ -n ... ]` keeps a last line that has no newline at its end: `read` returns false for it.
SHAS=()
SUBJECTS=()
while read -r sha subject || [ -n "$sha" ]; do
  case "$sha" in '' | '#'*) continue ;; esac
  SHAS+=("$sha")
  SUBJECTS+=("$subject")
done < "$HERE/fork-commits.txt"
[ "${#SHAS[@]}" -gt 0 ] || fail "no commits in fork-commits.txt"
[ -s "$HERE/cryptor-files.sha256" ] || fail "cryptor-files.sha256 is empty"

# Every file of cryptor-files.sha256, as it is in a commit, has the listed hash.
check_livekit_files() { # folder commit name
  local expected path actual
  while read -r expected path || [ -n "$expected" ]; do
    actual="$(git -C "$1" cat-file blob "$2:$path" | shasum -a 256 | awk '{print $1}')" || fail "cannot read $path in $3"
    [ "$actual" = "$expected" ] || fail "SHA-256 mismatch for $path in $3: expected $expected, got $actual"
  done < "$HERE/cryptor-files.sha256"
}

if [ "$MODE" != checkout ]; then
  TMP="$(mktemp -d)"
  trap 'rm -rf "$TMP"' EXIT
  REPO="$TMP/fork"
  partial_clone "$REPO" "$FORK_URL"
  # Our commits and some of the branch after the pin.
  fetch_partial "$REPO" $((${#SHAS[@]} + 50)) "refs/heads/$FORK_BRANCH"
  git -C "$REPO" merge-base --is-ancestor "$FORK_COMMIT" FETCH_HEAD 2> /dev/null ||
    fail "FORK_COMMIT $FORK_COMMIT is not on $FORK_BRANCH of $FORK_URL"
else
  REPO="$SRC"
  [ -d "$REPO/.git" ] || fail "no checkout at $REPO; run sync.sh first"
  [ "$(git -C "$REPO" rev-parse HEAD)" = "$FORK_COMMIT" ] || fail "the checkout is not at FORK_COMMIT $FORK_COMMIT; run sync.sh"
  # Files that git does not track are not checked: WebRTC's own hooks leave some. A release build has none of ours, because
  # sync.sh makes it take a fresh folder.
  changes="$(git -C "$REPO" status --porcelain --untracked-files=no)" || fail "git status failed in $REPO"
  [ -z "$changes" ] || fail "$REPO has local changes; a build takes commits only"
  # gclient --no-history leaves one commit; the chain below needs ours and the one of Google under them.
  git -C "$REPO" fetch --quiet --no-tags --depth=$((${#SHAS[@]} + 1)) "$FORK_URL" "$FORK_COMMIT"
fi

last="${SHAS[$((${#SHAS[@]} - 1))]}"
[ "$last" = "$FORK_COMMIT" ] || fail "fork-commits.txt ends at $last, not at FORK_COMMIT $FORK_COMMIT"
parent="$WEBRTC_COMMIT"
for i in "${!SHAS[@]}"; do
  sha="${SHAS[$i]}"
  [ "$(git -C "$REPO" rev-parse "$sha^@" 2> /dev/null || true)" = "$parent" ] ||
    fail "commit $sha must have exactly one parent, $parent (Google's commit or the line above it in fork-commits.txt)"
  [ "$(git -C "$REPO" log -1 --format=%s "$sha")" = "${SUBJECTS[$i]}" ] ||
    fail "the subject of $sha in fork-commits.txt is not the one of the commit"
  parent="$sha"
done

# The first commit: LiveKit's files as they are at LK_COMMIT. Our changes to them are separate commits that a reviewer can read.
first="${SHAS[0]}"
[ "$(git -C "$REPO" diff-tree -r --no-commit-id --no-renames --name-only "$first" | LC_ALL=C sort)" = \
  "$(cut -c67- "$HERE/cryptor-files.sha256" | LC_ALL=C sort)" ] || fail "commit $first changes other files than cryptor-files.sha256 lists"
check_livekit_files "$REPO" "$first" "$first"

if [ "$MODE" = "--ci" ]; then
  # A clone of its own, so that the files come from LiveKit and not from our fork. Their branch gets some commits a month.
  partial_clone "$TMP/livekit" "$LK_URL"
  fetch_partial "$TMP/livekit" 1000 "refs/heads/$LK_BRANCH"
  git -C "$TMP/livekit" merge-base --is-ancestor "$LK_COMMIT" FETCH_HEAD 2> /dev/null ||
    fail "LK_COMMIT $LK_COMMIT is not on $LK_BRANCH of $LK_URL"
  check_livekit_files "$TMP/livekit" "$LK_COMMIT" "LiveKit's $LK_COMMIT"
  echo "LiveKit's files: equal to $LK_URL at $LK_COMMIT ($LK_BRANCH)"
fi

if [ "$MODE" = checkout ]; then
  echo "source ok: $FORK_COMMIT = WEBRTC_COMMIT $WEBRTC_COMMIT + ${#SHAS[@]} commits:"
else
  python3 "$HERE/webrtc_watch.py" check --branch "$WEBRTC_BRANCH_HEAD" --commit "$WEBRTC_COMMIT" ||
    fail "WEBRTC_COMMIT $WEBRTC_COMMIT is not on Google's branch-heads/$WEBRTC_BRANCH_HEAD, or a required security merge is missing"
  echo "source ok: $FORK_COMMIT = Google's $WEBRTC_COMMIT + ${#SHAS[@]} commits:"
fi
git -C "$REPO" log --reverse --format='  %h %s' "$WEBRTC_COMMIT..$FORK_COMMIT"
