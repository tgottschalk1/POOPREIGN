"""Opt-in DS1 projectile physics/damage with reviewed native visual donors.

Never copy source effect IDs into Nightreign. Each projectile and attack gets
an independent row; chained projectiles must all be configured explicitly.
"""
import math

PHYSICS = (
    'life dist shootInterval gravityInRange gravityOutRange hormingStopRange '
    'initVellocity accelInRange accelOutRange maxVellocity minVellocity accelTime '
    'homingBeginDist hitRadius hitRadiusMax spreadTime expDelay hormingOffsetRange '
    'dmgHitRecordLifeTime externalForce numShoot homingAngle shootAngle '
    'shootAngleInterval shootAngleXInterval damageDamp spelDamageDamp fireDamageDamp '
    'thunderDamageDamp staminaDamp knockbackDamp shootAngleXZ lockShootLimitAng '
    'prevVelocityDirRate atkAttribute spAttribute Material_AttackType '
    'Material_AttackMaterial launchConditionType FollowType EmittePosType '
    'isAttackSFX isEndlessHit isPenetrateMap isHitBothTeam isUseSharedHitList '
    'isUseMultiDmyPolyIfPlace attachEffectType isHitForceMagic '
    'isIgnoreSfxIfHitWater isIgnoreMoveStateIfHitWater isHitDarkForceMagic'
).split()


def build_rows(combat, params):
    configured = params.get('projectiles', {})
    if not configured:
        return []
    dependencies = combat.get('projectile_dependencies', {})
    bullets = dependencies.get('bullets', {})
    attacks = dependencies.get('attacks', {})
    rows, used = [], set()
    scale = params.get('damage_scale', 1.0)
    for source_id, config in configured.items():
        source = bullets.get(str(source_id))
        if source is None:
            raise ValueError(f'Missing source projectile {source_id}')
        # Pure emitters (DS1 atkId_Bullet <= 0) only spawn children and get no attack row.
        damaging = source.get('atkId_Bullet', -1) > 0
        keys = ('id', 'attack_id', 'donor_bullet', 'donor_attack') if damaging else ('id', 'donor_bullet')
        for key in keys:
            if type(config.get(key)) is not int or config[key] <= 0:
                raise ValueError(f'Projectile {source_id} requires positive {key}')
        for param, key in (('Bullet', 'id'), ('AtkParam_Npc', 'attack_id'))[:2 if damaging else 1]:
            pair = (param, config[key])
            if pair in used:
                raise ValueError(f'Duplicate projectile destination {pair}')
            used.add(pair)
        # Source status/enchantment IDs belong to a different game. Refuse
        # conversion unless the boss config explicitly lists the field in
        # drop_effects (a reviewed, documented omission).
        dropped = set(config.get('drop_effects', []))
        for field in ('spEffectIDForShooter', 'autoSearchNPCThinkID',
                      'spEffectId0', 'spEffectId1', 'spEffectId2', 'spEffectId3', 'spEffectId4'):
            if source.get(field, 0) > 0 and field not in dropped:
                raise ValueError(f'Projectile {source_id} has unmapped {field}')
        attack = attacks.get(str(source.get('atkId_Bullet'))) if damaging else None
        if damaging and attack is None:
            raise ValueError(f'Missing projectile damage for {source_id}')
        settings = {field: source[field] for field in PHYSICS if field in source}
        if any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in settings.values()):
            raise ValueError(f'Nonfinite projectile physics for {source_id}')
        child = source.get('HitBulletID', -1)
        if child > 0 and str(child) not in configured:
            raise ValueError(f'Projectile {source_id} has unconfigured child {child}')
        settings.update(atkId_Bullet=config['attack_id'] if damaging else -1,
                        HitBulletID=configured[str(child)]['id'] if child > 0 else -1,
                        spEffectIDForShooter=0, autoSearchNPCThinkID=0,
                        intervalCreateBulletId=-1,
                        **{f'spEffectId{i}': 0 for i in range(5)})
        if config.get('aim'):
            # Opt-in (2026-11-16, Pinwheel), the RoR2 importer's proven recipe: a DLL-driven NPC has no engine lock
            # target, so its bullet leaves along an unset launch direction (Pinwheel's fireballs flew up-left and never
            # hit past 3 m). The bullet's own target search (the long-range RoR2 search think 69990101, in the combined
            # regulation) plus early homing turns it onto the player; single straight shots home fast and release 2 m
            # out (still dodgeable), source homing shots keep their own turn rate.
            settings.update(autoSearchNPCThinkID=69990101, lockShootLimitAng=90,
                            # Without these two the search row is never consulted when nothing is locked on, and a
                            # DLL-driven NPC never is (found on DS2/DS3 2026-10-28, build_ds3_enemy.aim_bullets; DS1
                            # 2026-12-13: owner "magic misses" on Gwyndolin, Man-Serpent Mage, Pinwheel, Guardian).
                            isEnableAutoHoming=1, nolockTargetDist=150.0)
            if source.get('homingAngle', 0) == 0 and source.get('numShoot', 1) <= 1 and not source.get('shootAngle', 0):
                # release 0.5 m out: the launch direction is arbitrary (Pinwheel's leave up-left), and a turn released
                # 2 m away let 0.4 m fireballs burst beside the player (8 m agent test: 0 hits)
                settings.update(homingAngle=360, hormingStopRange=max(source.get('hormingStopRange', 0), config.get('homing_stop', 0.5)))
            if config.get('homing'):  # explicit turn rate (Guardian bolts: source 5-15 deg/s relied on DS1's launch aim)
                settings.update(homingAngle=config['homing'], hormingStopRange=config.get('homing_stop', 0.5))
            if config.get('lob'):  # gravity lobs (Quelaag's lava spit): turn toward the target in yaw only, keep the arc
                settings['homingAngleX'] = 0
        if config.get('sfx_bullet') or config.get('sfx_hit'):
            # Visual override on an effect-less emitter donor (as RoR2 does): a player spell donor (Flame Sling) carries
            # player-only flags; its resident effects can ride a plain NPC bullet instead.
            settings.update(sfxId_Bullet=config.get('sfx_bullet', -1), sfxId_Hit=config.get('sfx_hit', -1),
                            sfxId_Flick=config.get('sfx_hit', -1), bulletSfxDeleteType_byHit=1,
                            bulletSfxDeleteType_byLifeDead=1, bulletSfxDeleteType_byForceErase=1)
        # DS1's single penetration bit covers both target kinds in Nightreign.
        settings['isPenetrateChr'] = source.get('isPenetrate', 0)
        settings['isPenetrateObj'] = source.get('isPenetrate', 0)
        rows.append({'param': 'Bullet', 'id': config['id'], 'copy_from': config['donor_bullet'], 'set': settings})
        if damaging:
            damage = {field: round(attack.get(field, 0) * scale)
                      for field in ('atkPhys', 'atkMag', 'atkFire', 'atkThun', 'atkStam')}
            damage.update(atkSuperArmor=attack.get('atkSuperArmor', 0),
                          dmgLevel=attack.get('dmgLevel', 0),
                          knockbackDist=attack.get('knockbackDist', 0), isDisableParry=1)
            rows.append({'param': 'AtkParam_Npc', 'id': config['attack_id'],
                         'copy_from': config['donor_attack'], 'set': damage})
    for behavior in combat['behaviors'].values():
        config = configured.get(str(behavior['refId'])) if behavior['refType'] == 1 else None
        if config:
            judge = behavior['behaviorJudgeId']
            rows.append({'param': 'BehaviorParam',
                         'id': 200000000 + params['behavior_variation'] * 1000 + judge,
                         'copy_from': params['donor_behavior'],
                         'set': {'variationId': params['behavior_variation'],
                                 'behaviorJudgeId': judge, 'refType': 1, 'refId': config['id']}})
    return rows
