"""Offline tests of pin-diff.sh on small local repositories (fork_fixture.py).
  python3 -m unittest test_pin_diff
"""
import unittest

from fork_fixture import ForkFixture


class PinDiffTests(ForkFixture):
    def setUp(self):
        super().setUp()
        self.old = self.recipe / "old-versions.env"
        self.old.write_text((self.recipe / "versions.env").read_text())

    def diff(self, **env):
        result = self.run_script("pin-diff.sh", str(self.old), **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def move_pin(self, files, subject="Fix a call bug"):
        fix = self.commit(subject, files)
        self.pin(fix, [self.livekit, self.ours, fix])

    def test_the_same_pin_prints_no_diff(self):
        text = self.diff()
        self.assertIn("The pin does not move", text)
        self.assertNotIn("diff --git", text)

    def test_a_moved_pin_prints_the_whole_change_and_nothing_older(self):
        self.move_pin({"BUILD.gn": b"four\n", "video/new.cc": b"int fix;\n"})
        text = self.diff()
        for line in ("-three", "+four", "+int fix;"):
            self.assertIn(line, text)
        self.assertNotIn("+header", text)
        self.assertIn("No changed file needs a crypto review", text)

    def test_our_change_to_a_livekit_file_is_printed(self):
        self.move_pin({"api/cryptor.cc": b"weaker cryptor\n"})
        self.assertIn("+weaker cryptor", self.diff())

    def test_the_files_that_need_a_crypto_review_are_named(self):
        named = ["DEPS", "api/crypto/BUILD.gn", "sdk/objc/api/peerconnection/RTCFrameCryptor.mm", "p2p/dtls/dtls_transport.cc",
                 "pc/srtp_session.cc", "pc/dtls_srtp_transport.h", "rtc_base/openssl_stream_adapter.cc", "rtc_base/ssl_identity.cc",
                 "modules/rtp_rtcp/source/rtp_sender_video_frame_transformer_delegate.cc",
                 "rtc_base/crypto_random.cc", "rtc_base/message_digest.h", "rtc_base/rtc_certificate_generator.cc",
                 "api/sframe/sframe_types.h", "modules/sframe/BUILD.gn", "modules/video_coding/sframe_packet_buffer.cc",
                 "common_video/h264/sps_parser.cc", "common_video/h265/h265_common.h"]
        others = ["modules/DEPS", "video/video_send_stream.cc", "rtc_base/random.cc", "common_video/frame_rate_estimator.cc"]
        self.move_pin({name: b"x\n" for name in named + others})
        text = self.diff()
        listing = text[text.index("need a crypto review"):text.index("Changed files")]
        self.assertEqual(sorted(listing.split("\n")[1:-1]), sorted(f"  {name}" for name in named))

    def test_a_file_that_hides_itself_as_binary_is_still_printed(self):
        self.move_pin({".gitattributes": b"* -diff\n", "BUILD.gn": b"hidden\n"})
        self.assertIn("+hidden", self.diff())

    def test_the_diff_cannot_give_commands_to_github(self):
        self.move_pin({"BUILD.gn": b"::warning::printed by the diff\n"})
        lines = self.diff(GITHUB_ACTIONS="true").splitlines()
        stop = next(i for i, line in enumerate(lines) if line.startswith("::stop-commands::"))
        token = lines[stop].removeprefix("::stop-commands::")
        printed = next(i for i, line in enumerate(lines) if "printed by the diff" in line)
        self.assertGreaterEqual(len(token), 32)
        self.assertLess(stop, printed)
        self.assertLess(printed, lines.index(f"::{token}::"))

    def test_github_gets_a_warning_only_for_files_that_need_a_crypto_review(self):
        self.move_pin({"BUILD.gn": b"four\n"})
        self.assertNotIn("::warning", self.diff(GITHUB_ACTIONS="true"))
        self.old.write_text((self.recipe / "versions.env").read_text())
        deps = self.commit("Roll", {"DEPS": b"x\n"})
        self.pin(deps, [deps])
        self.assertIn("::warning title=crypto review::1 changed file", self.diff(GITHUB_ACTIONS="true"))

    def test_an_old_pin_that_is_missing_or_cannot_be_fetched_is_an_error(self):
        for text in ("WEBRTC_COMMIT=somewhere\n", f"FORK_COMMIT={'0' * 40}\n"):
            self.old.write_text(text)
            self.assertNotEqual(self.run_script("pin-diff.sh", str(self.old)).returncode, 0)


if __name__ == "__main__":
    unittest.main()
