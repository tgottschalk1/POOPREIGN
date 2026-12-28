#pragma once
#include <algorithm>
#include <cmath>
#include <vector>

namespace nbl::lab::hollow_knight {
struct MotionSegment {
    float start=0, duration=0, vx=0, vy=0, gravity=0, y=0, x=0;
    float aimGain=0;
};
struct MotionPoint { float x=0,y=0; };
struct Flight {
    float speed=0,angle=0,ax=0,ay=0,angularSpeed=0,vy=0;
    bool explicitVy=false;
};
inline MotionPoint SampleFlight(const Flight& f,float time) {
    float x=0,y=0;
    if(std::abs(f.angularSpeed)>.00001f) {
        x=f.speed*(std::sin(f.angle+f.angularSpeed*time)-std::sin(f.angle))/f.angularSpeed;
        y=f.speed*(std::cos(f.angle)-std::cos(f.angle+f.angularSpeed*time))/f.angularSpeed;
    } else {
        x=f.speed*std::cos(f.angle)*time;
        y=(f.explicitVy?f.vy:f.speed*std::sin(f.angle))*time;
    }
    return {x+.5f*f.ax*time*time,y+.5f*f.ay*time*time};
}
inline void ChaseStep(MotionPoint& p,MotionPoint& velocity,MotionPoint target,float acceleration,float maxSpeed,float dt,float sourceScale=.45f) {
    const float dx=target.x-p.x,dy=target.y-p.y;
    const float distance=std::max(sourceScale,std::hypot(dx,dy));
    const float speed=std::hypot(velocity.x,velocity.y);
    if(speed>maxSpeed){velocity.x*=maxSpeed/speed;velocity.y*=maxSpeed/speed;}
    velocity.x+=dx/distance*acceleration*dt;velocity.y+=dy/distance*acceleration*dt;
    p.x+=velocity.x*dt;p.y+=velocity.y*dt;
}
// All values are metres/seconds. Source Unity gravity and state velocities
// are converted once by the compiler, not separately by sprites and hitboxes.
inline MotionPoint SampleMotion(const std::vector<MotionSegment>& segments,float time,float targetDelta=0) {
    MotionPoint p;
    float aimedX=0;
    for(const auto& s:segments) {
        if(time<s.start)break;
        const float t=std::clamp(time-s.start,0.f,s.duration);
        p.x=s.x+aimedX+(s.vx+s.aimGain*targetDelta)*t;
        p.y=std::max(0.f,s.y+s.vy*t-.5f*s.gravity*t*t);
        if(time<s.start+s.duration)break;
        aimedX+=s.aimGain*targetDelta*s.duration;
    }
    return p;
}
// Sprite local +X points right. Reflect in local space BEFORE rotating;
// reflecting the rotated quad reverses the vertical direction of left shots.
inline MotionPoint ProjectileVertex(float x,float y,int flip,float angle) {
    x*=flip;
    return {x*std::cos(angle)-y*std::sin(angle),x*std::sin(angle)+y*std::cos(angle)};
}
}
