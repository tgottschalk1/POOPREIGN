"""Audit the staged 2026-12-14 effects package against source params and its native readback receipts."""
import hashlib
import json
from pathlib import Path
import sys

import sekiro_params

ROOT = Path(__file__).resolve().parents[2]


def load(path):
    return json.loads(Path(path).read_text())


def verify(path):
    path = Path(path).resolve()
    manifest = load(path)
    checks = 0

    def require(condition, message):
        nonlocal checks
        if not condition:
            raise AssertionError(message)
        checks += 1

    for item in manifest["files"]:
        require(hashlib.sha256(Path(item["source"]).read_bytes()).hexdigest() == item["sha256"], item["source"])
        target = Path(item["target"])
        before = hashlib.sha256(target.read_bytes()).hexdigest() if target.exists() else None
        require(before == item["before"], f"Installed input changed during staging: {target}")
    rows = {}
    native_status = sekiro_params.table("SpEffectParam")  # source, used only to identify source terror below
    for dst, model in manifest["models"].items():
        out = Path(model["work"])
        fx = model["vfx"]
        require(not fx["skipped"], f"Skipped source effects: {dst}")
        require(fx["events"]["existing_events_preserved"], f"TAE preservation: {dst}")
        mapping = load(out / "vfx/mapping.json")
        require(all(0 < n < 100000 for n in mapping["textures"].values()), f"5-digit textures: {dst}")
        require(all(0 < n < 100000 for n in mapping["models"].values()), f"5-digit models: {dst}")
        for fid in fx["converted"]:
            audit = load(out / f"vfx/{fid}.json")
            require(audit["native_roundtrip"], f"FXR readback: {dst}/{fid}")
            require(not audit["converted_resources"]["sounds"], f"Foreign engine sound id: {dst}/{fid}")
        for old, new in fx["models"].items():
            original = load(out / f"vfx/model_{old}.json")
            rebuilt = load(out / f"vfx/model_{old}_report.json")
            require(original["vertices"] == rebuilt["vertices"] and original["meshes"] == rebuilt["meshes"], f"Source geometry: {dst}/{old}")
        authored = load(ROOT / f"extracted/sekiro/roster_specs/{dst}.json")["rows"]
        rows[dst] = {(r["param"], r["id"]): r for r in authored}
        for r in authored:
            if r["param"] != "Bullet":
                continue
            src = sekiro_params.table("Bullet").get(r["id"] - 600000000)
            if src is None:
                continue
            require(r["copy_from"] == 10301000, f"Invisible bullet donor: {dst}/{r['id']}")
            for channel in ("sfxId_Bullet", "sfxId_Hit", "sfxId_Flick"):
                expected = fx["mapping"].get(str(src.get(channel)), -1)
                require(r["set"][channel] == expected, f"Source bullet visual: {dst}/{r['id']}/{channel}")
            terror = any(native_status.get(src.get(f"spEffectId{i}"), {}).get("stateInfo") == 5 for i in range(5))
            if terror or r["id"] in (613000200, 613000201):
                require(66040060 in [r["set"].get(f"spEffectId{i}") for i in range(5)], f"Deathblight: {dst}/{r['id']}")
                atk = rows[dst].get(("AtkParam_Npc", r["set"].get("atkId_Bullet")), {})
                require(66040060 not in [atk.get("set", {}).get(f"spEffectId{i}") for i in range(5)], f"Buildup applied twice: {dst}/{r['id']}")
        if (out / "resident_report.json").exists():
            require(load(out / "resident_report.json")["added"] > 0, f"Resident aura: {dst}")
    require(manifest["models"]["c5100"]["vfx"]["mapping"] == manifest["models"]["c5101"]["vfx"]["mapping"], "Ape phase effect ids differ")
    for bid in (651000290, 651000291, 651000330):
        row = rows["c5100"][("Bullet", bid)]
        effects = [row["set"].get(f"spEffectId{i}") for i in range(5)]
        # Read the chosen native row, or the private native clone emitted by the converter.
        sys.path.insert(0, str(ROOT / "tools/ds3"))
        from build_ds3_enemy import native_table
        sp = {**native_table("SpEffectParam"), **{r["id"]: r["set"] for r in rows["c5100"].values() if r["param"] == "SpEffectParam"}}
        require(any(sp.get(i, {}).get("poizonAttackPower") == 80 for i in effects), f"Dung poison: {bid}")
    demon_fire = [r for r in rows["c7020"].values() if r["param"] == "AtkParam_Npc" and r["set"].get("atkFire", 0) > 0]
    require(bool(demon_fire), "Demon lost source fire damage")
    for r in demon_fire:
        src = sekiro_params.table("AtkParam_Npc")[r["id"] - 600000000]
        require(r["set"]["atkFire"] == src["atkFire"], f"Demon source fire damage: {r['id']}")
    arm = load(path.parent / "c7020/material/model_report.json")["materials"][3]
    require(arm["target_mtd"] == "C[AMSN]_Glow[Int].mtd" and arm["albedo"] == "c7020_arm_native_a.tif", "Ghost arm binding")
    audio = load(ROOT / "extracted/sekiro/c1080/sound/playback/audio.json")
    rendered = load(ROOT / "extracted/sekiro/c1080/sound/rendered/render_manifest.json")
    cues = [e for clip in audio["clips"].values() for e in clip]
    for name in ("s000610801", "s000610811", "s000610814", "s000610820", "s000610842"):
        require(name in rendered["events"] and any(e["event"] == name for e in cues), f"Original skull/magic sound: {name}")
    for e in cues:
        if any(s.get("bounded_loop") for s in rendered["events"].get(e["event"], [])):
            require(e.get("cutoff") and e["end"] > e["t"], f"Unbounded source loop: {e['event']}")
    result = {"checks": checks, "models": len(manifest["models"]), "staged_files": len(manifest["files"]),
              "converted_effects": sum(len(v["vfx"]["converted"]) for v in manifest["models"].values()),
              "source_fire_attacks": len(demon_fire), "gameplay_verified": False}
    (path.parent / "verification.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == "__main__":
    verify(sys.argv[1])
