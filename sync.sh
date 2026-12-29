#!/usr/bin/env bash
# Step 1: Google's build tools at their pin and the source at FORK_COMMIT, with the dependencies that its DEPS file pins.
# It takes a folder that does not exist yet: a file somebody left in an old one would go into the build unseen.
set -euo pipefail

# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

[ ! -e "$WORK" ] || { echo "$WORK exists; a build takes a fresh folder (WEBRTC_WORK)." >&2; exit 1; }
mkdir -p "$WORK"
disk "$MIN_GB_SYNC" "the sync"
use_xcode
# Before the long download: the pin is on our branch and is a commit of Google's release plus exactly our commits.
"$HERE/verify-source.sh" --fetch

cd "$WORK"
git clone --quiet --no-checkout "$DEPOT_TOOLS_URL" depot_tools
git -C depot_tools checkout --quiet --detach "$DEPOT_TOOLS_COMMIT"
bootstrap_depot_tools "$WORK/depot_tools"

# No history: only the files of the pinned commits.
cat > .gclient <<GCLIENT
solutions = [{"name": "src", "url": "$FORK_URL", "deps_file": "DEPS", "managed": False, "custom_deps": {}}]
target_os = ["ios", "mac"]
GCLIENT
gclient sync --no-history --nohooks -D --force --reset --revision "src@$FORK_COMMIT"
"$HERE/verify-source.sh"

# One hook downloads 1.5 GB of test videos for the .sha1 files in resources/. The hook has no name to turn it off by, so the
# folder is away while the hooks run.
disk "$MIN_GB_HOOKS" "the hooks"
mv src/resources resources-away
gclient runhooks
rm -rf src/resources
mv resources-away src/resources

# gn and siso call the copy inside the checkout.
bootstrap_depot_tools "$SRC/third_party/depot_tools"
echo "checkout: $(du -sk src | awk '{printf "%.1f", $1 / 1048576}') GB at $FORK_COMMIT ($FORK_BRANCH)"
