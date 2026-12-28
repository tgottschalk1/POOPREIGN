"""Write data/arenas/terraria_<key>.json for the lab and check them.
Health: the budget of the boss's night (the Hollow Knight fights' median in data/daybreak/balance_targets.json, the number expeditions
hand over too) times `share`: more
where the scripted player of tests/terraria_test.cpp has the boss in reach most of the time, less where it is mostly in the air. Hits are raw native damage before the player's defences, like the other night bosses' typical_hit
(392 in night 1, 706 in night 2), a little lower because Terraria bosses touch the player more often.
An owner's arena: set "arena" (and for a .wld "arena_rect" "left,top,width,height" + "arena_entry" "x,y") in data/terraria.json."""
import json, math
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
NIGHT_HP = {1: 3344, 2: 6221}
# Camera: 9.4 m of half height, feet at 70 % of the picture, 5.7 m of ground below them, 13.1 m of air above.
FOV, HALF, HEIGHT = 24.0, 9.4, 3.7
#  key: name, npc, night, source life of the fight (feel::Life), source damage of the usual hit, share of the night's health, raw native hit
BOSSES = {
    "king_slime": ("King Slime", 50, 1, 2000, 40, 1.3, 325), "eye_of_cthulhu": ("Eye of Cthulhu", 4, 1, 2800, 15, 1.1, 300),
    "eater_of_worlds": ("Eater of Worlds", 13, 1, 10050, 22, 1.6, 350), "brain_of_cthulhu": ("Brain of Cthulhu", 266, 1, 3250, 30, 1.3, 350),
    "queen_bee": ("Queen Bee", 222, 1, 3400, 30, 0.8, 350), "skeletron": ("Skeletron", 35, 1, 4400, 32, 1.4, 350),
    "deerclops": ("Deerclops", 668, 1, 7000, 20, 1.6, 300), "queen_slime": ("Queen Slime", 657, 2, 18000, 60, 1.3, 500),
    "the_twins": ("The Twins", 125, 2, 43000, 45, 1.0, 500), "the_destroyer": ("The Destroyer", 134, 2, 80000, 70, 1.6, 550),
    "skeletron_prime": ("Skeletron Prime", 127, 2, 28000, 47, 1.2, 500), "plantera": ("Plantera", 262, 2, 30000, 50, 1.6, 500),
    "golem": ("Golem", 245, 2, 40000, 72, 1.5, 550), "duke_fishron": ("Duke Fishron", 370, 2, 60000, 100, 1.1, 550),
    "empress_of_light": ("Empress of Light", 636, 2, 70000, 80, 0.65, 550), "lunatic_cultist": ("Lunatic Cultist", 439, 2, 32000, 50, 1.0, 550),
    "moon_lord": ("Moon Lord", 398, 2, 145000, 80, 1.0, 600)}
def main():
    p = ROOT / "data/terraria.json"
    if not p.exists(): p.write_text(json.dumps(dict(tmodloader="", terraria_content="", arena="", arena_rect="", arena_entry="", difficulty=0), indent=2) + "\n")
    own = json.loads(p.read_text())
    for key, (name, npc, night, life, contact, share, hit) in BOSSES.items():
        hp = NIGHT_HP[night] * share
        j = dict(id=f"terraria.{key}", name=name, source_game="Terraria", backend="terraria", boss_key=key, npc=npc, difficulty=own.get("difficulty", 0),
                 native_per_source_hp=round(hp / life, 6), native_per_source_damage=round(hit / contact, 4), source_life=life, source_hit=contact, budget_share=share,
                 scenery_model="c8451", scenery_npc_param=68440024, scenery_think_param=68421500,  # an invisible body: the sky is drawn by the DLL
                 half_width=19.5, source_world_scale=.03, source_visual_scale=.03, plane_yaw_degrees=0.0, entry_offset=1.0,
                 floor_height=509.31, return_floor_height=9.31, spawn_x=0.0, jump_scale=1.0,
                 camera=dict(vertical_fov_degrees=FOV, distance=round(HALF / math.tan(math.radians(FOV / 2)), 2), height=HEIGHT, follow_horizontal=True, follow_limit=19.5, follow_vertical=True, vertical_follow_limit=16.0),
                 visual_bounds=[-32.0, round(HEIGHT - HALF - .05, 2), 32.0, 32.0])
        if own.get("arena"): j.update({k: own[k] for k in ("arena", "arena_rect", "arena_entry") if own.get(k)})
        (ROOT / f"data/arenas/terraria_{key}.json").write_text(json.dumps(j, indent=2) + "\n", encoding="utf8")
    print(len(BOSSES), "arenas written")
if __name__ == "__main__": main()
