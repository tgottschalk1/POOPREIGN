"""The Lords of the Fallen creatures for the addon's compilers. They live only in the addon (extracted/daybreak/lotf, written by
lotf_stream.py): not in mod/, bosses/ or data/enemies.json. Everything here is a no-op while that stream is not staged."""
import json, subprocess
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; BASE = ROOT/"extracted/daybreak/lotf"
read = lambda p: json.loads(Path(p).read_text(encoding="utf8"))
# our own estimates on the 1..10 scale of data/poopreign/difficulty_ratings.json: place in the source game's order, bosses from 7 up = night 2
RATINGS = {"charredspirit": 1.5, "rhogarhound": 2, "putrid": 3, "brotherknight": 3, "axesthrall": 3.5, "strider": 4, "radiantwitch": 5, "marauder": 5, "umbralassassin": 5.5,
           "plagueknight": 6, "venatorix": 6, "hallowedbrother": 6.5, "umbralmama": 5, "pieta": 4, "hushed": 5, "bellman": 5.5, "visage": 6, "spurned": 7.5, "tancred": 8, "reinhold": 8, "lightreaper": 9.5}

def catalog(): return read(BASE/"catalog.json")["entries"] if (BASE/"catalog.json").exists() else []
def ids(): return {e["id"] for e in catalog()}

def definitions():
    out = {}
    for e in catalog():
        d = read(BASE/"root"/e["definition"]); d.update(e); d["folder"] = (BASE/"root"/e["definition"]).parent; d["chr_folder"] = BASE/"files/chr"; out[d["id"]] = d
    return out

def kept():
    """Entries like those of data/daybreak/content.json "keep"."""
    return [dict(id=i, name=d["display_name"], game=d["source_game"], kind=d["kind"], model=d["spawn"]["model"], npc=d["spawn"]["npc_param"], think=d["spawn"]["think_param"], spawnable=True, role=None) for i, d in definitions().items()]

def ratings():
    out = {}
    for i, d in definitions().items():
        out[i] = dict(rating=RATINGS[i.split(".", 1)[1]], role="boss" if d["kind"] in ("boss", "miniboss") else "enemy", weight=1, confidence="estimated", source_progression="Lords of the Fallen", basis="own estimate from the source game's order")
    return out

def add_rows(ours):
    """Our regulation (encounters_stream.Regulation or balance_measure.Tables) as if the stream's rows were installed."""
    if not (BASE/"rows.json").exists(): return
    for r in read(BASE/"rows.json")["rows"]:
        t = ours.table(r["param"]) if hasattr(ours, "table") else ours[r["param"]]; t[r["id"]] = {**t[r["copy_from"]], **r.get("set", {})}

def controllers(exe, out):
    if not catalog(): return {}
    subprocess.run([str(exe), "--export-eligibility", str(BASE/"root/bosses"), str(out)], check=True, stdout=subprocess.DEVNULL); return read(out)

def npcs():
    """NpcParam ids of these creatures: the base rows and every encounter clone of them."""
    base = {r["npc"] for r in kept()}; p = ROOT/"extracted/daybreak/encounters/rows.json"; now = p.stat().st_mtime if p.exists() else 0
    if _npcs.get("at") != now: _npcs.update(at=now, ids=base | ({r["id"] for r in read(p)["rows"] if r["param"] == "NpcParam" and r["copy_from"] in base} if now else set()))
    return _npcs["ids"]
_npcs = {}

def matchups():
    """Entries like those of data/scaling_runtime.json "matchups": only what the addon's balance needs (progression and the installed HP)."""
    rate, hp = ratings(), {r["id"]: r["set"]["hp"] for r in (read(BASE/"rows.json")["rows"] if (BASE/"rows.json").exists() else []) if r["param"] == "NpcParam"}
    return {r["id"]: dict(reference="none", npc=r["npc"], target_hp=hp[r["npc"]], phase={}, applied=True, display_name=r["name"], formula=dict(p=round((rate[r["id"]]["rating"]-1)/9, 6), tier="elite" if rate[r["id"]]["rating"] >= 5 else "common"),
                          attack_multiplier=1.0, impact_host=False, independent_damage=True) for r in kept()}
