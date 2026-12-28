"""The repositories that the tests of the scripts share: a small "Google", our "fork" of it, "LiveKit",
and the pins."""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIVEKIT = {"api/cryptor.cc": b"cryptor\n", "sdk/with space+Private.h": b"header\n"}
# Stands in for webrtc_watch.py, which asks Google over the network: Google's release branch is the branch `google` here.
GOOGLE = '''import subprocess, sys
check, _, branch, _, commit = sys.argv[1:]
assert (check, branch) == ("check", "{branch_head}"), sys.argv
sys.exit(subprocess.run(["git", "-C", "{fork}", "merge-base", "--is-ancestor", commit, "google"]).returncode)
'''


class ForkFixture(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve() / "web rtc"  # a space: the paths must be quoted
        self.recipe, self.src, self.fork = root / "recipe", root / "work" / "src", root / "fork"
        self.livekit_repo = root / "livekit"
        self.recipe.mkdir(parents=True)
        for name in ("common.sh", "sync.sh", "verify-source.sh", "pin-diff.sh"):
            shutil.copy(HERE / name, self.recipe / name)
        self.versions = (HERE / "versions.env").read_text(encoding="utf-8")
        (self.recipe / "webrtc_watch.py").write_text(GOOGLE.format(branch_head=self.value("WEBRTC_BRANCH_HEAD"), fork=self.fork))
        self.branch = f"lebiz/m{self.value('WEBRTC_MILESTONE')}"
        for repo, branch in ((self.fork, self.branch), (self.livekit_repo, self.value("LK_BRANCH"))):
            self.git(None, "init", "--quiet", "--initial-branch", branch, str(repo))
            self.git(repo, "config", "uploadpack.allowAnySHA1InWant", "true")
            self.git(repo, "config", "uploadpack.allowFilter", "true")
        self.livekit_pin = self.commit("The cryptor", {**LIVEKIT, "README.md": b"other files\n"}, self.livekit_repo)
        self.commit("LiveKit goes on", {"api/cryptor.cc": b"newer cryptor\n"}, self.livekit_repo)
        self.commit("Google 1", {"BUILD.gn": b"one\n", "resources/video.yuv.sha1": b"0\n"})
        self.base = self.commit("Google 2", {"BUILD.gn": b"two\n"})
        self.git(self.fork, "branch", "google")
        self.livekit = self.commit("Add LiveKit's files", LIVEKIT)
        self.ours = self.commit("Register the files", {"BUILD.gn": b"three\n"})
        self.files = self.recipe / "cryptor-files.sha256"
        self.list_livekit_files(LIVEKIT)
        self.pin(self.ours, [self.livekit, self.ours])

    def value(self, key):
        return re.search(rf"(?m)^{key}=(.*)$", self.versions).group(1)

    def git(self, folder, *args):
        where = ["-C", str(folder)] if folder else []
        settings = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
        return subprocess.run(["git", *where, *settings, *args], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, subject, files, repo=None):
        repo = repo or self.fork
        for name, data in files.items():
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_bytes(data)
        self.git(repo, "add", "--all")
        self.git(repo, "commit", "--quiet", "-m", subject)
        return self.git(repo, "rev-parse", "HEAD")

    def list_livekit_files(self, files):
        self.files.write_text("".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in files.items()))

    def start_branch(self, name, commit):
        self.git(self.fork, "checkout", "--quiet", "-b", name, commit)

    def pin(self, tip, commits, base=None, branch=None, livekit=None, **others):
        """The pins of the build: versions.env with our values, and the list of our commits."""
        text = self.versions
        branch = branch or self.git(self.fork, "branch", "--show-current")
        for key, value in (("WEBRTC_COMMIT", base or self.base), ("FORK_COMMIT", tip), ("FORK_BRANCH", branch),
                           ("FORK_URL", f'"file://{self.fork}"'), ("LK_COMMIT", livekit or self.livekit_pin),
                           ("LK_URL", f'"file://{self.livekit_repo}"'), *others.items()):
            text, count = re.subn(rf"(?m)^{key}=.*$", lambda _, line=f"{key}={value}": line, text)
            self.assertEqual(count, 1, key)
        (self.recipe / "versions.env").write_text(text, encoding="utf-8")
        listing = "".join(f"{sha} {self.git(self.fork, 'log', '-1', '--format=%s', sha)}\n" for sha in commits)
        (self.recipe / "fork-commits.txt").write_text(f"# a comment\n\n{listing}")

    def run_script(self, script, *args, **env):
        settings = {"PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.recipe),
                    "TMPDIR": tempfile.gettempdir(), "WEBRTC_WORK": str(self.src.parent), **env}
        return subprocess.run(["bash", str(self.recipe / script), *args], env=settings, capture_output=True, text=True)
