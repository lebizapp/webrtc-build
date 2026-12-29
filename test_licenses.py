"""Offline tests of licenses.sh with a stand-in for WebRTC's generate_licenses.py.
  python3 -m unittest test_licenses
"""
import shutil
import unittest

from fork_fixture import HERE, ForkFixture

# Like Google's script: one heading per library, the text escaped for HTML in a code block, an exception for an unknown library.
GENERATE = """import html, os, sys
assert sys.argv[1:3] == ["--target", "//sdk:framework_objc"], sys.argv
folder, build = sys.argv[3:]
libraries = open(os.path.join(build, "libraries")).read().split()
if "unknown" in libraries:
    raise Exception("Missing licenses for third_party targets: unknown")
with open(os.path.join(folder, "LICENSE.md"), "w") as out:
    for name in ["webrtc", *libraries]:
        text = html.escape(f'"{name}" & <others> \u00a9 1998', quote=True)
        out.write(f"# {name}\\n```\\n{text}\\n```\\n\\n")
"""
LIBRARIES = "abseil-cpp boringssl libsrtp libvpx libyuv opus"


class LicensesTests(ForkFixture):
    def setUp(self):
        super().setUp()
        shutil.copy(HERE / "licenses.sh", self.recipe)
        self.build = self.src / "out/ios-device"
        self.build.mkdir(parents=True)
        script = self.src / "tools_webrtc/libs/generate_licenses.py"
        script.parent.mkdir(parents=True)
        script.write_text(GENERATE, encoding="utf-8")

    def licenses(self, libraries):
        (self.build / "libraries").write_text(libraries)
        return self.run_script("licenses.sh", "out/ios-device", PYTHONUTF8="1")

    def test_every_library_is_there_with_its_text_as_it_was_written(self):
        result = self.licenses(LIBRARIES)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = (self.build / "licenses/THIRD-PARTY-LICENSES.md").read_text(encoding="utf-8")
        self.assertIn('# boringssl\n```\n"boringssl" & <others> \u00a9 1998\n```\n', text)
        self.assertNotIn("&quot;", text)
        self.assertIn(f"licenses: webrtc {LIBRARIES}", result.stdout)

    def test_a_library_without_a_known_license_is_an_error(self):
        result = self.licenses(LIBRARIES + " unknown")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Missing licenses", result.stderr)

    def test_a_list_that_lacks_a_library_of_every_build_is_an_error(self):
        result = self.licenses(LIBRARIES.replace("boringssl ", ""))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("lack boringssl", result.stderr)


if __name__ == "__main__":
    unittest.main()
