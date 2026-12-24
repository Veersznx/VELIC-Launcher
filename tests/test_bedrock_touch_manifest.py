"""tools/bedrock_touch_manifest.py --check: the bedrock-touch.json contract the game relies on.

Expected values are independent of the implementation: blob SHA-1s are recomputed with git's
own formula (SHA-1 of "blob <len>\\0" + bytes, as `git hash-object` computes), file names and
sources are the sprite list written out here, and sizes are plain integers chosen for the test.
"""

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location(
    "bedrock_touch_manifest", ROOT / "tools/bedrock_touch_manifest.py"
)
manifest_tool = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(manifest_tool)

# Sprite name -> Bedrock source, the list the game draws (hud touch sprites minus the plates
# it derives, plus the two plates). Written out here, not read from the tool or the manifest.
EXPECTED_SOURCES = {
    "attack": "resource_pack/textures/ui/attack.png",
    "attack_pressed": "resource_pack/textures/ui/attack_pressed.png",
    "use": "resource_pack/textures/ui/interact.png",
    "use_pressed": "resource_pack/textures/ui/interact_pressed.png",
    "jump": "resource_pack/textures/ui/jump.png",
    "jump_pressed": "resource_pack/textures/ui/jump_pressed.png",
    "sneak": "resource_pack/textures/ui/sneak.png",
    "sneak_pressed": "resource_pack/textures/ui/sneak_pressed.png",
    "dpad_up": "resource_pack/textures/gui/controls/up.png",
    "dpad_up_pressed": "resource_pack/textures/gui/controls/up_pressed.png",
    "dpad_down": "resource_pack/textures/gui/controls/down.png",
    "dpad_down_pressed": "resource_pack/textures/gui/controls/down_pressed.png",
    "dpad_left": "resource_pack/textures/gui/controls/left.png",
    "dpad_left_pressed": "resource_pack/textures/gui/controls/left_pressed.png",
    "dpad_right": "resource_pack/textures/gui/controls/right.png",
    "dpad_right_pressed": "resource_pack/textures/gui/controls/right_pressed.png",
    "stick": "resource_pack/textures/ui/joystick_frame.png",
    "stick_knob": "resource_pack/textures/ui/joystick_knob.png",
    "plate": "resource_pack/textures/ui/sprint.png",
    "plate_pressed": "resource_pack/textures/ui/sprint_pressed.png",
}


def blob_sha1(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def valid_manifest():
    files = [
        {"name": name, "source": source, "sha1": blob_sha1(source.encode()), "size": 100 + i}
        for i, (name, source) in enumerate(EXPECTED_SOURCES.items())
    ]
    return {
        "repository": "Mojang/bedrock-samples",
        "revision": blob_sha1(b"a commit"),
        "license": {"source": "LICENSE.md", "sha1": blob_sha1(b"terms"), "size": 42},
        "files": files,
    }


class ValidateTests(unittest.TestCase):
    def test_a_sound_manifest_has_no_problems(self):
        self.assertEqual(manifest_tool.validate(valid_manifest()), [])

    def test_the_committed_manifest_is_sound(self):
        committed = json.loads(
            (ROOT / "crates/horizon-client/assets/bedrock-touch.json").read_text(encoding="utf-8")
        )
        self.assertEqual(manifest_tool.validate(committed), [])
        self.assertEqual({f["name"] for f in committed["files"]}, set(EXPECTED_SOURCES))

    def test_a_truncated_sha1_is_rejected(self):
        manifest = valid_manifest()
        manifest["files"][0]["sha1"] = manifest["files"][0]["sha1"][:39]
        self.assertTrue(any("sha1" in problem for problem in manifest_tool.validate(manifest)))

    def test_an_uppercase_sha1_is_rejected(self):
        # Git blob names are lowercase hex; the game compares string equality with its own.
        manifest = valid_manifest()
        manifest["files"][0]["sha1"] = manifest["files"][0]["sha1"].upper()
        self.assertTrue(any("sha1" in problem for problem in manifest_tool.validate(manifest)))

    def test_a_missing_wrong_and_duplicate_file_are_rejected(self):
        manifest = valid_manifest()
        del manifest["files"][0]
        manifest["files"][1]["name"] = "bogus"
        manifest["files"].append(dict(manifest["files"][2]))
        problems = manifest_tool.validate(manifest)
        self.assertTrue(any("missing" in problem for problem in problems), problems)
        self.assertTrue(any("unexpected" in problem for problem in problems), problems)
        self.assertTrue(any("duplicate" in problem for problem in problems), problems)

    def test_a_wrong_source_and_bad_sizes_are_rejected(self):
        manifest = valid_manifest()
        manifest["files"][0]["source"] = "resource_pack/textures/ui/other.png"
        manifest["files"][1]["size"] = 0
        manifest["files"][2]["size"] = True
        manifest["license"]["size"] = -1
        problems = manifest_tool.validate(manifest)
        self.assertTrue(any("source" in problem for problem in problems), problems)
        self.assertEqual(sum("size" in problem for problem in problems), 3, problems)

    def test_a_wrong_repository_revision_and_keys_are_rejected(self):
        manifest = valid_manifest()
        manifest["repository"] = "someone/else"
        manifest["revision"] = "main"
        manifest["extra"] = True
        problems = manifest_tool.validate(manifest)
        self.assertTrue(any("repository" in problem for problem in problems), problems)
        self.assertTrue(any("revision" in problem for problem in problems), problems)
        self.assertTrue(any("keys" in problem for problem in problems), problems)

    def test_a_non_string_file_name_is_rejected_without_crashing(self):
        manifest = valid_manifest()
        manifest["files"][0]["name"] = ["attack"]
        problems = manifest_tool.validate(manifest)
        self.assertTrue(any("not a string" in problem for problem in problems), problems)
        self.assertTrue(any("missing" in problem for problem in problems), problems)


class CheckCommandTests(unittest.TestCase):
    def run_check(self, manifest):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bedrock-touch.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            return subprocess.run(
                [sys.executable, str(ROOT / "tools/bedrock_touch_manifest.py"), "--check", str(path)],
                capture_output=True, text=True, cwd=ROOT,
            )

    def test_check_passes_a_sound_manifest_and_fails_a_corrupt_one(self):
        good = self.run_check(valid_manifest())
        self.assertEqual(good.returncode, 0, good.stderr)
        bad = valid_manifest()
        bad["files"][0]["sha1"] = "xyz"
        corrupt = self.run_check(bad)
        self.assertEqual(corrupt.returncode, 1)
        self.assertIn("sha1", corrupt.stderr)

    def test_check_without_a_path_is_a_usage_error_not_a_generation_run(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "tools/bedrock_touch_manifest.py"), "--check"],
            capture_output=True, text=True, cwd=ROOT,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("usage", result.stderr)


if __name__ == "__main__":
    unittest.main()
