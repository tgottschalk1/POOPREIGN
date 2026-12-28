"""Preserve the owner's original sound archives in ignored extraction storage.

ER's main bank/media data lives in loose sd/*.bhd + *.bdt archives, distinct
from the tiny first/normal PCK members in Data0. No assumption is made that
Nightreign can load these banks or that copying them enables audio playback.
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-dir", type=Path, default=Path(
        "C:/Program Files (x86)/Steam/steamapps/common/ELDEN RING/Game"))
    args = parser.parse_args()
    output = ROOT / "extracted/eldenring/source/audio_archives"
    output.mkdir(parents=True, exist_ok=True)
    files = []
    for name in ("sd.bhd", "sd.bdt", "sd_dlc02.bhd", "sd_dlc02.bdt"):
        source = args.game_dir / "sd" / name
        if not source.is_file():
            files.append({"path": "sd/" + name, "missing": True})
            continue
        target = output / name
        if target.resolve().is_relative_to(args.game_dir.resolve()):
            raise ValueError("Staging cannot write into the source installation")
        digest = hashlib.sha256()
        length = 0
        with source.open("rb") as stream, target.open("wb") as destination:
            while chunk := stream.read(8 * 1024 * 1024):
                destination.write(chunk)
                digest.update(chunk)
                length += len(chunk)
        files.append({"path": "sd/" + name, "bytes": length, "sha256": digest.hexdigest()})
        print(f"Preserved original {name}: {length} bytes", flush=True)
    (output / "manifest.json").write_text(json.dumps({"state": "ORIGINAL_ARCHIVES_STAGED_NOT_ROUTED",
        "files": files, "remaining": ["Sound BHD member index/decryption", "Wwise bank/event/media dependency extraction",
                                       "Source versus Nightreign Wwise version and event ID reconciliation",
                                       "Boss music, voice and attack sound registration"]}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
