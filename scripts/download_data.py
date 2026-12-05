"""Fetch the versioned CINELDI archive and verify its SHA-256 digest."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data" / "cineldi_manifest.json"


def digest(path):
    hasher = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            hasher.update(block)
    return hasher.hexdigest()


def ensure_archive(manifest_path=MANIFEST, destination=None):
    with Path(manifest_path).open(encoding="utf-8") as source:
        metadata = json.load(source)
    filename = metadata["filename"]
    if Path(filename).name != filename or metadata["version"] not in filename:
        raise ValueError("Archive name must be a versioned plain filename")
    folder = Path(destination) if destination else ROOT / "data" / "raw"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / filename
    expected = metadata["sha256"]
    if target.exists() and digest(target) == expected:
        return target
    url = metadata["download_url"]
    with tempfile.NamedTemporaryFile(dir=folder, prefix=".cineldi-", delete=False) as output:
        temporary = Path(output.name)
        try:
            with urlopen(url, timeout=60) as response:
                for block in iter(lambda: response.read(1024 * 1024), b""):
                    output.write(block)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        if digest(temporary) != expected:
            raise ValueError("Downloaded CINELDI archive failed SHA-256 verification")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path)
    args = parser.parse_args()
    print(f"Verified archive: {ensure_archive(destination=args.destination)}")


if __name__ == "__main__":
    main()
