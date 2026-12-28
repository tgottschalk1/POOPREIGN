"""Original DS2 paired victim motions and native throw definitions for reviewed grabs.

The player uses c0001 and per-enemy extanibnd bundles. Only read source installs;
all converted motion stays under extracted/ds2. Existing player receivers survive.

First-build prerequisites are rebuilt here instead of being assumed (they used to come from a Sekiro-Ogre workspace
that no fresh checkout has, so the tool could not run at all):

  * the native player rig            extracted/ds2/native_player/skeleton.json
                                     (NrTool binder-get c0000.anibnd.dcx 4000000 -> skeleton-export)
                                     extracted/sekiro/c5020/native_player/skeleton.json still wins when present, so
                                     older workspaces keep working.
  * the player archives to append to  mod/chr/c0000*.dcx when already installed - a rebuild then APPENDS to whatever
                                     is installed - otherwise the vanilla archives from the owner's own Nightreign
                                     install, cached in extracted/ds2/player_base.

Everything is staged under extracted/ds2/build/player-grabs-<ts>/player; --install copies it into mod/chr with a
backup of whatever was there. `--verify` (always run before an install) checks the staged archives really carry the
receiver clips, the TAE protocol and the graph transitions, not just that the files exist.
"""
import argparse
import copy
from datetime import datetime
import math
from pathlib import Path
import shutil
import sys
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ds3"))
import nsa
import ds2_extract
import mesh_ragdoll
import render_pose
from ds2_common import (ROOT, OUT, SRC, GRAB_RECEIVER_ARCHIVES, NATIVE_PLAYER, PLAYER_BASE, fetch, read_json,
                        write_json, nrtool, params)
from ds3_common import game_running
from hk_spline_encode import encode_clip
from soulstruct.containers import Binder

# Verified catch damage -> GrabParam, own success clip, original c0001 clip group.
REVIEWED = {
    "c6020": (160200410, 65141020, 14),
    "c3180": (131800310, 65131020, 13),
    "c3000": (130000310, 65131020, 13),
    "c5000": (150000110, 65051020, 5),
}
# The player skeleton / TAE / receiver-graph entries inside the archives (verified against the vanilla c0000:
# anibnd 4000000 Skeleton.hkx, 5000000 a00.tae; behbnd 7000300/7000400/7000500).
SKELETON_ENTRY, TAE_ENTRY, GRAPH_ENTRY = 4000000, 5000000, 7000500
# NrReceiverTae writes family+0..+4 and NrReceiverGraph stages the same five slots; the free-slot search used to
# check three, which could have placed a family on top of an existing native animation.
FAMILY_SLOTS = 5
LEGACY_SKELETON = ROOT / "extracted/sekiro/c5020/native_player/skeleton.json"


def player_base(from_vanilla=False):
    """{archive name: path} of the three player archives the receivers are appended to.

    An installed mod/chr/c0000*.dcx always wins, so a rebuild keeps previously installed player modifications instead
    of replacing them with vanilla; only the archives that are NOT installed come from the game archive.
    `from_vanilla` ignores the installed archives, which is what re-building the SAME reviewed set needs: the
    receiver families are already in them, and appending on top would allocate different ids."""
    mod, chosen, fetched = ROOT / "mod/chr", {}, []
    for name in GRAB_RECEIVER_ARCHIVES:
        if (mod / name).exists() and not from_vanilla:
            chosen[name] = mod / name
            continue
        target = PLAYER_BASE / name
        if not target.exists():
            PLAYER_BASE.mkdir(parents=True, exist_ok=True)
            nrtool("extract", f"/chr/{name}", PLAYER_BASE)
        if not target.exists():
            raise FileNotFoundError(f"/chr/{name} is not in the Nightreign archive; cannot build the player receivers")
        chosen[name] = target
        fetched.append(name)
    return chosen, fetched


def player_skeleton(base, work):
    """The native player rig {name, bones: [{name, parent, t, r, s}]} and where it came from."""
    for path in (NATIVE_PLAYER / "skeleton.json", LEGACY_SKELETON):
        if path.exists() and read_json(path).get("bones"):
            return read_json(path), path
    nrtool("binder-get", base["c0000.anibnd.dcx"], SKELETON_ENTRY, work / "c0000_skeleton.hkx")
    nrtool("skeleton-export", work / "c0000_skeleton.hkx", NATIVE_PLAYER / "skeleton.json")
    rig = read_json(NATIVE_PLAYER / "skeleton.json")
    if not rig.get("bones"):
        raise RuntimeError(f"skeleton-export produced no bones in {NATIVE_PLAYER / 'skeleton.json'}")
    return rig, NATIVE_PLAYER / "skeleton.json"


def verify(base, player, families, work):
    """Prove the STAGED archives carry the receivers: clips in the bank, TAE protocol, graph transitions.

    File existence is not evidence - the defect this repairs was ThrowParam rows pointing at player archives that were
    never installed, reported as "grabs: 1, installed" by gates that only stat()ed the per-model files."""
    slots = sorted(f["family"] + k for f in families for k in range(FAMILY_SLOTS))
    # NrReceiverGraph stages five slots per family: +0 catch, +1 death, +2 death idle, +3 escape (keeps the native
    # player recovery clip), +4 hold (replays +0). Only +0..+2 get their own converted clip.
    clip_slots = sorted(f["family"] + k for f in families for k in range(3))
    found = {"families": [f["family"] for f in families], "slots": slots, "clip_slots": clip_slots}

    bank = Binder.from_path(player / "c0000_a00_hi.anibnd.dcx")
    clips = {e.entry_id for e in bank.entries}       # NrAppendAnims: 1000000000 + group * 1000000 + id, group a000
    missing = [i for i in clip_slots if (1000000000 + i) not in clips]
    if missing:
        raise RuntimeError(f"receiver clips absent from the staged animation bank: {missing}")
    original = {e.entry_id for e in Binder.from_path(base["c0000_a00_hi.anibnd.dcx"]).entries}
    if not original <= clips:
        raise RuntimeError(f"the staged animation bank dropped {len(original - clips)} existing entries")
    found["bank_entries"] = {"before": len(original), "after": len(clips), "receiver_clips": len(clip_slots)}

    nrtool("binder-get", player / "c0000.anibnd.dcx", TAE_ENTRY, work / "verify.tae")
    nrtool("tae-dump", work / "verify.tae", "NR", "--json", work / "verify_tae.json", cwd=ROOT / "tools/smithbox")
    tae = {a["id"]: a for a in read_json(work / "verify_tae.json")}
    absent = [i for i in slots if i not in tae]
    if absent:
        raise RuntimeError(f"receiver animations absent from the staged player TAE: {absent}")
    before_tae = {a["id"] for a in read_json(work / "input_tae.json")}
    if not before_tae <= set(tae):
        raise RuntimeError(f"the staged player TAE dropped {len(before_tae - set(tae))} existing animations")
    found["tae_aliases"] = {str(i): tae[i].get("file") for i in slots}
    for f in families:
        for k in range(3):     # the three slots that own a converted clip must name it, and it must be in the bank
            want, got = f"a000_{f['family'] + k:06d}", str(tae[f["family"] + k].get("file", ""))
            if want not in got:
                raise RuntimeError(f"player TAE {f['family'] + k} names {got!r}, not {want}")
            if (1000000000 + f["family"] + k) not in clips:
                raise RuntimeError(f"player TAE {f['family'] + k} names a clip the staged bank does not carry")
    # Honest limitation, not an invariant: NrReceiverTae names every slot a000_<id>.hkt, while NrReceiverGraph binds
    # +3 to the native player recovery clip and +4 back to the family's own clip (its documented protocol). So the
    # escape / hold TAE records name files that are not in the bank; the graph, not the TAE name, selects the clip.
    found["tae_slots_without_their_own_clip"] = sorted(f["family"] + k for f in families for k in (3, 4))
    found["tae_animations"] = {"before": len(before_tae), "after": len(tae)}

    graph = read_json(work / "graph.json")
    staged = {int(s) for s in graph.get("added", [])}
    if not set(slots) <= staged:
        raise RuntimeError(f"receiver graph slots missing: {sorted(set(slots) - staged)}")
    # nr-receiver-graph re-reads what it wrote and refuses to change any pre-existing slot; this proves the graph it
    # verified is the one inside the staged behbnd.
    nrtool("binder-get", player / "c0000.behbnd.dcx", GRAPH_ENTRY, work / "verify_graph.hkx")
    if (work / "verify_graph.hkx").read_bytes() != (work / "receiver.hkx").read_bytes():
        raise RuntimeError("the staged behbnd does not carry the patched receiver graph")
    found["graph"] = {"added": sorted(staged), "preserved_existing_slots": graph.get("preserved_existing_slots"),
                      "status": graph.get("status")}
    write_json(work / "verify.json", found)
    return found


def stage(install=False, from_vanilla=False):
    # Only the install touches mod/; staging reads the source archives and writes under extracted/, which is safe
    # while the owner is playing (the same split build_ds2_enemy.py uses: the guard lives in install_package).
    if install and game_running():
        raise RuntimeError("Close Nightreign before installing player receivers")
    work = OUT / "build" / f"player-grabs-{datetime.now():%Y%m%d-%H%M%S}"
    export, player = work / "export", work / "player"
    export.mkdir(parents=True); player.mkdir()
    source = Binder.from_path(fetch("/morpheme4/chr/c0001.anibnd.dcx"))
    rig = nsa.rig(next(e.data for e in source.entries if e.name.endswith(".nmb")))
    base, fetched = player_base(from_vanilla)
    native, skeleton_source = player_skeleton(base, work)
    target = native["bones"]
    source_names = {n: i for i, (n, p) in enumerate(rig[1:])}
    nrtool("binder-get", base["c0000.anibnd.dcx"], TAE_ENTRY, work / "input.tae")
    nrtool("tae-dump", work / "input.tae", "NR", "--json", work / "input_tae.json", cwd=ROOT / "tools/smithbox")
    occupied = {a["id"] for a in read_json(work / "input_tae.json")}
    # Append rather than refuse: the block used to be all-or-nothing, so a fifth reviewed grab could not be added
    # without re-installing the player archives from scratch. Families are allocated from the first free slot and the
    # existing data/ds2_grabs.json entries are carried over, so a rebuild keeps what is already wired.
    previous = read_json(ROOT / "data/ds2_grabs.json")["models"] if (ROOT / "data/ds2_grabs.json").exists() else {}
    # Only the families of models this run does NOT rebuild are reserved. Counting a rebuilt model's own family as
    # taken shifted every family on every rebuild (78000-78030 -> 78040-78070), which would have invalidated the
    # ThrowParam defAnimId rows already installed for those exact grabs.
    taken = {g["family"] for chr_id, rows in previous.items() if chr_id not in REVIEWED for g in rows}
    # Rebuilding a model whose receivers are ALREADY in the base (i.e. installed by an earlier run) cannot append:
    # the ids collide, and silently moving to the next free family would orphan its installed ThrowParam row. Say so
    # and point at --from-vanilla, which rebuilds the whole reviewed block from the untouched player archives.
    rebuilt = {g["family"] for chr_id, rows in previous.items() if chr_id in REVIEWED for g in rows}
    collisions = sorted(f for f in rebuilt if any(f + k in occupied for k in range(FAMILY_SLOTS)))
    if collisions and not from_vanilla:
        raise RuntimeError(f"the player archives in use already carry receiver families {collisions}; rebuild the "
                           "reviewed set with --from-vanilla (or restore a backups/ds2_grabs/<run> copy first)")
    families, models = [], {k: list(v) for k, v in previous.items() if k not in REVIEWED}
    next_family = 78000
    for chr_id, (grab_id, owner, group) in REVIEWED.items():
        while next_family in taken or any(next_family + k in occupied for k in range(FAMILY_SLOTS)):
            next_family += 10
            if next_family >= 78400:
                raise ValueError("DS2 receiver family block exhausted (78000-78399)")
        taken.add(next_family)
        binder = Binder.from_path(fetch(f"/morpheme4/chr/c0001/c0001_{chr_id}.extanibnd.dcx"))
        entry = next(e for e in binder.entries if e.name.startswith(f"a80_{group:02d}_"))
        raw = nsa.decode(entry.data)
        if nsa.header(entry.data)["channels"] != len(rig) - 1:
            raise ValueError(f"{chr_id}: victim rig channel count differs")
        source_frames, motion = ds2_extract.clip_frames(raw, rig)
        frames = []
        for source_frame in source_frames:
            world = []
            for i, (t, q, s) in enumerate(source_frame):
                parent = rig[i + 1][1] - 1
                local = render_pose.trs(t, q, s)
                world.append(world[parent] @ local if parent >= 0 else local)
            desired, frame = [], []
            for bone in target:
                parent = bone["parent"]
                ref = render_pose.trs(bone["t"], bone["r"], bone["s"])
                w = world[source_names[bone["name"]]] if bone["name"] in source_names else (desired[parent] @ ref if parent >= 0 else ref)
                desired.append(w)
                local = np.linalg.inv(desired[parent]) @ w if parent >= 0 else w
                scale = np.linalg.norm(local[:3, :3], axis=0)
                frame.append((tuple(local[:3, 3]), tuple(mesh_ragdoll.quat(local[:3, :3] / scale)), tuple(scale)))
            frames.append(frame)
        family = next_family
        payload = encode_clip(frames, fps=round(raw["rate"]), anim_id=family, skeleton="c0000", root_motion=motion, nr_name=f"a000_{family:06d}")
        for offset in range(3):
            copied = copy.deepcopy(payload)
            copied.update(anim_id=family + offset, nr_name=f"a000_{family + offset:06d}", source_entry=entry.name)
            write_json(export / f"{family + offset}.json", copied, indent=None)
        families.append({"family": family, "dead_start": max(0, payload["duration"] - 1 / 30)})
        grab = params("GrabParam")[grab_id]
        pair = {"Dist": max(2, grab["grabLength"]), "DiffAngMin": -180, "DiffAngMax": 180,
                "upperYRange": max(2, grab["grabHeight"]), "lowerYRange": max(2, grab["grabHeight"]), "diffAngMyToDef": 180,
                "isTurnAtker": 1, "atkSorbDmyId": grab["grabAttackDumyPolyId"], "defSorbDmyId": 0}
        models[chr_id] = [{"source_row": grab_id, "slot": 4100, "owner": owner, "family": family, "def": entry.name, "pair": pair}]
        next_family += 10
    write_json(work / "families.json", {"families": families})
    nrtool("nr-anims", export, "c0000", work / "clips")
    nrtool("nr-append-anims", base["c0000_a00_hi.anibnd.dcx"], work / "clips", player / "c0000_a00_hi.anibnd.dcx", work / "bank.json")
    nrtool("binder-get", base["c0000.behbnd.dcx"], GRAPH_ENTRY, work / "input.hkx")
    nrtool("nr-receiver-graph", work / "input.hkx", work / "receiver.hkx", work / "graph.json", work / "families.json")
    nrtool("nr-receiver-tae", work / "input.tae", export, work / "a00.tae", work / "tae.json", work / "families.json")
    for filename in ("c0000.anibnd.dcx", "c0000.behbnd.dcx"):
        shutil.copy2(base[filename], player / filename)
    nrtool("binder-replace", player / "c0000.anibnd.dcx", TAE_ENTRY, work / "a00.tae")
    nrtool("binder-replace", player / "c0000.behbnd.dcx", GRAPH_ENTRY, work / "receiver.hkx")
    checks = verify(base, player, families, work)
    config = {"comment": "Original DS2 c0001 victim motions rebound onto the native player rig.", "models": models,
              "work": str(work),
              "prerequisites": {"player_rig": str(skeleton_source.relative_to(ROOT)),
                                "player_base": {k: str(v.relative_to(ROOT)) for k, v in base.items()},
                                "extracted_from_game_archive": fetched},
              "verified": {k: checks[k] for k in ("families", "slots", "bank_entries", "tae_animations", "graph")}}
    write_json(work / "grabs.json", config)
    if install:
        if game_running():
            raise RuntimeError("Close Nightreign before installing player receivers")
        backup = ROOT / "backups/ds2_grabs" / work.name
        backup.mkdir(parents=True)
        installed = ROOT / "mod/chr"
        installed.mkdir(parents=True, exist_ok=True)
        for p in sorted(player.glob("*.dcx")):
            dest = installed / p.name
            # On the FIRST install there is nothing to back up: the old code copy2()'d a non-existent destination and
            # raised, which is one of the two reasons this tool could never bootstrap a clean checkout.
            if dest.exists():
                shutil.copy2(dest, backup / p.name)
            shutil.copy2(p, dest)
            if p.read_bytes() != dest.read_bytes():
                raise ValueError(f"DS2 player archive install mismatch: {p.name}")
        config["installed"] = sorted(p.name for p in player.glob("*.dcx"))
        config["backup"] = str(backup.relative_to(ROOT)) if any(backup.iterdir()) else None
        write_json(work / "grabs.json", config)
        shutil.copy2(work / "grabs.json", ROOT / "data/ds2_grabs.json")
    print(work, "installed" if install else "staged",
          f"({len(families)} receiver families, {len(checks['clip_slots'])} clips, {len(checks['slots'])} graph slots verified)")
    return work


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--from-vanilla", action="store_true",
                        help="rebuild the reviewed receiver block from the vanilla player archives instead of "
                             "appending to the installed ones (needed once a previous run is installed)")
    a = parser.parse_args()
    stage(a.install, a.from_vanilla)
