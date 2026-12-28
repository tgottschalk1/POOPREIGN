"""Source-evidenced motion/timing compilation; never labels a fallback verified.

The output uses one continuous native animation clock per attack. Spatial
segments are consumed by the NPC commit hook, sprites, TAE and traces together.
Original Unity physics and PlayMaker values remain in ignored manifests.
"""
import copy
import json
import math
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
SCALE=.45

def variables(fsm):
    return {v['name']:v['value'] for group in fsm['variables'].values() if isinstance(group,list)
            for v in group if isinstance(v,dict) and isinstance(v.get('value'),(float,int))}

def number(value, values):
    if isinstance(value,dict):return float(values.get(value.get('variable'),value.get('value',0)))
    return float(value)

def find_state(source,name):
    controls=[source['control']] if 'control' in source else source.get('controls',[])
    for f in controls:
        if name in f['states']:return f['states'][name],variables(f)
    return None,{}

def timed_step(source,state,sprite=None,duration=None,**extra):
    data,values=find_state(source,state)
    if data is None:raise ValueError(f'Missing original FSM state {state}')
    animations=source['animations']
    clip=sprite
    if not clip:
        clip=next((a['params']['clipName']['value'] for a in data['actions']
                   if a['type'].startswith('Tk2dPlayAnimation') and a['params'].get('clipName',{}).get('value')),'Idle')
    if clip not in animations:raise ValueError(f'Missing original animation {clip} for {state}')
    anim=animations[clip];length=len(anim['frames'])/anim['fps']
    waits=[number(a['params']['time'],values) for a in data['actions'] if a['type']=='Wait'
           and a['params'].get('finishEvent') in data['transitions']]
    completes=any(a['type']=='Tk2dPlayAnimationWithEvents' and
                  a['params'].get('animationCompleteEvent') in data['transitions'] for a in data['actions'])
    evidence='explicit source-derived trajectory' if duration is not None else 'source Wait/animation transition'
    if duration is None:duration=min([length,*waits]) if completes else (waits[0] if waits else length)
    if not waits and not completes and evidence!='explicit source-derived trajectory':evidence='estimated: source state exits on external/collision event; clip-length fallback'
    return {'source_state':state,'sprite':clip,'duration':max(1/120,float(duration)),
            'speed':0.,'jump_height':0.,'hit':None,'effect':'','projectile':'',
            'timing_evidence':evidence,'source_transitions':data['transitions'],**extra}

def motion(steps):
    """Build a continuous trajectory; gravity never resets between animation steps."""
    t=x=y=0.
    for step in steps:
        m=step.setdefault('motion',{})
        if 'set_y' in m:y=float(m['set_y'])*SCALE
        vx=float(m.get('vx',0))*SCALE;vy=float(m.get('vy',0))*SCALE;g=float(m.get('gravity',0))*SCALE
        m.update(start=t,x=x,y=y,vx=vx,vy=vy,gravity=g,duration=step['duration'],aim_gain=float(m.get('aim_gain',0)))
        step['start']=t
        x+=vx*step['duration'];y=max(0,y+vy*step['duration']-.5*g*step['duration']**2)
        t+=step['duration']
    return t

def configure_pv(source,plans,intro):
    v=variables(source['control']);g=60*v['Gravity Scale'];up=61.;peak=up*up/(2*g)
    # Source Dstab Air exits on vy <= 0, then Stomp Antic holds the apex.
    steps=plans['attacks']['dstab']
    steps[1]=timed_step(source,'Dstab Jump',duration=up/g,motion={'vy':up,'gravity':g,'aim_gain':3})
    steps[2]['motion']={'set_y':peak}
    steps[3]=timed_step(source,'Stomp Down',duration=peak/85,motion={'set_y':peak,'vx':v['Stomp X Speed'],'vy':-85},hit='Dstab Damage')
    steps[4]['motion']={'set_y':0}
    # Remove the accidentally doubled slash speed.
    for s in plans['attacks']['slash']:
        if s['hit']:s['speed']=v['Slash Speed']*SCALE
    for name,seq in plans['attacks'].items():
        for s in seq:
            s.setdefault('motion',{'vx':s.get('speed',0)/SCALE})
            s['timing_evidence']=s.get('timing_evidence','source state/animation; some explicit legacy windows remain estimated')
            s['projectiles']=[]
            if s.get('projectile')=='Dart':
                # Source initial Angle is 285..295 deg (+X basis), advances
                # by +220 deg/s; preserve the real sweep rather than -45 deg.
                s['projectiles']=[{'time':.015+i*.075,'angle':math.radians(-70+220*(.015+i*.075)),
                    'speed':35*SCALE,'life':3.2,'clip':next((p['default_clip'] for p in source.get('source_projectiles',[]) if p['name']=='Shot HK Shadow'),'Dart'),'sprite_angle_offset':-math.pi/2,
                    'offset':[.55,1.35],'radius':.28,'evidence':'source speed/frequency/angle range midpoint; first release/socket/radius provisional'} for i in range(8)]
        motion(seq)
    # Timing is original; amplitude is an explicit NR calibration, not a
    # measurement of Unity CameraShake. Only source-authored shake events fire.
    for item in intro:
        data,_=find_state(source,item['source_state'])
        item['screen_events']=screen_events(data)
    return plans,intro

def screen_events(state):
    if not state:return []
    output=[]
    for a in state['actions']:
        p=a['params'];event=p.get('sendEvent')
        if isinstance(event,dict):event=event.get('value')
        delay=p.get('delay',0)
        if isinstance(delay,dict):delay=delay.get('value',0)
        if a['type'] in ('SendEventByName','SendEvent') and isinstance(event,str) and 'shake' in event.lower():
            output.append({'kind':'shake','event':event,'time':float(delay or 0),
                           'duration':.25,'amplitude':.055,'evidence':'source cue; amplitude/duration calibrated'})
        if a['type']=='ApplyMusicCue':output.append({'kind':'music','time':0})
        if event=='UP' and p.get('eventTarget',{}).get('gameObject',{}).get('gameObject',{}).get('name')=='Title':
            output.append({'kind':'title','time':float(delay or 0),'duration':3.})
    return output

def configure(key,source,result):
    """Replace copied PV states with each boss's own source state sequence."""
    def s(name,clip=None,**kw):return timed_step(source,name,clip,**kw)
    v=variables(source['controls'][0]);plans={}
    if key=='hornet_sentinel':
        g=60*v['Gravity'];up=50.;peak=up*up/(2*g)
        plans['dash']=[s('GDash Antic'),s('G Dash',hit='Slash1',motion={'vx':abs(v['G Dash Speed'])}),s('GDash Recover1'),s('GDash Recover2')]
        plans['dstab']=[s('Jump Antic'),s('Jump',duration=up/g,motion={'vy':up,'gravity':g,'aim_gain':1}),
            s('ADash Antic',motion={'set_y':peak}),
            s('A Dash',duration=peak/(v['A Dash Speed']/math.sqrt(2)),motion={'set_y':peak,'vx':v['A Dash Speed']/math.sqrt(2),'vy':-v['A Dash Speed']/math.sqrt(2)},hit='Dstab Damage'),s('Hard Land',motion={'set_y':0}),s('Land')]
        plans['smallshot']=[s('Throw Antic'),s('Throw'),s('Thrown','Throw',duration=1.,timing_evidence='estimated: NEEDLE RETURN requires source projectile FSM'),s('Throw Recover')]
        plans['counter']=[s('Counter Antic'),s('Counter Stance',duration=.5),s('Counter End'),s('CA 1',hit='Counter'),s('CA 2',hit='Counter'),s('CA Recover')]
        plans['focus']=[s('Sphere Antic G'),s('Sphere',hit='Focus Burst'),s('Sphere Recover','Sphere Recover G')]
        # Escalation remains separately represented; not weighted as a normal
        # attack until its original HP/barb gate is implemented.
        result['intro']=[s('Refight Wake','Flourish'),s('GG Pause','Idle')]
    elif key=='watcher_knights':
        g=120.
        plans['slash']=[s('Slash Antic'),s('Slash1',hit='Slash1',motion={'vx':abs(v['Slash Speed'])}),s('Slash1 Recover'),s('Slash2',hit='Slash2'),s('Slash2 Recover')]
        plans['dash']=[s('Charge Start','Roll Start'),s('Charge Antic','Roll'),s('Charge','Roll',duration=1.,motion={'vx':v['Charge Speed']},timing_evidence='estimated: source charge uses a random 1..1.5 s timer'),s('Charge End','Roll End'),s('Charge Recover','Idle')]
        plans['dstab']=[s('Jump Start'),s('Jump Antic','Roll',duration=40/g,motion={'vy':20,'gravity':g}),
            s('Jump Launch','Roll',duration=100/g,motion={'vy':50,'gravity':g,'aim_gain':1.2}),
            s('Bounce','Roll Bounce',duration=80/g,motion={'vy':40,'gravity':g}),s('Land')]
        plans['backroll']=[s('Roll Start'),s('Roll',motion={'vx':-v['Charge Speed']}),s('Roll End')]
        result['intro']=[s('Roar Start'),s('Roar'),s('Roar End','RoarToIdle')]
    elif key=='sisters_of_battle':
        h=v['Dstab Y']-v['Land Y']
        distance=v['Dash X R']-v['Dash X L']
        plans['dash']=[s('Dash Arrive',motion={'set_y':v['Dash Y']-v['Land Y']}),s('Dash Antic',motion={'set_y':v['Dash Y']-v['Land Y']}),s('Dash Attack',duration=distance/v['Dash Speed'],hit='Dash Stab',motion={'set_y':v['Dash Y']-v['Land Y'],'vx':v['Dash Speed']}),s('Dash Recover',motion={'set_y':v['Dash Y']-v['Land Y']}),s('Dash Leave',motion={'set_y':v['Dash Y']-v['Land Y']})]
        plans['dstab']=[s('Dstab Arrive',motion={'set_y':h}),s('Dstab Attack',duration=h/abs(v['Dstab Speed']),motion={'set_y':h,'vy':v['Dstab Speed']}),s('Dstab Land',motion={'set_y':0}),s('Dstab Leave')]
        plans['smallshot']=[s('Throw Antic'),s('Throw'),s('Throw CD','Wall Ready'),s('Wall Leave 1'),s('Wall Leave 2')]
        # Throne animation is not in this actor's attack FSM. Its original
        # animation timing is available, but director transitions are not.
        result['intro']=[dict(source_state='Director: Throne Stand',sprite='Throne Stand',duration=len(source['animations']['Throne Stand']['frames'])/source['animations']['Throne Stand']['fps'],sounds=[],screen_events=[],timing_evidence='source clip; director sequencing incomplete')]
    elif key=='nightmare_king_grimm':
        plans['slash']=[s('Slash Antic'),s('Slash 1',hit='Slash1',motion={'vx':abs(v['Slash Speed'])}),s('Slash 2',hit='Slash2',motion={'vx':abs(v['Slash Speed'])}),s('Slash 3',hit='Slash3',motion={'vx':abs(v['Slash Speed'])}),s('Slash Recover'),s('Uppercut Antic'),s('Uppercut Up','Uppercut',motion={'vx':abs(v['Uppercut X Speed']),'vy':45}),s('UP Explode','Uppercut End'),s('Explode Pause','Tele Out')]
        h=8.25 # midpoint of original AD Pos RandomFloat(7.5,9), not a jump.
        plans['dash']=[s('AD Tele In','Tele In',motion={'set_y':h}),s('AD Antic',motion={'set_y':h}),s('AD Fire','Air Dash',duration=h/(v['AD Speed']/math.sqrt(2)),hit='Dash Stab',motion={'set_y':h,'vx':v['AD Speed']/math.sqrt(2),'vy':-v['AD Speed']/math.sqrt(2)}),s('GD Antic','G Dash Antic',motion={'set_y':0}),s('G Dash',hit='Dash Stab',motion={'vx':abs(v['G Dash Speed'])}),s('G Dash Recover','Idle')]
        plans['smallshot']=[s('FB Antic'),s('FB Cast'),*[s(f'Firebat {i}','Cast') for i in range(1,5)],s('FB Cast End')]
        plans['dstab']=[s('Pillar Antic'),s('Pillar','Idle'),s('Pillar End','Idle')]
        plans['tendril']=[s('Spike Antic'),s('Spike Attack','Capespike Cast'),s('Spike Return','Tele In')]
        result['intro']=[s('Dormant','Idle'),s('Slash Tele In','Tele In')]
    elif key=='absolute_radiance':
        # Radiance has NO ballistic jump. Retain separate source attack FSM
        # timing rather than borrowing Pure Vessel's downstab and counter.
        plans['slash']=[s('Nail Top Sweep','Cast'),s('Nail Fan Recover','Recover')]
        plans['dash']=[s('NF Glow','Antic'),s('EB 1','Cast'),s('EB 2','Cast'),s('EB 3','Cast'),s('EB Glow End','Cast'),s('Eye Beam Recover','Recover')]
        plans['smallshot']=[s('Orb Antic','Antic'),s('Orb Summon','Cast'),s('Orb Pause','Cast'),s('Orb Recover','Recover')]
        result['intro']=[s('Intro Antic','Antic'),s('Intro Attack','Cast'),s('Intro End','Idle')]
    else:raise ValueError(key)
    # Source atlas effects are state-specific; no inherited PV effects/volleys.
    effects={'hornet_sentinel':{'G Dash':'G Dash Effect','A Dash':'Air Dash Effect'},'watcher_knights':{'Slash1':'Slash Effect','Slash2':'Slash Effect'},'nightmare_king_grimm':{'G Dash':'G Dash Effect','AD Fire':'A Dash Effect'}}
    for family,seq in plans.items():
        for step in seq:
            step['effect']=effects.get(key,{}).get(step['source_state'],'')
            step['screen_events']=screen_events(find_state(source,step['source_state'])[0])
            step['projectiles']=[]
        motion(seq)
    for item in result['intro']:
        item.setdefault('sounds',source.get('audio_events',{}).get(item['source_state'],[]))
        item.setdefault('screen_events',screen_events(find_state(source,item['source_state'])[0]))
    result['plans']=plans
    result['motion_authority']='native animation clock -> native NPC candidate commit; no sprite-only displacement'
    result['fidelity_version']=2
    result['hud']={'show_boss_meter':False}
    return result

def build_arena_settings(key):
    scene=json.loads((ROOT/'extracted/hollow_knight'/key/'scene.json').read_text())
    path=ROOT/'data/arenas'/f'hollow_knight_{key}.json';cfg=json.loads(path.read_text())
    cfg['source_world_scale']=cfg['source_visual_scale']=SCALE
    cfg['source_center_x']=scene['center_x'];cfg['source_floor_y']=scene['floor_y']
    cfg['half_width']=scene['half_width']*SCALE
    cfg['visual_bounds']=[(scene['bounds'][0]-scene['center_x'])*SCALE,(scene['bounds'][1]-scene['floor_y'])*SCALE,(scene['bounds'][2]-scene['center_x'])*SCALE,(scene['bounds'][3]-scene['floor_y'])*SCALE]
    cfg['source_hazards']=scene.get('hazards',[])
    c=cfg['camera'];w=(scene['bounds'][2]-scene['bounds'][0])*SCALE
    c['distance']=w/(2*math.tan(math.radians(c['vertical_fov_degrees'])/2)*(16/9))
    c['height']=(cfg['visual_bounds'][1]+min(cfg['visual_bounds'][3],cfg['visual_bounds'][1]+w*9/16))/2
    c['follow_horizontal']=False;c['follow_limit']=0
    if key=='absolute_radiance':
        cfg['entry_height']=(min(p['source_top_y'] for p in cfg['platforms'])-scene['floor_y'])*SCALE
    else:
        cfg['spawn_x']=0.;c['follow_vertical']=False
    path.write_text(json.dumps(cfg,indent=2)+'\n')
    return cfg
