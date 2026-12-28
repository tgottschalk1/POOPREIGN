"""Bake Pure Vessel's scenery from the owner's Hollow Knight install (no boss assets).

Generated images and scene measurements stay in extracted/hollow_knight/. UnityPy
resolves the scene's external sprite atlases directly from the read-only install.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import UnityPy
from PIL import Image
from source import Source

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Hollow Knight\hollow_knight_Data")
SCENES = {
    # Both tiles form the floor. Chunk 0 0 alone is only its left three units.
    "pure_vessel": ("GG_Hollow_Knight.unity", ["Chunk 0 0", "Chunk 0 1"], "max"),
    "nightmare_king_grimm": ("GG_Grimm_Nightmare.unity", ["Chunk 0 2", "Chunk 0 3"], "max"),
    "absolute_radiance": ("GG_Radiance.unity", ["Chunk 0 1", "Chunk 0 2"], "min", (58.9,40.96)),
    # Hornet and the Watchers stand on GG_Arena_Prefab's "Floor Saver" box (top
    # Y=27.00 / 68.99), three units above the tile edges at Y=24 / 66 that the
    # first bake used; "spawn" measures the box under heroSpawn.
    "hornet_sentinel": ("GG_Hornet_2.unity", None, "spawn"),
    "sisters_of_battle": ("GG_Mantis_Lords_V.unity", ["Chunk 0 0", "Chunk 0 1"], "max"),
    "watcher_knights": ("GG_Watcher_Knights.unity", None, "spawn"),
    # Second batch: the fight floor is measured under BossSceneController.heroSpawn
    # and bounded by the camera lock that contains it (see spawn_floor).
    "failed_champion": ("GG_Failed_Champion.unity", None, "spawn"),
    "soul_tyrant": ("GG_Soul_Tyrant.unity", None, "spawn"),
    "lost_kin": ("GG_Lost_Kin.unity", None, "spawn"),
    "white_defender": ("GG_White_Defender.unity", None, "spawn"),
    "grey_prince_zote": ("GG_Grey_Prince_Zote.unity", None, "spawn"),
    "winged_nosk": ("GG_Nosk_Hornet.unity", None, "spawn"),
    "great_nailsage_sly": ("GG_Sly.unity", None, "spawn"),
    "paintmaster_sheo": ("GG_Painter.unity", None, "spawn"),
    "god_tamer": ("GG_God_Tamer.unity", None, "spawn"),
}
# Boss/actor hierarchies drawn by the runtime overlay, never baked as scenery.
ACTOR_NAMES = ("hollow knight", "hollow_knight", "hk prime", "battle gate", "boss scene", "godseeker", "glow response", "flash",
               "nightmare grimm", "grimm_nightmare", "radiance", "hornet", "mantis lord", "black knight", "watcher",
               "false knight", "mage lord", "lost kin", "white defender", "dung defender", "grey prince", "zote", "nosk",
               "sly boss", "sheo", "lancer", "lobster", "god tamer")
FRONT_DEPTH = .05  # -z above this (HK z < -0.05) is foreground
HK_HALF_VIEW = 14.9  # Hollow Knight camera half width at the play plane (38.1 m, 16:9)


def spawn_floor(objects, reader, world, transform, spawn=None, half_view=None):
    """Fight floor under the hero spawn, clipped to its camera lock."""
    half_view = half_view or HK_HALF_VIEW
    explicit_spawn = spawn is not None  # Silksong bakes pass the roster's hero entry
    for obj in ([] if spawn else objects):
        if obj.type.name != "MonoBehaviour" or obj.parse_monobehaviour_head().m_Script.read().m_ClassName != "BossSceneController":
            continue
        d = reader.read(obj)
        target = reader.ref(obj, d["heroSpawn"]) if d.get("heroSpawn", {}).get("m_PathID") else None
        if target is not None:
            m, _, _ = world(target.read())
            spawn = (float(m[0, 3]), float(m[1, 3]))
    if spawn is None:
        raise RuntimeError("scene has no BossSceneController.heroSpawn")
    segments, walls = [], []  # walls: (x, ylo, yhi) solid extents standing on the floor line
    for obj in objects:
        kind = obj.type.name
        if kind not in ("EdgeCollider2D", "BoxCollider2D", "PolygonCollider2D"):
            continue
        c = obj.read()
        game = c.m_GameObject.read()
        if game.m_Layer != 8 or getattr(c, "m_IsTrigger", False):
            continue
        m, active, _ = world(transform(game))
        if kind == "EdgeCollider2D":
            pts = [(m @ [p.x + c.m_Offset.x, p.y + c.m_Offset.y, 0, 1])[:2] for p in c.m_Points]
            for a, b in zip(pts, pts[1:]):
                if abs(a[1] - b[1]) < .01 and abs(a[0] - b[0]) > .5:
                    segments.append((float(min(a[0], b[0])), float(a[1]), float(max(a[0], b[0]))))
                elif abs(a[0] - b[0]) < .01 and abs(a[1] - b[1]) > .5:
                    walls.append((float(a[0]), float(a[0]), float(min(a[1], b[1])), float(max(a[1], b[1]))))
        elif kind == "PolygonCollider2D" and active and c.m_Enabled:
            pts = [(m @ [p.x + c.m_Offset.x, p.y + c.m_Offset.y, 0, 1])[:2] for path in c.m_Points.m_Paths for p in path]
            if pts:
                walls.append((float(min(p[0] for p in pts)), float(max(p[0] for p in pts)), float(min(p[1] for p in pts)), float(max(p[1] for p in pts))))
        elif active and c.m_Enabled:
            ox, oy, sx, sy = c.m_Offset.x, c.m_Offset.y, c.m_Size.x, c.m_Size.y
            corners = [m @ [ox + dx * sx / 2, oy + dy * sy / 2, 0, 1] for dx, dy in ((-1, 1), (1, 1))]
            segments.append((float(min(p[0] for p in corners)), float(max(p[1] for p in corners)), float(max(p[0] for p in corners))))
            box = [m @ [ox + dx * sx / 2, oy + dy * sy / 2, 0, 1] for dx in (-1, 1) for dy in (-1, 1)]
            walls.append((float(min(p[0] for p in box)), float(max(p[0] for p in box)), float(min(p[1] for p in box)), float(max(p[1] for p in box))))
    if explicit_spawn:
        # Silksong floors can be rows of touching plates (Song Golem floor pieces, ~4 units
        # each): join collinear segments that touch into one walkable span first.
        joined = []
        for x0, y, x1 in sorted(segments, key=lambda sg: (round(sg[1], 2), sg[0])):
            if joined and abs(joined[-1][1] - y) < .05 and x0 <= joined[-1][2] + .3:
                joined[-1] = (joined[-1][0], joined[-1][1], max(joined[-1][2], x1))
            else:
                joined.append((x0, y, x1))
        segments = joined
    under = sorted((sg for sg in segments if sg[0] - .5 <= spawn[0] <= sg[2] + .5 and sg[1] <= spawn[1] + .5 and sg[2] - sg[0] >= 8),
                   key=lambda sg: -sg[1])
    if not under:
        raise RuntimeError(f"no walkable floor under hero spawn {spawn}")
    floor_y = under[0][1]
    xlo, xhi = under[0][0], under[0][2]
    same = [sg for sg in segments if abs(sg[1] - floor_y) < .05]
    grown = True
    while grown:
        grown = False
        for a, _, b in same:
            if a < xlo <= b + .05 or a - .05 <= xhi < b:
                if a < xlo or b > xhi:
                    xlo, xhi, grown = min(xlo, a), max(xhi, b), True
    # Solids that stand on the floor line (tile walls, pillars) bound the room.
    probe = floor_y + 1
    for x0, x1, y0, y1 in walls:
        if not (y0 < probe < y1):
            continue
        if x1 <= spawn[0]:
            xlo = max(xlo, x1)
        elif x0 >= spawn[0]:
            xhi = min(xhi, x0)
    lock = None
    for obj in objects:
        if obj.type.name != "MonoBehaviour" or obj.parse_monobehaviour_head().m_Script.read().m_ClassName != "CameraLockArea":
            continue
        d = reader.read(obj)
        game = reader.ref(obj, d["m_GameObject"]).read()
        if game.m_Name.startswith("CamLock Floor"):
            continue
        m, _, _ = world(transform(game))
        for pair in game.m_Component:
            box = pair.component.deref()
            if box.type.name != "BoxCollider2D":
                continue
            b = box.read()
            cx, cy = (m @ [b.m_Offset.x, b.m_Offset.y, 0, 1])[:2]
            hx, hy = abs(b.m_Size.x * m[0, 0]) / 2, abs(b.m_Size.y * m[1, 1]) / 2
            if abs(spawn[0] - cx) <= hx and abs(spawn[1] - cy) <= hy:
                rank = ("intro" in game.m_Name.lower(), -(d["cameraXMax"] - d["cameraXMin"]))
                if lock is None or rank < lock[0]:
                    lock = (rank, d["cameraXMin"], d["cameraXMax"])
    if lock:
        xlo, xhi = max(xlo, lock[1] - half_view), min(xhi, lock[2] + half_view)
    return floor_y, xlo, xhi, spawn


def extract(source=DEFAULT, arena="pure_vessel", *, env=None, scene_files=None, profile=None, spawn=None,
            out_dir=None, world_json=None, actor_names=(), half_view=None, active_ids=None, max_perspective=None):
    """Bake one arena. Hollow Knight arenas use SCENES; other source games
    (tools/silksong/arena.py) pass their own loaded environment, scene files,
    profile, measured hero spawn and output directory."""
    if profile is None and arena not in SCENES:
        raise ValueError(f"unknown Hollow Knight arena {arena!r}")
    profile=profile or SCENES[arena];scene_name,floor_name,floor_edge=profile[:3]
    frame=profile[3] if len(profile)>3 else None
    actors = ACTOR_NAMES + tuple(actor_names)
    if env is None:
        settings = UnityPy.load(str(source / "globalgamemanagers"))
        scenes = next(o.read_typetree()["scenes"] for o in settings.objects if o.type.name == "BuildSettings")
        index = next(i for i, s in enumerate(scenes) if s.endswith("/"+scene_name))
        env = UnityPy.load(str(source / f"level{index}"))
        objects = list(env.objects)  # dependency resolution can load more files
    else:
        scenes, index = [scene_name], 0
        objects = [o for o in list(env.objects) if o.assets_file is not None and o.assets_file.name in scene_files]
    reader=Source(env,source)
    transforms, games = {}, {}
    for o in objects:
        if o.type.name == "GameObject":
            games[o.path_id] = o.read()
        elif o.type.name == "Transform":
            transforms[o.path_id] = o.read()
    cache = {}

    def world(t):
        if t.object_reader.path_id in cache:
            return cache[t.object_reader.path_id]
        p, s, q = t.m_LocalPosition, t.m_LocalScale, t.m_LocalRotation
        x, y, z, w = q.x, q.y, q.z, q.w
        m = np.eye(4)
        m[:3, :3] = np.array([[1-2*y*y-2*z*z, 2*x*y-2*z*w, 2*x*z+2*y*w],
                              [2*x*y+2*z*w, 1-2*x*x-2*z*z, 2*y*z-2*x*w],
                              [2*x*z-2*y*w, 2*y*z+2*x*w, 1-2*x*x-2*y*y]]) @ np.diag([s.x, s.y, s.z])
        m[:3, 3] = [p.x, p.y, p.z]
        g = t.m_GameObject.read()
        active = bool(g.m_IsActive)
        names = [g.m_Name]
        if t.m_Father.path_id:
            parent, pa, pn = world(t.m_Father.read())
            m = parent @ m
            active &= pa
            names += pn
        cache[t.object_reader.path_id] = (m, active, names)
        return m, active, names

    def transform(g):
        return next(c.component.read() for c in g.m_Component if c.component.type.name in ("Transform", "RectTransform"))

    # Use each refight's actual room collision, not a guessed screenshot floor.
    # The large BoxCollider in Pure Vessel is the ceiling; the named edge chunk
    # is its walkable floor. The other rooms likewise use their source tile.
    floor_names=set(floor_name if isinstance(floor_name,list) else ([floor_name] if floor_name else []));floor_points=[]
    for edge_obj in objects:
        if edge_obj.type.name!="EdgeCollider2D" or edge_obj.read().m_GameObject.read().m_Name not in floor_names:continue
        edge=edge_obj.read();em,_,_=world(transform(edge.m_GameObject.read()))
        floor_points.extend((em @ [p.x,p.y,0,1])[:2] for p in edge.m_Points)
    if floor_edge=="spawn":
        spawn_y,spawn_lo,spawn_hi,_=spawn_floor(objects,reader,world,transform,spawn,half_view)
        floor_points=[(spawn_lo,spawn_y),(spawn_hi,spawn_y)]
    if not floor_points:raise RuntimeError(f"No source floor collision in {scene_name}: {floor_names}")
    points = np.asarray(floor_points)
    floor_y = float((points[:,1].max() if floor_edge == "max" else points[:,1].min()))
    xlo, xhi = float(points[:,0].min()), float(points[:,0].max())
    center = (xlo+xhi)/2
    half = max((xhi-xlo)/2, 8.0)
    if frame:center,half=frame[0],frame[1]/2
    # Select actual horizontal walkable segments instead of the min/max of
    # an entire tile outline (Hornet's outline reaches Y=0, fight floor Y=24).
    fight_segments=[]
    for edge_obj in objects:
        if edge_obj.type.name!="EdgeCollider2D":continue
        edge=edge_obj.read();em,_,_=world(transform(edge.m_GameObject.read()))
        pts=[(em@[p.x,p.y,0,1])[:2] for p in edge.m_Points]
        for a,b in zip(pts,pts[1:]):
            if abs(a[1]-b[1])<.001 and abs(a[0]-b[0])>2:
                fight_segments.append([float(min(a[0],b[0])),float(a[1]),float(max(a[0],b[0]))])
    if arena=="sisters_of_battle":
        # Central walkable floor is X=21..43 at Y=6. Source spike boxes
        # occupy the two recessed side pits; the full 61-unit tile is not
        # the playable fight chamber. Keep those pits inside the boundaries.
        xlo,xhi=15.,45.;center=30.;half=15.
    if arena=="winged_nosk":
        # Spawn measures the pit floor immediately left of the raised block.
        # Include that approach and the recessed pit on the right in the bake.
        block = [(y, end) for start, y, end in fight_segments if y > floor_y and abs(start - xhi) < .05]
        if not block:
            raise RuntimeError("Winged Nosk fight block is missing beside the entry pit")
        pit_floor_y = floor_y
        floor_y, xhi = min(block)
        xhi += 1.5
        center, half = (xlo + xhi) / 2, (xhi - xlo) / 2
    if arena=="absolute_radiance":floor_y=20.
    hazards=[];camera_locks=[]
    for obj in objects:
        if obj.type.name!="MonoBehaviour":continue
        kind=obj.parse_monobehaviour_head().m_Script.read().m_ClassName
        if kind=="CameraLockArea":camera_locks.append(reader.read(obj))
        if kind!="DamageHero":continue
        d=reader.read(obj)
        if d.get("hazardType")!=2 or not d.get("damageDealt",0):continue
        game=reader.ref(obj,d["m_GameObject"]);matrix,active,names=world(transform(game.read()))
        for pair in game.read().m_Component:
            c=pair.component.deref()
            if c.type.name!="BoxCollider2D":continue
            b=c.read();cx,cy=b.m_Offset.x,b.m_Offset.y;sx,sy=b.m_Size.x,b.m_Size.y
            corners=[matrix@[cx+dx*sx/2,cy+dy*sy/2,0,1] for dx,dy in ((-1,-1),(1,-1),(1,1),(-1,1))]
            hazards.append({"name":game.read().m_Name,"bounds":[min(float(p[0]) for p in corners),min(float(p[1]) for p in corners),max(float(p[0]) for p in corners),max(float(p[1]) for p in corners)],"damage":d["damageDealt"],"hazard_type":2,"active":active})
    # Preserve the small, solid Godhome platform colliders in Absolute
    # Radiance's upper arena. They are separate from its lower source-floor
    # chunks and would otherwise disappear when the scene is baked to scenery.
    walkable_surfaces=[]
    entry_platform = None
    if arena == "winged_nosk":
        for collider in objects:
            if collider.type.name != "BoxCollider2D": continue
            box = collider.read()
            game = box.m_GameObject.read()
            if game.m_Name != "Entry Plat": continue
            matrix, _, _ = world(transform(game))
            corners = [matrix @ [box.m_Offset.x + x * box.m_Size.x / 2,
                                 box.m_Offset.y + y * box.m_Size.y / 2, 0, 1]
                       for x in (-1, 1) for y in (-1, 1)]
            entry_platform = [min(float(p[0]) for p in corners), max(float(p[1]) for p in corners),
                              max(float(p[0]) for p in corners)]
            xlo = min(xlo, entry_platform[0] - .5)
            center, half = (xlo + xhi) / 2, (xhi - xlo) / 2
    if arena=="absolute_radiance":
        for collider in objects:
            if collider.type.name!="BoxCollider2D":continue
            box=collider.read();game=box.m_GameObject.read()
            if game.m_Name!="Colliders" or box.m_IsTrigger:continue
            matrix,active,_=world(transform(game))
            if not active:continue
            cx,cy=box.m_Offset.x,box.m_Offset.y; sx,sy=box.m_Size.x,box.m_Size.y
            corners=[matrix @ [cx+dx*sx/2,cy+dy*sy/2,0,1] for dx,dy in ((-1,-1),(-1,1),(1,-1),(1,1))]
            xs=[float(p[0]) for p in corners];ys=[float(p[1]) for p in corners]
            if max(xs)<center-half or min(xs)>center+half or max(ys)<floor_y+20:continue
            walkable_surfaces.append({"source_center_x":(min(xs)+max(xs))/2,
                "source_top_y":max(ys),"source_width":max(xs)-min(xs),
                "source_depth":max(ys)-min(ys),"source_object":game.m_Name})
    # Frame the complete measured arena, with a little space beyond both ends.
    # Source background sprites use perspective depth, not an orthographic XY stack.
    view_width = half*2 if frame else half*2+2
    view_height = view_width*9/16
    if arena=="absolute_radiance":
        # The Radiance refight rises through a tall platform course. Keep the
        # entire source backdrop on one vertically scrollable scenery plane;
        # 3600x16384 stays inside D3D12's 16K texture dimension limit.
        width,height=4096,16384
        view_height=height*view_width/width
    else:
        width,height=4096,2304
    bottom = floor_y - 3
    if arena == "winged_nosk":
        bottom = pit_floor_y - .5
        view_height += floor_y - 3 - bottom
        height = round(width * view_height / view_width)
    bounds = [center-view_width/2, bottom, center+view_width/2, bottom+view_height]
    camera_xy = np.array([center, (bounds[1]+bounds[3])/2])
    source_camera_distance = 38.1
    ppm = width/(bounds[2]-bounds[0])
    # Godhome's strongest scene lighting is animated by Unity particle and
    # additive passes. The static sprite bake cannot reproduce those passes;
    # use a restrained per-room ambient field beneath the extracted artwork.
    ambient = {
        "nightmare_king_grimm": ((9, 4, 13), (94, 8, 39)),
        "absolute_radiance": ((17, 24, 43), (73, 91, 126)),
        "watcher_knights": ((10, 16, 27), (37, 60, 82)),
    }
    base, glow = ambient.get(arena, ((13, 17, 25), (13, 17, 25)))
    small_w, small_h = 512, 288
    gy, gx = np.mgrid[0:small_h, 0:small_w]
    nx, ny = gx/(small_w-1), gy/(small_h-1)
    radius = np.sqrt(((nx-.5)/.55)**2+((ny-.48)/.72)**2)
    strength = np.clip(1-radius,0,1)**1.7
    if arena=="nightmare_king_grimm":
        strength = np.maximum(strength,np.exp(-(((nx-.5)/.29)**2+((ny-.52)/.42)**2)*2.2)*.9)
    colors = np.asarray(base)[None,None,:]*(1-strength[:,:,None])+np.asarray(glow)[None,None,:]*strength[:,:,None]
    ambient_image=Image.fromarray(np.uint8(np.clip(colors,0,255))).resize((width,height),Image.Resampling.BICUBIC)
    canvas = ambient_image.convert("RGBA")
    layers, skipped, images = [], [], {}
    for o in objects:
        if o.type.name != "SpriteRenderer":
            continue
        r = o.read()
        g = r.m_GameObject.read()
        m, active, names = world(transform(g))
        # Some Godhome scenes serialize their room chunks inactive and activate
        # them through PlayMaker at runtime. They are still the real room art.
        if not r.m_Enabled or not r.m_Sprite.path_id:
            continue
        if active_ids is not None and f"{o.assets_file.name}:{r.m_GameObject.path_id}" not in active_ids:
            continue  # Silksong: bake only what the runtime has active after start-up (variants, effects off)
        if any(k in g.m_Name.lower() for k in ("white_scene_glow", "white_solid", "blanker white", "light solid", "statue death fader", "fader test", "init glow", "col_glow_remasker", "black_fader", "black_solid", "msk_generic", "vignette", "haze2", "gg_beam", "mainglow")) or (arena!="watcher_knights" and "gg_crowd" in g.m_Name.lower()):
            continue  # screen/additive shader masks are not ordinary alpha sprites
        # No boss, actors, HUD, or attack/effect objects enter the package.
        if any(any(k in n.lower() for k in actors) for n in names):
            skipped.append(g.m_Name)
            continue
        sprite = r.m_Sprite.read()
        key = (r.m_Sprite.file_id, r.m_Sprite.path_id)
        if key not in images:
            images[key] = sprite.image.convert("RGBA")
        img = images[key].copy()
        if r.m_FlipX:
            img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if r.m_FlipY:
            img = img.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        color = r.m_Color
        tint = np.array([color.r, color.g, color.b, color.a])
        if "haze" in g.m_Name.lower():
            tint[3] *= 0.18  # source shader opacity is driven by scene scripts
        img = Image.fromarray(np.clip(np.asarray(img)*tint, 0, 255).astype(np.uint8))
        # Pixel -> local sprite -> source world -> bake pixels; pivot/trim kept.
        ppu = sprite.m_PixelsToUnits
        sw, sh = sprite.m_Rect.width, sprite.m_Rect.height
        pivot = sprite.m_Pivot
        local = np.array([[1/ppu, 0, -pivot.x*sw/ppu], [0, -1/ppu, (1-pivot.y)*sh/ppu], [0, 0, 1]])
        plane = m[np.ix_([0, 1, 3], [0, 1, 3])]
        depth = source_camera_distance + float(m[2, 3])
        if depth <= 0.1:
            continue
        perspective = source_camera_distance/depth
        if max_perspective and perspective > max_perspective:
            skipped.append(g.m_Name)
            continue  # near-camera foreground blur would cover the fight plane
        plane[:2, :2] *= perspective
        plane[:2, 2] = camera_xy + (plane[:2, 2]-camera_xy)*perspective
        screen = np.array([[ppm, 0, -bounds[0]*ppm], [0, -ppm, bounds[3]*ppm], [0, 0, 1]])
        affine = screen @ plane @ local
        inv = np.linalg.inv(affine)
        # Restrict work to the sprite's screen rectangle.
        corners = affine @ np.array([[0, img.width, img.width, 0], [0, 0, img.height, img.height], [1, 1, 1, 1]])
        x0, y0 = np.maximum(np.floor(corners[:2].min(axis=1)), 0).astype(int)
        x1, y1 = np.minimum(np.ceil(corners[:2].max(axis=1)), [width, height]).astype(int)
        if x1 <= x0 or y1 <= y0:
            continue
        inv[:2, 2] += inv[:2, :2] @ [x0, y0]
        patch = img.transform((int(x1-x0), int(y1-y0)), Image.Transform.AFFINE, tuple(inv[:2].flat), Image.Resampling.BICUBIC)
        layers.append((r.m_SortingLayer, r.m_SortingOrder, -float(m[2, 3]), o.path_id, g.m_Name, patch, (int(x0), int(y0))))
    # Godseeker is a spectator, drawn into the native room behind the player.
    # Its tk2d sprite is not part of the SpriteRenderer loop above.
    exported = world_json or ROOT/"extracted/hollow_knight"/arena/"world/world.json"
    if exported.exists():
        w = json.loads(exported.read_text(encoding="utf-8"))
        for oid, obj in w["objects"].items():
            if obj.get("prefab") or "godseeker" not in obj["name"].lower(): continue
            sprite_component = next((c for c in obj["components"] if c["type"] == "tk2dSprite"), None)
            if not sprite_component: continue
            d = sprite_component["data"]
            collection = w["collections"][d["collection"]["asset"]]
            sprite = collection["sprites"][d["_spriteId"]]
            tex = w["textures"][collection["textures"][sprite.get("material",0)]]
            atlas = Image.open(exported.parent/tex["file"]).convert("RGBA")
            uv = np.asarray(sprite["uvs"])
            pixels = uv * [atlas.width,-atlas.height] + [0,atlas.height]
            p0 = np.floor(pixels.min(axis=0)).astype(int)
            p1 = np.ceil(pixels.max(axis=0)).astype(int)
            img = atlas.crop((*p0,*p1))
            # Affine atlas coordinates -> tk2d sprite local geometry.
            xy = np.asarray(sprite["positions"])[:,:2]
            local = np.eye(3)
            local[:2,:] = np.linalg.lstsq(np.column_stack((pixels-p0,np.ones(len(pixels)))),xy,rcond=None)[0].T
            go = games.get(int(oid.split(":")[-1]))
            if go is None: continue
            matrix,_,_ = world(transform(go))
            scale = d.get("_scale",dict(x=1,y=1))
            plane = matrix[np.ix_([0,1,3],[0,1,3])] @ np.diag([scale["x"],scale["y"],1])
            perspective = source_camera_distance/(source_camera_distance+float(matrix[2,3]))
            plane[:2,:2] *= perspective
            plane[:2,2] = camera_xy+(plane[:2,2]-camera_xy)*perspective
            affine = np.array([[ppm,0,-bounds[0]*ppm],[0,-ppm,bounds[3]*ppm],[0,0,1]]) @ plane @ local
            corners = affine @ np.array([[0,img.width,img.width,0],[0,0,img.height,img.height],[1,1,1,1]])
            a = np.maximum(np.floor(corners[:2].min(axis=1)),0).astype(int)
            b = np.minimum(np.ceil(corners[:2].max(axis=1)),[width,height]).astype(int)
            if np.any(b<=a): continue
            inv = np.linalg.inv(affine)
            inv[:2,2] += inv[:2,:2] @ a
            patch = img.transform(tuple(b-a),Image.Transform.AFFINE,tuple(inv[:2].flat),Image.Resampling.BICUBIC)
            layers.append((0,0,-float(matrix[2,3]),int(oid.split(":")[-1]),obj["name"],patch,tuple(int(v) for v in a)))
    layers.sort(key=lambda a: a[:4])
    # Foreground (in front of the play plane, HK z < 0) covers the Knight and the
    # boss in Hollow Knight. It goes to front.png, which the DLL overlay draws
    # after the runtime sprites; the native backdrop keeps everything behind.
    front_layers = [a for a in layers if a[2] > FRONT_DEPTH]
    for *_, patch, pos in layers:
        canvas.alpha_composite(patch, pos)
    out = out_dir or ROOT / "extracted/hollow_knight" / arena
    out.mkdir(parents=True, exist_ok=True)
    canvas.save(out / "arena.png")
    front_path = out / "front.png"
    if front_layers:
        front = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        for *_, patch, pos in front_layers:
            front.alpha_composite(patch, pos)
        front.save(front_path)
    elif front_path.exists():
        front_path.unlink()
    report = {"arena": arena, "source_scene": scenes[index], "scene_index": index, "floor_y": floor_y, "center_x": center,
              "measured_floor_bounds": [float(points[:,0].min()), floor_y, float(points[:,0].max())],
              "half_width": half, "bounds": bounds, "projection_distance": source_camera_distance,
              "walkable_surfaces":walkable_surfaces,
              "entry_platform":entry_platform,
              "source_floor_segments":fight_segments,"hazards":hazards,"camera_locks":camera_locks,
              "rendered_layers": [a[4] for a in layers],
              "foreground_layers": [a[4] for a in front_layers], "foreground_native": True,
              "layer_bounds":[{"name":a[4],"sort_layer":a[0],"sort_order":a[1],"top_left":a[6],"size":[a[5].width,a[5].height]} for a in layers],
              "excluded": skipped,
              "limitations": ["Static scenery bake: scripted lighting, particles and parallax not reproduced."]}
    (out / "scene.json").write_text(json.dumps(report, indent=2))
    print(f"Baked {len(layers)} scenery layers; floor {floor_y:.3f}, width {half*2:.3f} -> {out}")
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=DEFAULT)
    p.add_argument("--arena", choices=SCENES, default="pure_vessel")
    args=p.parse_args();extract(args.source,args.arena)
