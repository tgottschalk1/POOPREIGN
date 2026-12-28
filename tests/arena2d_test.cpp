#include "lab/arena2d_math.hpp"
#include "lab/hk_run_state.hpp"
#include "lab/hk_choice_math.hpp"
#include "lab/hk_fidelity_math.hpp"
#include <iostream>
#include <numbers>

int main() {
    using namespace nbl;
    int failures = 0;
    auto near = [&](float a, float b) { if (std::abs(a-b) > 0.0001f) ++failures; };
    {
        lab::arena2d::Plane sky{{-18,372,43},{1,0,0},10};
        sky.support = 372;
        sky.ceiling = 390;
        const auto crossing = sky.ConstrainDelta({-18,372.2f,43},{4,-5,0});
        near(crossing.y, 372.f - 372.2f);
        near(crossing.x,4);
        near(sky.AdaptVelocity({-18,372,43},{0,-80,0},0,false,.016f).y,0);
        near(sky.ConstrainDelta({-18,372,43},{0,3,0}).y,3);
        sky.support = 367;
        near(sky.ConstrainDelta({-18,372,43},{0,-8,0}).y,-5);
    }
    // Owner trace: rebase occurs inside the physics update, before the task or
    // scenery observes it. Stale anchors generated ~659/677 m/s corrections.
    const auto rebase=lab::arena2d::PhysicsShift({32.106f,509.31f,27.889f},{.259f,509.31f,3.889f});
    if(!rebase)++failures;
    else {
        near(rebase->x,-32);near(rebase->z,-24);
        lab::arena2d::Plane rebased{{31.7f+rebase->x,509.31f,27.889f+rebase->z},{1,0,0},8.08906f};
        const auto velocity=rebased.AdaptVelocity({.259f,509.31f,3.889f},{4,-.347f,0},1,false,.035425f);
        near(velocity.x,4);near(velocity.z,0);near(velocity.y,-.347f);
        // Return location receives the same translation without changing Y.
        near(31.7f+rebase->x,-.3f);near(26.889f+rebase->z,2.889f);
    }
    if(lab::arena2d::PhysicsShift({0,509,0},{8,9,0}))++failures;
    if(lab::arena2d::PhysicsShift({0,509,0},{2,509,0}))++failures;
    // Translation, airborne motion, both walls and existing depth drift.
    lab::arena2d::Plane p{{10,20,30},{1,0,0},11};
    auto d = p.ConstrainDelta({10,24,30},{3,-2,9});
    near(d.x,3); near(d.y,-2); near(d.z,0);
    d = p.ConstrainDelta({20,20,30},{5,1,0}); near(d.x,1); near(d.y,1);
    d = p.ConstrainDelta({0,20,30},{-5,0,0}); near(d.x,-1);
    d = p.ConstrainDelta({10,20,30.2f},{0,0,0}); near(d.z,-.2f);
    near(p.FacingYaw(1),-std::numbers::pi_v<float>/2);
    near(p.FacingYaw(-1),std::numbers::pi_v<float>/2);
    d = p.AdaptDelta({10,20,30},{0,2,3},-1,false);
    near(d.x,-3); near(d.y,2); near(d.z,0);
    d = p.AdaptDelta({10,20,30},{3,-2,4},0,true);
    near(d.x,0); near(d.y,-2); near(d.z,0);
    d = p.AdaptDelta({10,20,30},{-2,0,0},0,false);
    near(d.x,-2);  // no-input native backstep/root motion remains backward
    const auto edge=p.ClampPosition({30,24,34},.5f,1.5f);
    near(p.Along(edge),10.5f);near(p.Depth(edge),1.5f);near(edge.y,24);
    const auto leftEdge=p.ClampPosition({-30,19,-34},.5f,1.5f);
    near(p.Along(leftEdge),-10.5f);near(p.Depth(leftEdge),-1.5f);near(leftEdge.y,19);
    // A direction change updates facing, and a stationary attack retains the last direction.
    for (int facing : {-1,1}) for (float move : {-1.f,1.f}) {
        const int next = lab::arena2d::FacingForMovement(facing, move);
        near(float(next), move);
        near(float(lab::arena2d::FacingForMovement(next, 0.f)), move);
        d=p.AdaptDelta({10,20,30},{0,0,2},move,false);
        near(d.x,2*move); near(d.z,0);
    }
    // The owner's first entry shifted by eight metres, below the old 10 m
    // load threshold. Preserve the entry anchor through every native grid size.
    for(float shift : {-64.f,-32.f,-8.f,8.f,32.f,64.f}) {
        const auto found=lab::arena2d::StreamShift({31.7f,509.31f,26.8f},{31.2f+shift,509.31f,26.8f},
            {31.7f,509.31f,32.8f},{31.7f+shift,509.31f,32.8f});
        if(!found) ++failures; else near(found->x,shift);
    }
    if(lab::arena2d::StreamShift({0,509,0},{8,509,0},{0,509,6},{0,509,6})) ++failures;
    // Executor movement must not translate arena anchors, even on an 8m grid.
    if(lab::arena2d::StreamShift({0,509,0},{16,509,0},{0,509,6},{0,509,6})) ++failures;
    auto transformed=p;
    transformed.ceiling=28;
    d=transformed.ConstrainDelta({10,27,30},{30,20,30});
    near(d.x,11);near(d.y,1);near(d.z,0);
    auto ult=transformed.AdaptVelocity({10,27,30},{1800,1200,1800},0,false,1.f/60);
    near(ult.x/60,11);near(ult.y/60,1);near(ult.z,0);
    if(lab::arena2d::StreamShift({0,509,0},{8,9,0},{0,509,6},{8,509,6})) ++failures;
    // The normal Havok path consumes velocity. Bounds/depth corrections must
    // use the frame time instead of slowing exponentially toward the plane.
    for (float dt : {1.f/30,1.f/60,1.f/120}) {
        // Native solver -> Havok queue carries VELOCITY at both stages.
        // Test left and right, including stopping against either boundary.
        for(float sign : {-1.f,1.f}) {
            const game::Vec3 at{10+sign*10.99f,23,30};
            const auto solved=p.AdaptVelocity(at,{5,4,7},sign,false,dt);
            const auto queued=p.AdaptVelocity(at,solved,sign,false,dt);
            near(queued.x,solved.x); near(queued.y,4);
            near(at.x+queued.x*dt,10+sign*11);
            const auto free=p.AdaptVelocity({10,23,30},{sign*5,4,0},sign,false,dt);
            near(free.x,sign*5); near(free.y,4);
        }
        auto v=p.AdaptVelocity({20.99f,23,30.2f},{5,4,7},1,false,dt);
        near(20.99f+v.x*dt,21); near(30.2f+v.z*dt,30); near(v.y,4);
        v=p.AdaptVelocity({10,23,30},{5,-2,7},0,true,dt);
        near(v.x,0); near(v.z,0); near(v.y,-2);
    }
    // A rotated arena must constrain the world-space displacement identically.
    p.right = {0.6f,0,0.8f};
    const game::Vec3 pos{12.8f,25,33.4f};
    d = p.ConstrainDelta(pos,{4,3,-2});
    const game::Vec3 end{pos.x+d.x,pos.y+d.y,pos.z+d.z};
    near(p.Depth(end),0); near(end.y,28); near(p.Along(end),5.2f);
    if (failures) { std::cerr << failures << " plane checks failed\n"; return 1; }
    std::cout << "2D plane: airborne motion, boundaries, depth correction and rotated axes passed\n";
    using nbl::lab::hollow_knight::HornetUsesChoiceB;
    constexpr float leftThrow=-2.1555f,rightThrow=1.287f;
    if(HornetUsesChoiceB(2.0f,-1.0f,leftThrow,rightThrow) ||
       !HornetUsesChoiceB(2.0f,1.0f,leftThrow,rightThrow) ||
       HornetUsesChoiceB(-3.0f,1.0f,leftThrow,rightThrow) ||
       !HornetUsesChoiceB(-3.0f,-1.0f,leftThrow,rightThrow) ||
       !HornetUsesChoiceB(0.0f,1.0f,leftThrow,rightThrow)) {
        std::cerr << "Hornet source Can Throw? branch mapping failed\n";
        return 1;
    }
    std::cout << "Hornet source Can Throw? thresholds and alternate event table passed\n";
    using nbl::lab::hollow_knight::WatcherUsesDoubleBranch;
    if(WatcherUsesDoubleBranch(0,1) || WatcherUsesDoubleBranch(1,1) ||
       WatcherUsesDoubleBranch(2,1) || !WatcherUsesDoubleBranch(3,1) ||
       !WatcherUsesDoubleBranch(6,1)) {
        std::cerr << "Watcher Knights source Double count gate failed\n";
        return 1;
    }
    std::cout << "Watcher Knights source multi-actor threshold passed\n";
    // Extracted PV downstab: vy61, gravity3*60, followed by an apex hold
    // and a scripted -85 descent. The old 1.395m decorative arc fails this.
    using namespace nbl::lab::hollow_knight;
    constexpr float scale=.45f,apexTime=61.f/180,peak=61.f*61/(2*180)*scale;
    const float descent=peak/(85*scale);
    const std::vector<MotionSegment> pv={{0,apexTime,0,61*scale,180*scale,0,0,3},
        {apexTime,.2f,0,0,0,peak},{apexTime+.2f,descent,10*scale,-85*scale,0,peak}};
    near(SampleMotion(pv,apexTime).y,4.65125f);
    near(SampleMotion(pv,apexTime+.1f).y,peak);
    near(SampleMotion(pv,apexTime+.2f+descent).y,0);
    near(SampleMotion(pv,apexTime,2).x,2*3*apexTime);
    // Sampling the same clock at any rendering cadence gives the same path.
    for(float hz:{30.f,60.f,120.f})for(int i=0;i<30;i++) {
        const float t=i/hz;
        if(t<apexTime)near(SampleMotion(pv,t).y,61*scale*t-.5f*180*scale*t*t);
    }
    // Mantis boomerang turns at 33/24 seconds and returns after 2*33/24.
    Flight mantis{33*scale,0,-24*scale};mantis.explicitVy=true;mantis.vy=1.1f*scale;
    near(SampleFlight(mantis,2*33.f/24).x,0);
    near(SampleFlight(mantis,33.f/24).x,33.f*33/48*scale);
    Flight radial{25*scale,0,0,0,-std::numbers::pi_v<float>/6};
    const auto turned=SampleFlight(radial,1);
    if(turned.x<=0 || turned.y>=0)++failures;
    // The +Y source dart must point along its velocity, for both facings.
    for(float angle:{-1.2f,0.f,.7f,1.8f})for(int flip:{-1,1}) {
        const float worldAngle=flip>0?angle:std::numbers::pi_v<float>-angle;
        const auto tip=ProjectileVertex(0,1,1,worldAngle-std::numbers::pi_v<float>/2);
        near(tip.x,flip*std::cos(angle));near(tip.y,std::sin(angle));
    }
    {   // hk_run: the hand-over between a night / evergaol fight and its 2D fight
        using namespace lab::hk_run;
        const auto expect=[&](bool ok,const char* what){if(!ok){++failures;std::cerr<<"hk_run: "<<what<<"\n";}};
        const float dt=1/30.f;
        const auto run=[&](Machine& m,Input in,float seconds) {   // the first action within that time
            for(float t=0;t<seconds;t+=dt)if(const Act a=m.Step(in,dt);a!=Act::None)return a;
            return Act::None;
        };
        Input in;in.ready=in.alive=in.near=true;
        Machine m;
        expect(run(m,in,2)==Act::Up,"goes up");in.landed=true;
        expect(run(m,in,1)==Act::Enter,"enters on the deck");in.landed=false;in.busy=true;
        expect(run(m,in,3)==Act::None && m.state==State::Loading,"waits for the scenery");in.active=in.running=true;
        expect(run(m,in,60)==Act::None && m.state==State::Fighting,"keeps fighting");
        in.running=false;m.Step(in,dt);in.running=true;
        expect(run(m,in,5)==Act::None && m.state==State::Fighting,"survives a broken frame");in.ended=true;
        expect(run(m,in,5)==Act::Release && m.state==State::Settling,"victory leads down");in.active=in.busy=in.running=in.ended=false;
        expect(run(m,in,3)==Act::Kill,"host ends");
        expect(run(m,in,8)==Act::Kill,"asks again while the host lives");in.ready=false;
        expect(run(m,in,3)==Act::None && m.state==State::Idle && m.failures==0,"back to rest");
        // no floor: two tries, then the run goes on
        m={};in={};in.ready=in.alive=in.near=true;
        for(int i=0;i<2;i++) {
            expect(run(m,in,8)==Act::Up,"tries the deck");in.missed=true;
            expect(run(m,in,1)==Act::Ground,"missed deck returns");in.missed=false;
        }
        expect(run(m,in,8)==Act::Kill && m.state==State::Ending,"missing floor cannot block a run");
        // the 2D arena refuses or breaks: same way out
        m={};
        for(int i=0;i<2;i++) {
            in.landed=true;expect(run(m,in,8)==Act::Up && run(m,in,1)==Act::Enter,"up");in.landed=false;
            expect(run(m,in,1)==Act::Release,"refused arena returns");
        }
        expect(run(m,in,8)==Act::Kill,"refused arena cannot block a run");
        // the player dies up there, stands up again and gets the same fight back
        m={};in.landed=true;run(m,in,8);run(m,in,1);in.landed=false;in.busy=in.active=in.running=true;run(m,in,20);
        in.alive=false;expect(run(m,in,1)==Act::Release && m.state==State::Down,"death leaves 2D");in.busy=in.active=in.running=false;
        expect(run(m,in,120)==Act::None && m.state==State::Down,"waits for the revival");in.alive=true;
        expect(run(m,in,4)==Act::Ground,"stands up on the ground");
        expect(run(m,in,9)==Act::Up && m.failures==0,"fight restarts");
        // leaving by hand restarts it too and never counts as a missing floor
        for(int i=0;i<3;i++) {
            in.landed=true;run(m,in,8);in.landed=false;in.busy=in.active=in.running=true;run(m,in,20);
            expect(m.state==State::Fighting,"in the fight");in.busy=in.active=in.running=false;
            expect(run(m,in,1)==Act::Ground && run(m,in,9)==Act::Up,"left by hand");
        }
        // unloaded map in the middle of a fight; several players
        in.landed=true;run(m,in,1);in.busy=in.active=in.running=true;run(m,in,9);in.ready=false;
        expect(run(m,in,3)==Act::Release && m.state==State::Idle,"unloaded map releases the player");
        m={};in={};in.ready=in.alive=in.near=in.multi=true;
        expect(run(m,in,300)==Act::None && m.state==State::Idle,"never in multiplayer");
        Landing l;l.Start(500);float y=502.5f;
        for(float v=0;y>500.6f;y+=v*dt){v-=9.8f*dt;l.Feed(y,dt);}
        expect(!l.landed && !l.missed,"still falling");y=500.6f;for(int i=0;i<12;i++)l.Feed(y,dt);
        expect(l.landed && l.last==500.6f,"measures the deck");
        l.Start(500);for(y=502.5f;y>490;y-=.5f)l.Feed(y,dt);expect(l.missed && !l.landed,"no deck");
        expect(GuardHp(900,1000,850,1000)==900 && !GuardHp(900,1000,950,1000) && !GuardHp(900,1000,0,1000) && !GuardHp(900,1000,800,900) && !GuardHp(0,0,800,1000),"health guard");
        expect(HostHp(0,6000)==60 && HostHp(1,6000)==6000 && HostHp(.5f,6000)==3000 && HostHp(0,20)==1,"host health");
        for(float yaw:{0.f,.6f,-2.1f,3.1f}) {   // the deck's plane is the map piece's own +X, for any rotation
            const lab::arena2d::Plane plane{{},{std::cos(-yaw),0,std::sin(-yaw)}};
            const auto along=ToWorld({},yaw,{5,0,0}),deep=ToWorld({},yaw,{0,0,3});
            near(plane.Along(along),5);near(plane.Depth(along),0);near(plane.Depth(deep),3);near(plane.Along(deep),0);
        }
    }
    // Full viewport, including shake, fits the source visual rectangle.
    for(float aspect:{4.f/3,16.f/9,21.f/9,32.f/9})for(float x:{-100.f,0.f,100.f})for(float y:{-100.f,0.f,100.f}) {
        const auto v=lab::arena2d::FitViewport(x+.1f,y-.1f,.418879f,20.84f,aspect,-7.875f,-1.35f,7.875f,7.5f);
        if(v.x-v.halfWidth<-7.8751f || v.x+v.halfWidth>7.8751f || v.y-v.halfHeight<-1.3501f || v.y+v.halfHeight>7.5001f)++failures;
    }
    if(failures){std::cerr<<failures<<" fidelity math checks failed\n";return 1;}
    std::cout<<"Source trajectories, returning/curving projectiles, mirrored dart orientation and viewport bounds passed\n";
}
