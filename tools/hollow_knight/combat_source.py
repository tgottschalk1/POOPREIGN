"""Decode source PlayMaker actions without inventing attack timings or weights."""
import struct


def actions(state, strict=False, only=None):
    data = state['actionData']
    raw = bytes(data['byteData'])
    pools = {5: 'unityObjectParams', 18: 'fsmStringParams', 19: 'fsmGameObjectParams', 20: 'fsmOwnerDefaultParams',
             21: 'functionCallParams', 24: 'fsmObjectParams', 31: 'fsmEventTargetParams'}

    def value(index):
        kind, pos, size = (data[k][index] for k in ['paramDataType', 'paramDataPos', 'paramByteDataSize'])
        blob = raw[pos:pos+size]
        if kind == 12:
            count = data['arrayParamSizes'][pos]
            return [value(index+1+n)[0] for n in range(count)], count+1
        if kind in pools:
            return data[pools[kind]][pos], 1
        if kind == 23:
            strings=data.get('stringParams', [])
            if 0 <= pos < len(strings):
                return strings[pos], 1
        if kind in (15, 16, 17):
            pool=data.get({15:'fsmFloatParams',16:'fsmIntParams',17:'fsmBoolParams'}[kind], [])
            if 0 <= pos < len(pool):
                item=pool[pos]
                return {'value':item.get('value'),
                        'variable':item.get('name','') if item.get('useVariable') else ''}, 1
        if kind in (15, 16):
            return {'value': struct.unpack('<f' if kind == 15 else '<i', blob[:4])[0],
                    'variable': blob[5:].decode('utf-8') if len(blob)>4 and blob[4] else ''}, 1
        if kind == 17:
            return {'value': bool(blob[0]), 'variable': blob[2:].decode('utf-8') if len(blob)>1 and blob[1] else ''}, 1
        if kind == 23:
            return blob.decode('utf-8'), 1
        if kind == 1:
            return bool(blob[0]), 1
        if kind in (0, 7):
            return struct.unpack('<i', blob)[0], 1
        return {'source_type': kind, 'bytes': list(blob)}, 1

    output = []
    starts = data['actionStartIndex']+[len(data['paramName'])]
    for number, name in enumerate(data['actionNames']):
        if not data['actionEnabled'][number]:
            continue
        if only and not name.endswith(only):
            continue
        params = {}
        index = starts[number]
        try:
            while index < starts[number+1]:
                decoded, consumed = value(index)
                params[data['paramName'][index]] = decoded
                index += consumed
            output.append({'type': name.rsplit('.', 1)[-1], 'params': params})
        except (IndexError, KeyError, UnicodeDecodeError, struct.error) as exc:
            # Some Hollow Knight PlayMaker actions contain truncated/unknown
            # serialized params. A bad action must not discard the remaining
            # actions in this state: later AudioPlayerOneShotSingle entries
            # still carry valid source SFX and transitions remain available.
            if strict:
                raise ValueError(f"cannot decode action {name} in state {state.get('name', '?')}: {exc}") from exc
            continue
    return output


def compile_fsm(fsm):
    return {'start': fsm['startState'], 'variables': fsm['variables'],
            'states': {s['name']: {'actions': actions(s), 'transitions': {
                t['fsmEvent']['name']: t['toState'] for t in s['transitions']}} for s in fsm['states']}}


def _vec(value, default):
    if not isinstance(value, dict):
        return default
    return [float(value.get(axis, fallback)) for axis, fallback in zip("xyz", default)]


def _quat(value):
    if not isinstance(value, dict):
        return [0.0, 0.0, 0.0, 1.0]
    return [float(value.get(axis, fallback)) for axis, fallback in
            zip(("x", "y", "z", "w"), (0.0, 0.0, 0.0, 1.0))]


def _rotate(q, p):
    # q * (p, 0) * conjugate(q), written without temporary quaternions.
    x, y, z, w = q
    tx = 2.0 * (y * p[2] - z * p[1])
    ty = 2.0 * (z * p[0] - x * p[2])
    tz = 2.0 * (x * p[1] - y * p[0])
    return [p[0] + w * tx + y * tz - z * ty,
            p[1] + w * ty + z * tx - x * tz,
            p[2] + w * tz + x * ty - y * tx]


def _mul_quat(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [aw*bx + ax*bw + ay*bz - az*by,
            aw*by - ax*bz + ay*bw + az*bx,
            aw*bz + ax*by - ay*bx + az*bw,
            aw*bw - ax*bx - ay*by - az*bz]


def objects(reader, transform):
    """Extract boss-relative Unity collider geometry, including its hierarchy transform.

    Hollow Knight attack colliders are commonly nested under state-specific objects.
    Recording only each Transform's local values makes the coordinates useless to
    the native hitbox builder, so descendants are accumulated into boss-root space.
    """
    output = []
    def walk(t, parent_position, parent_rotation, parent_scale, names, root=False):
        data = t.read_typetree()
        go = reader.ref(t, data['m_GameObject'])
        name = go.read().m_Name
        local_position = [0.0, 0.0, 0.0] if root else _vec(data.get('m_LocalPosition'), [0.0, 0.0, 0.0])
        local_rotation = [0.0, 0.0, 0.0, 1.0] if root else _quat(data.get('m_LocalRotation'))
        local_scale = [1.0, 1.0, 1.0] if root else _vec(data.get('m_LocalScale'), [1.0, 1.0, 1.0])
        offset = _rotate(parent_rotation, [parent_scale[i] * local_position[i] for i in range(3)])
        position = [parent_position[i] + offset[i] for i in range(3)]
        rotation = _mul_quat(parent_rotation, local_rotation)
        scale = [parent_scale[i] * local_scale[i] for i in range(3)]
        path = names + [name]
        record = {'id': go.path_id, 'transform_id': t.path_id, 'name': name,
                  'hierarchy': path, 'source_local': {'position': position,
                  'rotation': rotation, 'scale': scale}, 'transform': data, 'components': []}
        for pair in go.read().m_Component:
            component = pair.component.deref()
            kind = component.type.name
            if 'Collider2D' in kind:
                collider = component.read_typetree()
                local_offset = _vec(collider.get('m_Offset'), [0.0, 0.0])
                center_local = [local_offset[0], local_offset[1], 0.0]
                center_offset = _rotate(rotation, [scale[i] * center_local[i] for i in range(3)])
                shape = {'type': kind, 'enabled': bool(collider.get('m_Enabled', 0)),
                         'center': [position[i] + center_offset[i] for i in range(3)],
                         'rotation': rotation, 'offset': local_offset}
                if 'm_Size' in collider:
                    size = _vec(collider['m_Size'], [0.0, 0.0, 0.0])
                    shape['size'] = [abs(size[i] * scale[i]) for i in range(2)]
                if 'm_Radius' in collider:
                    shape['radius'] = abs(float(collider['m_Radius']) * max(abs(scale[0]), abs(scale[1])))
                if 'm_EdgeRadius' in collider:
                    shape['edge_radius'] = abs(float(collider['m_EdgeRadius']) * max(abs(scale[0]), abs(scale[1])))
                if 'm_Points' in collider:
                    raw_points = collider['m_Points']
                    paths = raw_points.get('m_Paths', []) if isinstance(raw_points, dict) else [raw_points]
                    transformed_paths = []
                    for path_points in paths:
                        points = []
                        for point in path_points:
                            p = _vec(point, [0.0, 0.0, 0.0])
                            p3 = _rotate(rotation, [scale[0] * (p[0] + local_offset[0]),
                                                      scale[1] * (p[1] + local_offset[1]), 0.0])
                            points.append([position[i] + p3[i] for i in range(3)])
                        transformed_paths.append(points)
                    shape['paths'] = transformed_paths
                    shape['points'] = transformed_paths[0] if transformed_paths else []
                record['components'].append({'type': kind, 'data': collider, 'source_shape': shape})
            elif kind == 'MonoBehaviour':
                kind = component.parse_monobehaviour_head().m_Script.read().m_ClassName
                if kind == 'DamageHero':
                    damage = reader.read(component)
                    record['components'].append({'type': kind, 'enabled': bool(damage.get('m_Enabled', 0)),
                        'data': damage, 'damage': int(damage.get('damageDealt', 0))})
        output.append(record)
        for child in data['m_Children']:
            walk(reader.ref(t, child), position, rotation, scale, path)
    walk(transform, [0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 1.0], [1.0, 1.0, 1.0], [], root=True)
    return output
