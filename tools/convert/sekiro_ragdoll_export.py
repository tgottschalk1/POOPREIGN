"""Export original Sekiro capsules/mappers to the existing native ragdoll builder.

Source geometry, body transforms, skeleton and mass are preserved. The native
builder supplies engine collision layers, motion settings and joint limits.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
from sekiro_physics_audit import MetadataReader

def qs(transform):
    return {'t':transform['translation'], 'r':transform['rotation'], 's':transform['scale']}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    reader=MetadataReader(args.source)
    objects={name:[reader.decode(kind,at) for item in reader.items if item
        for kind,at,count in [item] if kind.name==name]
        for name in ('hknpRagdollData','hkaSkeletonMapper')}
    if len(objects['hknpRagdollData'])!=1 or len(objects['hkaSkeletonMapper'])!=2:
        raise ValueError('Expected exactly one ragdoll and two source skeleton mappers')
    ragdoll=objects['hknpRagdollData'][0]
    skeleton=ragdoll['skeleton']
    if ragdoll['boneToBodyMap']!=list(range(len(skeleton['bones']))):
        raise ValueError('Nonidentity source body order requires reviewed remapping')
    bodies=[]
    for index,body in enumerate(ragdoll['bodyCinfos']):
        shape=body['shape']
        approximation=None
        if shape['__type'] in ('hknpBoxShape','hknpConvexPolytopeShape') and shape.get('vertices'):
            # Fit the source hull (never donor geometry) with a capsule along its longest extent.
            verts=[v[:3] for v in shape['vertices']]
            lo=[min(v[i] for v in verts) for i in range(3)]; hi=[max(v[i] for v in verts) for i in range(3)]
            ext=[h-l for h,l in zip(hi,lo)]; axis=max(range(3),key=lambda i:ext[i])
            others=[ext[i]/2 for i in range(3) if i!=axis]
            radius=sum(others)/2+shape.get('convexRadius',0)
            center=[(h+l)/2 for h,l in zip(hi,lo)]
            half=max(0.0,ext[axis]/2-radius)
            a=list(center); b=list(center); a[axis]-=half; b[axis]+=half
            shape={**shape,'a':a+[radius],'b':b+[radius]}
            approximation=f"{body['shape']['__type']} fitted to a capsule from its source vertices"
        elif shape['__type']!='hknpCapsuleShape':
            raise ValueError('Unsupported source shape; never substitute donor geometry')
        radius=shape['a'][3]
        if not math.isfinite(radius) or radius<=0 or any(not math.isfinite(v) for v in shape['a']+shape['b']):
            raise ValueError('Invalid source capsule geometry')
        mass=body['mass']
        if mass<0:
            # Source -1 requests mass from the authored shape mass properties.
            properties=[e['object']['compressedMassProperties'] for e in shape['properties']['entries']
                        if e['object']['__type']=='hknpShapeMassProperties']
            if len(properties)!=1:
                raise ValueError('Source automatic mass has no unique shape mass properties')
            mass=properties[0]['mass']
        if not math.isfinite(mass) or mass<=0:
            raise ValueError('Invalid effective source body mass')
        bodies.append({'name':body['name'],'bone':index,'position':body['position'][:3],
            'orientation':body['orientation'],'a':shape['a'][:3],'b':shape['b'][:3],
            'radius':radius,'mass':mass,'source_mass_override':body['mass'],'source_shape':shape['__type'],
            'geometry_approximation':approximation})
    mappers=[]
    for obj in objects['hkaSkeletonMapper']:
        md=obj['mapping']
        mappers.append({'skeletonA':md['skeletonA']['name'],'skeletonB':md['skeletonB']['name'],
            'mappingType':md['mappingType'],'keepUnmappedLocal':md['keepUnmappedLocal'],
            'unmapped':md['unmappedBones'],
            'simple':[{'a':s['boneA'],'b':s['boneB'],**qs(s['aFromBTransform'])} for s in md['simpleMappings']],
            'chain':[{'startA':c['startBoneA'],'endA':c['endBoneA'],'startB':c['startBoneB'],'endB':c['endBoneB'],
                'startAFromB':qs(c['startAFromBTransform']),'endAFromB':qs(c['endAFromBTransform'])} for c in md['chainMappings']],
            'extracted':qs(md['extractedMotionMapping'])})
    data={'status':'SOURCE_GEOMETRY_READY_NOT_GAMEPLAY_CERTIFIED',
        'source_sha256':hashlib.sha256(reader.data).hexdigest(),
        'ragdoll_skeleton':{'name':skeleton['name'],'bones':[
            {'name':bone['name'],'parent':parent,**qs(pose)}
            for bone,parent,pose in zip(skeleton['bones'],skeleton['parentIndices'],skeleton['referencePose'])]},
        'bodies':bodies,'mappers':mappers,
        'limitations':['Native joint limits/motion settings adapted by existing NrRagdoll','Source cloth not converted']}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(data,indent=2))
    print(f'Original geometry exported: {len(bodies)} capsules, two source mappers')

if __name__=='__main__':main()
