#pragma once
// Minecraft's Quick Charge: the native crossbow's loading clips play faster (docs/BLOCK_AND_VIKING_WEAPONS.md).
// data/weapons/mc_crossbow_*.json: weapon.id, weapon.reload_speed (1 = native: shot + loading take 1.33 s, Minecraft's plain crossbow 1.25 s)
#include <cstdint>
namespace quick_charge {
// Loading clips of class 46, one and two handed, standing / moving / crouching: 36040, 37030, 37130, 37330, 37530, 37630, 37830 (+1 = mirrored)
constexpr bool Loading(int32_t anim) {
    if (anim / 1000000 != 46) return false;
    const int32_t a = anim % 1000000 / 2 * 2;
    return a == 36040 || (a >= 37000 && a < 38000 && a % 100 == 30);
}
constexpr float Rate(int32_t anim, float speed) { return Loading(anim) ? speed : 1.f; }
static_assert(Loading(46037030) && Loading(46037131) && Loading(46036040) && !Loading(46037000) && !Loading(46037040) && !Loading(44037030));
}
