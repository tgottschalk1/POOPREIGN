#pragma once
#include <algorithm>
#include <cmath>
#include <optional>
#include <limits>
#include "game/chr.hpp"

namespace nbl::lab::arena2d {
inline int FacingForMovement(int previous, float horizontal) {
    return horizontal == 0.f ? previous : (horizontal > 0.f ? 1 : -1);
}

struct Viewport { float x=0,y=0,fov=0,halfWidth=0,halfHeight=0; };
// Perspective extents at the gameplay plane. The baked scenery is expanded
// to the same projection at its own depth by build_arena.py.
inline Viewport FitViewport(float x,float y,float fov,float distance,float aspect,
                            float left,float bottom,float right,float top) {
    aspect=std::clamp(aspect,.5f,4.f);
    float hh=distance*std::tan(fov*.5f);
    hh=std::min({hh,(right-left)/(2*aspect),(top-bottom)*.5f});
    hh=std::max(.001f,hh);
    const float hw=hh*aspect;
    // Rounding at an exactly fitted viewport must not invert clamp's bounds.
    return {std::clamp(x,std::min(left+hw,(left+right)*.5f),std::max(right-hw,(left+right)*.5f)),
            std::clamp(y,std::min(bottom+hh,(bottom+top)*.5f),std::max(top-hh,(bottom+top)*.5f)),
            2*std::atan(hh/distance),hw,hh};
}
// Observe native coordinate rebases before applying a movement constraint.
// The engine may already have translated the player while NPCs await their update.
inline std::optional<game::Vec3> PhysicsShift(const game::Vec3& previous,const game::Vec3& current) {
    const game::Vec3 shift{std::round((current.x-previous.x)/8)*8,0,std::round((current.z-previous.z)/8)*8};
    if(std::abs(current.y-previous.y)>1 || std::hypot(shift.x,shift.z)<4 || std::hypot(shift.x,shift.z)>256 ||
       std::hypot(current.x-previous.x-shift.x,current.z-previous.z-shift.z)>.75f)return {};
    return shift;
}
inline std::optional<game::Vec3> StreamShift(const game::Vec3& previous, const game::Vec3& current,
    const game::Vec3& previousHost, const game::Vec3& currentHost) {
    const game::Vec3 shift{std::round((currentHost.x-previousHost.x)/8)*8,0,std::round((currentHost.z-previousHost.z)/8)*8};
    if (std::abs(current.y-previous.y)>1 || std::abs(currentHost.y-previousHost.y)>1 ||
        std::hypot(shift.x,shift.z)<4 || std::hypot(shift.x,shift.z)>256 ||
        std::hypot(current.x-previous.x-shift.x,current.z-previous.z-shift.z)>2 ||
        std::hypot(currentHost.x-previousHost.x-shift.x,currentHost.z-previousHost.z-shift.z)>.5f) return {};
    return shift;
}
struct Plane {
    game::Vec3 origin;
    // Unit horizontal screen-right vector. Normal = (-right.z, 0, right.x).
    game::Vec3 right{1, 0, 0};
    float halfWidth = 12;
    float ceiling = std::numeric_limits<float>::infinity();
    // Portable rooms publish terrain from the source scene on the game thread.
    // Physics callbacks only see this value, never a mutable scene.
    float support = -std::numeric_limits<float>::infinity();
    float Along(const game::Vec3& p) const { return (p.x-origin.x)*right.x + (p.z-origin.z)*right.z; }
    float Depth(const game::Vec3& p) const { return -(p.x-origin.x)*right.z + (p.z-origin.z)*right.x; }
    game::Vec3 ConstrainDelta(const game::Vec3& p, const game::Vec3& d) const {
        const float x = Along(p);
        const float dx = std::clamp(x + d.x*right.x + d.z*right.z, -halfWidth, halfWidth) - x;
        // Correct drift through the native movement solver, never by a per-frame teleport.
        const float depth = Depth(p);
        return {dx*right.x + depth*right.z, std::max(support-p.y, std::min(d.y,ceiling-p.y)), dx*right.z - depth*right.x};
    }
    game::Vec3 ClampPosition(const game::Vec3& p, float inset, float maxDepth) const {
        const float along=std::clamp(Along(p),-std::max(0.f,halfWidth-inset),std::max(0.f,halfWidth-inset));
        const float depth=std::clamp(Depth(p),-maxDepth,maxDepth);
        return {origin.x+along*right.x-depth*right.z,p.y,origin.z+along*right.z+depth*right.x};
    }
    float FacingYaw(int facing) const { return std::atan2(-right.x*facing, -right.z*facing); }
    game::Vec3 AdaptDelta(const game::Vec3& p, game::Vec3 d, float horizontal, bool depthOnly) const {
        if (horizontal != 0 || depthOnly) {
            const float distance = std::hypot(d.x,d.z);
            d.x = right.x*distance*horizontal;
            d.z = right.z*distance*horizontal;
        }
        return ConstrainDelta(p,d);
    }
    game::Vec3 AdaptVelocity(const game::Vec3& p, game::Vec3 velocity, float horizontal, bool depthOnly, float dt) const {
        const auto d=AdaptDelta(p,{velocity.x*dt,velocity.y*dt,velocity.z*dt},horizontal,depthOnly);
        return {d.x/dt,d.y/dt,d.z/dt};
    }
};
}  // namespace nbl::lab::arena2d
