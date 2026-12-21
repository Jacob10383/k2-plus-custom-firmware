#!/usr/bin/env python3
"""Build the GitHub release that install.py and bootstrap --update download.

The release holds rootfs.sqsh, kernel.img, swap, bootstrap and install.py.
`index` (written by release.py) pins the SHA-256 and size of the first four.
rootfs and kernel come from R2 by SHA, not from Git LFS, which bills bandwidth.
The tag is the release date plus a short hash of all five files.

  release_assets.py tag REPO          print the tag for a checkout
  release_assets.py collect REPO OUT  fetch and verify the files into OUT,
                                      then print tag=<tag> for $GITHUB_OUTPUT
"""

import hashlib
import json
import re
import shutil
import sys
import urllib.request
from pathlib import Path

R2_BASE_URL = "https://firmware.jacobean.xyz"
# Release file -> its entry in index; None when the file is taken as committed.
FILES = {
    "rootfs.sqsh": "rootfs",
    "kernel.img": "kernel",
    "swap": "swap",
    "bootstrap": "bootstrap",
    "install.py": None,
}
FROM_R2 = {"rootfs.sqsh", "kernel.img"}
EXPECTED_MAGIC = {
    "rootfs.sqsh": b"hsqs",
    "kernel.img": b"ANDROID!",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_index(repo: Path) -> dict:
    index = json.loads((repo / "index").read_text())
    if index.get("format") != "k2-release-index-v1":
        raise SystemExit("index has an unsupported format")
    return index


def pinned(index: dict, name: str) -> tuple[str, int]:
    entry = index[FILES[name]]
    return entry["sha256"], entry["size"]


def check(path: Path, name: str, index: dict) -> None:
    expected = pinned(index, name)
    actual = (sha256(path), path.stat().st_size)
    if actual != expected:
        raise SystemExit(
            f"{name} is {actual[1]} bytes, sha256 {actual[0]}; "
            f"index pins {expected[1]} bytes, sha256 {expected[0]}"
        )


def release_info(repo: Path) -> tuple[str, str]:
    """Return (tag, title): CalVer + 6-char content hash tag and date-only title."""
    index = load_index(repo)
    digests = {}
    for name, key in FILES.items():
        if name in FROM_R2:
            digests[name] = pinned(index, name)[0]
        else:
            if key:
                check(repo / name, name, index)
            digests[name] = sha256(repo / name)
    content = hashlib.sha256(json.dumps(digests, sort_keys=True).encode()).hexdigest()
    release_date = index.get("release_date")
    if not isinstance(release_date, str) or not re.fullmatch(r"\d{4}\.\d{2}\.\d{2}", release_date):
        raise SystemExit(f"index has missing or invalid release_date: {release_date!r}")
    return f"{release_date}-{content[:6]}", release_date


def release_tag(repo: Path) -> str:
    return release_info(repo)[0]


def collect(repo: Path, out: Path) -> tuple[str, str]:
    index = load_index(repo)
    tag, title = release_info(repo)
    out.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        dest = out / name
        if name in FROM_R2:
            url = f"{R2_BASE_URL}/{index['version']}/o/{pinned(index, name)[0]}"
            print(f"fetching {name} from {url}", file=sys.stderr)
            with urllib.request.urlopen(url, timeout=300) as response, dest.open("wb") as handle:
                shutil.copyfileobj(response, handle)
            check(dest, name, index)
            expected_magic = EXPECTED_MAGIC.get(name)
            if expected_magic is not None:
                with dest.open("rb") as handle:
                    actual_magic = handle.read(len(expected_magic))
                if actual_magic != expected_magic:
                    raise SystemExit(f"{name} has unexpected magic {actual_magic!r}, expected {expected_magic!r}")
        else:
            shutil.copyfile(repo / name, dest)
        print(f"{name}: {dest.stat().st_size} bytes, sha256 {sha256(dest)}", file=sys.stderr)
    return tag, title


def main() -> None:
    command, repo = sys.argv[1], Path(sys.argv[2])
    if command == "tag":
        print(release_tag(repo))
    elif command == "collect":
        tag, title = collect(repo, Path(sys.argv[3]))
        print(f"tag={tag}")
        print(f"title={title}")
    else:
        raise SystemExit(f"unknown command {command!r}")


if __name__ == "__main__":
    main()
