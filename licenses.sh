#!/usr/bin/env bash
# Writes THIRD-PARTY-LICENSES.md for a GN output folder of the checkout into its folder licenses/: every library that GN links into
# the framework, with its license. WebRTC's own script does the work and fails for a library that it does not know.
#   licenses.sh <output folder, relative to $SRC>
set -euo pipefail

# shellcheck source=common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
cd "$SRC"
mkdir -p "$1/licenses"
python3 tools_webrtc/libs/generate_licenses.py --target //sdk:framework_objc "$1/licenses" "$1"
# Google's script escapes the texts for HTML (&quot;). A license is shown as it was written.
python3 -c 'import html, sys; sys.stdout.write(html.unescape(sys.stdin.read()))' \
  < "$1/licenses/LICENSE.md" > "$1/licenses/THIRD-PARTY-LICENSES.md"
# These are in every build of this recipe: a list without one of them is not complete.
for library in webrtc abseil-cpp boringssl libsrtp libvpx libyuv opus; do
  grep -qx "# $library" "$1/licenses/THIRD-PARTY-LICENSES.md" || {
    echo "The licenses lack $library." >&2
    exit 1
  }
done
echo "licenses: $(sed -n 's/^# //p' "$1/licenses/THIRD-PARTY-LICENSES.md" | tr '\n' ' ')"
