#!/usr/bin/env python3
"""Write crates/horizon-client/assets/bedrock-touch.json: which of Bedrock's touch textures the
game fetches on the phone from Mojang's own samples repository (bedrock-samples, at one pinned
revision), with each file's git blob SHA-1 and size to check it by. Names, paths and hashes only:
no texture is in the project.

    python tools/bedrock_touch_manifest.py [REVISION]    # default: the repository's main now

Needs `gh` (signed in) for GitHub's API; nothing is downloaded but the file list.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "crates" / "horizon-client" / "assets" / "bedrock-touch.json"
REPO = "Mojang/bedrock-samples"
BASE = "resource_pack/textures/"

# Starling's sprite (starling:touch/<name>) and the Bedrock texture that is it, up and pressed.
WHOLE = {
    "attack": "ui/attack.png",
    "attack_pressed": "ui/attack_pressed.png",
    "use": "ui/interact.png",
    "use_pressed": "ui/interact_pressed.png",
    "jump": "ui/jump.png",
    "jump_pressed": "ui/jump_pressed.png",
    "sneak": "ui/sneak.png",
    "sneak_pressed": "ui/sneak_pressed.png",
    "dpad_up": "gui/controls/up.png",
    "dpad_up_pressed": "gui/controls/up_pressed.png",
    "dpad_down": "gui/controls/down.png",
    "dpad_down_pressed": "gui/controls/down_pressed.png",
    "dpad_left": "gui/controls/left.png",
    "dpad_left_pressed": "gui/controls/left_pressed.png",
    "dpad_right": "gui/controls/right.png",
    "dpad_right_pressed": "gui/controls/right_pressed.png",
    "stick": "ui/joystick_frame.png",
    "stick_knob": "ui/joystick_knob.png",
}
# The plate the other buttons are drawn on: sprint's, its icon taken off (bedrock_touch.rs).
PLATES = {"plate": "ui/sprint.png", "plate_pressed": "ui/sprint_pressed.png"}


def gh(path):
    return json.loads(subprocess.run(["gh", "api", path], capture_output=True, check=True,
                                     text=True).stdout)


def _is_sha1(value):
    return (isinstance(value, str) and len(value) == 40
            and all(c in "0123456789abcdef" for c in value))


def _is_size(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def validate(manifest):
    """What the game relies on in `bedrock-touch.json`, as a list of problems ([] when sound).

    The game (bedrock_touch.rs) reads the manifest leniently, defaulting a missing or mistyped
    field to "", so a truncated SHA-1 or a wrong size would only surface on the phone, as a
    download that fails its check. Pin the contract here instead: the repository is Mojang's,
    the revision a full commit SHA-1, every file the generator names (no more, no fewer, no
    duplicates) at the source the generator gives it, with a git blob SHA-1 and a positive size.
    """
    if not isinstance(manifest, dict):
        return ["manifest is not an object"]
    errors = []
    if set(manifest) != {"repository", "revision", "license", "files"}:
        errors.append("manifest keys are not exactly repository, revision, license, files")
    if manifest.get("repository") != REPO:
        errors.append(f"repository is {manifest.get('repository')!r}, expected {REPO!r}")
    if not _is_sha1(manifest.get("revision")):
        errors.append("revision is not a full commit SHA-1")
    license_ = manifest.get("license")
    if not isinstance(license_, dict) or set(license_) != {"source", "sha1", "size"}:
        errors.append("license is not exactly source, sha1 and size")
    else:
        if license_["source"] != "LICENSE.md":
            errors.append(f"license source is {license_['source']!r}, expected 'LICENSE.md'")
        if not _is_sha1(license_["sha1"]):
            errors.append("license sha1 is not a git blob SHA-1")
        if not _is_size(license_["size"]):
            errors.append("license size is not a positive integer")
    files = manifest.get("files")
    if not isinstance(files, list):
        return errors + ["files is not a list"]
    expected = {**{name: BASE + source for name, source in WHOLE.items()},
                **{name: BASE + source for name, source in PLATES.items()}}
    seen = {}
    for entry in files:
        if not isinstance(entry, dict) or set(entry) != {"name", "source", "sha1", "size"}:
            errors.append(f"file entry is not exactly name, source, sha1 and size: {entry!r}")
            continue
        name = entry["name"]
        if not isinstance(name, str):
            errors.append(f"file name is not a string: {name!r}")
            continue
        if name in seen:
            errors.append(f"duplicate file {name!r}")
        seen[name] = entry
        if name not in expected:
            errors.append(f"unexpected file {name!r}")
            continue
        if entry["source"] != expected[name]:
            errors.append(f"{name}: source is {entry['source']!r}, expected {expected[name]!r}")
        if not _is_sha1(entry["sha1"]):
            errors.append(f"{name}: sha1 is not a git blob SHA-1")
        if not _is_size(entry["size"]):
            errors.append(f"{name}: size is not a positive integer")
    for name in sorted(set(expected) - set(seen)):
        errors.append(f"missing file {name!r}")
    return errors


def check_file(path):
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return [f"{path}: {error}"]
    return validate(manifest)


def main():
    args = sys.argv[1:]
    if args and args[0] == "--check":
        if len(args) != 2:
            print("usage: bedrock_touch_manifest.py --check MANIFEST", file=sys.stderr)
            return 2
        problems = check_file(Path(args[1]))
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1 if problems else 0
    if len(args) > 1:
        print("usage: bedrock_touch_manifest.py [REVISION]", file=sys.stderr)
        return 2
    revision = args[0] if args else gh(f"repos/{REPO}/commits/main")["sha"]
    files = []
    for name, source in {**WHOLE, **PLATES}.items():
        info = gh(f"repos/{REPO}/contents/{BASE}{source}?ref={revision}")
        files.append({"name": name, "source": BASE + source, "sha1": info["sha"],
                      "size": info["size"]})
        print(f"{info['size']:>6} {name:<20} {source}")
    licence = gh(f"repos/{REPO}/contents/LICENSE.md?ref={revision}")
    manifest = {
        "repository": REPO,
        "revision": revision,
        # Kept beside the textures on the phone: Mojang's terms they come with.
        "license": {"source": "LICENSE.md", "sha1": licence["sha"], "size": licence["size"]},
        "files": files,
    }
    problems = validate(manifest)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        sys.exit(1)
    OUT.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(OUT, revision)


if __name__ == "__main__":
    sys.exit(main())
