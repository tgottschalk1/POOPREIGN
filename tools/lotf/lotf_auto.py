"""Write the data/lotf_roster.json entry of a creature from the game's own data (raw export + json export must exist).

    tools/.venv/Scripts/python.exe tools/lotf/lotf_auto.py hallowedbrother [...]

Attacks: every montage of the creature's folder with a DamageWindow of its own damage table. The window's times, damage row
and hit box row (bones / sockets, radius, length) are kept as they are. Range: how far the hit volume reaches from where the
clip starts, measured on the animation itself (root travel included). Cooldowns are ours (the behaviour trees are not ported)."""
import json, re, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lotf_extract import OUT, ROOT
import lotf_saa
J = OUT / "json"; ENEMY = "Characters/Enemies/"; DATA = "Blueprints/Data/Character/Enemies/"
BOSS = "Characters/Bosses/"
R, L = "r_arm_prop_env", "l_arm_prop_env"
# names: the game's own name cards (DA_FOE_*_UI / DA_MBO_*_UI)
# key: name, id, folder, data folder, stats row, mesh, weapons [(file under Characters/Weapons, bone)], size, kind, options
T = {
 "hallowedbrother": dict(name="Crimson Rector", dst="c9842", dir="HallowedBrother", skip="|HealingAura", data="HallowedBro", stats="HallowedBro", mesh="SK_HallowedBrother", weapons=[("GreatSwords/HallowedBro_GreatSword/SM_WPN_FOE_GS_HallowedBroGreatSword_B", R)]),
 "umbralassassin": dict(name="Bringer of Stillness", dst="c9843", dir="UmbralAssassin", data="UmbralAssassin", stats="UmbralAssassin", mesh="SK_UmbralAssassin", also={"SAA_AOE_UmbralAssassin_UmbralBlade_Blades": "SAA_AOE_UmbralAssassin_UmbralBlade_Hit"}, weapons=[("ShortSwords/UmbralAssassin_Sword/SM_WPN_FOE_SS_UmbralAssassinBlade_R", R)]),
 "plagueknight": dict(name="Carrion Knight", dst="c9844", dir="PlagueKnight", data="PlagueKnight", stats="PlagueKnight", mesh="SK_PlagueKnight_New", combos={"PokeComboStart": {"PokeComboLoop": .5, "ClawSwipe": .3}, "PokeComboLoop": {"PokeComboOverhead": .7}}, weapons=[("Polearms/PlagueKnight_Staff/SM_WPN_FOE_PA_PlagueKnightStaff_double", R)]),
 "rhogarhound": dict(name="Rhogar Hound", dst="c9845", dir="RhogarHound", data="RhogarHound", stats="RhogarHound", mesh="SK_RhogarHoundNEW", weapons=[]),
 "brotherknight": dict(name="Pureblade", dst="c9846", dir="BrotherKnight", data="BrotherKnight", stats="BroKnight", mesh="SK_BrotherKnight", weapons=[("Hammers/BrotherKnight_Mace/SM_WPN_FOE_HA_BroKnightMace", R), ("Shields/BrotherKnight_Shield/SM_WPN_FOE_SH_BroKnightShield", L)]),
 "marauder": dict(name="Ruiner", dst="c9847", dir="Marauder", data="Marauder", stats="Marauder", mesh="SK_Marauder", skip="|SpawnTotem", combos={"BullCharge_Intro": {"BullCharge_Loop_Long": 1}, "BullCharge_Loop_Long": {"BullCharge_Outro": 1}}, ranges={"BullCharge_Intro": [5, 18]}, cooldowns={"BullCharge_Intro": 14, "SpawnLavaPillar": 16}, weapons=[("GreatAxes/MarauderAxe/SM_WPN_FOE_GA_MarauderAxe", R), ("Shields/Marauder_Shield/SM_WPN_FOE_SH_MarauderShield", L)]),
 "axesthrall": dict(name="Raw Mangler", dst="c9848", dir="AxesThrall", data="AxesThrall", stats="AxesThrall", mesh="SK_AxesThrall", weapons=[("Axes/AxesThrallAxe/SM_WPN_FOE_AX_AxesThrallAxe", R), ("Axes/AxesThrallAxe/SM_WPN_FOE_AX_AxesThrallAxe", L)]),
 "venatorix": dict(name="Sanctified Huntress", dst="c9849", dir="Venatorix", data="Venatorix", stats="Venatorix", mesh="SK_Venatorix", weapons=[("Spears/VenatorixSpear/SM_WPN_FOE_SP_VenatorixSpear", R), ("Shields/VenatorixShield/SM_WPN_FOE_SH_VenatorixShield", L)]),
 "putrid": dict(name="Shuja Warrior", dst="c9850", dir="Putrid", data="Putrid", stats="Putrid", mesh="SK_Putrid", weapons=[("Spears/PutridSpear/SM_WPN_FOE_SP_PutridSpear", R)]),
 "radiantwitch": dict(name="Abbess", dst="c9851", dir="RadiantWitch", data="RadiantWitch", stats="RadiantWitch", mesh="SK_RadiantWitch", no_saa="HomingLaser", skip="|SummonMines", weapons=[("Polearms/RadiantWitch_Staff/SM_WPN_FOE_PA_RadiantWitchStaff", R), ("Magic/RadiantWitchChalice/SM_WPN_FOE_MA_RadiantWitchChalice", L)]),
 "charredspirit": dict(name="Seared Soul", dst="c9852", dir="CharredSpirit", data="CharredSpirit", stats="CharredSpirit", mesh="SK_CharredSpirit", skip="|IceBlood|IceWall|ScreamDisengage|SpamBreaker|Banshee|IceZombie", cooldowns={"SelfSacrifice": 40}, weapons=[]),
 "umbralmama": dict(name="Womb of Despair", dst="c9853", dir="UmbralMama", data="UmbralMama", stats="UmbralMama", mesh="SK_UmbralMama", weapons=[], beams={"UmbralBurst": "head_jnt"}),
 "strider": dict(name="Shuja Strider", dst="c9854", dir="Strider", data="Strider", stats="Strider", mesh="SK_StriderTall", weapons=[], size="large", capsule={"radius": 0.6, "height": 6.0}, skip="|AttackPush", loco={"Death": "AS_Strider_TumpleDown"},
   lift=4.65, native=["Poke", "Death", "Spit"]),
 "visage": dict(name="Mendacious Visage", dst="c9841", dir="UmbralTank", data="UmbralTank", stats="MBO_UmbralTank", mesh="SK_UmbralTank", weapons=[], kind="boss", size="large", capsule={"radius": 1.0, "height": 2.6}, hp_scale=1.0, strip="^(Closed|Open)_",
   skip="|Relaxed|_Nav|_BT_|OLD", bridge="ChargeAttack_(Intro|Outro)_M", hold="ChargeAttack_(start|loop)", ranges={"OpenShell": [5, 20], "ChargeAttack_start": [6, 18]}, cooldowns={"OpenShell": 13, "ChargeAttack_start": 14, "PeakOpenShockwave": 20, "JumpBackward": 14},
   combos={"OpenShell": {"RageClumps_Spawn": .5, "DirectProjectileSpit": .5}, "RageClumps_Spawn": {"CloseShell": 1}, "DirectProjectileSpit": {"CloseShell": 1}, "ChargeAttack_start": {"ChargeAttack_loop": 1}, "ChargeAttack_loop": {"ChargeAttack_end": 1}},
   loco={"Idle": "AS_UmbralTank_Closed_Idle", "WalkF": "AS_UmbralTank_Closed_Walk", "WalkB": "AS_UmbralTank_Closed_WalkBck", "WalkL": "AS_UmbralTank_Closed_WalkLft", "WalkR": "AS_UmbralTank_Closed_WalkRht", "StaggerF": "AS_UmbralTank_Open_ImpactHeavy", "StaggerL": "AS_UmbralTank_Open_ImpactHeavyLft", "StaggerR": "AS_UmbralTank_Open_ImpactHeavyRht", "Stunned": "AS_UmbralTank_Open_Staggered", "Death": "AS_UmbralTank_Closed_Death", "TurnL": "AS_UmbralTank_Closed_TurnLft90", "TurnR": "AS_UmbralTank_Closed_TurnRht90"}),
 "pieta": dict(name="Pieta, She of Blessed Renewal", dst="c9860", root=BOSS, dir="Pieta", data="Bosses/Pieta", stats="Pieta", mesh="SK_PietaLight", skip="|Flight|PhaseTransition", ranges={"linear_thrust_01": [0, 9]}, combos={"Light_Vertical_Downward": {"Light_Vertical_Downward_Follow_Up": .6}}, drop="Wings", weapons=[("GreatSwords/PietaLight_GreatSword/SM_WPN_FOE_GS_PietaLightGreatSword", R)], kind="boss", hp_scale=2.0),
 "spurned": dict(name="Spurned Progeny", dst="c9861", root=BOSS, dir="FireGiant", data="Bosses/FireGiant", stats="FireGiant", mesh="SK_FireGiant", scale=0.55, fx_radius=3.5, weapons=[], skip="|Platform|Crouch|ThirdArm", kind="boss", walk_rate=2.0, ranges={"ClawShred_Left": [0, 4.8], "ClawShred_Right": [0, 4.8], "standing_swipe_left": [0, 5.2], "standing_swipe_right": [0, 5.2], "Double_Smash_Finisher": [0, 5.2]},   # comes close enough for all of its attacks
  
   loco={"Idle": "AS_FireGiant_Standing_idle", "WalkF": "AS_FireGiant_standing_walk", "StaggerF": "AS_FireGiant_Impact_Weakened_Enter", "Stunned": "AS_FireGiant_Impact_Weakened_Loop", "Death": "AS_FireGiant_Impact_Death", "TurnL": "AS_FireGiant_standing_turn_left_90", "TurnR": "AS_FireGiant_standing_turn_Right_90"}, size="large", capsule={"radius": 2.0, "height": 7.0}),
 "tancred": dict(name="Tancred, Master of Castigations", dst="c9862", root=BOSS, dir="Chastener_A", data="Bosses/ChastenerA", stats="ChastenerA", mesh="SK_ChastenerA", sockets=[BOSS + "SwampKnight/Knight"], weapons=[], kind="boss", size="large", capsule={"radius": 0.8, "height": 2.8}),
 "reinhold": dict(name="Reinhold the Immured", dst="c9863", root=BOSS, dir="Chastener_B", data="Bosses/ChastenerB", stats="ChastenerB", mesh="Meshes/SK_ChastenerB", weapons=[],
   loco={"Idle": "AS_CHAB_Idle_Break", "WalkF": "AS_CHAB_Walk_RM", "StaggerF": "AS_CHAB_Impact_Knockdown_Downward", "Stunned": "AS_CHAB_Impact_Knockdown_Downward", "Death": "AS_CHAB_Death"}, kind="boss", size="large", capsule={"radius": 1.0, "height": 3.0}, hp_scale=0.3),
 "hushed": dict(name="The Hushed Saint", dst="c9864", root=BOSS, dir="SwampKnight/Knight", data="Bosses/SwampKnight/Knight", stats="SwampKnight_Knight", mesh="SK_SwampKnight", skip="|_Mounted", weapons=[],
   loco={"Stunned": "AS_SwampKnight_Staggered_Retargeted", "WalkB": "AS_SwampKnight_WalkBack", "WalkL": "AS_SwampKnight_WalkLeft", "WalkR": "AS_SwampKnight_WalkRight"}, kind="boss", size="large", capsule={"radius": 0.6, "height": 2.4}, hp_scale=1.0),
 "lightreaper": dict(name="The Lightreaper", dst="c9865", root=BOSS, dir="LampHunterRider", data="Bosses/LampHunter", stats="LampHunterRider", mesh="SK_S_LampHunterRider", weapons=[], skip="|Soulflay|Transition_PH", ranges={"Unmounted_Lft_Cage_RunStartUp": [5, 16], "Unmounted_Rht_Cage_RunStartUp": [5, 16]}, combos={"Unmounted_Lft_Cage_RunStartUp": {"Unmounted_Left_Cage_Run": 1}, "Unmounted_Rht_Cage_RunStartUp": {"Unmounted_Right_Cage_Run": 1}, "Unmounted_Left_Cage_Run": {"Unmounted_Attack_CageRun_Left_Slash": 1}, "Unmounted_Right_Cage_Run": {"Unmounted_Attack_CageRun_Right_Slash": 1}},
   drop="Spear|Shield",   # his own model carries every weapon; spear and shield belong to the mounted phase
   loco={**{n: "AS_LH_Unmounted_" + a for n, a in dict(Idle="Idle_Break", WalkF="Walk_Fwd", WalkB="Walk_Bck", WalkL="Walk_Lft", WalkR="Walk_Rht", Run="Run_Fwd", StaggerF="Impact_Heavy_Front", StaggerB="Impact_Heavy_Back", StaggerL="Impact_Heavy_Leftward", StaggerR="Impact_Heavy_Rightward", Stunned="Impact_Staggered", Death="Death").items()}}, kind="boss", hp_scale=0.25),
}
SKIP = r"HardMode|Fall_|Stabbed|UNUSED|OLD_|NotUsed|Clone|Statue|Pumpkin|ShadowDodge|ExitShadow|Death|Impact|Stagger|Parr(y|ied)"

def load(p): return json.loads(p.read_text(encoding="utf8"))
def rot(q, v):
    q, v = np.asarray(q, float), np.asarray(v, float); u = q[..., :3]; t = 2 * np.cross(u, v); return v + q[..., 3:4] * t + np.cross(u, t)
def mul(a, b):
    ax, ay, az, aw = np.moveaxis(np.asarray(a, float), -1, 0); bx, by, bz, bw = np.moveaxis(np.asarray(b, float), -1, 0)
    return np.stack([aw*bx+ax*bw+ay*bz-az*by, aw*by-ax*bz+ay*bw+az*bx, aw*bz+ax*by-ay*bx+az*bw, aw*bw-ax*bx-ay*by-az*bz], -1)

class Pose:
    """raw animation of one creature in Unreal space (cm, X forward, Z up)"""
    def __init__(s, key):
        s.raw = OUT / "raw" / key; s.bones = load(s.raw / "mesh.json")["bones"]; s.names = [b["name"] for b in s.bones]; s.anims = load(s.raw / "anims.json"); s.low = {n.lower(): i for i, n in enumerate(s.names)}
    def world(s, anim, t):
        a = s.anims[anim]; d = np.memmap(s.raw / "anim" / f"{anim}.bin", "<f4", "r").reshape(a["frames"], len(a["bones"]), 10); f = int(np.clip(round(t * a["fps"]), 0, a["frames"] - 1)); at = {b: i for i, b in enumerate(a["bones"])}
        P, Q = [], []
        for i, b in enumerate(s.bones):
            tr, q = (d[f, at[b["name"]], :3], d[f, at[b["name"]], 3:7]) if b["name"] in at else (b["t"], b["r"])
            if b["parent"] < 0: P.append(np.array(tr, float)); Q.append(np.array(q, float))
            else: P.append(P[b["parent"]] + rot(Q[b["parent"]], tr)); Q.append(mul(Q[b["parent"]], q))
        return P, Q

def sockets(cfg, weapons):
    """socket name (lower case) -> (bone, position in the bone)"""
    out = {}
    def read(p, bone=None):
        for e in load(p):
            if "Socket" not in e["Type"]: continue
            v = e["Properties"]; l = v.get("RelativeLocation", {}); b = bone or v.get("BoneName")
            out.setdefault(str(v.get("SocketName")).lower(), (b, [l.get("X", 0), l.get("Y", 0), l.get("Z", 0)]))
    for w, bone in weapons:
        p = J / "Characters/Weapons" / f"{w}.json"
        if p.exists(): read(p, bone)
    for d in [cfg.get("root", ENEMY) + cfg["dir"], *cfg.get("sockets", [])]:
        for p in sorted((J / d).glob("SK*.json")): read(p)
    return out

def boxes(row, sock, pose, cfg):
    """[(bone, offset, bone2, offset2, radius m)]; None when a bone is unknown"""
    out = []
    def at(n):
        n = n.lower()
        if n in sock and sock[n][0] and sock[n][0].lower() in pose.low: return pose.names[pose.low[sock[n][0].lower()]], list(sock[n][1])
        if n in pose.low: return pose.names[pose.low[n]], [0., 0, 0]
    for h in row["HitBoxes"]:
        a = at(h["StartBoneName"])
        if not a: continue
        o = h["LocalOffset"]; a = (a[0], [a[1][k] + o[c] for k, c in enumerate("XYZ")]); r = max(h["CapsuleRadius"] * cfg.get("scale", 1.0), 25) / 100
        if h["HitBoxType"].endswith("FromBoneToBone"):
            b = at(h["EndBoneName"])
            if not b: continue
        else:
            n = h["CapsuleLength"] + h["ExtraCapsuleLength"]; axis = "XYZ".index(h["AxisFromBone"][-1]) if h["AxisFromBone"][-1] in "XYZ" else 0; e = list(a[1]); e[axis] += -n if h["bInvertAxis"] else n; b = (a[0], e) if n else a
        out.append([a[0], a[1], b[0], b[1], round(r, 3)])
    return out

def spawns(montage, clock, length, cfg, pose, sock):
    """the abilities (lotf_saa.py) this montage releases, at clip time, with the bone they leave from"""
    out = []; own = cfg.get("tags", r"Character\.Enemy\.(%s)$|Phase\.3|Encircle\.Default|ReinforcedShield" % cfg["data"].split("/")[-1])
    for t, held, saa, bone, d, cond, typ in lotf_saa.notifies(montage):
        if re.search(cfg.get("no_saa", "$^") + "|NPC|DarkPieta|Simulacrum|HardMode|WideFov|Grab|Clone|BlockImpact", saa): continue
        if cond and cond[0] and cond[1] == bool(re.search(own, cond[0])): continue   # "only with the tag" / "only without it"
        c = clock(t)
        if c is None or c >= length - 0.02: continue
        o = d.get("LocalOffset") or {}; o = [o.get(k, 0.) or 0. for k in "XYZ"]; b = str(bone).lower()
        if b in sock and sock[b][0] and sock[b][0].lower() in pose.low: o = [x + y for x, y in zip(o, sock[b][1])]; b = sock[b][0].lower()
        if b not in pose.low: b = "root_env"
        recs = lotf_saa.flatten(saa, 0, lotf_saa.tail(d.get("ReferenceActor")) == "Target", 0, held)
        for r in list(recs):   # a hit the game keeps apart from its visual (nothing in the data links the two)
            if r["saa"] in cfg.get("also", {}): recs += lotf_saa.flatten(cfg["also"][r["saa"]], r["t"], r["target"], 1, None)
        for r in recs:
            if r["radius"] > 24 or r["kind"] == "area" and r["life"] > 60: continue   # arena-wide supernova and lava floor: nowhere to hide on Limveld's open ground
            if not r["target"] and c + r["t"] > length - 0.02:
                if r["kind"] != "area" or r["life"] < 1.0: continue
                r = {**r, "t": 0.0}   # ground fire that would catch after the clip is over: it burns from the moment it is dropped
            r = {**r, "at": round(max(0.0, c) + (0 if r["target"] else r["t"]), 4), "bone": pose.names[pose.low[b]], "offset": [round(x, 1) for x in o]}
            if not any(x["saa"] == r["saa"] and x["kind"] == r["kind"] and abs(x["at"] - r["at"]) < 0.03 and x["bone"] == r["bone"] and x["t"] == r["t"] for x in out): out.append(r)
    return out

def spawn_range(sp, scale):
    """[near, far] at which an attack made only of abilities is worth using"""
    def far(r):
        if r["kind"] == "beam" or r["target"]: return 18.
        way = r["speed"] * r["life"]; return min(24., max(8., way * 0.7)) if way > 9 else way * 0.8
    s = [far(r) for r in sp if r["kind"] in ("shot", "beam") or r["target"]]
    if s: return [3. if max(s) > 9 else 0, round(max(s), 1)]
    return [0, round(max(2.0, max((r["radius"] + max(0, r.get("forward", 0))) * scale for r in sp) * 0.7), 1)]

def pick(anims, pats, skip=r"Relaxed|Parry|Block|_PH_|Fall|Stab|Turn|Attack|UpwardRun|DownwardRun|UppercutRun|Shadow|_to_|NoRM|Statue|Umbral_"):
    for p in pats:
        c = sorted((n for n, a in anims.items() if re.search(p, n) and not a["additive"] and not re.search(skip, n.replace("UmbralAssassin", "").replace("UmbralMama", ""))), key=len)
        if c: return c[0]

def unit(key):
    cfg = T[key]; pose = Pose(key); A = pose.anims; weapons = cfg["weapons"]; sock = sockets(cfg, weapons); data = J / DATA / cfg["data"]; 
    tab = lambda w: [p for p in data.rglob("*.json") if re.search(w, p.stem) and p.stem.startswith(("DT_", "Boss_"))]
    dm, hb = (next(iter(tab(w)), None) for w in ("DamageDef", "Hit[Bb]oxe?s?")); dmg, hit = (load(p)[0]["Rows"] if p else {} for p in (dm, hb))
    clips, used = {}, {}
    def clip(name, anim, cid, loop=False):
        if anim: clips[name] = {"id": cid, "anim": anim, **({"loop": True} if loop else {})}
    # the _ROOT variants carry the root travel the engine needs
    loco = [("Idle", [r"_IdleCombat$", r"_Idle$", r"_standidle_01$"], 3000, 1), ("WalkF", [r"_Walk(Fnt|Fwd)?_ROOT$", r"_Walk(Fnt|Fwd)?$"], 3001, 1), ("WalkB", [r"_WalkB(ck|wd)_ROOT$", r"_WalkB(ck|wd|ack)$", r"_WalkBlock_Bck$"], 3002, 1), ("WalkL", [r"_WalkLft_ROOT$", r"_WalkL(ft|eft)$", r"_WalkBlock_Lft$"], 3003, 1), ("WalkR", [r"_WalkR(ht|ft|gt)_ROOT$", r"_WalkR(ht|ft|gt|ight)$", r"_WalkBlock_Rht$"], 3004, 1), ("Run", [r"_Run(Fnt|Fwd)?_ROOT$", r"_Run(Fnt|Fwd)?$"], 3005, 1),
            ("StaggerF", [r"_ImpactHeavy(Fnt)?$", r"_Impact\w*Fnt$", r"_ImpactMedium$", r"_Staggered\w*$"], 3030, 0), ("StaggerB", [r"_ImpactHeavyBck$"], 3031, 0), ("StaggerL", [r"_ImpactHeavyLft$"], 3032, 0), ("StaggerR", [r"_ImpactHeavyRht$"], 3033, 0), ("Stunned", [r"_Staggered(Fnt)?$", r"_ImpactHeavy(Fnt)?$"], 3034, 0), ("Death", [r"_Death(_A)?$", r"_Death"], 3035, 0)]
    if key == "venatorix": cfg = {**cfg, "loco": {**{"Walk"+x: "AS_Venatorix_WalkBlock_"+y for x, y in (("B", "Bck"), ("L", "Lft"), ("R", "Rht"))}, **cfg.get("loco", {})}}   # she only side-steps behind her guard
    for n, a in cfg.get("loco", {}).items():
        if a not in A: raise SystemExit(f"{key}: {n}: no animation {a}")
    for n, pats, cid, lp in loco: clip(n, cfg.get("loco", {}).get(n) or pick(A, pats), cid, bool(lp))
    for n, p, cid in (("TurnL", r"(?<!Block)(_Idle)?_?Turn_?Lft_?90$|_TurnLft_RM$", 3036), ("TurnR", r"(?<!Block)(_Idle)?_?Turn_?Rht_?90$|_TurnRht_RM$", 3037)): clip(n, cfg.get("loco", {}).get(n) or next((a for a in sorted(A) if re.search(p, a) and "Wings" not in a and "Block" not in a and "Parry" not in a), None), cid)
    if cfg.get("walk_rate"): w = clips["WalkF"]; w["segs"] = [[0.0, cfg["walk_rate"], round(A[w["anim"]]["length"] / cfg["walk_rate"], 4)]]   # no run of its own and too slow to follow anyone
    missing = [n for n in ("Idle", "WalkF", "StaggerF", "Stunned", "Death") if n not in clips]
    if missing: raise SystemExit(f"{key}: no clip for {missing}; have {sorted(A)}")
    attacks, dropped, cid = [], [], 3010
    for p in sorted((J / cfg.get("root", ENEMY) / cfg["dir"]).rglob("*Montage*.json")):
        if re.search(SKIP + cfg.get("skip", ""), p.stem): continue
        d = load(p); by = {e["Name"]: e for e in d}; m = next((e for e in d if e["Type"] == "AnimMontage"), None)
        if not m: continue
        seg = m["Properties"]["SlotAnimTracks"][0]["AnimTrack"]["AnimSegments"]
        if not seg: continue
        name0 = (seg[0].get("AnimReference") or {}).get("ObjectName"); same = []
        for x in seg:   # the pieces that play the same animation, up to a change of animation
            if (x.get("AnimReference") or {}).get("ObjectName") != name0: break
            same.append([round(x["AnimStartTime"], 4), round(x["AnimPlayRate"], 4), round((x["AnimEndTime"] - x["AnimStartTime"]) / max(x["AnimPlayRate"], 1e-3), 4), x["StartPos"]])
        retimed = len(same) > 1 and any(abs(x[1] - 1) > 0.01 or abs(x[0] - (y[0] + y[1] * y[2])) > 0.05 for x, y in zip(same[1:], same)) or abs(same[0][1] - 1) > 0.01
        seg = seg[0]; anim = seg["AnimReference"]["ObjectName"].split("'")[1] if seg.get("AnimReference") else None; hits = {}
        for n in m["Properties"].get("Notifies", []):
            r = (n.get("NotifyStateClass") or {}).get("ObjectName", "")
            if not r.startswith("DamageWindow'"): continue
            v = by[r.split(":")[-1].strip("'")]["Properties"]; a, h = v.get("AttackDamageDefinition") or {}, v.get("AttackHitBoxesDefinition") or {}
            if not dm or dm.stem not in (a.get("DataTable") or {}).get("ObjectName", "") or a.get("RowName") not in dmg or a["RowName"] in ("NoDamage", "Landing") or h.get("RowName") not in hit: continue
            t = n["LinkValue"] if retimed else (n["LinkValue"] - seg["StartPos"]) * seg["AnimPlayRate"] + seg["AnimStartTime"]
            if retimed and t > sum(x[2] for x in same): dropped.append(f"{p.stem}: hit after a change of animation"); continue
            bx = boxes(hit[h["RowName"]], sock, pose, cfg)
            if not bx: dropped.append(f"{p.stem}: hit boxes {h['RowName']}"); continue
            hits.setdefault(round(t, 2), {"t": [round(t, 4), round(t + n["Duration"] * (1 if retimed else seg["AnimPlayRate"]), 4)], "row": a["RowName"], "boxes": bx})   # one per moment: the others are for parries, clones, umbral
        sp_any = [x for x in lotf_saa.notifies(d) if lotf_saa.flatten(x[2])]; bridge = bool(re.search(cfg.get("bridge", "$^"), p.stem))
        if not hits and not sp_any and not bridge: continue
        if anim not in A: dropped.append(f"{p.stem}: animation {anim} not exported"); continue
        total = sum(x[2] for x in same) if retimed else A[anim]["length"]; clock = lambda t: (t - same[0][3] if t <= same[0][3] + total + 0.01 else None) if retimed else (t - seg["StartPos"]) * seg["AnimPlayRate"] + seg["AnimStartTime"]
        sp = spawns(d, clock, total, cfg, pose, sock)
        if not hits and not sp and not bridge: continue
        hits = [hits[t] for t in sorted(hits)]; far, side = [], []; keep = []
        for h in hits:   # the same swing listed twice (plain / buffed / holy row a few ms apart) hits once, with the plain row
            if keep and h["t"][0] - keep[-1]["t"][0] < 0.025:
                both = keep[-1]["boxes"] + [b for b in h["boxes"] if b not in keep[-1]["boxes"]]
                if re.search("buffed|holy", keep[-1]["row"], re.I) and not re.search("buffed|holy", h["row"], re.I): keep[-1] = h
                keep[-1] = {**keep[-1], "boxes": both}; continue
            keep.append(h)
        merged = []
        power = lambda r: sum(x["Value"] for x in dmg[r]["DamagePercentageMultiplier"] if x["Key"]["TagName"].rsplit(".", 1)[-1] in ("Physical", "Holy", "Fire", "Dark"))
        for h in keep:   # windows that mostly overlap are one blow (body + ground + weapon volumes): Nightreign would count each of them
            p_ = merged[-1] if merged else None
            if p_ and min(h["t"][1], p_["t"][1]) - h["t"][0] >= 0.5 * min(h["t"][1] - h["t"][0], p_["t"][1] - p_["t"][0]):
                merged[-1] = {"t": [p_["t"][0], max(h["t"][1], p_["t"][1])], "row": max(p_["row"], h["row"], key=power), "boxes": p_["boxes"] + [b for b in h["boxes"] if b not in p_["boxes"]]}
            else: merged.append(h)
        hits = [{**h, "boxes": h["boxes"][:16]} for h in merged]
        def when(t):
            if not retimed: return t
            for a0, rate, secs, _ in same:
                if t <= secs: return a0 + t * rate
                t -= secs
            return a0 + secs * rate
        P0 = pose.world(anim, when(0))[0][0]
        for h in hits:
            P, Q = pose.world(anim, when(sum(h["t"]) / 2))
            for b1, o1, b2, o2, r in h["boxes"]:
                for b, o in ((b1, o1), (b2, o2)):
                    i = pose.low[b.lower()]; w = P[i] + rot(Q[i], o) - P0; far.append(float(np.hypot(w[0], w[1])) / 100 * cfg.get("scale", 1.0) + r); side.append(float(w[0]) / 100 * cfg.get("scale", 1.0))
        first = hits[0]["t"][0] if hits else sp[0]["at"] if sp else total / 2; travel = pose.world(anim, when(first))[0][0] - P0; travel = float(travel[0]) / 100 * cfg.get("scale", 1.0); reach = max(far, default=0); behind = bool(side) and np.mean(side) < -0.4
        held = lambda s_: s_["life"] if s_["kind"] == "beam" else (s_.get("repeat") or [0, 0])[0] * (s_.get("repeat") or [0, 0])[1]
        ends = max([h["t"][1] for h in hits] + [min(total, s_["at"] + held(s_)) for s_ in sp] or [total - 0.55]); cut = []
        if re.search(cfg.get("hold", "$^"), anim): ends = total - 0.05   # the next part starts where this one ends   # when the game lets this swing flow on: its first interrupt window after the last hit
        for n in m["Properties"].get("Notifies", []):
            r = (n.get("NotifyStateClass") or n.get("Notify") or {}).get("ObjectName", "")
            if r.startswith(("ANS_InterruptibleWindow", "AnimNotify_InterruptEnabledCombo", "AnimNotify_InterruptEnabledAttack")):
                t = n["LinkValue"] if retimed else (n["LinkValue"] - seg["StartPos"]) * seg["AnimPlayRate"] + seg["AnimStartTime"]
                if t >= ends - 0.02: cut.append(t)
        short = re.sub(r"^((FW_)?AS_[A-Za-z]+?|PietaLight|PietaDark)_", "", re.sub(r"_?Montage\w*$", "", p.stem) if retimed else anim); short = re.sub(r"^Attack_?", "", short)
        short = re.sub(cfg.get("strip", "$^"), "", short)
        if short in clips: continue
        clip(short, anim, cid)
        if retimed: clips[short]["segs"] = [x[:3] for x in same]
        cid += 1 if cid != 3029 else 11; combo = bool(re.search(r"Combo_|_From|Finisher", anim, re.I))
        near = round(max(0.0, travel - 1.5), 1) if travel > 2.5 else 0; rng_ = [near, round(max(1.6, reach * 0.9), 1)]; cool = round((9 if travel > 2.5 else 6) + (3 if combo else 0), 1)
        if not hits and sp: rng_ = spawn_range(sp, cfg.get("scale", 1.0)); rng_[1] = round(rng_[1] + max(0, travel), 1); cool = 14.0 if rng_[1] > 8 or max(s_["radius"] for s_ in sp) > 7 else 9.0
        if short in cfg.get("beams", {}):   # a long thin hit box that is a beam in the game: fired as one, so it is seen (as a box it also missed beyond 2 m, 12-25 test)
            sp = sp + [{"saa": "SAA_Umbral" + short, "t": 0, "target": False, "cue": [], "kind": "beam", "damage": {"mult": {x["Key"]["TagName"].rsplit(".", 1)[-1]: x["Value"] for x in dmg[h["row"]]["DamagePercentageMultiplier"] if x["Key"]["TagName"].rsplit(".", 1)[-1] in ("Physical", "Holy", "Fire", "Dark")}, "status": [], "knockback": 1.0, "down": False},
                        "radius": max(b[4] for b in h["boxes"]), "life": round(h["t"][1] - h["t"][0], 3), "sweep": 0.0, "at": h["t"][0], "bone": cfg["beams"][short], "offset": [0.0, 0.0, 0.0]} for h in hits]; hits = []
        rng_ = cfg.get("ranges", {}).get(short, rng_); cool = cfg.get("cooldowns", {}).get(short, cool)
        attacks.append({"clip": short, "hits": hits, "range": rng_, **({"spawns": sp} if sp else {}), **({"bridge": True} if not hits and not sp else {}), "combo_at": round(min([min(cut) if cut else ends + 0.4, total - 0.05]), 3), "cooldown": cool, "angle": 100, **({"behind": True} if behind else {})})
    if not attacks: raise SystemExit(f"{key}: no attack found; dropped {dropped}")
    if cid > 3099: raise SystemExit(f"{key}: too many attacks ({len(attacks)})")
    # chains: "..._Combo_From<opener>", numbered / lettered parts, "..._followUp"; a part that only exists inside a chain is never an opener
    by = {a["clip"]: a for a in attacks}; links = {}
    def link(a, b_, chance): links.setdefault(a, {})[b_] = chance
    for n in by:
        g = re.search(r"_Combo_From(\w+)$", n, re.I)
        if g:
            o = g[1].lower().replace("upwardrun", "uppercutrun"); o = next((x for x in sorted(by, key=len) if x != n and not re.search("_From", x, re.I) and x.lower().replace("_", "").endswith(o)), None)
            if o: link(o, n, 0.35)
        g = re.search(r"^(.*?Combo_?)([1-8A-H])(_NEW|_V2)?$", n)
        if g:
            nx = g[1] + chr(ord(g[2]) + 1) + (g[3] or "")
            if nx in by: link(n, nx, 0.75)
        g = re.search(r"^(.*?)(_01)?$", n)[1]
        for x in by:
            if x != n and re.fullmatch(re.escape(g) + r"_followUp(_01)?", x, re.I): link(n, x, 0.6)
    for a_, v in cfg.get("combos", {}).items():
        for b_, c_ in v.items():
            if a_ not in by or b_ not in by: raise SystemExit(f"{key}: combo {a_} -> {b_}: have {sorted(by)}")
            link(a_, b_, c_)
    for a_, v in links.items():
        fixed = a_ in cfg.get("combos", {}) and sum(cfg["combos"][a_].values()) >= 1   # one move cut into parts (charge, cage run, open head): always plays on, wherever the player is
        total = 1.0 if fixed or max(v.values()) >= 1 else max(1.0, sum(v.values()) / 0.85); by[a_]["follow_ups"] = [{"name": b_, "chance": round(c_ / total, 3), "range": 99.0 if fixed else round(by[b_]["range"][1] + 1.0, 1)} for b_, c_ in v.items()]
        for b_ in v: by[b_]["combo_only"] = True
    openers = [a for a in attacks if not a.get("combo_only")]
    if not openers: raise SystemExit(f"{key}: every attack is a combo part")
    b = pose.low; jn = lambda *c: next((pose.names[b[x]] for x in c if x in b), pose.names[0])
    dummies = {"Head": jn("head_jnt"), "Chest": jn("spine_d_jnt", "spine_c_jnt", "spine_e_jnt", "spine_b_jnt"), "RightHand": jn("r_arm_wrist_jnt", "r_arm_1_wrist_jnt", "head_jnt"), "LeftHand": jn("l_arm_wrist_jnt", "l_arm_1_wrist_jnt", "head_jnt")}
    print(f"{key}: {len(attacks)} attacks, {len(clips)} clips; dropped {dropped}")
    for n, c in clips.items(): print(f"   {c['id']} {n}: {c['anim']} ({A[c['anim']]['length']:.1f} s)")
    for a in attacks: print("  ", a["clip"], "SPAWNS %d" % len(a["spawns"]) if a.get("spawns") else "", [(h["t"], h["row"], len(h["boxes"])) for h in a["hits"]], a["range"], a["cooldown"], "BEHIND" if a.get("behind") else "", "combo part" if a.get("combo_only") else "", f"-> {[(f['name'], f['chance']) for f in a['follow_ups']]} at {a['combo_at']}" if a.get("follow_ups") else "")
    if cfg.get("lift"):   # Strider: the game walks its stilts by physics; its on-foot clips are raised onto them, the ones made on stilts stay
        for n, c in clips.items():
            if n not in cfg["native"]: c["lift"] = cfg["lift"]
    kind = cfg.get("kind", "enemy")
    return {"name": cfg["name"], "dst": cfg["dst"], "kind": kind, "size": cfg.get("size", "human"), "mesh": f"{cfg.get('root', ENEMY)}{cfg['dir']}/{cfg['mesh']}", "stats": cfg["stats"], **({"damage_table": dm.stem} if dm else {}), "hp_scale": cfg.get("hp_scale", 1.5 if kind == "enemy" else 0.5), "damage_scale": cfg.get("damage_scale", 1.6 if kind == "enemy" else 1.0),
            "pause": 1.2, "capsule": cfg.get("capsule", {"radius": 0.45, "height": 1.9}), "weapons": [{"bone": bone} for _, bone in weapons], "dummies": dummies, "clips": clips, "attacks": attacks, "auto": True, **{k: cfg[k] for k in ("drop", "scale", "fx_radius") if cfg.get(k)}}

if __name__ == "__main__":
    f = ROOT / "data/lotf_roster.json"
    for k in sys.argv[1:]:
        u = unit(k); r = json.loads(f.read_text()); r["units"][k] = u; f.write_text(json.dumps(r, indent=1) + "\n")
