"""Reviewed grounded actions by FSM node id. Values are weapon-bank motion ids.
Use the node recording where available. The maps also identify the expected attack
independently of the compiler, so losing a timeline cannot turn it into a link.
"""
ATTACK = {
    "ls": {1:104, 2:108, 3:107, 4:105, 5:109, 6:110, 7:103, 8:128, 9:127, 10:102,
           11:101, 12:106, 23:112, 28:140, 38:107, 45:170},
    # db 14 / 12 (Archdemon combo) and the right-hand spins 61 / 8 are matched by clip shape, not seen in the lab
    "db": {14:118, 12:119, 61:107, 8:109, 1:101, 2:103, 3:102, 6:107, 7:145, 9:146, 10:104, 11:110, 13:121, 15:114,
           16:111, 31:123, 34:122, 37:130, 39:129, 40:124, 54:104, 60:145},
    "sns": {0:101, 2:102, 3:103, 5:104, 6:106, 7:112, 8:120, 9:121, 10:105, 11:118, 12:119,
            14:116, 34:135, 38:123, 39:122, 47:141, 60:344},
    "hammer": {1:102, 2:101, 6:103, 7:113, 9:105, 10:135, 11:106, 13:134, 66:182, 67:186,
               52:191, 53:193, 54:198, 61:200, 55:202},
    "sa": {1:101, 3:103, 4:102, 5:118, 6:144, 7:104, 13:120, 16:146, 17:260, 39:122,
           61:181, 62:156, 77:178, 86:270, 89:272},
    "cb": {1:101, 2:102, 3:107, 5:106, 6:105, 7:103, 12:145, 15:135, 16:136, 17:143,
           18:144, 19:147, 58:107, 96:134},
    "ig": {1:110, 2:103, 3:101, 4:117, 5:118, 6:115, 8:102, 9:114},
    "lance": {10:102, 13:112, 1:105, 2:106, 3:107, 4:131, 5:133, 6:135, 7:136, 8:134, 9:132, 16:116, 39:121},
    "gl": {1:105, 2:111, 3:106, 4:128, 5:109, 14:117, 15:116, 16:123, 42:143, 55:112,
           97:144, 96:145},
    "hh": {1:102, 2:101, 3:145, 4:106, 5:104, 6:103, 7:105, 30:108, 61:180, 62:170, 63:160, 69:190},
}
# Non-damaging actions (e.g. enter demon mode). Link motions come straight from the FSM.
UTILITY = {"db": {22:18, 23:47}, "sns": {4:110, 29:5, 13:6, 15:7}, "hammer": {29:132, 4:133, 41:162}, "cb": {4:104, 11:5, 13:6},
           "lance": {38:5, 18:6, 37:7, 11:120, 21:122, 94:101, 15:103, 107:176}, "gl": {23:5, 13:6, 24:7}}
# Shield up (runner GuardTick): guard start / hold and the thrusts made from behind the shield. Clips 5 / 6 / 7 were
# recorded for the Sword and Shield; motion 6 is the looping clip in all four banks.
GUARD = {"sns": (29, 13), "lance": (38, 18, 16, 11, 107), "gl": (23, 13, 15, 14, 16), "cb": (11, 13)}
# A released RT before GraphTick's 150 ms release threshold still gets a swing.
# 13 / 18: the raised shield loops until RT is let go (its clip ran out into a drop and re-raise every 3.3 s).
AUTO = {"sns": {29:13, 13:13}, "lance": {38:18, 18:18, 16:18, 94:10, 10:10, 107:18}, "gl": {23:13, 13:13, 97:96}, "hammer": {29:4, 41:4}, "sa": {6:13, 89:16}, "cb": {4:5, 11:13, 13:13}}
# Resolve hit-confirm recoil nodes into the corresponding follow-up button.
BYPASS = {"hammer": {49:53, 50:54, 51:61, 62:55},
          "sa": {2:49, 18:4}}
# Mid thrust follow-ups missing from the decoded condition list. Same progression
# as the sweep-to-mid links 59/60 and the high-thrust chain.
# RT held in neutral raises the shield (MHW's Rキープ), also when it was held through the end of a move.
# Counter stance (lab): thrusts by itself after 1.97 s or when it blocks a hit ("HIT"), a short thrust when let go early.
EXTRA = {"db": {0:{"RT":(23, .05, "鬼人化")}}, "lance": {0:{"RT":38, "RT~":38, "RT+Y":16}, 11:{"RT+B~":(39, 1.97), "RT+B^":21, "HIT":39}, 10:{"A":15}, 18:{"RT^":37}, 38:{"RT^":37}, 1:{"Y":4}, 2:{"Y":4}, 4:{"Y":9}, 5:{"Y":9}},
         "gl": {0:{"RT":23, "RT~":23, "RT+Y":15}, 13:{"RT^":24}, 23:{"RT^":24}},
         "sns": {1:{"RT":29, "RT~":29}, 13:{"RT^":15}, 29:{"RT^":15, "RT+B":14, "RT+Y":6}},
         "cb": {0:{"RT":11, "RT~":11}}}
# Observed action entry AFTER the lead-in. LS 101, 102 and 103 also have full-clip direct entries.
ENTRIES = {"ls": {53:48, 31:22, 40:14, 37:28, 39:28, 30:17, 32:18}}
# Additional input spellings and state disambiguation for GraphTick.
INPUT = {
    "ig": {(0,1):"Y@S", (0,2):"Y"},
    "lance": {(0,94):"RT+YB", (10,107):"RT~"},
    "gl": {(3,1):None, (42,97):"Y"},
    "sa": {(0,7):"Y@S", (0,60):"B", (1,60):"B", (3,11):"B", (4,60):"B", (7,60):"B",
           (61,60):"B", (62,60):"B", (5,5):"B", (5,10):"RT", (5,65):"Y"},
    "cb": {(4,6):"B^", (4,5):None},
    "hammer": {(0,29):"RT", (29,9):"RT^", (29,4):None, (29,41):"RT+B", (4,41):"RT+B",
               (4,9):"RT^", (4,10):"RT^", (4,11):"RT^", (4,66):"RT^", (4,67):"RT^", (52,49):"B", (53,50):"B", (54,51):"B", (61,62):"B"},
    "sns": {(1,4):None, (4,7):"B~", (4,21):"B@B", (4,22):"B@F"},
    # lab: standing Y is 1 (72) / in Demon Mode 31 (77); 11 / 34 are the moving versions
    "db": {(0,11):None, (0,34):None},
}

def horn_token(props):
    for p in props:
        if p == "柄攻撃":
            return "Y@B"
        if p.startswith("演奏開始"):
            return {"前":"RT@F", "後ろ":"RT@B", "左":"RT@L", "右":"RT@R", "通常":"RT"}[p[5:-1]]

# Link conditions the runner evaluates (src/lab/mhw_weapon.cpp FlagsMet, data/weapons/weapon_mechanics.json).
GATES = {
    "ls": ("練気ゲージ判定", "オーラレベル", "見切り回避成功"),
    "db": ("鬼人化", "非鬼人化", "鬼人強化"),
    "hammer": ("溜めLV", "バフ中", "攻撃ヒット"),
}
# Conditions that are always true for a drawn weapon on the ground without the slinger.
NO_CONDITION = ("フェイズ1", "NoAim", "NoAim(TLを無視)", "溜め攻撃", "R押してない", "スタミナ切れ", "アクション終了", "エネステ無視ヒットではない")
# Actions that play a second motion by themselves (lab): node -> motion.
CHAIN = {"hh": {3:146}, "hammer": {41:163}, "lance": {21:(106, 16)}}
# Clips that can be left at any moment (besides loops and the guard start): the Lance rush.
HELD = {"lance": (102,)}
