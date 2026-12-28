"""Check catalog identity links and spawn definitions; optionally check local built assets."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from convert.controller_schema import required_animations, native_reactions

ROOT = Path(__file__).resolve().parents[1]
STATUSES = {'HELPER','DISCOVERED','EXISTING','DUPLICATE','PLANNED','IMPORTING','PARTIAL','PLAYABLE','COMPLETE','BLOCKED','SHELVED',
            'FULL_COMBAT_PENDING_TEST','IMPLEMENTED_PENDING_USER_TEST'}

def read(path):
    return json.loads(re.sub(r'^\s*//.*$', '', Path(path).read_text(), flags=re.M))

def shares_source_model(previous, current):
    """Allow intentional variants, with original actor provenance for ER phases."""
    if previous.get('source_game') == current.get('source_game') == 'Sekiro':
        return bool(current.get('source', {}).get('chr')) and previous.get('source', {}).get('chr') == current['source']['chr']
    # DARK SOULS III variants / phases of one source character (Iudex / Champion Gundyr, Abyss Watchers' fire phase =
    # NpcParam 304000 under think 304010): distinct source (NpcParam, think) pairs.
    if previous.get('source_game') == current.get('source_game') == 'Dark Souls III':
        old, new = previous.get('source', {}), current.get('source', {})
        # one model, several actors: distinct NpcParam / think / goal branch / clip group / own SpEffects (Soul of
        # Cinder's Gwyn phase = same rows, branch GOAL_LastBoss_Gwyn_Battle on group a005; Blackflame Friede = 5404)
        key = lambda s: (s.get('npc_param'), s.get('think_param'), s.get('goal_name'), s.get('anim_group'), tuple(s.get('effects', [])))
        return bool(new.get('chr')) and old.get('chr') == new['chr'] and key(old) != key(new)
    # DARK SOULS (Remastered) actors of one source model with their own source NpcParam row (Pinwheel 332000 and
    # its 1-HP clone 332001, owner 2026-12-08)
    if previous.get('source_game') == current.get('source_game') == 'Dark Souls Remastered':
        old, new = previous.get('source', {}), current.get('source', {})
        return bool(new.get('chr')) and old.get('chr') == new['chr'] and old.get('npc_param') != new.get('npc_param')
    # DARK SOULS II variants of one source model (Ogre 300000 / 300002, the three Ruin Sentinels, Lud / Zallen): each its
    # own spawned NpcParam row built from its own EnemyParam.
    if previous.get('source_game') == current.get('source_game') == 'Dark Souls II':
        return (bool(current.get('source', {}).get('chr')) and previous.get('source', {}).get('chr') == current['source']['chr']
                and previous['spawn']['npc_param'] != current['spawn']['npc_param'])
    # ELDEN RING source-event summons on NR's own retained summon rows (Rennala's spirit Troll c4600 / 46008000,
    # owner 2026-12-13): the native model on its own NpcParam row, never placed on its own.
    if any(d.get('id', '').startswith('er.') and d.get('encounter_role') == 'summon' and d.get('origin') == 'existing'
           and d.get('native_assets') for d in (previous, current)):
        return previous['spawn']['npc_param'] != current['spawn']['npc_param']
    if not all(d.get('id', '').startswith('er.') and d.get('source_game', '').startswith('Elden Ring')
               for d in (previous, current)):
        old, new = previous.get('source_actor', {}), current.get('source_actor', {})
        # The authored Margit uses the original ER model shared by Morgott.
        # The two fights have separate actor rows and engine AI goals.
        return (all(d.get('native_ai') and not d.get('native_assets') for d in (previous, current))
                and bool(new.get('model')) and old.get('model') == new['model']
                and any(d.get('authored_only') and d.get('equivalent_to') == 'nr.' + new['model']
                        for d in (previous, current))
                and previous['spawn']['npc_param'] != current['spawn']['npc_param']
                and previous['spawn']['think_param'] != current['spawn']['think_param'])
    recipe = current.get('source_recipe', '')
    if not recipe.startswith('content/eldenring/encounters.json#er.') or previous.get('source_recipe') != recipe:
        return False
    old, new = previous.get('source_actor', {}), current.get('source_actor', {})
    # The same source entity after an original transformation event (Malenia 15002811): a private NPC clone.
    if new.get('post_event') and old.get('entity_id') == new.get('entity_id'):
        return (old.get('model') == new.get('model') and isinstance(new['post_event'], int)
                and previous['spawn']['npc_param'] != current['spawn']['npc_param'])
    return (bool(new.get('model')) and old.get('model') == new['model']
            and all(isinstance(actor.get('entity_id'), int) and actor['entity_id'] > 0
                    and actor.get('npc_param', 0) > 0 and actor.get('think_param', 0) > 0
                    for actor in (old, new))
            and old['entity_id'] != new['entity_id']
            and (old['npc_param'], old['think_param']) != (new['npc_param'], new['think_param']))

def ror2_controller_errors(folder, controller):
    """RoR2 BaseAI port (ror2.json): every clip it requests needs a request slot; effect names must exist in vfx.json."""
    ai = read(folder/controller['config'])
    clips = {a['id']: a for a in read(folder/'animations.json')['animations']}
    vfx = read(folder/'vfx.json') if (folder/'vfx.json').exists() else {'effects': {}}
    # source_fx characters draw RoR2's own prefabs from the installed effect world (mod/ror2fx/<key>/world.json
    # "effects", lab/ror2_fx Has()): a name there is drawn even without a vfx.json FXR entry (clip animation-event
    # effects, plan doc fix 30)
    world = ROOT/'mod'/'ror2fx'/folder.name.lower()/'world.json'
    if not world.exists():
        key = str(read(folder/'boss.json').get('id', '')).split('.', 1)[-1]
        world = ROOT/'mod'/'ror2fx'/key/'world.json'
    source_effects = set(read(world).get('effects', {})) if world.exists() else set()
    errors = []
    def need(clip, what):
        if clip is not None and clip >= 0 and (clip not in clips or clips[clip].get('request', -1) < 0):
            errors.append(f'{what} clip{clip} unavailable')
    if not ai.get('root_motion'): errors.append('ror2.json predates root-motion locomotion (rebuild the character)')
    need(ai['idle'], 'idle')
    for key in ('death', 'spawn', 'hurt'): need(ai.get(key, -1), key)
    for key, clip in ai['loco'].items(): need(clip, f'loco {key}')
    for s in ai.get('loco_sets', []):
        for key in ('forward', 'back', 'left', 'right'): need(s.get(key, -1), f'loco {key} x{s.get("scale")}{" sprint" if s.get("sprint") else ""}')
    if ai.get('move_speed', 0) > 0 and ai['loco'].get('forward', -1) < 0 and not ai.get('always_move'):
        errors.append('moves but has no forward locomotion clip')
    for name, skill in ai['skills'].items():
        for step in skill['steps']:
            need(step['clip'], f'{name}/{step["state"]}'); need(step.get('move_clip', -1), f'{name}/{step["state"]} moving')
            for ev in step.get('vfx', []):
                for key in ('fx', 'ghost', 'impact'):
                    if ev.get(key) and ev[key] not in vfx['effects'] and ev[key] not in source_effects:
                        errors.append(f'{name}/{step["state"]}: effect {ev[key]} missing')
    if not ai['drivers']: errors.append('no skill drivers')
    for d in ai['drivers']:
        if d.get('skill') and d['skill'] not in ai['skills']: errors.append(f'driver {d["name"]}: unknown skill {d["skill"]}')
    return errors

def minecraft_controller_errors(folder, controller):
    """Minecraft goal-AI configs (tools/minecraft/build_minecraft_enemy.py): every clip the controller names is built."""
    mc = read(folder/controller['config'])
    ids = {a['id'] for a in read(folder/'animations.json')['animations']}
    return [f'clip {name} ({cid}) not in animations.json' for name, cid in mc.get('clips', {}).items() if cid not in ids]

def valheim_controller_errors(folder, controller):
    """Valheim MonsterAI configs (tools/valheim/build_valheim_enemy.py): clips built, every attack names a built clip."""
    vh = read(folder/controller['config'])
    ids = {a['id'] for a in read(folder/'animations.json')['animations']}
    errors = [f'clip {name} ({cid}) not in animations.json' for name, cid in vh.get('clips', {}).items() if cid not in ids]
    clips = vh.get('clips', {})
    for a in vh.get('attacks', []):
        named = [a['clip']] + [v['clip'] for v in a.get('variants', [])] + ([a['fly_clip']] if a.get('fly_clip') else [])
        errors += [f'attack {a["name"]}: clip {c} not built' for c in named if c not in clips]
        if a.get('kind') == 'heal' and not a.get('heal', {}).get('amount'): errors.append(f'attack {a["name"]}: heal without an amount')
    flight = vh.get('flight', {})
    errors += [f'flight {role}: clip {flight[role]} not built' for role in ('idle', 'walk', 'run', 'takeoff', 'land') if flight.get(role) and flight[role] not in clips]
    if not vh.get('attacks'): errors.append('no attacks')
    return errors

def tung_controller_errors(folder, controller):
    """TUNG port (src/lab/tung_ai.*): its five clips built, its sounds and WB_DEAD pack installed under mod/."""
    cfg = read(folder/controller['config'])
    clips = {a['id'] for a in read(folder/'animations.json')['animations']}
    errors = [f'clip {n} ({cfg["clips"].get(n)}) not built' for n in ('Idle', 'Loco Roam', 'Loco Chase', 'Death', 'Jumpscare') if cfg['clips'].get(n) not in clips]
    mod = ROOT/'mod'
    errors += [f'sound {role} missing ({path})' for role, path in cfg.get('sounds', {}).items() if not (mod/path).exists()]
    spec = cfg.get('death_screen_spec')
    if not spec or not (mod/spec).exists(): errors.append('death screen pack missing')
    return errors

def granny_controller_errors(folder, controller):
    """Granny port (src/lab/granny_ai.*): her six clips built and her sounds installed under mod/."""
    cfg = read(folder/controller['config'])
    clips = {a['id'] for a in read(folder/'animations.json')['animations']}
    errors = [f'clip {n} ({cfg["clips"].get(n)}) not built' for n in ('Idle', 'Loco Patrol', 'Loco Chase', 'Hit', 'Look', 'Death') if cfg['clips'].get(n) not in clips]
    errors += [f'sound {f} missing' for files in cfg.get('sounds', {}).values() for f in files if not (ROOT/'mod'/f).exists()]
    if not cfg.get('sounds', {}).get('voice'): errors.append('no voice lines')
    return errors

def hd2_controller_errors(folder, controller):
    """HELLDIVERS 2 port (src/lab/hd2_ai.*): idle / walk / death clips built and requestable; native gun fire has its
    fire clips built, its muzzle dummies, and its weapon effects binder (mod/sfx/sfxbnd_<chr>.ffxbnd.dcx); sounds."""
    cfg = read(folder/controller['config'])
    anims = {a['id']: a for a in read(folder/'animations.json')['animations']}
    clips = cfg.get('clips', {})
    errors = [f'clip {n} ({clips.get(n)}) not built' for n in ('Idle', 'Death') if clips.get(n) not in anims]
    errors += [f'clip {n} ({c}) has no request slot' for n, c in clips.items() if c in anims and anims[c].get('request', -1) < 0]
    if 'WalkF' not in clips and 'Walk' not in clips: errors.append('no walk clip')
    weapon = cfg.get('weapon') or {}
    if not isinstance(cfg.get('ai'), dict): errors.append('ai section missing')
    if weapon.get('native'):
        fires = weapon.get('fire_clips') or {}
        if not fires: errors.append('native fire without fire clips')
        errors += [f'fire clip {n} ({c}) not built' for n, c in fires.items() if c not in anims]
        if not weapon.get('muzzles'): errors.append('native fire without muzzles')
        model = read(folder/'boss.json').get('spawn', {}).get('model')
        if weapon.get('fx') and model and not (ROOT/'mod/sfx'/f'sfxbnd_{model}.ffxbnd.dcx').exists():
            errors.append(f'weapon effects binder sfxbnd_{model} missing')
    errors += [f'sound {f} missing' for s_ in cfg.get('sounds', {}).values() for f in s_.get('files', []) if not (ROOT/'mod/audio'/read(folder/'boss.json').get('spawn', {}).get('model', '')/f).exists()]
    return errors

def controller_errors(folder, definition, config=None):
    controller = definition.get('controller', {})
    if not controller.get('config'): return []
    if controller.get('type') == 'ror2': return ror2_controller_errors(folder, controller)
    if controller.get('type') == 'minecraft': return minecraft_controller_errors(folder, controller)
    if controller.get('type') == 'valheim': return valheim_controller_errors(folder, controller)
    if controller.get('type') == 'tung': return tung_controller_errors(folder, controller)
    if controller.get('type') == 'granny': return granny_controller_errors(folder, controller)
    if controller.get('type') == 'hd2': return hd2_controller_errors(folder, controller)
    ai = read(folder/(config or controller['config']))
    phase_errors = []
    previous = 1.0
    for phase in ai.get('phases', []):
        if config: phase_errors.append('phase tables cannot nest phases'); break
        if not 0 < phase['below_hp'] < previous: phase_errors.append('phase thresholds must descend within (0, 1)')
        previous = phase['below_hp']
        if not (folder/phase['config']).exists(): phase_errors.append(f"phase config {phase['config']} missing"); continue
        phase_errors.extend(f"{phase['config']}: {e}" for e in controller_errors(folder, definition, phase['config']))
    clips = {a['id']: a for a in read(folder/'animations.json')['animations']}
    attacks = ai['attacks']
    errors = []
    try:
        required = required_animations(ai)
    except ValueError as error:
        return [str(error)]
    for key, attack in attacks.items():
        if attack.get('combo', -1) >= 0:
            if str(attack['combo']) not in attacks: errors.append(f'attack{key}: combo has no attack definition')
        branches = attack.get('combo_branches', [])
        if branches and attack.get('combo', -1) >= 0: errors.append(f'attack{key}: mixed combo formats')
        if sum(branch['chance'] for branch in branches) > 100: errors.append(f'attack{key}: combo chances exceed100')
        for branch in branches:
            if branch['chance'] <= 0 or not branch['clips']: errors.append(f'attack{key}: invalid combo branch')
            if any(str(clip) not in attacks for clip in branch['clips']): errors.append(f'attack{key}: branch has no attack definition')
    for clip in sorted(required):
        if clip not in clips or clips[clip].get('request', -1) < 0 or clips[clip].get('duration', 0) <= 0:
            errors.append(f'controller clip{clip} unavailable')
    for clip in sorted(native_reactions(ai)):
        if clip not in clips or clips[clip].get('duration', 0) <= 0:
            errors.append(f'native reaction clip{clip} unavailable')
    stagger = ai.get('stagger')
    if stagger:
        if len(stagger['clips']) not in (1, 4) or any(c not in ai.get('reactions', []) for c in stagger['clips']):
            errors.append('stagger clips must be 1 or 4 listed reactions')
        if any(c not in clips or clips[c].get('request', -1) < 0 for c in stagger['clips']):
            errors.append('stagger clip has no request slot')
    if not ai['bands'] or min(b['min_dist'] for b in ai['bands']) != 0:
        errors.append('controller bands must cover distance 0')
    errors.extend(phase_errors)
    for band in ai['bands']:
        if sum(band['weights'].values()) > 2**31 - 1: errors.append('controller band total exceeds int32')
        if sum(band['weights'].values()) <= 0 or any(k not in attacks or v < 0 for k,v in band['weights'].items()):
            errors.append('invalid controller band')
    return errors

def bloodborne_errors(entries):
    """data/bloodborne_roster.json: destinations unique, inside the reserved block, unused by any other import or by
    Nightreign's own characters (extracted/nr/character_inventory.txt when present)."""
    path = ROOT / 'data/bloodborne_roster.json'
    if not path.exists(): return []
    r = read(path)
    lo, hi = r['dst_block']
    errors, seen = [], Counter()
    ids = {m['id'] for m in r['models']}
    others = {e.get('model') for e in entries if e['id'] not in ids}
    inventory = ROOT / 'extracted/nr/character_inventory.txt'
    native = set(re.findall(r'c\d{4}', inventory.read_text(encoding='utf-16'))) if inventory.exists() else set()
    for m in r['models']:
        for dst in [m['dst'], *(ph['dst'] for ph in m.get('phases', []) if ph.get('dst'))]:
            seen[dst] += 1
            if not lo <= int(dst[1:]) <= hi: errors.append(f"bloodborne {m['key']}: {dst} outside c{lo}-c{hi}")
            if dst in others: errors.append(f"bloodborne {m['key']}: {dst} already used by another catalog entry")
            if dst in native: errors.append(f"bloodborne {m['key']}: {dst} is a native Nightreign character")
    errors += [f'bloodborne: destination {d} used {n} times' for d, n in seen.items() if n > 1]
    return errors

def ds2_shared_asset_errors(entries):
    """Shared DARK SOULS II runtime dependencies: a per-model gate cannot see them.

    `--assets` used to check only mod/chr/<model>.{chrbnd,anibnd,behbnd}, so four installed grabs whose entire victim
    side (the c0000 receiver families) had never been installed reported 0 problems, and 16 models shipped a boss.json
    advertising converted effects with no mod/sfx binder anywhere. Both are checked from what is actually installed
    and generated, so other rosters are untouched."""
    errors = []
    ds2 = [e for e in entries if e.get('source_game') == 'Dark Souls II' and e.get('spawnable') and e.get('definition')]
    if not ds2:
        return errors
    grabs_path = ROOT / 'data/ds2_grabs.json'
    grabs = read(grabs_path)['models'] if grabs_path.exists() else {}
    families = sorted({g['family'] for rows in grabs.values() for g in rows})
    if families:
        # Every wired grab's ThrowParam defAnimId is a c0000 clip family installed by tools/ds2/build_ds2_grabs.py.
        for name in ('c0000.anibnd.dcx', 'c0000.behbnd.dcx', 'c0000_a00_hi.anibnd.dcx'):
            if not (ROOT / 'mod/chr' / name).exists():
                errors.append(f'ds2 grab receivers: mod/chr/{name} missing (families {families} unreachable; '
                              'run tools/.venv/Scripts/python.exe tools/ds2/build_ds2_grabs.py --install)')
    for e in ds2:
        definition = read(ROOT / e['definition'])
        model = definition['spawn']['model']
        limitations = definition.get('pipeline', {}).get('limitations', [])
        # A boss.json that claims converted source effects needs the binder that carries them. Two shapes count as a
        # claim: the derived "<n> of <m> DS2 effect(s) converted" line with n > 0, and the stale hardcoded sentence
        # every model shipped before 2026-11-02 ("DLsE billboards / lights converted"), which was never true here.
        def claims_effects(line):
            counted = re.match(r'source effects: (\d+) of \d+ DS2 effect', line)
            return (counted and int(counted[1]) > 0) or line.startswith('source effects: DLsE billboards')
        claims = [x for x in limitations if x.startswith('source effects:') and claims_effects(x)]
        if claims and not (ROOT / 'mod/sfx' / f'sfxbnd_{model}.ffxbnd.dcx').exists():
            errors.append(f"{e['id']}: boss.json claims converted source effects but mod/sfx/sfxbnd_{model}.ffxbnd.dcx "
                          'is not installed')
        if not any(x.startswith('source effects:') for x in limitations):
            errors.append(f"{e['id']}: boss.json states nothing about source effects (rebuild with tools/ds2/build_ds2_enemy.py)")
    return errors


def validate(assets=False, game=None):
    entries = read(ROOT / 'data/enemies.json')['entries']
    by_id = {e['id']: e for e in entries}
    if game:
        # Exact (case-insensitive) match: 'Dark Souls II' is a substring of 'Dark Souls III'.
        entries = [e for e in entries if (e.get('source_game') or '').lower() == game.lower()]
        if not entries: raise ValueError(f'no catalog entry has source_game {game!r}')
    counts = Counter(e['id'] for e in entries)
    errors = [f'Duplicate id: {k}' for k,v in counts.items() if v != 1]
    models = {}
    for e in entries:
        label = e['id']
        if e['status'] not in STATUSES: errors.append(f'{label}: unknown status')
        if e.get('equivalent_to'):
            target = by_id.get(e['equivalent_to'])
            if not target or target.get('equivalent_to'): errors.append(f'{label}: invalid canonical equivalent')
            if target and e.get('spawn') != target.get('spawn'): errors.append(f'{label}: duplicate spawn differs from canonical')
        definition = {}
        if e.get('definition'):
            path = (ROOT/e['definition']).resolve()
            if not path.is_relative_to(ROOT/'bosses'): errors.append(f'{label}: definition outside bosses'); continue
            definition = read(path)
            canonical = by_id.get(e.get('equivalent_to'), {})
            shared_definition = (e.get('authored_only') and canonical.get('id') == definition['id']
                                 and canonical.get('definition') == e['definition'])
            if definition['id'] != label and not shared_definition:
                errors.append(f'{label}: definition id differs')
            model = definition['spawn']['model']
            # Check every previous user, so a third phase cannot hide an accidental duplicate.
            if not shared_definition:
                for previous in models.get(model, []):
                    if not shares_source_model(previous, definition):
                        errors.append(f'{label}: model also used by {previous["id"]}')
                models.setdefault(model, []).append(definition)
            for companion in definition.get('companions', []):
                if companion['id'] not in by_id: errors.append(f"{label}: companion {companion['id']} not registered")
            if e.get('spawnable') and not (path.parent/'animations.json').exists() and definition.get('controller'):
                errors.append(f'{label}: controller animations missing')
            elif e.get('spawnable'):
                errors.extend(f'{label}: {error}' for error in controller_errors(path.parent, definition))
        if e.get('spawnable'):
            spawn = e.get('spawn',definition.get('spawn',{}))
            if not spawn.get('model') or spawn.get('npc_param',0) <= 0: errors.append(f'{label}: invalid spawn')
            if assets and e.get('origin', definition.get('origin')) == 'import':
                for suffix in ('chrbnd','anibnd','behbnd'):
                    if not (ROOT/'mod/chr'/f"{spawn['model']}.{suffix}.dcx").exists(): errors.append(f'{label}: {suffix} missing')
    errors.extend(bloodborne_errors(entries))
    if assets: errors.extend(ds2_shared_asset_errors(entries))
    if errors: raise ValueError('\n'.join(errors))
    print(f'{len(entries)} unique entries; statuses: {dict(Counter(e["status"] for e in entries))}')

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--assets',action='store_true')
    # One roster at a time: --assets fails for every entry of a roster that is simply not installed in this checkout,
    # which drowns the roster being worked on (602 non-DS2 lines, 0 DS2 lines, on 2026-11-02).
    p.add_argument('--game', help="only entries whose source_game contains this (e.g. 'Dark Souls II')")
    a=p.parse_args(); validate(a.assets, a.game)
