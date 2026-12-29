#!/usr/bin/env bash
# shellcheck disable=SC2034 # the variables are used by the scripts that source this file
# Shared by the scripts in this directory: pins, paths and the GN arguments of both slices. Source it, do not run it.
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=versions.env
source "$HERE/versions.env"

WORK="${WEBRTC_WORK:-$HOME/webrtc-work}"
SRC="$WORK/src"
DIST="$WORK/dist"
export DEPOT_TOOLS_UPDATE=0 # a self-updating depot_tools would defeat DEPOT_TOOLS_COMMIT
export PATH="$WORK/depot_tools:$PATH"

# The GN arguments of both slices; the README says why.
COMMON_ARGS=(
  'target_os="ios"'
  'ios_enable_code_signing=false'
  "ios_deployment_target=\"$IOS_DEPLOYMENT_TARGET\""
  'is_debug=false'
  'is_component_build=false'
  'rtc_include_tests=false'
  'rtc_build_examples=false'
  'rtc_build_tools=false'
  'rtc_enable_protobuf=false'
  'use_rtti=true'
  'rtc_use_h264=false'
  'rtc_libvpx_build_vp9=false'
  'enable_libaom=false'
  'rtc_include_dav1d_in_internal_decoder_factory=false'
  'rtc_enable_objc_symbol_export=true'
  'optimize_for_size=true'
  'enable_dsyms=true'
  'enable_stripping=true'
  'strip_absolute_paths_from_debug_symbols=true'
  'treat_warnings_as_errors=true'
  'use_lld=true'
  'use_siso=true'
)

# Prints the free disk, and stops below a limit: a full disk then ends the job with one clear line, not in the middle of a link.
disk() { # limit in GB, what comes next
  local free
  free="$(df -g "$WORK" | awk 'NR==2 {print $4}')"
  echo "disk: $free GB free before $2 (limit $1 GB)"
  [ "$free" -ge "$1" ] || {
    echo "Too little free disk for $2." >&2
    return 1
  }
}

# Uses the pinned Xcode and refuses every other build of it.
use_xcode() {
  export DEVELOPER_DIR="$XCODE_APP/Contents/Developer"
  local version
  version="$(xcodebuild -version | tr '\n' ' ')"
  case "$version" in *"Build version $XCODE_BUILD "*) ;; *)
    echo "The build needs Xcode build $XCODE_BUILD, not: $version" >&2
    return 1
    ;;
  esac
  TOOLCHAIN="macOS $(sw_vers -productVersion), ${version% }, iPhoneOS SDK $(xcrun --sdk iphoneos --show-sdk-version)"
  echo "toolchain: $TOOLCHAIN"
}

# The commit of this recipe, for the lock file. A changed or unknown checkout is named as such and cannot pass for a commit.
recipe_commit() {
  local commit changes
  if commit="$(git -C "$HERE" rev-parse HEAD)" && changes="$(git -C "$HERE" status --porcelain)"; then
    echo "$commit${changes:+-changed}"
  else
    echo unknown
  fi
}

# A fresh copy of depot_tools has no python of its own yet, and with the self-update off nothing else gets it. Google's script
# works only from inside the folder: from outside it prints an error, does nothing and still ends with 0. So check the result.
bootstrap_depot_tools() { # folder
  [ -f "$1/python3_bin_reldir.txt" ] || (cd "$1" && ./ensure_bootstrap)
  [ -f "$1/python3_bin_reldir.txt" ] || {
    echo "The tools in $1 did not get their own python." >&2
    return 1
  }
}

# An empty clone. It fetches the contents of a file only when a command reads it, so it stays at a few MB.
partial_clone() { # folder url
  git init --quiet "$1"
  git -C "$1" remote add origin "$2"
  git -C "$1" config remote.origin.promisor true
}
fetch_partial() { # folder depth ref-or-commit...
  local folder="$1" depth="$2"
  shift 2
  git -C "$folder" fetch --quiet --no-tags --depth="$depth" --filter=blob:none origin "$@"
}
