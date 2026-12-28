"""Build Pure Vessel's native combat proxy; original sprites remain the presentation.

Native TAE/AtkParam handle damage, dodge invulnerability and Executioner Deflect.
Never implement player damage by writing HP. All source assets remain ignored.
"""
import argparse
import copy
import json
import math
from datetime import datetime
from pathlib import Path
import shutil
import subprocess
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'tools/convert'),str(ROOT/'tools/ror2')]
from build_sekiro_enemy import Build
import sekiro_params
from hk_spline_encode import encode_clip
from extract_boss import extract
from build_arena import stopped

DST='c8421'
NPC=68421000
VAR=84210
ATK=684210000
PROJECTILE_JUDGE=100
PROJECTILE_BULLET=68421100
PROJECTILE_ATK=684211000
PROJECTILE_DUMMY=221
SCALE=.45
IDENT={'t':[0,0,0,0],'r':[0,0,0,1],'s':[1,1,1,0]}


def number(p, variables):
    return variables.get(p.get('variable',''),p['value'])


def make_plan(source):
    states=source['control']['states']
    variables={v['name']:v['value'] for group in source['control']['variables'].values() if isinstance(group,list) for v in group if isinstance(v,dict) and 'name' in v and isinstance(v.get('value'),(float,int))}
    clips=source['animations']
    def step(state, speed=0, hit=None, duration=None, sprite=None, jump_height=0, effect=None, projectile=None):
        data=states[state]
        animation=sprite or next((a['params']['clipName']['value'] for a in data['actions'] if a['type'].startswith('Tk2dPlayAnimation') and a['params'].get('clipName',{}).get('value')), 'Idle')
        clip=clips[animation]
        length=len(clip['frames'])/clip['fps']
        waits=[number(a['params']['time'],variables) for a in data['actions'] if a['type']=='Wait']
        # In states with Wait, source Wait wins only when it sends a transition.
        times=[number(a['params']['time'],variables) for a in data['actions'] if a['type']=='Wait' and a['params'].get('finishEvent') in data['transitions']]
        if duration is None:duration=min([length,*times]) if any(a['type']=='Tk2dPlayAnimationWithEvents' and a['params'].get('animationCompleteEvent') in data['transitions'] for a in data['actions']) else (times[0] if times else length)
        return {'source_state':state,'sprite':animation,'duration':duration,'speed':speed*SCALE,'hit':hit,
                'jump_height':jump_height*SCALE,'effect':effect or '', 'projectile':projectile or ''}
    slash=variables['Slash Speed']
    plans={
        'slash':[step('Slash1 Antic'),step('Slash1',slash*2,'Slash1'),step('Slash1 Recover'),step('Slash 2',slash*2,'Slash2'),step('Slash2 Recover'),step('Slash 3',slash*2,'Slash3'),step('Slash3 Recover')],
        'dash':[step('Dash Antic'),step('Dash',variables['Dash Speed'],'Dash Stab'),step('Dash Recover'),step('Dash End')],
        'smallshot':[step('SmallShot Antic'),step('SmallShot Start'),step('SmallShot LowHigh',hit='SmallShot',duration=.6,sprite='DartShoot',projectile='Dart'),step('SmallShot Recover')],
        # Preserve the source telegraph, jump, descending strike and plume
        # recovery. The proxy uses native root motion for a short vertical arc.
        'dstab':[step('Dstab Antic'),step('Dstab Jump',duration=.72,jump_height=3.1),
                 step('Stomp Antic'),step('Stomp Down',hit='Dstab Damage',duration=.35),
                 step('Plume Gen',hit='Plume',duration=.22,sprite='DStab Land',effect='Plume Burst'),step('Plume Pause',duration=.06,sprite='DStab Land'),
                 step('Plume Up'),step('Stomp Recover')],
        'counter':[step('Counter Antic',duration=.28),step('Counter Stance',duration=.72,sprite='Counter Ready'),
                   step('Counter End',duration=.25),step('CSlash',hit='Counter',duration=.34,effect='Counter Flash'),step('CSlash Recover')],
        # These are full native states with source clips and timing.  Focus uses
        # the source's circular hit area; Tendril uses the source T Hit polygon.
        'focus':[step('Focus Charge'),step('Ball Up',duration=.8,sprite='Focus Antic'),step('Focus Burst',hit='Focus Burst',duration=.3,effect='Focus Burst'),step('Hit End',duration=.3),step('Focus Recover')],
        'tendril':[step('Tendril Antic'),step('Tendril Burst',duration=.75),step('Tendril Start',duration=.5,hit='T Hit',sprite='Tendril'),step('Tendril Hit End',duration=.25),step('Tendril Recover')],
    }
    # Keep the original SendRandomEventV3 phase weights and per-choice repeat
    # limits, while omitting attacks that do not have native implementations.
    phase_data={}
    names={'SLASH':'slash','DASH':'dash','FOCUS':'focus','TENDRIL':'tendril','DSTAB':'dstab','SMALL SHOT':'smallshot'}
    for phase_no in (1,2,3):
        state=source['control']['states'][f'Choice P{phase_no}']
        picker=next(a for a in state['actions'] if a['type']=='SendRandomEventV3')
        params=picker['params'];weights={}
        for i,event in enumerate(params['events']):
            name=names.get(event)
            if name:
                weights[name]={'weight':number(params['weights'][i],variables),
                               'max_consecutive':int(number(params['eventMax'][i],variables))}
        phase_data[str(phase_no)]=weights
    plans={'attacks':plans,'phases':phase_data}
    intro=[step('Intro 1',duration=4.75,sprite='Intro 1'),
           step('Intro 2',duration=1.75),step('Intro 3',duration=2.0),
           step('Intro 4'),step('Intro 5'),step('Intro 6'),
           step('Intro Roar',duration=3.0,sprite='Roar'),step('Intro Roar End'),
           step('Intro Idle',duration=.25,sprite='Idle')]
    source_audio=source.get('audio_events',{})
    for intro_step in intro:intro_step['sounds']=source_audio.get(intro_step['source_state'],[])
    # Counter Stance is a reactive source state; give the player occasional
    # readable opportunities to trigger it. The runtime only activates the
    # counterattack when a native hit actually lands during the stance.
    for phase in phase_data.values():phase['counter']={'weight':.06,'max_consecutive':1}
    return plans,variables,intro


def collider_geometry(source):
    objects=source['combat_objects'];by_transform={o['transform_id']:o for o in objects};cache={}
    def transform(o):
        key=o['transform_id']
        if key in cache:return cache[key]
        if o['name']=='HK Prime':m=np.eye(3)
        else:
            t=o['transform'];p=t['m_LocalPosition'];s=t['m_LocalScale'];q=t['m_LocalRotation']
            angle=2*math.atan2(q['z'],q['w']);c,si=math.cos(angle),math.sin(angle)
            m=np.array([[c*s['x'],-si*s['y'],p['x']],[si*s['x'],c*s['y'],p['y']],[0,0,1]])
            parent=by_transform.get(t['m_Father']['m_PathID'])
            if parent:m=transform(parent)@m
        cache[key]=m;return m
    geometry={}
    for o in objects:
        for component in o['components']:
            typ=component['type'];d=component['data']
            if 'Collider2D' not in typ:continue
            offset=d['m_Offset'];points=[]
            if typ=='BoxCollider2D':
                size=d['m_Size'];points=[(x*size['x']/2,y*size['y']/2) for x,y in [(-1,-1),(1,-1),(1,1),(-1,1)]]
            elif typ=='PolygonCollider2D':points=[(p['x'],p['y']) for p in d['m_Points']['m_Paths'][0]]
            elif typ=='CircleCollider2D':points=[(math.cos(i*math.pi/32)*d['m_Radius'],math.sin(i*math.pi/32)*d['m_Radius']) for i in range(64)]
            if not points:continue
            transformed=[transform(o)@np.array([x+offset['x'],y+offset['y'],1]) for x,y in points]
            geometry[o['name']]=[[float(p[0])*SCALE,(float(p[1])+4.13)*SCALE] for p in transformed]
    return geometry


def hit_slices(polygon, count=8):
    # Approximate the original 2D polygon with thin horizontal native capsules.
    bottom=min(p[1] for p in polygon);top=max(p[1] for p in polygon);height=(top-bottom)/count
    boxes=[]
    for row in range(count):
        y=bottom+(row+.5)*height;xs=[]
        for a,b in zip(polygon,polygon[1:]+polygon[:1]):
            if (a[1]<=y<b[1]) or (b[1]<=y<a[1]):xs.append(a[0]+(b[0]-a[0])*(y-a[1])/(b[1]-a[1]))
        if len(xs)>=2:
            radius=height/2;lo,hi=min(xs),max(xs)
            boxes.append({'a':[0,y,-(lo+min(radius,(hi-lo)/2))],'b':[0,y,-(hi-min(radius,(hi-lo)/2))],'radius':radius})
    return boxes


def build(install=False):
    if install:stopped()
    src=extract(install=False);source=json.loads((src/'boss.json').read_text())
    plans,variables,intro=make_plan(source)
    from fidelity_source import configure_pv
    plans,intro=configure_pv(source,plans,intro)
    geometry=collider_geometry(source)
    work=ROOT/'extracted/hollow_knight/build'/datetime.now().strftime('%Y%m%d-%H%M%S-combat');work.mkdir(parents=True)
    b=Build(DST,work);stage=work/'package';donor=work/'donor'
    for name in ['c4600.chrbnd','c4600.anibnd','c4600_div00.anibnd','c4350.anibnd','c4351.anibnd']:b.nr('extract',f'/chr/{name}.dcx',donor)
    dchr=donor/'c4600.chrbnd.dcx.unpacked';danim=donor/'c4600.anibnd.dcx.unpacked';bdir=donor/'c4351.anibnd.dcx.unpacked'
    body=geometry['Idle'];lo=[min(p[k] for p in body) for k in (0,1)];hi=[max(p[k] for p in body) for k in (0,1)]
    center=[0,(lo[1]+hi[1])/2,-(lo[0]+hi[0])/2];radius=(hi[0]-lo[0])/2;half=max(0,(hi[1]-lo[1])/2-radius)
    bones=[{'name':'Master','parent':-1,'lock_translation':False,**IDENT},{'name':'Pelvis','parent':0,'lock_translation':False,**{**IDENT,'t':[*center,0]}}]
    bones += [{'name':f'ProjectileSocket{i}','parent':0,'lock_translation':False,**IDENT} for i in range(16)]
    (work/'skeleton.json').write_text(json.dumps({'bones':bones}))
    b.nr('nr-skeleton',danim/'skeleton.hkx',work/'skeleton.json',DST,work/'skeleton.hkx')
    rag={'ragdoll_skeleton':{'name':'Ragdoll_Pelvis','bones':[{'name':'Ragdoll_Pelvis','parent':-1,**{**IDENT,'t':[*center,0]}}]},
         # Ragdoll is the damage receiver, not the locomotion capsule. Native
         # action 50 removes body blocking without shrinking this hurtbox.
         'bodies':[{'name':'Ragdoll_Pelvis','position':center,'orientation':[0,0,0,1],'a':[0,-half,0],'b':[0,half,0],'radius':radius,'mass':80}],
         'mappers':[{'skeletonA':DST,'skeletonB':'Ragdoll_Pelvis','simple':[{'a':1,'b':0,**IDENT}],'chain':[],'unmapped':[],'extracted':IDENT},
                    {'skeletonA':'Ragdoll_Pelvis','skeletonB':DST,'simple':[{'a':0,'b':1,**IDENT}],'chain':[],'unmapped':[0,*range(2,len(bones))],'extracted':IDENT}]}
    (work/'ragdoll.json').write_text(json.dumps(rag));b.nr('nr-ragdoll',dchr/'c4600.hkx',work/'ragdoll.json',work/'skeleton.hkx',work/'physics.hkx')
    b.run(sys.executable,ROOT/'tools/convert/hk_fix_relarrays.py',work/'physics.hkx',work/'physics_fixed.hkx',dchr/'c4600.hkx')
    dummies=[];dummy_cursor=100;reserved_dummies={220,PROJECTILE_DUMMY}
    attacks={'body':[{'a':[0,lo[1]+radius,center[2]],'b':[0,hi[1]-radius,center[2]],'radius':radius}]}
    for name in ['Slash1','Slash2','Slash3','Dash Stab','T Hit','SmallShot','Dstab Damage','Counter']:attacks[name]=hit_slices(geometry[name])
    attacks['Focus Burst']=hit_slices(geometry['Focus Hit'])
    # DStab's spawned floor plumes are scene objects rather than an attached
    # collider. Use a narrow ground-level sweep that remains jumpable.
    attacks['Plume']=[{'a':[0,.26,-6.4],'b':[0,.26,6.4],'radius':.22}]
    rows=[];judges={}
    for judge,(name,boxes) in enumerate(attacks.items()):
        judges[name]=judge
        values={'atkPhys':240,'atkMag':0,'atkFire':0,'atkThun':0,'atkStam':35,'atkSuperArmor':30,'atkSa_JustGuard':10,
                'disableGuard':0,'isDisableParry':0,'isDisableNoDamage':0,'opposeTarget':1,'friendlyTarget':0,'selfTarget':0,'throwFlag':0,'throwTypeId':0,'knockbackDist':0.0}
        for i in range(16):values.update({f'hit{i}_Radius':0,f'hit{i}_DmyPoly1':-1,f'hit{i}_DmyPoly2':-1})
        for i,box in enumerate(boxes):
            ids=[]
            for point in [box['a'],box['b']]:
                while dummy_cursor in reserved_dummies:dummy_cursor+=1
                did=dummy_cursor;dummy_cursor+=1;ids.append(did)
                dummies.append({'id':did,'bone':0,'position':point,'forward':[0,0,-1],'up':[0,1,0]})
            values.update({f'hit{i}_Radius':box['radius'],f'hit{i}_DmyPoly1':ids[0],f'hit{i}_DmyPoly2':ids[1]})
        rows.extend([{'param':'AtkParam_Npc','id':ATK+judge,'copy_from':4600350,'name':'Pure Vessel '+name,'set':values},
                     {'param':'BehaviorParam','id':200000000+VAR*1000+judge,'copy_from':246000350,'set':{'variationId':VAR,'behaviorJudgeId':judge,'refType':0,'refId':ATK+judge}}])
    # Invisible native proxy: a tiny triangle beneath the floor, not a donor model.
    mesh={'material':0,'positions':[[0,-10,0],[.001,-10,0],[0,-10,.001]],'normals':[[0,1,0]]*3,'tangents':[[1,0,0,1]]*3,'uvs':[[0,0]]*3,'bone_indices':[[0,0,0,0]]*3,'bone_weights':[[1,0,0,0]]*3,'triangles':[[0,1,2]]}
    model={'nodes':[{'name':x['name'],'parent':x['parent'],'t':x['t'][:3],'q':x['r'],'s':x['s'][:3]} for x in bones], 'meshes':[mesh],
           'materials':[{'name':'Invisible combat proxy','albedo':'c8420_black','normal':'c8420_normal','cull':0}],
           'textures':json.loads((ROOT/'extracted/hollow_knight/build/20261012-222011/model.json').read_text())['textures'],
           'dummies':dummies+[{'id':1000+i,'bone':2+i,'position':[0,0,0],'forward':[0,0,-1],'up':[0,1,0]} for i in range(16)]+[{'id':220,'bone':0,'position':center,'forward':[0,0,-1],'up':[0,1,0]},
                              {'id':PROJECTILE_DUMMY,'bone':0,'position':[0,1.4,center[2]],'forward':[0,0,-1],'up':[0,1,0]}]}
    (work/'model.json').write_text(json.dumps(model))
    flat=[{'source_state':'Idle','sprite':'Idle','duration':.5,'speed':0,'hit':None},
          {'source_state':'Death','sprite':'FallToStun','duration':1,'speed':0,'hit':None}]
    runtime={'model':DST,'npc':NPC,'think':NPC,'idle':flat[0],'death':flat[1],'intro':intro,
             'plans':plans['attacks'],'phase_weights':plans['phases'],'phase_thresholds':[2/3,1/3],
             'source_hp':source['source_hp'],'native_hp':source['source_hp']*10,'source_scale':SCALE,
             'sprite_origin_y':4.13*SCALE,'fidelity_version':2,'hud':{'show_boss_meter':False},
             'status':'Source timing and native animation-clock spatial controller; exact FSM execution and source effects remain incomplete.','geometry':geometry}
    # Give each imported fight its own native NPC variation and source-shaped
    # attack capsules while reusing this invisible animation host.
    from native_variants import generate as generate_native_variants
    variant_rows,variant_dummies,variants=generate_native_variants(
        ROOT/'extracted/sekiro/roster_specs/c8421.json',work/'model.json',work/'native_variants')
    rows.extend(variant_rows)
    (work/'native_variants.json').write_text(json.dumps(variants,indent=2))
    from projectile_proxy import prepare as prepare_projectiles,native_rows as projectile_rows
    variant_combats={key:json.loads(Path(variant['combat']).read_text()) for key,variant in variants.items()}
    source_by_key={'pure_vessel':source,**{key:json.loads((ROOT/'extracted/hollow_knight'/key/'boss/boss.json').read_text()) for key in variants}}
    npc_template={'param':'NpcParam','copy_from':46000000,'set':{'behaviorVariationId':VAR,'hp':999999,'isNoDamageMotion':1}}
    atk_template=next(r for r in rows if r['param']=='AtkParam_Npc')
    behavior_template=next(r for r in rows if r['param']=='BehaviorParam')
    for index,(key,combat) in enumerate([('pure_vessel',runtime),*variant_combats.items()]):
        prepare_projectiles(key,source_by_key[key],combat)
        rows.extend(projectile_rows(key,index,combat,work/'model.json',npc_template,atk_template,behavior_template))
    b.nr('clone-chr','c4600',DST,stage);b.nr('clone-beh','c4351',DST,stage)
    b.nr('unity-model',work/'model.json',ROOT/'extracted/hollow_knight/build/20261012-222011/textures',donor/'c4600.chrbnd.dcx',work,DST)
    chrbnd,anibnd,behbnd=[stage/'chr'/f'{DST}.{kind}.dcx' for kind in ['chrbnd','anibnd','behbnd']]
    b.nr('binder-replace',chrbnd,200,work/f'{DST}.flver');b.nr('binder-set',chrbnd,300,f'{DST}.hkx',work/'physics_fixed.hkx');b.nr('binder-set',chrbnd,500,f'{DST}.hkxpwv',work/'physics.hkxpwv');b.nr('binder-remove',chrbnd,700,1200)
    from native_timeline import groups_for,compile_groups
    groups=groups_for('pure_vessel',runtime)
    for key,combat in variant_combats.items():groups.extend(groups_for(key,combat))
    pose=[(x['t'][:3],x['r'],x['s'][:3]) for x in bones]
    nrclips,audio_banks,clips=compile_groups(b,work,stage,donor,danim,pose,groups,source_by_key,judges,encode_clip)
    flat=[step for _,_,sequence in groups for step in sequence]
    b.nr('binder-replace',anibnd,4000000,work/'skeleton.hkx');b.nr('binder-remove',anibnd,6300000,6300001,6300002,6300003)
    b.nr('pack-anims',donor/'c4600_div00.anibnd.dcx',danim/'c4600_div00.blf',anibnd,nrclips,DST,stage/'chr')
    b.nr('tae-json',danim/'c4600.tae',work/'events.json',DST,anibnd,work/'tae_report.json',donor/'c4350.anibnd.dcx.unpacked/c4350.tae')
    b.nr('nr-rig-retarget',behbnd,bdir/'skeleton.hkx',work/'skeleton.hkx','-',work/'rig.json')
    roles={str(k):{'to':20000,'role':'Pure Vessel idle'} for k in [0,20,2000,2001,2002,2003,2100,2300,5000,5001,5002,5003,5010,5011,6001]}
    roles.update({str(k):{'to':20001,'role':'Pure Vessel death'} for k in [10000,10001]})
    # 31xx/32xx/35xx selectors are conditional donor branches: Sisters' idle
    # assigned to 3501 never started in the 2026-10-13 live trace. Use generic
    # events and ordinary attacks, excluding the shared riding event slots.
    (work/'graph.json').write_text(json.dumps({'event_slot_prefix':'Event2','roles':roles,
        'requestable_ranges':[[3000,3039],[20002,20002],[20005,20059]],
        'request_priority':[s['animation'] for s in flat]}));b.nr('nr-graph-remap',behbnd,work/'graph.json',nrclips,work/'graph_report.json')
    requests=json.loads((work/'anim_requests.json').read_text())
    for step in flat:step['request']=requests[str(step['animation'])]
    for key,combat in variant_combats.items():
        Path(variants[key]['combat']).write_text(json.dumps(combat,indent=2))
        audio_dir=Path(variants[key]['combat']).parent
        audio_banks[key]['0']=[{'t':0,'volume':c.get('volume',1),'pitch_min':c.get('pitch_min',1),'pitch_max':c.get('pitch_max',1),'files':[c['file']]}
            for cues in source_by_key[key].get('audio_events',{}).values() for c in cues]
        (audio_dir/'audio.json').write_text(json.dumps({'clips':audio_banks[key]}))
    intro_bank=source.get('audio_events',{})
    if intro_bank:
        audio_banks['pure_vessel']['0']=[{'t':0,'volume':c['volume'],'pitch_min':c.get('pitch_min',1),'pitch_max':c.get('pitch_max',1),'files':[c['file']]} for cues in intro_bank.values() for c in cues]
    (work/'audio.json').write_text(json.dumps({'clips':audio_banks['pure_vessel']},indent=2))
    # Keep the independent hurt/target radius and TAE body-contact capsules,
    # but remove the character-to-character capsule so the player can cross PV.
    rows[:0]=[{'param':'NpcParam','id':NPC,'copy_from':46000000,'name':'Pure Vessel native combat body','set':{'behaviorVariationId':VAR,'hp':source['source_hp']*10,'superArmorDurability':200,'isNoDamageMotion':1,'hitRadius':radius,'chrHitRadius':.001,'hitHeight':hi[1]-lo[1],'chrHitHeight':.001,'turnVellocity':0,**{f'modelDispMask{i}':1 for i in range(32)}}},
               {'param':'NpcThinkParam','id':NPC,'copy_from':46000000,'set':{'logicId':0,'battleGoalID':0,'eye_dist':0,'ear_dist':0,'nose_dist':0,'goalAction_ToCaution':0,'goalAction_ToSearchLv1':0,'goalAction_ToSearchLv2':0,'goalAction_ToDisappear':0}}]
    bullet={'atkId_Bullet':PROJECTILE_ATK,'life':3.2,'dist':36,'shootInterval':0,
        'initVellocity':15.75,'maxVellocity':15.75,'minVellocity':15.75,
        'gravityInRange':0,'gravityOutRange':0,'accelInRange':0,'accelOutRange':0,'accelTime':0,
        'hitRadius':.28,'hitRadiusMax':-1,'numShoot':1,'homingAngle':0,
        'hormingStopRange':1.4,'homingBeginDist':0,'autoSearchNPCThinkID':0, 'isEnableAutoHoming':0, 'sfxId_Bullet':-1, 'sfxId_Hit':-1, 'sfxId_Flick':-1,
        'shootAngle':0,'shootAngleInterval':0,'shootAngleXInterval':0,'shootAngleXZ':0,
        'HitBulletID':-1,'intervalCreateBulletId':-1,'spEffectIDForShooter':0,
        **{f'spEffectId{i}':0 for i in range(5)}}
    bullet_atk={'atkPhys':240,'atkMag':0,'atkFire':0,'atkThun':0,'atkStam':35,'atkSuperArmor':0,
        'disableGuard':0,'isDisableParry':0,'isDisableNoDamage':0,'opposeTarget':1,
        'friendlyTarget':0,'selfTarget':0,'throwFlag':0,'throwTypeId':0,'knockbackDist':0.0}
    rows.extend([
        {'param':'NpcThinkParam',**sekiro_params.SEARCH_ROW},
        {'param':'Bullet','id':PROJECTILE_BULLET,'copy_from':sekiro_params.VISUALS['magic'],'name':'Pure Vessel soul dagger','set':bullet},
        {'param':'AtkParam_Npc','id':PROJECTILE_ATK,'copy_from':4600350,'name':'Pure Vessel soul dagger hit','set':bullet_atk},
        {'param':'BehaviorParam','id':200000000+VAR*1000+PROJECTILE_JUDGE,'copy_from':246000350,'name':'Pure Vessel soul dagger behavior',
         'set':{'variationId':VAR,'behaviorJudgeId':PROJECTILE_JUDGE,'refType':1,'refId':PROJECTILE_BULLET}},
    ])
    (work/'spec.json').write_text(json.dumps({'rows':rows}));b.nr('param-check',work/'spec.json')
    (work/'combat.json').write_text(json.dumps(runtime,indent=2))
    for lod in ['h','l']:shutil.copy2(work/f'{DST}_{lod}.texbnd.dcx',stage/'chr')
    if install:
        stopped();target=ROOT/'mod/chr';backup=work/'previous';backup.mkdir()
        for f in (stage/'chr').glob(f'{DST}*'):
            if (target/f.name).exists():shutil.copy2(target/f.name,backup/f.name)
            shutil.copy2(f,target/f.name)
        target=ROOT/'mod/hollow_knight/pure_vessel';target.mkdir(parents=True,exist_ok=True)
        shutil.copy2(work/'combat.json',target/'combat.json')
        for f in [src/'boss.json',src/'music.wav',*[src/p for p in source['textures']]]:shutil.copy2(f,target/f.name)
        audio_target=ROOT/'mod/audio/hollow_knight_pure_vessel';audio_target.mkdir(parents=True,exist_ok=True)
        shutil.copy2(work/'audio.json',audio_target/'audio.json')
        for sound in (src/'audio').glob('*.wav'):shutil.copy2(sound,audio_target/sound.name)
        for key,variant in variants.items():
            source_dir=ROOT/'extracted/hollow_knight'/key/'boss'
            manifest=json.loads((source_dir/'boss.json').read_text(encoding='utf-8'))
            target=ROOT/'mod/hollow_knight'/key;target.mkdir(parents=True,exist_ok=True)
            shutil.copy2(variant['combat'],target/'combat.json')
            shutil.copy2(source_dir/'boss.json',target/'boss.json')
            for texture in manifest.get('textures',[]):shutil.copy2(source_dir/texture,target/Path(texture).name)
            audio_source=Path(variant['combat']).parent
            audio_target=ROOT/'mod/audio'/('hollow_knight_'+key)
            audio_target.mkdir(parents=True,exist_ok=True)
            if (audio_source/'audio.json').is_file():
                shutil.copy2(audio_source/'audio.json',audio_target/'audio.json')
            for sound in (source_dir/'audio').glob('*.wav'):
                shutil.copy2(sound,audio_target/sound.name)
            if (source_dir/'music.wav').exists():shutil.copy2(source_dir/'music.wav',target/'music.wav')
        shutil.copy2(work/'spec.json',ROOT/'extracted/sekiro/roster_specs/c8421.json')
        subprocess.run([sys.executable,str(ROOT/'tools/convert/build_sekiro_regulation.py'),'--install'],check=True)
    print('Pure Vessel and five source-atlas native combat variants:',work)
    return work


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--install',action='store_true');build(parser.parse_args().install)
