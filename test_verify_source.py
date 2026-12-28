"""Offline tests of verify-source.sh on small local repositories (fork_fixture.py).
  python3 -m unittest test_verify_source
"""
import shutil
import unittest

from fork_fixture import LIVEKIT, ForkFixture


class VerifySourceTests(ForkFixture):
    def setUp(self):
        super().setUp()
        self.git(None, "clone", "--quiet", str(self.fork), str(self.src))

    def move_checkout(self, commit):
        self.git(self.src, "fetch", "--quiet", "origin", commit)
        self.git(self.src, "checkout", "--quiet", "--detach", commit)

    def assert_accepted(self, *args):
        result = self.run_script("verify-source.sh", *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("source ok", result.stdout)

    def assert_refused(self, words, *args):
        result = self.run_script("verify-source.sh", *args)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("source ok", result.stdout)
        self.assertIn(words, result.stderr)

    def test_the_pinned_source_passes_in_every_mode(self):
        for args in ((), ("--fetch",), ("--ci",)):
            with self.subTest(args):
                self.assert_accepted(*args)

    def test_an_unknown_argument_is_refused(self):
        self.assert_refused("unknown argument", "--fetsh")

    def test_a_checkout_without_history_gets_the_commits_it_needs(self):
        """gclient --no-history leaves one commit: the check fetches ours and the one of Google under them."""
        shutil.rmtree(self.src)
        self.git(None, "init", "--quiet", str(self.src))
        self.git(self.src, "remote", "add", "origin", f"file://{self.fork}")
        self.git(self.src, "fetch", "--quiet", "--depth=1", "origin", self.ours)
        self.git(self.src, "checkout", "--quiet", "--detach", self.ours)
        self.assert_accepted()
        self.assertEqual(self.git(self.src, "rev-list", "--count", "HEAD"), "3")

    # Google's commit

    def test_a_commit_hidden_under_livekits_and_called_googles_is_refused(self):
        self.start_branch("hidden", self.base)
        hidden = self.commit("Google 3", {"BUILD.gn": b"hidden change\n"})
        livekit = self.commit("Add LiveKit's files", LIVEKIT)
        ours = self.commit("Register the files", {"BUILD.gn": b"three\n"})
        self.git(self.fork, "branch", "--force", self.branch, ours)
        self.pin(ours, [livekit, ours], base=hidden, branch=self.branch)
        self.assert_refused("not on Google's branch-heads", "--fetch")
        self.assert_refused("not on Google's branch-heads", "--ci")

    def test_a_check_that_cannot_ask_google_is_refused(self):
        (self.recipe / "webrtc_watch.py").write_text("raise OSError('no network')\n")
        self.assert_refused("not on Google's branch-heads", "--fetch")

    def test_another_base_than_the_parent_of_the_first_commit_is_refused(self):
        self.pin(self.ours, [self.livekit, self.ours], base=self.git(self.fork, "rev-parse", f"{self.base}~1"))
        self.assert_refused("must have exactly one parent")
        self.assert_refused("must have exactly one parent", "--fetch")

    # Our branch

    def test_a_pin_stays_valid_after_the_branch_moves_on(self):
        self.commit("A later fix", {"BUILD.gn": b"four\n"})
        self.assert_accepted("--fetch")

    def test_a_commit_outside_our_branch_is_refused(self):
        self.start_branch("somebody-else", self.ours)
        other = self.commit("Looks like ours", {"BUILD.gn": b"four\n"})
        self.pin(other, [self.livekit, self.ours, other], branch=self.branch)
        self.assert_refused("is not on", "--fetch")

    def test_a_branch_with_work_in_progress_can_be_built_but_not_merged(self):
        self.start_branch("fix/topic", self.ours)
        fix = self.commit("Fix a call bug", {"BUILD.gn": b"four\n"})
        self.pin(fix, [self.livekit, self.ours, fix])
        self.assert_accepted("--fetch")
        self.assert_refused(f"must be {self.branch}", "--ci")

    # The checkout

    def test_a_checkout_at_another_commit_is_refused(self):
        self.move_checkout(self.livekit)
        self.assert_refused("not at FORK_COMMIT")

    def test_a_changed_file_in_the_checkout_is_refused(self):
        (self.src / "BUILD.gn").write_bytes(b"local change\n")
        self.assert_refused("local changes")

    def test_a_git_status_that_fails_is_not_taken_for_no_changes(self):
        (self.src / "BUILD.gn").write_bytes(b"local change\n")
        (self.src / ".git" / "index").write_bytes(b"broken")
        self.assert_refused("git status failed")

    # Our commits

    def test_a_commit_that_is_not_in_the_list_is_refused(self):
        extra = self.commit("Not reviewed", {"BUILD.gn": b"four\n"})
        self.pin(extra, [self.livekit, self.ours])
        self.move_checkout(extra)
        self.assert_refused("fork-commits.txt ends at")

    def test_a_commit_missing_in_the_middle_of_the_list_is_refused(self):
        tip = self.commit("Fix a call bug", {"BUILD.gn": b"four\n"})
        self.pin(tip, [self.livekit, tip])
        self.move_checkout(tip)
        self.assert_refused("must have exactly one parent")

    def test_a_merge_is_refused(self):
        self.start_branch("side", self.livekit)
        self.commit("Side", {"side.txt": b"side\n"})
        self.start_branch("merged", self.ours)
        self.git(self.fork, "merge", "--quiet", "--no-ff", "-m", "Merge", "side")
        merge = self.git(self.fork, "rev-parse", "HEAD")
        self.pin(merge, [self.livekit, self.ours, merge])
        self.assert_refused("must have exactly one parent", "--fetch")

    def test_a_subject_that_differs_from_the_commit_is_refused(self):
        listing = self.recipe / "fork-commits.txt"
        listing.write_text(listing.read_text().replace("Register the files", "Harmless words"))
        self.assert_refused("subject")

    def test_an_empty_list_is_refused(self):
        (self.recipe / "fork-commits.txt").write_text("# nothing\n")
        self.assert_refused("no commits")

    def test_the_last_commit_counts_without_a_final_newline(self):
        listing = self.recipe / "fork-commits.txt"
        listing.write_text(listing.read_text().rstrip("\n"))
        self.assert_accepted()

    # LiveKit's files

    def test_livekit_files_changed_inside_the_first_commit_are_refused(self):
        self.start_branch("changed", self.base)
        first = self.commit("Add LiveKit's files", {**LIVEKIT, "api/cryptor.cc": b"weaker cryptor\n"})
        self.pin(first, [first])
        self.assert_refused("SHA-256 mismatch for api/cryptor.cc", "--fetch")

    def test_a_wrong_last_hash_is_refused_with_and_without_a_final_newline(self):
        self.start_branch("changed", self.base)
        first = self.commit("Add LiveKit's files", {**LIVEKIT, "sdk/with space+Private.h": b"weaker header\n"})
        self.pin(first, [first])
        for text in (self.files.read_text(), self.files.read_text().rstrip("\n")):
            self.files.write_text(text)
            self.assert_refused("SHA-256 mismatch for sdk/with space+Private.h", "--fetch")

    def test_files_that_are_not_livekits_are_refused_even_when_the_list_and_our_commit_agree(self):
        weaker = {**LIVEKIT, "sdk/with space+Private.h": b"weaker header\n"}
        self.start_branch("changed", self.base)
        first = self.commit("Add LiveKit's files", weaker)
        self.git(self.fork, "branch", "--force", self.branch, first)
        self.pin(first, [first], branch=self.branch)
        self.list_livekit_files(weaker)
        self.assert_refused("SHA-256 mismatch for sdk/with space+Private.h in LiveKit's", "--ci")

    def test_a_livekit_commit_outside_their_branch_is_refused(self):
        self.git(self.livekit_repo, "checkout", "--quiet", "-b", "somebody-else", self.livekit_pin)
        other = self.commit("Looks like LiveKit's", {"README.md": b"same cryptor, unknown author\n"}, self.livekit_repo)
        self.pin(self.ours, [self.livekit, self.ours], livekit=other)
        self.assert_refused(f"LK_COMMIT {other} is not on", "--ci")

    def test_a_listed_file_that_livekit_does_not_have_is_refused(self):
        self.pin(self.ours, [self.livekit, self.ours],
                 livekit=self.commit("Remove a file", {"api/cryptor.cc": b"cryptor\n"}, self.livekit_repo))
        self.assert_accepted("--ci")
        self.git(self.livekit_repo, "rm", "--quiet", "api/cryptor.cc")
        self.git(self.livekit_repo, "commit", "--quiet", "-m", "Remove a file")
        self.pin(self.ours, [self.livekit, self.ours], livekit=self.git(self.livekit_repo, "rev-parse", "HEAD"))
        self.assert_refused("api/cryptor.cc", "--ci")

    def test_another_file_inside_the_livekit_commit_is_refused(self):
        self.start_branch("more", self.base)
        first = self.commit("Add LiveKit's files", {**LIVEKIT, "BUILD.gn": b"hidden change\n"})
        self.pin(first, [first])
        self.assert_refused("other files than cryptor-files.sha256", "--fetch")

    def test_an_empty_list_of_livekit_files_is_refused(self):
        self.start_branch("empty", self.base)
        self.git(self.fork, "commit", "--quiet", "--allow-empty", "-m", "Add LiveKit's files")
        first = self.git(self.fork, "rev-parse", "HEAD")
        self.pin(first, [first])
        self.files.write_text("")
        self.assert_refused("cryptor-files.sha256 is empty", "--fetch")


if __name__ == "__main__":
    unittest.main()
