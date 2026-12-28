"""Native query/damage hosts for original 2D projectile paths.

Unlike Bullet homing plus an unrelated overlay, these hosts use one sampled
clock for native damage geometry and the source sprite. No player HP writes.
"""
import copy
import json
import math
from fidelity_source import ROOT,SCALE

def prepare(key,source,combat):
    from build_encounters import source_hitbox_catalog
    prefabs={p['name']:p for p in source.get('source_projectiles',[])}
    def shot(prefab,**kw):
        p=prefabs[prefab]
        if not p.get('default_clip'):raise ValueError(f'{key}: missing projectile presentation {prefab}')
        return dict(time=0.,angle=0.,speed=0.,life=3.,clip=p['default_clip'],sprite_angle_offset=0.,
                    offset=[0.,combat.get('sprite_origin_y',1.8585)],radius=.12,rotate=False,
                    ax=0.,ay=0.,angular_speed=0.,source_prefab=prefab,evidence='source prefab; spawn placement/cadence still requires rendered comparison',**kw)
    if key=='pure_vessel':
        step=next(s for s in combat['plans']['smallshot'] if s.get('projectile')=='Dart')
        # FlingObjectsFromGlobalPoolTime.OnUpdate resets timer to zero, does
        # not subtract frequency. At the 60-Hz reference rate .075 becomes
        # five frames. The old 15-ms/eight-release table had no source basis.
        socket=next(o for o in source['combat_objects'] if o['name']=='Spawn SmallShot')['transform']['m_LocalPosition']
        step['projectiles']=[]
        for i in range(7):
            t=(i+1)*5/60
            q=shot('Shot HK Shadow');q.update(time=t,angle=math.radians(-70+220*t),speed=35*SCALE,
                life=3.2,sprite_angle_offset=-math.pi/2,rotate=True,
                offset=[socket['x']*SCALE,(4.13+socket['y'])*SCALE],evidence='source +Y dart, spawn transform, 35 speed, 220 deg/s sweep; deterministic initial 60-Hz timer trace; angle midpoint')
            step['projectiles'].append(q)
        # Source Plume Gen emits a pair, advances +/-3.7, waits 50 ms,
        # then repeats. The distant columns must not become a giant floor hit.
        plume=next(s for s in combat['plans']['dstab'] if s['source_state']=='Plume Gen')
        plume['hit']=None;plume['effect']='';plume['projectiles']=[]
        for i in range(4):
            for sign in (-1,1):
                q=shot('HK Plume Prime');q.update(time=i*.05,offset=[sign*(4+3.7*i)*SCALE,-.8*SCALE],
                    life=.85,active_start=.2,active_end=.65,rotate=False,evidence='source spacing +/-3.7, initial +/-4, source plume polygon; activation/sequence count provisional')
                plume['projectiles'].append(q)
    elif key=='sisters_of_battle':
        throw=next(s for s in combat['plans']['smallshot'] if s['source_state']=='Throw')
        q=shot('Shot Mantis Lord');q.update(speed=33*SCALE,ax=-24*SCALE,life=6.,vy=1.1*SCALE,
            offset=[0.,1.5],evidence='source Set R/Fly: vx=33, Fx=-24, mass=1, vy=+/-1.1, lifetime 6; DU branch selected, launch placement provisional')
        throw['projectiles']=[q]
    elif key=='hornet_sentinel':
        # Needle is an attached source child, rather than a pooled prefab.
        needle=next(o for o in source['combat_objects'] if o['name']=='Needle')
        p={'name':'Needle','default_clip':'Needle','objects':[needle]};prefabs['Needle']=p
        q=shot('Needle');q.update(speed=38*SCALE,ax=-76*SCALE,life=1.,rotate=False,
            offset=[.5,combat['sprite_origin_y']],evidence='source launch speed 38; return acceleration/duration estimated pending exact Out/Decel/Return variable execution')
        next(s for s in combat['plans']['smallshot'] if s['source_state']=='Throw')['projectiles']=[q]
    elif key=='nightmare_king_grimm':
        for s in combat['plans']['smallshot']:
            if s['source_state'].startswith('Firebat '):
                q=shot('Nightmare Firebat');q.update(speed=25*SCALE,chase_speed=30*SCALE,chase_acceleration=16*SCALE,
                    life=3.,offset=[.5,combat['sprite_origin_y']],evidence='source Firebat Speed 25, ChaseObjectV2 cap 30/force 16; initial 60-Hz launch and targeting adaptation')
                s['projectiles']=[q]
    elif key=='absolute_radiance':
        # Original Radiant Nail Fire CW updates Angle by -30 degrees/sec;
        # native damage follows that same curved path instead of homing at
        # the player while the picture flies straight.
        s=combat['plans']['slash'][0];s['projectiles']=[]
        for i in range(12):
            q=shot('Radiant Nail');q.update(time=.4+i*.01,angle=math.tau*i/12,speed=25*SCALE,angular_speed=-math.pi/6,
                life=2.,rotate=True,sprite_angle_offset=-math.pi/2,offset=[0.,4.],evidence='source Fire CW: speed 25, turn -30 deg/s, lifetime 2; radial count/initial ring placement provisional')
            s['projectiles'].append(q)
        s=next(s for s in combat['plans']['smallshot'] if s['source_state']=='Orb Summon')
        q=shot('Radiant Orb');q.update(chase_speed=20*SCALE,chase_acceleration=50*SCALE,life=2.25,
            offset=[0.,4.],evidence='source Chase Hero V2: speed cap 20, acceleration 50, lifetime 2.25; summon positioning incomplete')
        s['projectiles']=[q]
    combat['projectile_prefabs']=prefabs
    combat['projectile_pool_size']=16 if any(s.get('projectiles') for seq in combat['plans'].values() for s in seq) else 0

def native_rows(key,index,combat,model_path,npc_template,atk_template,behavior_template):
    from build_encounters import native_capsules
    npc_id=68428000+index*100;variation=84700+index;atkbase=684280000+index*1000
    npc=copy.deepcopy(npc_template);npc.update(id=npc_id,name=key+' nonblocking projectile query host')
    npc['set'].update(behaviorVariationId=variation,hp=999999,chrHitRadius=.001,chrHitHeight=.001,
                      hitRadius=.001,hitHeight=.001,lockDist=0,turnVellocity=0,weight=0)
    for i in range(8):npc['set'][f'lockGazePoint{i}']=-1
    rows=[npc];model=json.loads(model_path.read_text());cursor=max(d['id'] for d in model['dummies'])+1
    combat['projectile_host']={'model':'c8421','npc':npc_id,'think':68421000}
    combat['projectile_idle']={'source_state':'Projectile pool idle','sprite':combat['idle']['sprite'],'duration':10.,'speed':0,'hit':None,'kind':'projectile_idle'}
    combat['projectile_steps']=[]
    for seq in combat['plans'].values():
        for step in seq:
            for q in step.get('projectiles',[]):
                judge=len(combat['projectile_steps'])+1
                attack=copy.deepcopy(atk_template);attack.update(id=atkbase+judge,name=key+' '+q['source_prefab'])
                values=attack['set'];values.update(knockbackDist=0.,isDisableParry=0,isDisableNoDamage=0)
                for i in range(16):values.update({f'hit{i}_Radius':0.,f'hit{i}_DmyPoly1':-1,f'hit{i}_DmyPoly2':-1})
                prefab=combat['projectile_prefabs'][q['source_prefab']]
                shapes=[c['source_shape'] for obj in prefab['objects'] for c in obj['components'] if c.get('source_shape')]
                capsules=[c for shape in shapes for c in native_capsules(shape)][:16]
                for i,c in enumerate(capsules):
                    for point in (c['a'],c['b']):
                        model['dummies'].append({'id':cursor,'bone':2,'position':point,'forward':[0,0,-1],'up':[0,1,0]});cursor+=1
                    values.update({f'hit{i}_Radius':c['radius'],f'hit{i}_DmyPoly1':cursor-2,f'hit{i}_DmyPoly2':cursor-1})
                if not capsules:raise ValueError(f'{key} projectile has no native damage shape: '+q['source_prefab'])
                behavior=copy.deepcopy(behavior_template);behavior.update(id=200000000+variation*1000+judge)
                behavior['set'].update(variationId=variation,behaviorJudgeId=judge,refType=0,refId=atkbase+judge)
                rows.extend([attack,behavior])
                flight={'source_state':q['source_prefab'],'sprite':q['clip'],'duration':q['life'],
                        'speed':0,'hit':q['source_prefab'],'native_judge':judge,'kind':'projectile','flight':q.copy()}
                combat['projectile_steps'].append(flight);q['flight_index']=judge-1
    model_path.write_text(json.dumps(model))
    return rows
