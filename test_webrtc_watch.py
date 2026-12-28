"""Offline tests of `webrtc_watch.py check`: the security merges are looked up at Google, on Google's release branch.
  python3 -m unittest test_webrtc_watch
"""
import argparse
import contextlib
import io
import unittest
import urllib.error
from unittest import mock

import webrtc_watch

COMMIT = "e" * 40


class CheckTests(unittest.TestCase):
    def check(self, titles, not_on_branch=(), commit=COMMIT):
        """Runs `check` against a fake Gitiles whose history has these titles; returns the exit code and the asked URLs."""
        asked = []

        def gitiles(url):
            asked.append(url)
            subjects = not_on_branch if f"8154..{COMMIT}" in url else titles
            return {"log": [{"commit": "a" * 40, "message": f"{subject}\n\nBug: none"} for subject in subjects]}

        with mock.patch.object(webrtc_watch, "gitiles_json", gitiles), contextlib.redirect_stdout(io.StringIO()):
            return webrtc_watch.cmd_check(argparse.Namespace(branch="8154", commit=commit)), asked

    def test_a_commit_of_the_release_branch_with_every_merge_passes_and_only_google_is_asked(self):
        code, asked = self.check(webrtc_watch.required_titles())
        self.assertEqual(code, 0)
        self.assertTrue(asked)
        self.assertTrue(all(url.startswith("https://webrtc.googlesource.com/src/") for url in asked), asked)

    def test_a_missing_merge_fails(self):
        self.assertEqual(self.check(webrtc_watch.required_titles()[1:])[0], 1)

    def test_a_commit_that_is_not_on_the_release_branch_fails_even_with_every_merge(self):
        self.assertEqual(self.check(webrtc_watch.required_titles(), not_on_branch=["Not released"])[0], 1)

    def test_a_commit_that_google_does_not_know_fails_and_other_errors_are_not_swallowed(self):
        for code, expected in ((404, 1), (500, None)):
            error = urllib.error.HTTPError("https://webrtc.googlesource.com/src", code, "", None, None)
            with mock.patch.object(webrtc_watch, "gitiles_json", side_effect=error), contextlib.redirect_stdout(io.StringIO()):
                args = argparse.Namespace(branch="8154", commit=COMMIT)
                if expected is None:
                    self.assertRaises(urllib.error.HTTPError, webrtc_watch.cmd_check, args)
                else:
                    self.assertEqual(webrtc_watch.cmd_check(args), expected)

    def test_without_a_commit_the_tip_of_the_branch_is_checked(self):
        code, asked = self.check(webrtc_watch.required_titles(), commit=None)
        self.assertEqual(code, 0)
        self.assertTrue(all("refs/branch-heads/8154" in url for url in asked), asked)


if __name__ == "__main__":
    unittest.main()
