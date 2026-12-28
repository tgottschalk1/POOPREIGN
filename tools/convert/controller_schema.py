"""Resolve action identifiers to actual clips required by the imported controller."""
import math


def required_animations(ai):
    offset = ai.get('distance_offset_m', 0)
    if type(offset) not in (int, float) or not math.isfinite(offset) or offset < 0:
        raise ValueError('AI distance offset must be finite and nonnegative')
    for band in ai.get('bands', []):
        if any(type(weight) is not int or weight < 0 for weight in band['weights'].values()):
            raise ValueError('AI selection weights must be nonnegative integers')
    attacks = ai['attacks']
    required = {ai.get('idle', 0), ai['death'], ai['walk'], ai['run'], *ai['turn'].values()}
    required.update(ai['reposition'][key] for key in ('step_back', 'strafe_left', 'strafe_right', 'leave'))
    for key, attack in attacks.items():
        tolerance = attack.get('aim_tolerance_deg', 180)
        if type(tolerance) not in (int, float) or not math.isfinite(tolerance) or not 0 < tolerance <= 180:
            raise ValueError(f'action{key}: invalid aim tolerance')
        animation = attack.get('animation', int(key))
        if not isinstance(animation, int) or animation < 0:
            raise ValueError(f'action{key}: invalid animation')
        required.add(animation)
        followups = [attack['combo']] if attack.get('combo', -1) >= 0 else []
        followups.extend(clip for branch in attack.get('combo_branches', []) for clip in branch['clips'])
        if any(str(action) not in attacks for action in followups):
            raise ValueError(f'action{key}: combo has no attack definition')
    if 'leap' in ai and str(ai['leap']['id']) not in attacks:
        raise ValueError('leap has no attack definition')
    return required


def native_reactions(ai):
    """Native states need converted clips, not forced-animation request slots."""
    return set(ai.get('reactions', [])) | set(ai.get('critical_reactions', []))
