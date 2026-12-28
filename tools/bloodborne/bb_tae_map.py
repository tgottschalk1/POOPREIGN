"""Generate tools/bloodborne/tae_event_map_bb_nr.json (the Bloodborne -> Nightreign event map for NrTool nr-tae) from
Smithbox's TAE templates (Assets/TAE/TAE.Template.BB.xml / .NR.xml).

    tools/.venv/Scripts/python.exe tools/bloodborne/bb_tae_map.py [--source BB|DS3] [--out FILE]

Every source event type is classified by its parameter layout against Nightreign's:
  identical    same field types in the same order (copied whole)
  nr_extends   the source fields are a prefix of NR's (copied; NR's appended fields come from a real NR TAE)
  source_pads  NR's fields are a prefix of the source's; the rest is the source's 32-bit-era padding (copied up to NR's size)
  incompatible same id, different field layout (needs a field remap)
  source_only  no NR event with this id
Only REVIEWED meanings are converted ("to"); every other type is written as "todo" with its classification, so nr-tae
counts it in tae_report.json instead of carrying source ids (effects, sounds, SpEffects, params) into Nightreign.
Jump table ids are converted only where the source and NR templates name the id identically.
"""
import argparse
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).parent))
from bb_common import ROOT, SMITHBOX, write_json  # noqa: E402

SIZES = {"b": 1, "u8": 1, "s8": 1, "u16": 2, "s16": 2, "u32": 4, "s32": 4, "f32": 4, "u64": 8, "s64": 8, "f64": 8}
# Reviewed: same meaning in Bloodborne and Nightreign, and the parameters refer to data the import converts.
REVIEWED = {
    0: "jump table: state flags and AI cancel windows (only identically named ids)",
    1: "attack hitbox: Behavior Judge id -> BehaviorParam -> AtkParam_Npc (the boss's own converted rows)",
    16: "blend (transition into this animation)",
    193: "opacity keyframe (fade in / out)",
    224: "turn speed",
    233: "Change Character Draw Mask (weapon / prop visibility)",
    711: "Hide Model Mask",
    713: "Show Model Mask",
    760: "root motion multiplier",
}
TODO = {
    2: "projectile: converted by the tae-projectiles step from the boss's Bullet rows (BB Bullet layout differs)",
    5: "common behaviour (BehaviorParam judge, not ported)",
    32: "weapon style (player-style event)", 33: "weapon switch (player-style event)",
    66: "SpEffect: Bloodborne SpEffect ids mean something else in Nightreign (converted rows only)",
    67: "SpEffect: Bloodborne SpEffect ids mean something else in Nightreign (converted rows only)",
    128: "sound: Bloodborne FMOD ids, played by the Boss Lab audio path (bb_audio.py)",
    129: "sound: Bloodborne FMOD ids, played by the Boss Lab audio path (bb_audio.py)",
    131: "sound at a dummy poly: Bloodborne FMOD ids, played by the Boss Lab audio path (bb_audio.py)",
    304: "paired grab damage: needs a native grab owner template (not built yet)",
    318: "Bloodborne gunfire (Gun Behavior): no Nightreign event; needs a Bullet-based replacement",
    795: "toughness / poise window: meaning not cross-checked",
}
# Jump table ids whose templates word the same flag differently (reviewed side by side); every other renamed id
# means something else in Nightreign (e.g. 100-124: BB input cancels vs NR ceremony / weapon-skill flags) and is dropped.
SAME_JUMP_TABLE = {86: "AI Attack Anim Cancel = Anim Cancel - AI Attack", 89: "Completely Disable Movement = Disable All Movement",
                   95: "Disable Shadow Displaying = Disable Shadow Display"}
EFFECT_TYPES = {95, 96, 99, 100, 101, 108, 109, 110, 112, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 10096}


def template(game):
    root = ET.parse(SMITHBOX / f"Assets/TAE/TAE.Template.{game}.xml").getroot()
    out = {}
    for e in root.findall("event"):
        fields = [(f.tag, f.get("name") or "") for f in e]
        enums = {f.get("name"): {int(x.get("value")): x.get("name") for x in f.findall("entry")} for f in e if f.findall("entry")}
        out[int(e.get("id"))] = {"name": e.get("name"), "fields": fields, "enums": enums}
    return out


def size(fields):
    return sum(SIZES.get(t, 4) for t, _ in fields)


def classify(src, nr):
    if nr is None:
        return "source_only"
    s, n = [t for t, _ in src["fields"]], [t for t, _ in nr["fields"]]
    if s == n:
        return "identical"
    if n[:len(s)] == s:
        return "nr_extends"
    if s[:len(n)] == n:
        return "source_pads"
    return "incompatible"


def norm(name):
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def build(source="BB"):
    src, nr = template(source), template("NR")
    events, layout = {}, {}
    for eid, ev in sorted(src.items()):
        kind = classify(ev, nr.get(eid))
        layout[eid] = kind
        entry = {"meaning": REVIEWED.get(eid) or TODO.get(eid) or ev["name"], "source_name": ev["name"],
                 "nr_name": nr.get(eid, {}).get("name"), "layout": kind,
                 "source_bytes": size(ev["fields"]), "nr_bytes": size(nr[eid]["fields"]) if eid in nr else None}
        if eid in REVIEWED and kind in ("identical", "nr_extends", "source_pads"):
            entry["to"] = eid
            # bytes of real source fields nr-tae copies (the rest comes from the NR template event)
            entry["copy_bytes"] = min(entry["source_bytes"], entry["nr_bytes"]) if kind == "source_pads" else entry["source_bytes"]
            if eid == 0:
                s_enum = next(iter(ev["enums"].values()), {})
                n_enum = next(iter(nr[0]["enums"].values()), {})
                entry["jump_table_ids"] = {str(k): v for k, v in sorted(s_enum.items()) if k in n_enum and (norm(v) == norm(n_enum[k]) or k in SAME_JUMP_TABLE)}
                entry["jump_table_dropped"] = {str(k): v for k, v in sorted(s_enum.items()) if str(k) not in entry["jump_table_ids"]}
        else:
            entry["todo"] = ("VFX: source effect ids, no native Nightreign effects yet" if eid in EFFECT_TYPES else
                             TODO.get(eid) or f"not reviewed ({kind})")
        events[str(eid)] = entry
    return {"comment": f"Generated by tools/bloodborne/bb_tae_map.py from Smithbox TAE.Template.{source}.xml vs TAE.Template.NR.xml. "
                       "'to' entries are converted by NrTool nr-tae (copy_bytes of source fields, NR's remaining bytes from a real "
                       "Nightreign TAE); 'todo' entries are counted, never carried over.",
            "source_template": source, "layout_counts": {k: list(layout.values()).count(k) for k in sorted(set(layout.values()))},
            "events": events}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--source", default="BB")
    p.add_argument("--out")
    a = p.parse_args()
    out = Path(a.out) if a.out else ROOT / f"tools/bloodborne/tae_event_map_{a.source.lower()}_nr.json"
    m = build(a.source)
    write_json(out, m)
    converted = [k for k, v in m["events"].items() if "to" in v]
    jt = len(m["events"]["0"].get("jump_table_ids", {}))
    print(f"{out}: {len(m['events'])} source event types {m['layout_counts']}; converted {converted}; {jt} jump table ids cross-checked")


if __name__ == "__main__":
    main()
