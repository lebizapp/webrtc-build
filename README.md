# webrtc-build
Builds `WebRTC.xcframework` for iOS (device and simulator, arm64) from Google's WebRTC plus the commits of
[lebizapp/webrtc](https://github.com/lebizapp/webrtc), on GitHub's own runners. This repository holds the recipe and its pins, no
WebRTC source.

## What is built
`versions.env` pins everything by commit: Google's release commit, our branch on top of it, LiveKit's frame cryptor, Google's build
tools and the Xcode build. `verify-source.sh` refuses a source that is anything else than:
- a commit of Google's release branch that has the security fixes of `required-security-merges.txt`,
- plus exactly the commits of `fork-commits.txt`,
- the first of which adds LiveKit's files unmodified (`cryptor-files.sha256`, compared with LiveKit's repository in the checks).

| Step | Script | Output |
|---|---|---|
| 1 | `sync.sh` | the source and its dependencies in a fresh folder (`WEBRTC_WORK`, default `~/webrtc-work`) |
| 2 | `build-slice.sh device`, `build-slice.sh simulator` | one framework each, with its debug symbols, from the same checkout |
| 3 | `assemble.sh` | `WebRTC.xcframework.zip`, `WebRTC-dSYMs.tar.xz`, `webrtc.lock` (what it was built from), `SHA256SUMS` |

Each script prints the free disk and stops below the limits of `versions.env`. `audit-framework.sh` fails a framework that lacks the
frame cryptor, the simulcast encoder or VideoToolbox, that contains a software H.264 encoder, or that needs a newer iOS.

## Checking a binary
The `build` workflow runs only by hand and only on `main`. One job builds; the other one, which has no checkout and runs no code of the
build, signs the SHA-256 of the three files. For a file from a run of commit `<commit>` of this repository:

```bash
gh attestation verify WebRTC.xcframework.zip --repo lebizapp/webrtc-build \
  --signer-workflow lebizapp/webrtc-build/.github/workflows/build.yml \
  --signer-digest <commit> --source-digest <commit> --source-ref refs/heads/main --deny-self-hosted-runners
```

This proves which recipe made the file and where it ran. The recipe names the source; read it at that commit.

**Building it again gives the same code.** With the same pins and the same Xcode build, two builds on different machines differed only in
the UUID that the linker gives every build, in the simulator's ad hoc signature over it, and in the macOS build number in `Info.plist`
(measured on 2026-12-29). So anybody can check a binary by building it: `compare-xcframework.sh <theirs> <yours>` prints how two
frameworks differ and says whether the code is the same. The zip files never have the same checksum.

## GN arguments (`common.sh`)
| Argument | Why |
|---|---|
| `rtc_use_h264=false` | no software H.264. On Apple systems the encoder and decoder are VideoToolbox classes, which this does not turn off |
| `rtc_libvpx_build_vp9=false`, `enable_libaom=false`, `rtc_include_dav1d_in_internal_decoder_factory=false` | no VP9 and AV1: less code that parses video from the network |
| `use_rtti=true` | the Objective-C layer and the cryptor's observers need it |
| `rtc_enable_objc_symbol_export=true` | the classes are exported from the framework |
| `optimize_for_size=true` | a smaller binary |
| `enable_dsyms=true`, `enable_stripping=true`, `strip_absolute_paths_from_debug_symbols=true` | debug symbols next to the binary, not in it |
| `is_debug=false`, `treat_warnings_as_errors=true`, `use_lld=true`, `use_siso=true` | a release build, as in WebRTC's own iOS script |

## Changing a pin
By pull request. The `check` workflow runs the tests (`python3 -m unittest`), verifies the source and prints the whole difference
between the old and the new source, with a warning for files that need a crypto review.

1. `python3 webrtc_watch.py cves --since <date>` lists WebRTC's security fixes in Chrome releases, `merges --branch <N>` what Google
   merged into a release branch, `lk --since <date>` LiveKit's changes to the cryptor.
2. Set the commits in `versions.env` and the list in `fork-commits.txt`; a new security fix goes to `required-security-merges.txt`.
3. `./verify-source.sh --ci`

## Licenses
The scripts: BSD 3-Clause (`LICENSE`). The framework: `NOTICE`, and `THIRD-PARTY-LICENSES.md` inside it, which WebRTC's own
`generate_licenses.py` writes from what GN links. An app that ships the framework has to show both.
