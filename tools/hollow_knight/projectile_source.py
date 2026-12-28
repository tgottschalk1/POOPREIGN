"""Read original spawned prefabs, their atlases, physics and FSMs read-only."""
import json
import struct
from combat_source import actions,compile_fsm,objects

def export(reader,components,out,manifest):
    found={};failures=[]
    for component in components:
        if component.type.name!='MonoBehaviour':continue
        if component.parse_monobehaviour_head().m_Script.read().m_ClassName!='PlayMakerFSM':continue
        fsm=reader.read(component).get('fsm',{})
        for state in fsm.get('states',[]):
            for action in actions(state):
                if not any(k in action['type'] for k in ('SpawnObject','FlingObjects')):continue
                pointer=action['params'].get('gameObject',{}).get('value',{})
                if not isinstance(pointer,dict) or not pointer.get('m_PathID'):continue
                try:
                    owner=reader.ref(component,pointer)
                    if owner.type.name!='GameObject':continue
                    identity=f'{owner.assets_file.name}:{owner.path_id}'
                    if identity in found:found[identity]['source_spawn_states'].append(state['name']);continue
                    own=[p.component.deref() for p in owner.read().m_Component]
                    scripts={c.parse_monobehaviour_head().m_Script.read().m_ClassName:c for c in own if c.type.name=='MonoBehaviour'}
                    transform=next(c for c in own if c.type.name=='Transform')
                    subtree=objects(reader,transform)
                    damage=next((c['data'] for o in subtree for c in o['components'] if c['type']=='DamageHero'),None)
                    if damage is None:continue
                    record={'name':owner.read().m_Name,'source_spawn_states':[state['name']],
                            'physics':next((c.read_typetree() for c in own if c.type.name=='Rigidbody2D'),{}),
                            'damage':damage,
                            'objects':subtree,'controls':[],'animations':[]}
                    for c in own:
                        if c.type.name=='MonoBehaviour' and c.parse_monobehaviour_head().m_Script.read().m_ClassName=='PlayMakerFSM':
                            record['controls'].append(compile_fsm(reader.read(c)['fsm']))
                    if 'tk2dSprite' in scripts and 'tk2dSpriteAnimator' in scripts:
                        animator=scripts['tk2dSpriteAnimator'];ad=reader.read(animator)
                        lib=reader.ref(animator,ad['library']);clips=reader.read(lib)['clips']
                        sprite=scripts['tk2dSprite'];coll=reader.ref(sprite,reader.read(sprite)['collection']);data=reader.read(coll)
                        tex_offset=len(manifest['textures']);sprite_offset=len(manifest['sprites'])
                        for i,p in enumerate(data['textures']):
                            image=reader.ref(coll,p).read().image.convert('RGBA')
                            if max(image.size)>4096:image.thumbnail((4096,4096))
                            name=f'projectile_{len(found)}_{i}.etdi'
                            (out/name).write_bytes(b'ETDI'+struct.pack('<II',*image.size)+image.tobytes());manifest['textures'].append(name)
                        for d in data['spriteDefinitions']:
                            manifest['sprites'].append({'name':d['name'],'texture':tex_offset+int(d['materialId']),
                                'positions':[[p['x'],p['y']] for p in d['positions']],
                                'uvs':[[p['x'],1-p['y']] for p in d['uvs']],'indices':d['indices']})
                        for i,c in enumerate(clips):
                            if not c['name'] or not c['frames']:continue
                            name=f"Projectile/{len(found)}/{c['name']}"
                            manifest['animations'][name]={'fps':c['fps'],'wrap_mode':c['wrapMode'],'loop_start':c['loopStart'],
                                'frames':[sprite_offset+f['spriteId'] for f in c['frames']]}
                            record['animations'].append(name)
                            if i==ad['defaultClipId']:record['default_clip']=name
                        record.setdefault('default_clip',record['animations'][0] if record['animations'] else '')
                    if not record.get('default_clip'):
                        renderer=next((c for c in own if c.type.name=='SpriteRenderer' and c.read().m_Sprite.path_id),None)
                        if renderer:
                            sprite=renderer.read().m_Sprite.read();image=sprite.image.convert('RGBA')
                            name=f'projectile_static_{len(found)}.etdi';texture=len(manifest['textures'])
                            (out/name).write_bytes(b'ETDI'+struct.pack('<II',*image.size)+image.tobytes());manifest['textures'].append(name)
                            sx,sy=sprite.m_Rect.width/sprite.m_PixelsToUnits,sprite.m_Rect.height/sprite.m_PixelsToUnits
                            px,py=sprite.m_Pivot.x*sx,sprite.m_Pivot.y*sy;frame=len(manifest['sprites'])
                            manifest['sprites'].append({'name':record['name'],'texture':texture,'positions':[[-px,-py],[sx-px,-py],[-px,sy-py],[sx-px,sy-py]],'uvs':[[0,1],[1,1],[0,0],[1,0]],'indices':[0,1,2,1,3,2]})
                            clip=f'Projectile/{len(found)}/Static';record['default_clip']=clip;record['animations'].append(clip)
                            manifest['animations'][clip]={'fps':1,'wrap_mode':0,'loop_start':0,'frames':[frame]}
                    found[identity]=record
                except Exception as exc:failures.append({'state':state['name'],'error':str(exc)})
    manifest['source_projectiles']=list(found.values())
    manifest['projectile_extraction_failures']=failures
    (out/'projectile_reference.json').write_text(json.dumps({'prefabs':list(found.values()),'failures':failures},indent=2))
