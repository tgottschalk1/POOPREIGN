"""ELDEN RING grab receivers on free player ids (owner note 2026-12-13: Bayle / Messmer "grab animation is broken").

Root cause: an ER boss grab plays ThrowParam.defAnimId on the player. ER keeps the Shadow of the Erdtree receivers
(70650-70890) in c0000_dlc01/02, which Nightreign does not load; Nightreign reuses the SAME ids for its own grabs
(own clips in c0000_a00_hi, own receiver graph slots Throw707x0_CMSG, own TAE incl. Throw Attack Behavior events).
So Bayle (defAnimId 70730) / Messmer (70790) - and every other ER boss whose receiver differs - played a Nightreign
victim animation with Nightreign damage timing. Base-game receivers whose clips Nightreign kept byte-identical are
left alone.

Fix (same append-only path as the DS2 / DS3 / Sekiro receivers): each clashing ER family F (+0 catch, +1 death,
+2 death idle) becomes a new family N (77000, 77010 ...):
  * clips    ER a000_F+k.hkx made self-contained (NrTool clips-selfcontain, as er_weapons.py) -> a000_N+k.hkx,
             appended to the installed c0000_a00_hi.anibnd (nr-append-anims; every existing entry kept byte for byte)
  * graph    nr-receiver-graph: five native receiver slots per family (Throw / ThrowDeath / ThrowDeathIdle /
             ThrowEscape / ThrowDefHold, copied from the native 70090 protocol); existing slots unchanged
  * TAE      N+0..N+2 carry ER's own receiver events for F+0..F+2 (invincibility, lock-on, camera, sounds; ER
             player TAE events already run in Nightreign via the ER weapon import); N+3 / N+4 the native 70093 /
             70094 protocol events (types 0 / 16 / 320, as NrReceiverTae)
  * params   ThrowParam defAnimId F -> N in the ER roster spec (extracted/sekiro/roster_specs/cEldenRing.json),
             written only by --install (so the regulation never points at families that are not installed)

    tools/.venv/Scripts/python.exe tools/eldenring/build_er_grabs.py                    # stage + verify (no mod/)
    tools/.venv/Scripts/python.exe tools/eldenring/build_er_grabs.py --install [<work>]  # game closed
    then: bash tools/ror2/reinstall_regulation.sh

Staging reads the installed mod/chr/c0000*.dcx (other importers' receivers / weapons are kept) and the owner's ER
archives (cached under extracted/weapons/source/ER). Output: extracted/eldenring/build/er-grabs-<stamp>/.
"""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from soulstruct.containers import Binder  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
OUT = ROOT / "extracted/eldenring/build"
MOD_CHR = ROOT / "mod/chr"
ER_CHR = ROOT / "extracted/weapons/source/ER/chr"
ER_TAE = ROOT / "extracted/eldenring/player_source/ER/a00.tae"   # ER c0000.anibnd a00.tae (player_receivers.py)
SPEC = ROOT / "extracted/sekiro/roster_specs/cEldenRing.json"
RECORD = ROOT / "data/er_grabs.json"
ARCHIVES = ("c0000.anibnd.dcx", "c0000.behbnd.dcx", "c0000_a00_hi.anibnd.dcx")
ER_BANKS = ("c0000_a00_hi.anibnd.dcx", "c0000_dlc01.anibnd.dcx", "c0000_dlc02.anibnd.dcx")
TAE_ENTRY, GRAPH_ENTRY = 5000000, 7000500
FIRST_FAMILY, SLOTS = 77000, 5
PROTOCOL_TYPES = (0, 16, 320)   # NrReceiverTae: native state protocol only (no donor damage / sound / camera)
MODELS = {f"c{int(v[1:]):04d}" for v in json.loads((ROOT / "extracted/eldenring/integration/model_map.json").read_text()).values()}


def nrtool(*args, log=None):
    result = subprocess.run([str(TOOL), *map(str, args)], cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
    if log:
        Path(log).write_text(result.stdout + result.stderr, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"NrTool {args[0]} failed:\n{(result.stdout + result.stderr)[-2000:]}")
    return result.stdout


def game_running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq nightreign.exe"], capture_output=True, text=True).stdout
    return re.search(r"^nightreign\.exe", out, re.I | re.M) is not None


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


def clips(binder_path):
    return {e.name.lower(): e.data for e in Binder.from_path(binder_path).entries if e.name.lower().endswith(".hkx")}


def er_throws():
    """Player-receiving ThrowParam rows of the ER roster (AtkChrId = an imported ER model, DefChrId = 0 = player)."""
    rows = []
    for row in json.loads(SPEC.read_text())["rows"]:
        s = row["set"]
        if row["param"] == "ThrowParam" and s["DefChrId"] == 0 and f"c{s['AtkChrId']:04d}" in MODELS and s["defAnimId"] > 0:
            rows.append(row)
    return rows


def stage():
    work = OUT / f"er-grabs-{datetime.now():%Y%m%d-%H%M%S}"
    player, clipdir, raw = work / "player", work / "clips", work / "selfcontained"
    for d in (player, clipdir, raw):
        d.mkdir(parents=True)
    base = {name: MOD_CHR / name for name in ARCHIVES}
    for name, path in base.items():
        if not path.exists():
            raise FileNotFoundError(f"{path} missing (the receivers are appended to the installed player archives)")
    base_digests = {name: digest(path) for name, path in base.items()}
    previous = json.loads(RECORD.read_text()) if RECORD.exists() else {}
    if previous.get("installed_digests") and any(previous["installed_digests"].get(n) == d for n, d in base_digests.items()):
        raise RuntimeError("mod/chr already carries the ER receivers (data/er_grabs.json); restore the backup listed "
                           "there before rebuilding")

    native = clips(base["c0000_a00_hi.anibnd.dcx"])
    er = {}
    for bank in ER_BANKS:
        for name, data in clips(ER_CHR / bank).items():
            er.setdefault(name, (bank, data))
    nrtool("binder-get", base["c0000.anibnd.dcx"], TAE_ENTRY, work / "input.tae")
    nrtool("tae-dump", work / "input.tae", "NR", "--json", work / "input_tae.json", "--ids", "^7\\d{4}$")
    occupied = {a["id"] for a in json.loads((work / "input_tae.json").read_text(encoding="utf-8-sig"))}
    occupied |= {int(n[5:11]) for n in native if re.match(r"a000_\d{6}\.hkx$", n)}

    families, relocate, kept = [], {}, {}
    next_family = FIRST_FAMILY
    for row in er_throws():
        source = row["set"]["defAnimId"]
        if source in relocate or source in kept:
            continue
        members = [k for k in range(SLOTS) if f"a000_{source + k:06d}.hkx" in er]
        if 0 not in members:
            raise ValueError(f"ER receiver clip a000_{source:06d} not found in {ER_BANKS}")
        same = all(native.get(f"a000_{source + k:06d}.hkx") == er[f"a000_{source + k:06d}.hkx"][1]
                   and er[f"a000_{source + k:06d}.hkx"][0] == "c0000_a00_hi.anibnd.dcx" for k in members)
        if same:
            kept[source] = "Nightreign carries the identical ER clips under this id"
            continue
        while any(next_family + k in occupied for k in range(SLOTS)):
            next_family += 10
        family = next_family
        next_family += 10
        occupied.update(range(family, family + SLOTS))
        why = ("absent from Nightreign" if f"a000_{source:06d}.hkx" not in native else "Nightreign uses this id for its own receiver")
        relocate[source] = {"family": family, "source_members": [source + k for k in members if k < 3], "reason": why,
                            "banks": sorted({er[f"a000_{source + k:06d}.hkx"][0] for k in members})}
        families.append({"family": family, "dead_start": 0.0})
    if not relocate:
        print("no clashing ER receivers")
        return work

    # 1. clips: self-contained ER clips under the new ids
    by_bank = {}
    for source, info in relocate.items():
        for member in info["source_members"]:
            by_bank.setdefault(er[f"a000_{member:06d}.hkx"][0], []).append(member)
    for bank, members in by_bank.items():
        pattern = "^a000_(" + "|".join(f"{m:06d}" for m in sorted(members)) + ")\\.hkx$"
        nrtool("clips-selfcontain", ER_CHR / bank, pattern, raw)
    for source, info in relocate.items():
        for k in range(3):
            src = raw / f"a000_{source + k:06d}.hkx"
            if not src.exists():   # ER has no death idle: freeze the death clip, as the DS3 builder does
                src = raw / f"a000_{source + (1 if k == 2 else 0):06d}.hkx"
            shutil.copy2(src, clipdir / f"a000_{info['family'] + k:06d}.hkx")
    nrtool("nr-append-anims", base["c0000_a00_hi.anibnd.dcx"], clipdir, player / "c0000_a00_hi.anibnd.dcx", work / "bank.json")

    # 2. graph
    write_json(work / "families.json", {"families": families})
    nrtool("binder-get", base["c0000.behbnd.dcx"], GRAPH_ENTRY, work / "input.hkx")
    nrtool("nr-receiver-graph", work / "input.hkx", work / "receiver.hkx", work / "graph.json", work / "families.json")

    # 3. TAE: ER events for +0..+2, native protocol for +3 / +4
    protocol = {}
    for role in (3, 4):
        events = []
        for event_type in PROTOCOL_TYPES:
            lines = [l for l in nrtool("tae-event-bytes", work / "input.tae", 70090 + role, event_type).splitlines() if l.strip()]
            for nth, line in enumerate(lines):
                m = re.match(r"^\d+ type (\d+) ([\d.]+)-([\d.]+) ", line)
                start, end = float(m[2]), float(m[3])
                events.append({"type": event_type, "start": start, "end": 100.0 if end >= 99 else end,
                               "donor_tae": str(work / "input.tae"), "donor_anim": 70090 + role,
                               "donor_type": event_type, "donor_nth": nth})
        protocol[role] = events
    anims = []
    for source, info in relocate.items():
        for k in range(5):
            target = info["family"] + k
            entry = {"id": target, "file": f"a000_{target:06d}.hkt"}
            if k < 3:
                entry["copy_events_from"] = {"tae": str(ER_TAE), "anim": source + k}
            else:
                entry["events"] = protocol[k]
            anims.append(entry)
    write_json(work / "tae_spec.json", {"anims": anims})
    nrtool("tae-add-anims", work / "input.tae", work / "tae_spec.json", work / "a00.tae")

    for name in ("c0000.anibnd.dcx", "c0000.behbnd.dcx"):
        shutil.copy2(base[name], player / name)
    nrtool("binder-replace", player / "c0000.anibnd.dcx", TAE_ENTRY, work / "a00.tae")
    nrtool("binder-replace", player / "c0000.behbnd.dcx", GRAPH_ENTRY, work / "receiver.hkx")

    throws = {str(r["id"]): {"attacker": f"c{r['set']['AtkChrId']:04d}", "from": r["set"]["defAnimId"],
                             "to": relocate[r["set"]["defAnimId"]]["family"]}
              for r in er_throws() if r["set"]["defAnimId"] in relocate}
    plan = {"comment": "ER grab receivers on free player ids; generated by tools/eldenring/build_er_grabs.py",
            "work": str(work), "base_digests": base_digests, "relocated": {str(k): v for k, v in relocate.items()},
            "kept": {str(k): v for k, v in kept.items()}, "throw_rows": throws,
            "staged_digests": {n: digest(player / n) for n in ARCHIVES}}
    write_json(work / "plan.json", plan)
    verify(work, plan)
    print(f"{len(relocate)} ER receiver families relocated ({', '.join(f'{s}->{i['family']}' for s, i in relocate.items())}); "
          f"{len(kept)} kept; {len(throws)} ThrowParam rows; staged at {work}")
    return work


def verify(work, plan):
    """The staged archives carry every slot (bank clips, TAE records with ER events, graph slots); nothing existing lost."""
    player = work / "player"
    families = [v["family"] for v in plan["relocated"].values()]
    slots = sorted(f + k for f in families for k in range(SLOTS))
    bank = {e.entry_id for e in Binder.from_path(player / "c0000_a00_hi.anibnd.dcx").entries}
    before = {e.entry_id for e in Binder.from_path(MOD_CHR / "c0000_a00_hi.anibnd.dcx").entries}
    missing = [f + k for f in families for k in range(3) if 1000000000 + f + k not in bank]
    if missing or not before <= bank:
        raise RuntimeError(f"bank: missing clips {missing} / dropped {len(before - bank)} entries")
    nrtool("binder-get", player / "c0000.anibnd.dcx", TAE_ENTRY, work / "verify.tae")
    nrtool("tae-dump", work / "verify.tae", "NR", "--json", work / "verify_tae.json")
    tae = {a["id"]: a for a in json.loads((work / "verify_tae.json").read_text(encoding="utf-8-sig"))}
    nrtool("tae-dump", ER_TAE, "ER", "--json", work / "er_tae.json", "--ids",
           "^(" + "|".join(str(int(s) + k) for s in plan["relocated"] for k in range(3)) + ")$")
    source = {a["id"]: a for a in json.loads((work / "er_tae.json").read_text(encoding="utf-8-sig"))}
    nrtool("tae-dump", work / "input.tae", "NR", "--json", work / "input_all.json")
    old = {a["id"] for a in json.loads((work / "input_all.json").read_text(encoding="utf-8-sig"))}
    if not old <= set(tae) or any(s not in tae for s in slots):
        raise RuntimeError("TAE: existing animations dropped or receiver slots absent")
    for s, info in plan["relocated"].items():
        for k in range(3):
            got, want = tae[info["family"] + k], source[int(s) + k]
            if len(got["events"]) != len(want["events"]) or f"a000_{info['family'] + k:06d}" not in got["file"]:
                raise RuntimeError(f"TAE {info['family'] + k}: {len(got['events'])} events / {got['file']} "
                                   f"(ER {int(s) + k}: {len(want['events'])})")
    graph = json.loads((work / "graph.json").read_text())
    if not set(slots) <= {int(x) for x in graph["added"]}:
        raise RuntimeError("graph slots missing")
    nrtool("binder-get", player / "c0000.behbnd.dcx", GRAPH_ENTRY, work / "verify_graph.hkx")
    if (work / "verify_graph.hkx").read_bytes() != (work / "receiver.hkx").read_bytes():
        raise RuntimeError("staged behbnd does not carry the receiver graph")
    report = {"slots": slots, "bank": {"before": len(before), "after": len(bank)},
              "tae": {"before": len(old), "after": len(tae)}, "graph": graph}
    write_json(work / "verify.json", report)
    print(f"verified: {len(slots)} slots, bank {len(before)}->{len(bank)}, TAE {len(old)}->{len(tae)}, "
          f"graph +{len(graph['added'])} (preserved {graph['preserved_existing_slots']})")


def install(work):
    if game_running():
        raise RuntimeError("Close Nightreign before installing player receivers")
    plan = json.loads((work / "plan.json").read_text())
    for name, want in plan["base_digests"].items():
        if digest(MOD_CHR / name) != want:
            raise RuntimeError(f"mod/chr/{name} changed since staging; restage")
    backup = ROOT / "backups/er_grabs" / work.name
    backup.mkdir(parents=True, exist_ok=True)
    for name in ARCHIVES:
        shutil.copy2(MOD_CHR / name, backup / name)
        shutil.copy2(work / "player" / name, MOD_CHR / name)
        if digest(MOD_CHR / name) != plan["staged_digests"][name]:
            raise RuntimeError(f"install hash mismatch {name}")
    # ThrowParam defAnimId in the ER roster spec (surgical: only the listed rows' defAnimId)
    shutil.copy2(SPEC, backup / "cEldenRing.json")
    spec = json.loads(SPEC.read_text())
    changed = 0
    for row in spec["rows"]:
        hit = plan["throw_rows"].get(str(row["id"])) if row["param"] == "ThrowParam" else None
        if hit and row["set"]["defAnimId"] in (hit["from"], hit["to"]):
            changed += row["set"]["defAnimId"] != hit["to"]
            row["set"]["defAnimId"] = hit["to"]
    SPEC.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8", newline="\n")
    plan.update(installed=datetime.now().isoformat(timespec="seconds"), backup=str(backup),
                installed_digests={n: digest(MOD_CHR / n) for n in ARCHIVES})
    write_json(RECORD, plan)
    print(f"installed {len(ARCHIVES)} player archives (backup {backup}); {changed} ThrowParam rows -> new receivers in "
          f"{SPEC.relative_to(ROOT)}; next: bash tools/ror2/reinstall_regulation.sh")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--install", nargs="?", const="", metavar="WORK", help="install a staged build (default: stage now)")
    args = parser.parse_args()
    if args.install is None:
        stage()
    else:
        install(Path(args.install) if args.install else stage())
