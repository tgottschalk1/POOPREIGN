"""Check the staged owner overlay against its original specs and live read-only inputs."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from owner_effects_20261214 import WORK, ROOT, read, digest
from mhw_roster import BY_EM
from mhw_audio import MONSTER_GAIN


def main():
    read(WORK / "ready.json")  # staging must have completed before comparing mutable outputs
    reports = sorted(WORK.glob("c67*/report.json"))
    assert reports, "No staging reports"
    total_shots = 0
    for p in reports:
        report = read(p)
        folder, em, dst = p.parent, report["em"], report["model"]
        timeline = read(folder / "preserved_tae_report.json")
        assert timeline["preserved_non_projectile_events"] > 0, f"Missing native timeline preservation: {dst}"
        if em == "em110":
            assert timeline["masks"] > 0, "Paolumu balloon masks lost"
        assert timeline["opacity_events"] > 0, f"Death fade lost: {dst}"
        old, new = read(folder / "before_spec.json"), read(folder / "spec.json")
        npc = lambda spec: [r for r in spec["rows"] if r["param"] in ("NpcParam", "NpcThinkParam")]
        assert npc(old) == npc(new), f"NPC/HP/think changed: {dst}"
        assert read(ROOT / f"extracted/sekiro/roster_specs/{dst}.json") == new, f"Spec differs from stage: {dst}"
        for path, expected in report["inputs"].items():
            assert digest(ROOT / path) == expected, f"Live input changed: {path}"
        rows = {(r["param"], r["id"]): r for r in new["rows"]}
        assert len(rows) == len(new["rows"]), f"Duplicate row: {dst}"
        behaviors = [r for r in new["rows"] if r["param"] == "BehaviorParam" and r["set"].get("refType") == 1]
        if em in ("em007", "em114", "em109"):
            assert not behaviors, f"Utility shells still fire: {dst}"
        for b in behaviors:
            bullet = rows["Bullet", b["set"]["refId"]]
            settings = bullet["set"]
            if report["profile"]["element"] != "fire" and em != "em118":
                assert settings["sfxId_Bullet"] not in (646612, 530405), f"Wrong fire visual: {dst}"
            if settings.get("atkId_Bullet", -1) > 0:
                attack = rows["AtkParam_Npc", settings["atkId_Bullet"]]["set"]
                if report["profile"]["element"] != "fire":
                    assert attack.get("atkFire", 0) == 0, f"Wrong fire damage: {dst}"
                if em in ("em043", "em115", "em042"):
                    assert attack.get("spEffectId0", -1) > 0, f"Missing status: {dst}"
        if em in MONSTER_GAIN:
            audio = read(WORK / f"package/audio/{dst}/audio.json")
            assert all(e["volume"] == MONSTER_GAIN[em] for clip in audio["clips"].values() for e in clip)
        shots = sum(h.get("shots", 0) for h in report["shots"] if h.get("kind") in ("fireball", "bomb"))
        total_shots += shots
        print(f"{BY_EM[em]['name']}: {shots} releases; NPC/HP, status routing and live input preservation pass")
    print(f"PASS: {len(reports)} staged models, {total_shots} releases. No gameplay or listening check performed.")


if __name__ == "__main__":
    main()
