"""Build a patched copy of Cherry Studio 2.2.8 with the "mark as unread" feature."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import plistlib
import re
import struct
import subprocess
from pathlib import Path

from asar_patch import archive_paths, read_archive_assets, replace_archive

SUPPORTED_VERSIONS = ("2.2.8",)
VERSION_ERROR = "此补丁目前只适配 Cherry Studio 2.2.8。请先更新适配代码。"
RENDERER_DIR = "out/renderer/assets/"

import unread  # noqa: E402


def archive_version(archive) -> str:
    if "package.json" in archive_paths(archive):
        pkg = json.loads(read_archive_assets(archive, ["package.json"])["package.json"].decode())
        version = pkg.get("version")
        if isinstance(version, str):
            return version
    raise ValueError("Cannot read Cherry Studio version from app.asar")


def pick_assets(paths):
    """Pick the renderer chunks our patch touches, by filename and content."""
    js_paths = [p for p in paths if p.startswith(RENDERER_DIR) and p.endswith(".js")]
    candidates = {"agents": [], "chat": [], "session_menu": [], "topic_menu": [], "locales": []}
    for path in js_paths:
        name = path.rsplit("/", 1)[-1]
        if name.startswith("agents-"):
            candidates["agents"].append(path)
        elif name.startswith("chat-"):
            candidates["chat"].append(path)
        elif name.startswith("useSessionMenuActions-"):
            candidates["session_menu"].append(path)
        elif name.startswith("topicsHelpers-"):
            candidates["topic_menu"].append(path)
        elif unread.locale_code(name):
            candidates["locales"].append(path)
    return candidates


def find_asset(archive, candidates, kind, needle: bytes):
    hits = []
    for path in candidates[kind]:
        data = read_archive_assets(archive, [path])[path]
        if needle in data:
            hits.append(path)
    if len(hits) != 1:
        raise ValueError(f"Expected one {kind} asset containing {needle!r}, found {len(hits)}: {hits}")
    return hits[0]


def build_replacements(archive):
    paths = list(archive_paths(archive))
    candidates = pick_assets(paths)

    # Locate the exact chunks by content so a re-pack of the same build works.
    all_needed = []
    for kind, needle in (
        ("agents", b"var SessionItem = ({ active = false"),
        ("chat", b"var TopicRow = (0, import_react.memo)(function TopicRow("),
        ("session_menu", b'id: "session.toggle-pin"'),
        ("topic_menu", b'id: "topic.pin"'),
    ):
        all_needed.append((kind, find_asset(archive, candidates, kind, needle)))

    # Only read the handful of chunks we know we need.
    locale_paths = []
    for path in candidates["locales"]:
        data = read_archive_assets(archive, [path])[path]
        if b'"chat.topics.pin":' in data and b'"agent.session.pin.title":' in data:
            locale_paths.append(path)

    targets = [path for _, path in all_needed] + locale_paths
    if not locale_paths:
        raise ValueError("No locale assets found")
    assets = read_archive_assets(archive, targets)

    replacements = {}
    for kind, path in all_needed:
        text = assets[path].decode("utf-8")
        if kind == "agents":
            updated = unread.patch_agents(text)
        elif kind == "chat":
            updated = unread.patch_chat_topics(text)
        elif kind == "session_menu":
            updated = unread.patch_session_menu(text)
        else:
            updated = unread.patch_topic_menu(text)
        if updated != text:
            replacements[path] = updated.encode("utf-8")

    for path in locale_paths:
        name = path.rsplit("/", 1)[-1]
        code = unread.locale_code(name)
        text = assets[path].decode("utf-8")
        try:
            updated = unread.patch_locale(text, code)
        except ValueError as error:
            # Only the English (or matching) locale is required; skip packs that do not match.
            print(f"skip locale {name}: {error}")
            continue
        if updated != text:
            replacements[path] = updated.encode("utf-8")

    return replacements


def build(source: Path, staged_app: Path):
    source, staged_app = source.resolve(), staged_app.resolve()
    if source == staged_app:
        raise ValueError("Supply a separate staging directory for the app")
    if staged_app.exists():
        raise ValueError("The staging path must be empty")
    info = plistlib.loads((source / "Contents/Info.plist").read_bytes())
    version = str(info.get("CFBundleShortVersionString"))
    if version not in SUPPORTED_VERSIONS:
        raise ValueError(f"{VERSION_ERROR} (当前 {version})")
    source_asar = source / "Contents/Resources/app.asar"

    replacements = build_replacements(source_asar)
    if not replacements:
        print("Cherry Studio 补丁已齐备。")
        return

    staged_app.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ditto", str(source), str(staged_app)], check=True)
    subprocess.run(["/usr/bin/xattr", "-cr", str(staged_app)], check=False)
    staged_asar = staged_app / "Contents/Resources/app.asar"
    replace_archive(source_asar, staged_asar, replacements)
    if read_archive_assets(staged_asar, replacements.keys()) != replacements:
        raise ValueError("Packaged assets differ from candidate patches")

    with staged_asar.open("rb") as handle:
        _, _, _, length = struct.unpack("<IIII", handle.read(16))
        header_digest = hashlib.sha256(handle.read(length)).hexdigest()
    info["ElectronAsarIntegrity"]["Resources/app.asar"]["hash"] = header_digest
    with (staged_app / "Contents/Info.plist").open("wb") as handle:
        plistlib.dump(info, handle)

    signing_tool = os.environ.get("CHERRY_SIGNING_TOOL")
    if signing_tool:
        subprocess.run(["/bin/bash", signing_tool, "sign", str(staged_app)], check=True)
    else:
        subprocess.run([
            "/usr/bin/codesign", "--force", "--sign", "-", "--timestamp=none",
            "--preserve-metadata=identifier,entitlements,flags,runtime", str(staged_app),
        ], check=True)
    subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(staged_app)], check=True)
    print(f"Signed and verified {staged_app}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        build(args.source, args.destination)
    except ValueError as error:
        print(error)
        raise SystemExit(1)