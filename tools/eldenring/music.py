"""Resolve and decode original ER music through source EMEVD/PARAM/Wwise.

No game or audio playback. Installation merges owned ER bindings into the
existing music catalog; source banks/media stay in ignored local staging.
"""
import argparse
import ast
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import wave
import xml.etree.ElementTree as ET

from archive import Archive, dictionary
from install_bosslab import closed
from param_codec import Schema, Table
from repair_binder_layout import atomic
from source_data import SourceParams
from extract_roster import EMEVD

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "extracted/eldenring/full_repair/music"
BANKS = WORK / "banks"
VGM = ROOT / "tools/vgmstream/vgmstream-cli.exe"
CATALOG = ROOT / "data/poopreign/music_status.json"
# IDs are checked against actual original encounter calls below. Gaius really
# uses Fortress in ER; this is source routing, never a generic fallback.
BGM = dict(malenia=212000, maliketh=211000, starscourge_radahn=473000,
           morgott=213001, godfrey=472000, radagon=219000, rennala=203000,
           rykard=471000, fire_giant=476000, placidusax=452000, fortissax=451000,
           consort_radahn=522000, messmer=513000, rellana=530000, bayle=512000,
           midra=505000, metyr=520000, romina=503000, putrescent_knight=502000,
           scadutree_avatar=523000, gaius=950000)
ENTRY_STATE = {"er.rennala": 1, "er.rykard": 1, "er.midra": 1,
               "er.maliketh.phase2": 1, "er.godfrey.hoarah_loux": 1,
               "er.radagon.elden_beast": 1, "er.fire_giant.phase2": 1}
# Phase actors added by phase_handoffs.py: the music state their source transition event's phase flag selects.
ENTRY_STATE.update(json.loads((ROOT / "content/eldenring/phase_handoffs.json").read_text(encoding="utf-8"))["music_entry_states"])


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic(path, (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fnv(name):
    value = 2166136261
    for char in name.lower().encode("ascii"):
        value = ((value * 16777619) ^ char) & 0xffffffff
    return value


def field(node, name):
    found = node.find("field[@name='" + name + "']")
    return int(found.get("value")) if found is not None else None


def leaves(node, keys=()):
    key = field(node, "key")
    if key is not None:
        keys = (*keys, key)
    leaf = field(node, "audioNodeId")
    if leaf is not None:
        yield keys[1:], leaf  # decision-tree root is not a game-sync argument
    for child in node:
        if child.tag in ("object", "list"):
            yield from leaves(child, keys)


def routing():
    source = SourceParams((ROOT / "extracted/eldenring/inspection/regulation.parambnd.dcx").read_bytes(), ROOT)
    names = Table(source.entries["WwiseValueToStrParam_BgmBossChrIdConv"].get_uncompressed_data(),
                  Schema(ROOT / "tools/smithbox/Assets/PARAM/ER/Defs/WwiseValueToStrConvertParamFormat.xml"))
    tree = ET.fromstring("<banks>" + (BANKS / "source_music.xml").read_text() + "</banks>")
    objects = {field(n, "ulID"): n for n in tree.iter("object") if field(n, "ulID") is not None}
    roots = [n for n in objects.values() if n.get("name") == "CAkMusicSwitchCntr"
             and n.find(".//field[@name='key'][@value='" + str(fnv("c2030")) + "']") is not None]
    if len(roots) != 1:
        raise ValueError("Original boss music root is ambiguous")
    root = roots[0]
    groups = [field(n, "ulGroup") for n in root.findall(".//list[@name='pArguments']/object")]
    enemy_index = groups.index(fnv("BgmEnemyType"))
    root_paths = list(leaves(root.find(".//object[@name='AkDecisionTree']")))
    routes = {}
    for key, bgm in BGM.items():
        calls = []
        folder = ROOT / "extracted/eldenring/source/encounters" / key / "events"
        for path in folder.glob("*.numeric.txt"):
            for line in path.read_text().splitlines():
                if not re.match(r"\s*2000\[(?:00|06)\].*\[0, (?:900582[234]|28002830),", line):
                    continue
                args = ast.literal_eval(line[line.index(")[") + 1:])
                if args[3] == bgm:
                    calls.append(dict(map=path.name.split(".")[0], args=args, source=str(path.relative_to(ROOT))))
        if len(calls) != 1:
            raise ValueError(f"{key}: expected one original music call, found {len(calls)}")
        name = names.schema.decode(names.rows[bgm])["ParamStr"]
        targets = {target for keys, target in root_paths if keys[enemy_index] == fnv(name)
                   and all(value == 0 for index, value in enumerate(keys) if index != enemy_index)}
        if len(targets) != 1:
            raise ValueError(f"{key}: ambiguous boss-state music root: {targets}")
        target = objects[next(iter(targets))]
        states = {}
        decision = target.find(".//object[@name='AkDecisionTree']")
        if decision is None:
            states["0"] = field(target, "ulID")
        else:
            arguments = [field(n, "ulGroup") for n in target.findall(".//list[@name='pArguments']/object")]
            if arguments != [fnv("BossBattleState")]:
                raise ValueError(f"{key}: additional music conditions require adaptation: {arguments}")
            paths = dict(leaves(decision))
            for state, hashed in ((0, 0), (1, fnv("HU1")), (2, fnv("HU2"))):
                if (hashed,) in paths and paths[hashed,]:
                    states[str(state)] = paths[hashed,]
        routes[key] = dict(bgm_id=bgm, enemy_state=name, source_call=calls[0],
                           music_switch=field(target, "ulID"), states=states)
    report = dict(bank="cs_smain.bnk", bank_sha256=sha(BANKS / "cs_smain.bnk"),
                  source="Source EMEVD BGM ID -> WwiseValueToStr PARAM -> BgmEnemyType / BossBattleState", encounters=routes)
    write(WORK / "routing.json", report)
    return report


def decode(routes):
    nodes = sorted({n for r in routes["encounters"].values() for n in r["states"].values()})
    output = WORK / "txtp"
    output.mkdir(exist_ok=True)
    result = subprocess.run([sys.executable, str(ROOT / "tools/vgmstream/wwiser.pyz"),
        "Init.bnk", "cs_smain.bnk", "-d", "none", "-g", "-gu", "-go", str(output),
        "-gf", *map(str, nodes)], cwd=BANKS, capture_output=True)
    (WORK / "decode_parse.log").write_bytes(result.stdout + result.stderr)
    result.check_returncode()
    archive = Archive("C:/Program Files (x86)/Steam/steamapps/common/ELDEN RING/Game/sd", "../eldenring.exe",
                      ROOT / "extracted/eldenring/sound_headers")
    media_paths = {Path(p).name: p for p in dictionary(ROOT, "ER")
                   if p.startswith("/wem/") and p.endswith(".wem")}
    txtps = {}
    for path in output.glob("*.txtp"):
        text = path.read_text()
        match = re.search(r"#   CAk\w+\[\d+\] (\d+)\s", text)
        if not match or int(match[1]) not in nodes:
            continue
        node = int(match[1])
        if node in txtps:
            raise ValueError(f"Music container {node} has multiple unresolved variants")
        txtps[node] = path
        for line in text.splitlines():
            media = re.match(r"\s*([^#\n]*?(\d+)\.wem)\b", line)
            if not media:
                continue
            dest = (path.parent / media[1].strip()).resolve()
            if not dest.is_relative_to(WORK.resolve()):
                raise ValueError("Media path outside staging")
            if not dest.exists():
                member = media_paths.get(media[2] + ".wem")
                if member and not archive.has(member):
                    member = None
                if member is None:
                    raise ValueError("Original streamed music missing: " + media[2])
                dest.parent.mkdir(exist_ok=True, parents=True)
                dest.write_bytes(archive.read(member))
    decoded = {}
    pcm_dir = WORK / "pcm"
    pcm_dir.mkdir(exist_ok=True)
    for node in nodes:
        path = txtps[node]
        target = pcm_dir / f"{node}.wav"
        metadata = subprocess.run([str(VGM), "-m", str(path)], capture_output=True, text=True, check=True).stdout
        identity = dict(music_node=node, source_txtp_sha256=sha(path), source_bank_sha256=routes["bank_sha256"])
        for name in ("start", "end"):
            match = re.search(r"loop " + name + r": (\d+)", metadata)
            if match:
                identity["loop_" + name] = int(match[1])
        if not target.exists():
            subprocess.run([str(VGM), "-i", "-o", str(target), str(path)], capture_output=True, check=True)
        with wave.open(str(target), "rb") as w:
            info = dict(rate=w.getframerate(), channels=w.getnchannels(), frames=w.getnframes(),
                        seconds=w.getnframes() / w.getframerate())
            audible = False
            while chunk := w.readframes(65536):
                audible |= any(chunk)
            if info["seconds"] < 5 or not audible:
                raise ValueError("Original music decode is empty/too short")
        decoded[node] = dict(**info, identity=identity, sha256=sha(target), file=f"music/eldenring/{node}.wav",
                             status="DECODED", installed=False, source="eldenring")
        print(f"Original music node {node}: {info['seconds']:.1f}s decoded", flush=True)
    records = {}
    for entry in read(ROOT / "data/enemies.json")["entries"]:
        id_ = entry["id"]
        if not id_.startswith("er."):
            continue
        route = routes["encounters"][id_.split(".")[1]]
        state = ENTRY_STATE.get(id_, 0)
        if str(state) not in route["states"]:
            raise ValueError(f"{id_}: source phase {state} missing, no fallback allowed")
        row = dict(decoded[route["states"][str(state)]], bgm_id=route["bgm_id"], entry_state=state,
                   phase_tracks={k: decoded[n]["file"] for k, n in route["states"].items()},
                   phase_automation="pending_original_encounter_adapter", runtime_verified=False)
        records[id_] = row
    for id_, rule in read(ROOT / "content/eldenring/music_phases.json")["rules"].items():
        route = routes["encounters"][id_.split(".")[1]]
        script = EMEVD.from_path(ROOT / "extracted/eldenring/source/files/event" / (rule["map"] + ".emevd.dcx"))
        event = script.events[rule["event"]]
        effects = {ins.args_list[2] for ins in event.instructions
                   if ins.category == 4 and ins.index == 5 and len(ins.args_list) >= 3}
        actions = {ins.args_list[1] for ins in event.instructions
                   if ins.category == 2004 and ins.index == 8}
        if not set(rule["effects"]).issubset(actions if "source_action" in rule else effects):
            raise ValueError("Source music phase effects differ from original event: " + id_)
        if not any(ins.category == 2003 and ins.index in (66, 69)
                   and len(ins.args_list) == 3 and ins.args_list[1:] == [rule["flag"], 1]
                   for ins in event.instructions):
            raise ValueError("Original event no longer enables the expected music flag: " + id_)
        node = route["states"][str(rule["state"])]
        key = id_ + ".music_state" + str(rule["state"])
        records[key] = dict(decoded[node], registry=id_, when_sp_effects=rule["effects"],
                            max_hp=rule.get("max_hp", 1), original_phase_rule=rule,
                            runtime_verified=False)
    report = dict(tracks=records, nodes={str(n): r for n, r in decoded.items()}, game_launched=False)
    write(WORK / "status.json", report)
    return report


def install(report):
    closed()
    current = read(CATALOG)
    receipt = WORK / "installed.json"
    previous = read(receipt) if receipt.exists() else dict(files={}, bindings={})
    backup = WORK / ("install-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    backup.mkdir()
    shutil.copy2(CATALOG, backup / "music_status.json")
    source_catalog_path = ROOT / "data/poopreign/music_catalog.json"
    source_catalog = read(source_catalog_path)
    shutil.copy2(source_catalog_path, backup / "music_catalog.json")
    for id_, row in report["tracks"].items():
        if id_ in current["tracks"] and current["tracks"][id_] != previous["bindings"].get(id_):
            raise ValueError("Unowned/changed music binding: " + id_)
    for row in report["nodes"].values():
        dest = ROOT / "mod" / row["file"]
        if dest.exists() and sha(dest) not in (row["sha256"], previous["files"].get(row["file"])):
            raise ValueError("Unowned/changed music file: " + str(dest))
    for node, row in report["nodes"].items():
        closed()
        dest = ROOT / "mod" / row["file"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists() or sha(dest) != row["sha256"]:
            atomic(dest, (WORK / "pcm" / (node + ".wav")).read_bytes())
        previous["files"][row["file"]] = row["sha256"]
    for id_, row in report["tracks"].items():
        current["tracks"][id_] = dict(row, installed=True)
        previous["bindings"][id_] = current["tracks"][id_]
        existing = source_catalog["tracks"].get(id_)
        if existing and existing.get("source") != "eldenring":
            raise ValueError("Music catalog identity belongs to another source: " + id_)
        source_catalog["tracks"][id_] = dict({k: v for k, v in row.items()
            if k not in ("file", "status", "installed", "sha256", "frames", "seconds", "rate", "channels")},
            music_node=row["identity"]["music_node"], source_pcm_sha256=row["sha256"])
    closed()
    write(source_catalog_path, source_catalog)
    write(CATALOG, current)
    write(receipt, previous)
    actors = sum('registry' not in row for row in report['tracks'].values())
    print(f"Installed {actors} original actor music bindings and {len(report['tracks']) - actors} phase bindings; existing roster music preserved")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--route-only", action="store_true")
    args = parser.parse_args()
    routes = routing()
    if not args.route_only:
        report = decode(routes)
        if args.install:
            install(report)
