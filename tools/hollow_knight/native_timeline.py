"""Bake one native TAE clock per source attack, with independent launch sockets."""
import json
import math
from fidelity_source import SCALE


def root_sample(steps, time):
    """Supply native extracted motion as well as the runtime correction curve.

    An all-zero clip can bypass native movement entirely in generic event
    selectors. The physics hooks then have no candidate/velocity to adapt.
    Keep the skeleton in its rest pose so this does not double sprite motion.
    Target-dependent aim and chasing remain runtime corrections.
    """
    if steps[0].get('kind') == 'projectile':
        q = steps[0]['flight']
        speed, angle, turn = q['speed'], q['angle'], q.get('angular_speed', 0)
        if abs(turn) > .00001:
            x = speed * (math.sin(angle + turn*time) - math.sin(angle)) / turn
            y = speed * (math.cos(angle) - math.cos(angle + turn*time)) / turn
        else:
            x = speed * math.cos(angle) * time
            y = q.get('vy', speed * math.sin(angle)) * time
        x += .5*q.get('ax', 0)*time*time
        y += .5*q.get('ay', 0)*time*time
    else:
        x = y = 0.
        for step in steps:
            if time < step['start']:
                break
            m = step.get('motion', {})
            t = min(time-step['start'], step['duration'])
            x = m.get('x', 0) + m.get('vx', 0)*t
            y = max(0., m.get('y', 0) + m.get('vy', 0)*t - .5*m.get('gravity', 0)*t*t)
    # Imported hosts face local -Z; screen X is rotated by the native yaw.
    return [0., y, -x, 0.]

def groups_for(key,combat):
    out=[(key,combat,[combat['idle']]),(key,combat,[combat['death']])]
    for name,steps in combat['plans'].items():
        # Reactive stance must be able to branch into its response without
        # pretending the native animation clock jumped forward in one clip.
        if name=='counter':out.extend([(key,combat,steps[:3]),(key,combat,steps[3:])])
        else:out.append((key,combat,steps))
    if combat.get("projectile_pool_size",0):
        out.append((key,combat,[combat["projectile_idle"]]))
        out.extend((key,combat,[step]) for step in combat["projectile_steps"])
    return out

def compile_groups(b,work,stage,donor,danim,pose,groups,source_by_key,judges,encode_clip):
    clips=work/'clips';clips.mkdir();manifest=[];events={};counter=20000;audio={}
    for key,combat,steps in groups:
        aid=counter;counter+=1;duration=sum(s['duration'] for s in steps);cursor=0
        for step in steps:
            step.update(animation=aid,start=cursor)
            if 'motion' in step:step['motion']['start']=cursor
            cursor+=step['duration']
        n=max(2,math.ceil(duration*60)+1);frames=[]
        # Native action 50 disables only character-capsule blocking; retain
        # ragdoll hurtboxes. 27 prevents NR gravity competing with source motion.
        flags=[50,27]
        if steps[0].get('kind','').startswith('projectile'):flags.extend([19,39,49])
        ev=[{'type':0,'start':0,'end':duration,'set':[{'offset':0,'i32':flag}]} for flag in flags]
        for i in range(n):
            time=duration*i/(n-1)
            # Extracted motion moves the native host; keep the skeleton at rest
            # so sprite and native attack dummies do not add a second jump.
            frame=[(list(t),list(r),list(s)) for t,r,s in pose]
            if steps[0].get('kind')=='projectile':
                q=steps[0]['flight'];angle=q['angle']+q.get('angular_speed',0)*time+q['sprite_angle_offset'] if q.get('rotate',False) else 0
                frame[2]=([0,0,0],[math.sin(angle/2),0,0,math.cos(angle/2)],[1,1,1])
            frames.append(frame)
        samples=[root_sample(steps,duration*i/(n-1)) for i in range(n)]
        encoded=encode_clip(frames,(n-1)/duration,aid,'c8421',root_motion=samples)
        (clips/f'{aid}.json').write_text(json.dumps(encoded));manifest.append({'anim_id':aid,'duration':duration,'source_entry':key+'/'+steps[0]['source_state'],'status':'ok'})
        cues=[]
        for step in steps:
            start=step['start'];end=start+step['duration']
            if steps[0] is not combat['death'] and not step.get('kind','').startswith('projectile') and not step.get('hit'):
                ev.append({'type':1,'start':start,'end':end,'set':[{'offset':0,'i32':0},{'offset':8,'i32':0}]})
            if step.get('hit'):
                judge=step.get('native_judge',judges.get(step['hit']))
                if judge is not None:
                    ev.append({'type':1,'start':start+step.get('flight',{}).get('active_start',0),'end':min(end,start+step.get('flight',{}).get('active_end',step['duration'])),'set':[{'offset':0,'i32':0},{'offset':8,'i32':judge}]})
            for no,shot in enumerate(step.get('projectiles',[])):
                if 'flight_index' in shot:continue
                t=start+shot['time']
                ev.append({'type':2,'start':t,'end':min(t+.01,duration),'sample':{'anim':3014,'judge':220},
                           'set':[{'offset':0,'i32':1000+no},{'offset':8,'i32':shot.get('judge',100)}]})
            for cue in source_by_key[key].get('audio_events',{}).get(step['source_state'],[]):
                cues.append({'t':start+cue['t'],'volume':cue['volume'],'pitch_min':cue.get('pitch_min',1),'pitch_max':cue.get('pitch_max',1),'files':[cue['file']]})
        events[str(aid)]={'events':ev};audio.setdefault(key,{})[str(aid)]=cues
    (clips/'manifest.json').write_text(json.dumps({'clips':manifest}));(work/'events.json').write_text(json.dumps({'animations':events}))
    nrclips=work/'nr_clips';b.nr('nr-anims',clips,'c8421',nrclips)
    return nrclips,audio,clips
