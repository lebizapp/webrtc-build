"""Offline tests of sync.sh: a stand-in for Google's gclient, for macOS's tools and for the free disk.
  python3 -m unittest test_sync
"""
import os
import unittest

from fork_fixture import ForkFixture

# Does what `gclient sync --no-history` and `gclient runhooks` do as far as sync.sh relies on it, and writes down what it saw.
GCLIENT = """#!/bin/bash
set -e
echo "gclient $*" >> "$SEEN"
if [ "$1" = sync ]; then
  git init --quiet src
  git -C src remote add origin "$(sed -n 's/.*"url": "\\([^"]*\\)".*/\\1/p' .gclient)"
  git -C src fetch --quiet --depth=1 origin "${10#src@}"
  git -C src checkout --quiet --detach FETCH_HEAD
  mkdir -p src/third_party/depot_tools
  cp depot_tools/ensure_bootstrap src/third_party/depot_tools/
else
  [ ! -e src/resources ] || echo "the hooks saw resources" >> "$SEEN"
  mkdir -p src/resources && touch src/resources/left-by-a-hook
fi
"""
# Google's script looks for its files relative to its own folder after it has entered it: called by a relative path from
# elsewhere it finds nothing, prints an error and still ends with 0.
BOOTSTRAP = """#!/bin/bash
case "$0" in ./ensure_bootstrap | /*) ;; *) echo "No such file or directory" >&2; exit 0 ;; esac
[ -z "$BROKEN_BOOTSTRAP" ] || exit 0
cd "$(dirname "$0")"
echo "bootstrap in $PWD" >> "$SEEN"
touch python3_bin_reldir.txt
"""
TOOLS = {
    "df": 'echo "Filesystem 1G-blocks Used Available"; echo "/dev/disk1 200 100 $FREE_GB"',
    "xcodebuild": 'echo "Xcode 27.2"; echo "Build version $FOUND_XCODE"',
    "xcrun": "echo 27.2",
    "sw_vers": "echo 27.0.1",
}


class SyncTests(ForkFixture):
    def setUp(self):
        super().setUp()
        root = self.recipe.parent
        self.work, self.seen, self.tools = root / "work", root / "seen.txt", root / "tools"
        depot = root / "depot"
        self.git(None, "init", "--quiet", str(depot))
        for name, text in (("gclient", GCLIENT), ("ensure_bootstrap", BOOTSTRAP)):
            (depot / name).write_text(text)
            (depot / name).chmod(0o755)
        self.pins = {"DEPOT_TOOLS_URL": f'"file://{depot}"', "DEPOT_TOOLS_COMMIT": self.commit("Tools", {}, depot)}
        self.commit("Newer tools", {"gclient": b"#!/bin/bash\necho 'not the pinned tools' >&2\nexit 1\n"}, depot)
        self.pin(self.ours, [self.livekit, self.ours], **self.pins)
        self.tools.mkdir()
        for name, text in TOOLS.items():
            (self.tools / name).write_text(f"#!/bin/bash\n{text}\n")
            (self.tools / name).chmod(0o755)

    def sync(self, **env):
        settings = {"PATH": f"{self.tools}{os.pathsep}{os.environ['PATH']}", "SEEN": str(self.seen), "FREE_GB": "40",
                    "FOUND_XCODE": self.value("XCODE_BUILD"), **env}
        return self.run_script("sync.sh", **settings)

    def assert_stopped_before_any_download(self, words, result):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(words, result.stderr)
        self.assertFalse((self.work / "depot_tools").exists())

    def test_the_checkout_is_the_pinned_commit_from_the_pinned_tools(self):
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(self.src, "rev-parse", "HEAD"), self.ours)
        seen = self.seen.read_text()
        self.assertIn(f"gclient sync --no-history --nohooks -D --force --reset --revision src@{self.ours}", seen)

    def test_both_copies_of_the_tools_get_their_python(self):
        self.assertEqual(self.sync().returncode, 0)
        for folder in (self.work / "depot_tools", self.src / "third_party/depot_tools"):
            self.assertTrue((folder / "python3_bin_reldir.txt").exists(), folder)

    def test_tools_that_did_not_get_their_python_stop_before_the_source_is_downloaded(self):
        result = self.sync(BROKEN_BOOTSTRAP="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("did not get their own python", result.stderr)
        self.assertFalse(self.src.exists())

    def test_the_hooks_do_not_see_the_list_of_test_videos_and_the_checkout_gets_it_back(self):
        self.assertEqual(self.sync().returncode, 0)
        seen = self.seen.read_text()
        self.assertIn("gclient runhooks", seen)
        self.assertNotIn("the hooks saw resources", seen)
        self.assertEqual(os.listdir(self.src / "resources"), ["video.yuv.sha1"])
        self.assertEqual(self.git(self.src, "status", "--porcelain", "--untracked-files=no"), "")

    def test_the_free_disk_is_printed_before_each_step(self):
        lines = [line for line in self.sync().stdout.splitlines() if line.startswith("disk: ")]
        self.assertEqual([line.split(" before ")[1].split(" (")[0] for line in lines], ["the sync", "the hooks"])

    def test_too_little_disk_stops_before_any_download(self):
        self.assert_stopped_before_any_download("Too little free disk", self.sync(FREE_GB="19"))

    def test_another_xcode_stops_before_any_download(self):
        self.assert_stopped_before_any_download("needs Xcode build", self.sync(FOUND_XCODE="27A1"))

    def test_a_source_that_does_not_verify_stops_before_any_download(self):
        self.pin(self.ours, [self.ours], **self.pins)
        self.assert_stopped_before_any_download("verify-source:", self.sync())

    def test_a_folder_that_was_used_before_is_refused(self):
        self.work.mkdir()
        self.assert_stopped_before_any_download("takes a fresh folder", self.sync())


if __name__ == "__main__":
    unittest.main()
