"""Regulation rows of one gun shot: BehaviorParam_PC (refType 1) -> Bullet -> AtkParam_Pc.

Donors are a player skill's straight shot (behaviour 105000000 -> Bullet 20000000 -> AtkParam_Pc 20000000): owned by the
player, no homing, no gravity, hits enemies only (opposeTarget 1, no friendlyTarget). The native hit keeps a token share
of the damage, as for the melee weapons; the DLL deals the shot's damage."""
DONOR_BEHAVIOR, DONOR_BULLET, DONOR_ATK = 105000000, 20000000, 20000000


def shot_poise(mv):
    """poise damage in % of the weapon's own: by damage, so that a burst of small bullets does not stagger more than one heavy shot"""
    return float(max(10, round(5 * mv)))


def shot_rows(w, role, judge, atk, shot):
    """shot: {speed m/s, range m, radius m, count, spread deg, pierce}"""
    name = f"{w['name']} {role}"
    speed, reach = float(shot["speed"]), float(shot["range"])
    bullet = {"atkId_Bullet": atk, "initVellocity": speed, "maxVellocity": speed, "minVellocity": speed,
              "dist": reach, "life": round(reach / speed + 0.05, 3), "hitRadius": shot["radius"], "hitRadiusMax": shot["radius"],
              "numShoot": int(shot.get("count", 1)), "isPenetrateChr": int(bool(shot.get("pierce")))}
    if shot.get("spread"):
        bullet.update(shootAngleInterval=int(shot["spread"]), shootAngle=-int(shot["spread"] * (shot.get("count", 1) - 1) / 2))
    return [
        {"param": "BehaviorParam_PC", "id": 100000000 + w["variation"] * 1000 + judge, "copy_from": DONOR_BEHAVIOR, "name": name,
         "set": {"variationId": w["variation"], "behaviorJudgeId": judge, "refType": 1, "refId": atk, "stamina": 0}},
        {"param": "Bullet", "id": atk, "copy_from": DONOR_BULLET, "name": name, "set": bullet},
        {"param": "AtkParam_Pc", "id": atk, "copy_from": DONOR_ATK, "name": name,
         "set": {"atkPhysCorrection": int(w.get("native_correction", 10)), "atkMagCorrection": 0, "atkFireCorrection": 0,
                 "atkThunCorrection": 0, "atkDarkCorrection": 0,
                 "atkSuperArmorCorrection": shot_poise(w["motion_values"][role][0])}}]
