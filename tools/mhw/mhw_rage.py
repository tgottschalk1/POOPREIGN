"""MHW rage as a second phase (owner 2026-11-16: "make it being enraged be like a second phase so it activates at 70%
health"): one SpEffect per imported monster carrying MHW's own enraged attack multiplier (.dtt_agr High Rank record,
mult[1]; Rathalos 1.1, Paolumu 1.05, Radobaan 1.1). The DLL applies it when the phase starts (ai.json rage.speffect,
rage.phase_hp). Rows go to data/poopreign/mhw_rage_amendments.json, which build_sekiro_regulation.py appends.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_rage.py            # write the amendments
    tools/.venv/Scripts/python.exe tools/mhw/mhw_rage.py --apply    # also patch rage.phase_hp / speffect into ai.json

MHW's speed multiplier (mult[0]) has no SpEffect field in Nightreign: rage.speed, a playback rate the DLL sets (BossController::MhwRate).
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_dtt  # noqa: E402

PHASE_HP = 0.7
BASE = 99990700  # + (dst number - 6700); 99990700-99990799 were free in the installed regulation (2026-11-16)
ATTACK_FIELDS = ("physicsAttackPowerRate", "magicAttackPowerRate", "fireAttackPowerRate", "thunderAttackPowerRate",
                 "darkAttackPowerRate")
OUT = ROOT / "data/poopreign/mhw_rage_amendments.json"
# Anjanath's fins are an independent LMT layer, not the rage attack-multiplier SpEffect.
# 6:1 opens (49 frames), 6:2 loops (151 frames, loop_frame 0), 6:3 closes (31 frames).
# Each has only the twelve fin joints; replacing it with an ordinary full-body action would stop combat.
PART_LAYERS = {"em100": {"open": (6, 1), "loop": (6, 2), "close": (6, 3)}}


def export_part_layers(em, output):
    """Offline handoff for the controller worker: source rotations and matching imported model nodes.

    This does not claim to activate a native animation layer. The current DLL has no rage part-layer adapter;
    it needs either these local joint rotations composed during rage, or phase-specific baked clip variants.
    """
    import mhw_lmt
    import mhw_mod3
    base = ROOT / f"extracted/mhw/files/em/{em}/00"
    bones = mhw_mod3.read(base / "mod" / f"{em}_00.mod3", lods=())[0]
    nodes = {b.function: b.index + 1 for b in bones if b.function >= 0}
    layers = {}
    for state, (bank, motion) in PART_LAYERS[em].items():
        mot = mhw_lmt.read(base / "mot" / f"{em}_{bank:02d}" / f"{em}_{bank:02d}.lmt")[1][motion]
        tracks = [t for t in mot.tracks if t.usage % 3 == 0]
        assert len(tracks) == 12 and all(t.bone in nodes for t in tracks)
        layers[state] = {"source_motion": [bank, motion], "source_frames": mot.frames, "loop_frame": mot.loop_frame,
                         "source_fps": 60, "tracks": [{"function": t.bone, "model_node": nodes[t.bone],
                              "nr_local_rotations": [[-float(q[0]), -float(q[1]), float(q[2]), float(q[3])]
                                  for f in range(int(mot.frames) + 1) for q in [mhw_lmt.sample(t, f)]]} for t in tracks]}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"em": em, "phase_hp": PHASE_HP, "layers": layers,
                                 "activation": "NOT IMPLEMENTED: requires controller composition or baked phase clips"}, indent=1))
    return layers


def speffect_id(dst):
    return BASE + int(dst[1:]) - 6700


def monsters():
    for boss in sorted((ROOT / "bosses/MHW").glob("*/boss.json")):
        b = json.loads(boss.read_text(encoding="utf-8"))
        em, dst = (b.get("source") or {}).get("em"), (b.get("spawn") or {}).get("model")
        if em and dst:
            yield boss.parent, b["id"], em, dst


def rows():
    out = []
    for folder, ident, em, dst in monsters():
        try:
            rage = mhw_dtt.hr(mhw_dtt.anger(em))
        except (FileNotFoundError, ValueError):
            rage = None
        if not rage or rage["trigger"] <= 0:
            continue
        mult = round(max(1.0, rage["mult"][1]), 3)
        out.append({"param": "SpEffectParam", "id": speffect_id(dst), "copy_from": 5255,
                    "name": f"[MHW] {ident} enraged (attack x{mult})",
                    "set": {"effectEndurance": -1.0, "effectTargetSelf": 1, "effectTargetAI": 1, "effectTargetLive": 1,
                            "effectTargetGhost": 1, **{k: mult for k in ATTACK_FIELDS}}})
    import mhw_tune  # Fatalis's head break (weaker fire)
    return out + mhw_tune.speffect_rows()


def phase_block(rage, dst):
    em = next((e for _, _, e, d in monsters() if d == dst), None)
    speed = {"speed": max(1.0, mhw_dtt.anger(em)[0]["mult"][0])} if em else {}
    return {**rage, **speed, "phase_hp": PHASE_HP, "speffect": speffect_id(dst)}


def main():
    if "--audit-parts" in sys.argv:
        path = ROOT / "extracted/mhw/owner_fx_20261214/anjanath_fin_layers.json"
        export_part_layers("em100", path)
        print(f"Source fin layers exported for controller handoff -> {path}; not activated")
        return
    r = rows()
    OUT.write_text(json.dumps({"comment": "Generated by tools/mhw/mhw_rage.py: MHW enraged attack multiplier per monster, "
                               "applied by the DLL at the rage second phase (rage.phase_hp).", "rows": r}, indent=1) + "\n")
    print(f"{len(r)} rage SpEffects -> {OUT}")
    if "--apply" in sys.argv:
        with_rows = {row["id"] for row in r}
        for folder, ident, em, dst in monsters():
            p = folder / "ai.json"
            a = json.loads(p.read_text(encoding="utf-8"))
            m = a.get("mhw") or {}
            if m.get("rage") and speffect_id(dst) in with_rows:
                m["rage"] = phase_block(m["rage"], dst)
                p.write_text(json.dumps(a, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                print(f"  {ident}: rage phase at {PHASE_HP:.0%}, speffect {speffect_id(dst)}")


if __name__ == "__main__":
    main()
