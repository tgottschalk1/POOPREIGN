#include "lab/arena2d.hpp"
#include "platform/input_block.hpp"
#include "lab/gunner_zoom.hpp"
#include "lab/arena2d_math.hpp"
#include "lab/hollow_knight.hpp"
#include "lab/terraria.hpp"
#include "lab/hk_run.hpp"

#include <thread>
#include <windows.h>
#include <Xinput.h>
#include <MinHook.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <chrono>
#include <atomic>
#include <filesystem>
#include <fstream>
#include <format>
#include <mutex>
#include <numbers>
#include <unordered_map>
#include <vector>
#include <nlohmann/json.hpp>
#include "game/chars.hpp"
#include "game/camera.hpp"
#include "game/layout.hpp"
#include "game/memory.hpp"
#include "game/spawner.hpp"
#include "platform/d3d12_overlay.hpp"
#include "platform/log.hpp"
#include "platform/arena_pad_shared.hpp"

namespace nbl::lab::arena2d {
extern "C" void Arena2DCommitHook();
extern "C" { void* Arena2DCommitOriginal = nullptr; }
namespace {
namespace fs = std::filesystem;
using game::Vec3;
struct Config {
    std::string model,bossKey;
    bool terraria = false;  // backend: the Terraria worker instead of the Hollow Knight runtime
    int npc = 0, think = 0, left = 'A', right = 'D', forward = 'W', back = 'S';
    float width = 11, angle = 0, offset = 1, spawnX = -6;
    float entryHeight = .05f;
    float floorHeight = 509.31f;
    float pitFloorHeight = 509.31f;
    float returnFloorHeight = 9.31f;
    float sourceScale = .45f;
    float visualScale = .45f;
    float streamSettleSeconds = 0.0f;
    // Upward player velocity multiplier (Hollow Knight platform courses need a
    // Knight-height jump; 1 = native Nightreign jump).
    float jumpScale = 1;
    std::optional<float> nativeCenterX;
    std::optional<float> nativeCenterZ;
    float fov = 0.418879f, distance = 45.65f, height = 5.95f, followLimit = 0, verticalFollowLimit = 0;
    bool follow = false, followVertical = false;
    std::array<float,4> visualBounds{-12,-2,12,12};
};
struct Live {
    bool active = false;
    bool held = false;  // no slab under the arena (Terraria, or started by hand): the constraint itself is the ground
    bool portable = false;
    game::Tracked player;
    uintptr_t physics = 0, sceneryPhysics = 0;
    Plane plane;
    int facing = 1;
    float inputHorizontal = 0;
    bool depthOnly = false;
    float dt = 1.f/60;
    Config config;
    Vec3 cameraAt;
    Vec3 sceneryAt;
    Vec3 observedAt,shiftTotal;
    bool observed=false;
};
std::mutex liveMutex;
Live live;
std::wstring root;
game::Tracked player, scenery;
game::Spawner spawner;
Vec3 returnAt, lastAt;
Vec3 consumedShift;
float returnYaw = 0;
bool waiting = false, menu = false;
bool sceneryReady = false;
ULONGLONG activateAt = 0;
std::string status = "Choose a fight to enter the sky arena above your current location.";
std::atomic<bool> enabled{false};
bool installed = false;
using PadStateFn = DWORD (WINAPI*)(DWORD,XINPUT_STATE*);
PadStateFn padOriginal = nullptr;
std::mutex padMutex;
struct PadSample { XINPUT_STATE state{}; ULONGLONG time=0; DWORD result=ERROR_DEVICE_NOT_CONNECTED; };
std::array<PadSample,XUSER_MAX_COUNT> padSamples;
HANDLE padMapping=nullptr,padLock=nullptr;
platform::ArenaPads* externalPads=nullptr;
bool StartPadReader() {
    if(externalPads && padLock)return true;
    // Reader is launched by launch_bosslab.bat before Steam injects into the game.
    // Starting it from here inherited Steam hooks even with a clean environment.
    const auto name=platform::ArenaPadName(GetCurrentProcessId());
    padMapping=OpenFileMappingW(FILE_MAP_READ,FALSE,name.c_str());
    padLock=OpenMutexW(SYNCHRONIZE|MUTEX_MODIFY_STATE,FALSE,(name+L"_lock").c_str());
    externalPads=padMapping ? static_cast<platform::ArenaPads*>(MapViewOfFile(padMapping,FILE_MAP_READ,0,0,sizeof(platform::ArenaPads))) : nullptr;
    if(externalPads && padLock) {
        platform::log::Info("arena2d: connected launcher-owned Xbox reader");return true;
    }
    if(externalPads){UnmapViewOfFile(externalPads);externalPads=nullptr;}
    if(padMapping){CloseHandle(padMapping);padMapping=nullptr;}
    if(padLock){CloseHandle(padLock);padLock=nullptr;}
    return false;
}
std::atomic<uint16_t> padInject{0};
std::atomic<ULONGLONG> padInjectUntil{0};
std::atomic<bool> padInjectForce{false};
std::atomic<unsigned> padCalls{0};
std::atomic<bool> padPretend{false};  // lab: a connected pad with nothing pressed, for tests without one
DWORD WINAPI CapturePad(DWORD slot,XINPUT_STATE* state) {
    DWORD result=padOriginal(slot,state);
    if(slot==0) ++padCalls;
    if(state && slot==0 && result!=ERROR_SUCCESS && padPretend.load()) { *state=XINPUT_STATE{}; result=ERROR_SUCCESS; }
    if(slot<XUSER_MAX_COUNT && state) {
        std::lock_guard lock(padMutex);
        padSamples[slot]={result==ERROR_SUCCESS ? *state : XINPUT_STATE{},GetTickCount64(),result};
    }
    if(state && result==ERROR_SUCCESS && platform::input_block::On()) {  // our menu is open: the game sees a pad at rest
        state->Gamepad=XINPUT_GAMEPAD{};state->dwPacketNumber=DWORD(GetTickCount64());
        return result;
    }
    if(state && result==ERROR_SUCCESS && platform::input_block::HoldingInteract()) state->Gamepad.wButtons&=WORD(~0x8000);
    // buttons pressed on the game's behalf (InjectPad): only on a connected pad, after the sample is recorded
    if(state && GetTickCount64()<padInjectUntil.load() && (result==ERROR_SUCCESS || (padInjectForce.load() && slot==0))) {
        if(result!=ERROR_SUCCESS) *state=XINPUT_STATE{};  // test only: a pad that is not there
        state->Gamepad.wButtons|=padInject.load();
        state->dwPacketNumber=DWORD(GetTickCount64());
        return ERROR_SUCCESS;
    }
    return result;
}
DWORD ReadGamePad(DWORD slot,XINPUT_STATE* state) {
    if(externalPads && padLock) {
        const DWORD locked=WaitForSingleObject(padLock,0);
        if(locked==WAIT_OBJECT_0 || locked==WAIT_ABANDONED) {
            const auto sample=*externalPads;ReleaseMutex(padLock);
            if(sample.timestamp && GetTickCount64()-sample.timestamp<250 && sample.results[slot]==ERROR_SUCCESS) {
                *state=sample.states[slot];return ERROR_SUCCESS;
            }
        }
    }
    // Observe the state actually returned to the game, rather than making a
    // second call through Steam's input wrapper from a different task/caller.
    PadSample sample;
    { std::lock_guard lock(padMutex); sample=padSamples[slot]; }
    if(sample.time && GetTickCount64()-sample.time<250 && sample.result==ERROR_SUCCESS) {
        *state=sample.state;
        const auto& p=state->Gamepad;
        if(p.wButtons || p.bLeftTrigger || p.bRightTrigger ||
           std::abs(int(p.sThumbLX))>XINPUT_GAMEPAD_LEFT_THUMB_DEADZONE ||
           std::abs(int(p.sThumbLY))>XINPUT_GAMEPAD_LEFT_THUMB_DEADZONE ||
           std::abs(int(p.sThumbRX))>XINPUT_GAMEPAD_RIGHT_THUMB_DEADZONE) return ERROR_SUCCESS;
    }
    // A menu/focus wrapper can supply neutral states. Poll a separate XInput
    // module as fallback; never change the game's XInputEnable setting.
    static const PadStateFn fallback=[] {
        const HMODULE module=LoadLibraryW(L"xinput1_3.dll");
        return module ? reinterpret_cast<PadStateFn>(GetProcAddress(module,"XInputGetState")) : &XInputGetState;
    }();
    XINPUT_STATE direct{};
    const DWORD result=fallback ? fallback(slot,&direct) : ERROR_DEVICE_NOT_CONNECTED;
    if(result==ERROR_SUCCESS) { *state=direct; return result; }
    if(sample.time && GetTickCount64()-sample.time<250) { *state=sample.state; return sample.result; }
    return result;
}
std::atomic<unsigned> solveCount{0}, applyCount{0}, commitCount{0}, rotateCount{0};
std::atomic<unsigned> proxyCount{0};
std::atomic<float> fallSpeed{0};
float unsupportedTime = 0;
// Ground flags of the physics module (ELDEN RING's standing_on_solid_ground / touching_solid_ground, right before the proxy
// pointers at +0x98). Used only when both read 1 on real ground at the moment of entry. Terraria floors without a deck.
constexpr uintptr_t kGroundFlags = 0x92;
std::atomic<bool> groundFlagsKnown{false}, heldOnFloor{false};
std::atomic<int> groundFlagsLost{0};  // times the engine had cleared them again
std::atomic<float> queuedFall{0};
unsigned diagnosticFrames = 0;
// Havok space re-centres in multiples of 8 m (entering the sky, returning, streaming).
// Arenas with a fixed native centre (Radiance's map-baked platform course) give that
// centre in the frame of the Sparring Grounds warp arrival, which always lands at the
// same live position; every later re-centre is accumulated here. Empty = no arrival
// seen since the DLL loaded, so the frame is unknown.
constexpr Vec3 kWarpArrival{31.70f, 9.311f, 26.80f};
std::optional<Vec3> frameShift;
Vec3 trackLast;
bool trackHave = false;
int ownTeleportFrames = 0;
void TrackFrame(const Vec3& at) {
    if (!Active() && trackHave && ownTeleportFrames <= 0 && (std::hypot(at.x-trackLast.x, at.z-trackLast.z) > 3.5f || std::abs(at.y-trackLast.y) > 3)) {
        if (const auto shift = PhysicsShift(trackLast, at)) {
            if (frameShift) { frameShift->x += shift->x; frameShift->z += shift->z; }
            platform::log::Info("arena2d: havok re-centre ({:.0f},{:.0f}); warp-frame shift {}", shift->x, shift->z,
                frameShift ? std::format("({:.0f},{:.0f})", frameShift->x, frameShift->z) : std::string("unknown"));
        } else if (std::hypot(at.x-kWarpArrival.x, at.z-kWarpArrival.z) < .5f && std::abs(at.y-kWarpArrival.y) < .5f) {
            frameShift = Vec3{};
            platform::log::Info("arena2d: Sparring Grounds warp arrival: fixed-centre arenas use this frame");
        }
    }
    ownTeleportFrames = std::max(0, ownTeleportFrames - 1);
    trackLast = at;
    trackHave = true;
}
// Jump apex measurement (height gained from take-off) and clamp report pacing.
float riseFrom = 0, lastY = 0, lastClampReport = 0;
bool rising = false;

// ABI and call site checked against the owner's NR 1.3.3 executable:
// 0x47025B calls 0x46AC70 with (physics, result, displacement, context, 0x7F, scratch).
// Its result+0x10 displacement is consumed at 0x470264. This is the collision
// solver, BEFORE the engine commits movement and synchronizes its Havok proxy.
using SolveFn = uintptr_t (*)(uintptr_t, uintptr_t, const float*, uintptr_t, uintptr_t, uintptr_t);
using ApplyFn = uintptr_t (*)(uintptr_t);
using RotateFn = uintptr_t (*)(uintptr_t, uintptr_t, uintptr_t);
using SetRotationFn = uintptr_t (*)(uintptr_t, const float*);
using ComposeFn = void (*)(uintptr_t, float, uintptr_t, uintptr_t);
using ProxyMotionFn = uintptr_t (*)(uintptr_t, const float*);
ProxyMotionFn proxyMotionOriginal = nullptr;
SolveFn solveOriginal = nullptr;
ApplyFn applyOriginal = nullptr;
RotateFn rotateOriginal = nullptr;
SetRotationFn setRotationOriginal = nullptr;
ComposeFn composeOriginal = nullptr;
struct NearOverride { float original, applied; };
std::mutex cameraMutex;
// a fixed camera another feature asks for while no 2D arena runs (TUNG jumpscare close-up); guarded by cameraMutex
std::optional<CameraOverride> cameraOverride;
std::array<float, 3> cameraShift{};
std::array<float, 2> cameraShake{};
std::chrono::steady_clock::time_point cameraShakeAt{};
std::chrono::steady_clock::time_point cameraShiftAt{};
std::unordered_map<uintptr_t, NearOverride> cameraNear;

bool Matches(const Live& s, uintptr_t physics) {
    return s.active && physics == s.physics && s.player.valid() && game::MainPlayer() == s.player.chr;
}
Live CopyLive() { std::lock_guard lock(liveMutex); return live; }
Live ObservePhysics(uintptr_t physics,const Vec3& at) {
    std::lock_guard lock(liveMutex);
    if(!live.active || live.physics!=physics)return live;
    // Large skill/root-motion steps (Executor's transformation) are player
    // movement. A coordinate rebase must also move the scenery host.
    const auto scene=game::Position(scenery.chr);
    if(live.observed && scene)if(const auto shift=StreamShift(live.observedAt,at,live.sceneryAt,*scene)) {
        auto move=[&](Vec3& v){v.x+=shift->x;v.z+=shift->z;};
        move(live.plane.origin);move(live.cameraAt);move(live.sceneryAt);move(live.shiftTotal);
        live.observedAt=at;
        platform::log::Info("arena2d: physics-hook rebase ({:.0f},{:.0f}) before constraint",shift->x,shift->z);
    }
    // The player can receive a native grid translation before NPCs do. Use
    // that frame for this physics callback only; commit arena anchors once
    // the stationary host confirms it. A skill cannot move the saved frame.
    if(live.observed)if(const auto shift=PhysicsShift(live.observedAt,at)) {
        auto provisional=live;
        provisional.plane.origin.x+=shift->x;
        provisional.plane.origin.z+=shift->z;
        return provisional;
    }
    live.observedAt=at;live.observed=true;
    return live;
}
bool ConsumePhysicsShift() {
    const auto s=CopyLive();
    const Vec3 shift{s.shiftTotal.x-consumedShift.x,0,s.shiftTotal.z-consumedShift.z};
    if(shift.x==0 && shift.z==0)return false;
    returnAt.x+=shift.x;returnAt.z+=shift.z;lastAt.x+=shift.x;lastAt.z+=shift.z;
    if(frameShift) { frameShift->x+=shift.x;frameShift->z+=shift.z; }
    consumedShift=s.shiftTotal;
    return true;
}
float NativeDt(const Live& s) {
    const auto context=game::Read<uintptr_t>(s.physics+0x3A0).value_or(0);
    const float dt=game::Read<float>(context+8).value_or(s.dt);
    return std::isfinite(dt) && dt>0 && dt<.2f ? dt : s.dt;
}
template<class T> bool Write(uintptr_t addr, const T& value) {
    return game::IsPlausiblePointer(addr) && game::SafeCopy(reinterpret_cast<void*>(addr), &value, sizeof(value));
}
void HoldGrounded(uintptr_t physics) {
    if (!groundFlagsKnown.load(std::memory_order_relaxed) || !heldOnFloor.load(std::memory_order_relaxed)) return;
    const auto flags = game::Read<uint16_t>(physics+kGroundFlags);
    if (!flags || *flags == 0x0101) return;
    ++groundFlagsLost;
    Write(physics+kGroundFlags, uint16_t(0x0101));
}
void Face(const Live& s, uintptr_t physics) {
    const float yaw = s.plane.FacingYaw(s.facing);
    const std::array<float, 4> q{0, std::sin(yaw/2), 0, std::cos(yaw/2)};
    Write(physics+0x50, q);
    Write(physics+0x60, q);  // native interpolated orientation; do not let TAE turn away from the plane
}
// Source-game character motors (SetNpcVelocity): physics module -> horizontal velocity, plus what was applied.
// Entries expire when their controller stops refreshing them (despawn, pause, unload): a freed character's memory
// must never keep steering whatever reuses it.
struct NpcMotor { uintptr_t chr = 0, physics = 0; game::Vec3 velocity, applied; bool seen = false; ULONGLONG stamp = 0;
                  std::shared_ptr<mhw::FlightMotor> motor; double lastStep = 0; };
constexpr ULONGLONG kNpcMotorExpiryMs = 300;
std::mutex npcMotorMutex;
std::vector<NpcMotor> npcMotors;
std::atomic<int> npcMotorCount{0};
bool NpcMotorVelocity(uintptr_t proxy, const float* delta, std::array<float,4>& out) {
    if (npcMotorCount.load(std::memory_order_acquire) == 0) return false;
    std::lock_guard lock(npcMotorMutex);
    const ULONGLONG now = GetTickCount64();
    for (auto& m : npcMotors) {
        if (now - m.stamp > kNpcMotorExpiryMs) continue;
        const bool first = proxy == game::Read<uintptr_t>(m.physics + 0x98).value_or(0);
        if (!first && proxy != game::Read<uintptr_t>(m.physics + 0xA0).value_or(0)) continue;
        if (!game::SafeCopy(out.data(), delta, sizeof(out))) return false;
        const std::array<float,4> in = out;
        if (!std::isfinite(out[1])) out[1] = 0;
        if (m.motor) {
            const auto at = game::Read<Vec3>(m.physics + 0x70);
            LARGE_INTEGER count, rate; QueryPerformanceCounter(&count); QueryPerformanceFrequency(&rate);
            const double clock = double(count.QuadPart) / double(rate.QuadPart), since = clock - m.lastStep;
            m.lastStep = clock;
            const auto context = game::Read<uintptr_t>(m.physics + 0x3A0).value_or(0);
            const float native = game::Read<float>(context + 8).value_or(0.f);
            const float dt = std::isfinite(native) && native > .002f && native < .1f ? native : float(since);
            const bool again = since < std::min(.002, double(dt) * .25);  // the tick's second query (other proxy slot / solver pass)
            if (at) { const auto v = again ? m.motor->Repeat({out[0], out[1], out[2]}) : m.motor->Step({out[0], out[1], out[2]}, *at, dt); out[0] = v.x; out[1] = v.y; out[2] = v.z; }
        } else {
            out[0] = m.velocity.x; out[2] = m.velocity.z;  // vertical stays native (gravity, slopes, steps)
        }
        m.applied = {out[0], out[1], out[2]};
        m.seen = true;
        static ULONGLONG lastLog = 0;
        static int calls = 0;
        ++calls;
        if (now - lastLog > 2000) {
            platform::log::Info("arena2d: npc motor proxy {:X} slot {} ({} calls) in ({:.2f},{:.2f},{:.2f}) out ({:.2f},{:.2f},{:.2f})", proxy,
                                first ? "0x98" : "0xA0", calls, in[0], in[1], in[2], out[0], out[1], out[2]);
            lastLog = now;
            calls = 0;
        }
        return true;
    }
    return false;
}
uintptr_t ProxyMotionHook(uintptr_t proxy, const float* delta) {
    {
        alignas(16) std::array<float,4> motor{};
        if (NpcMotorVelocity(proxy, delta, motor)) return proxyMotionOriginal(proxy, motor.data());
    }
    if (!enabled.load(std::memory_order_acquire)) return proxyMotionOriginal(proxy,delta);
    auto s = CopyLive();
    alignas(16) std::array<float,4> npcDelta{};
    if(s.active && s.sceneryPhysics &&
       (proxy==game::Read<uintptr_t>(s.sceneryPhysics+0x98).value_or(0) ||
        proxy==game::Read<uintptr_t>(s.sceneryPhysics+0xA0).value_or(0)) &&
       game::SafeCopy(npcDelta.data(),delta,sizeof(npcDelta))) {
        const auto at=game::Position(scenery.chr);
        if(at) {
            const float dt=NativeDt(s);
            npcDelta[0]=0;
            npcDelta[1]=(s.sceneryAt.y-at->y)/dt;
            npcDelta[2]=0;
            return proxyMotionOriginal(proxy,npcDelta.data());
        }
    }
    Vec3 npcVelocity;
    if((s.config.terraria ? terraria::ProxyVelocity(proxy,NativeDt(s),npcVelocity) :
        hollow_knight::ProxyVelocity(proxy,s.plane.origin,s.plane.right,s.plane.halfWidth,NativeDt(s),npcVelocity)) &&
       game::SafeCopy(npcDelta.data(),delta,sizeof(npcDelta))) {
        npcDelta[0]=npcVelocity.x;npcDelta[1]=npcVelocity.y;npcDelta[2]=npcVelocity.z;
        return proxyMotionOriginal(proxy,npcDelta.data());
    }
    if (!Matches(s,s.physics) || (proxy!=game::Read<uintptr_t>(s.physics+0x98).value_or(0) &&
        proxy!=game::Read<uintptr_t>(s.physics+0xA0).value_or(0))) return proxyMotionOriginal(proxy,delta);
    const auto p=game::Read<Vec3>(s.physics+0x70);
    if(p)s=ObservePhysics(s.physics,*p);
    alignas(16) std::array<float,4> d{};
    if (!p || !game::SafeCopy(d.data(),delta,sizeof(d))) return proxyMotionOriginal(proxy,delta);
    if (!std::isfinite(d[0]) || !std::isfinite(d[1]) || !std::isfinite(d[2])) return proxyMotionOriginal(proxy,delta);
    const float dt=NativeDt(s);
    fallSpeed.store(-d[1], std::memory_order_relaxed);
    const auto constrained=s.plane.AdaptVelocity(*p,{d[0],d[1],d[2]},s.inputHorizontal,s.depthOnly,dt);
    if(proxyCount.load()<24) platform::log::Info("arena2d: proxy p=({:.3f},{:.3f},{:.3f}) in=({:.3f},{:.3f},{:.3f}) out=({:.3f},{:.3f},{:.3f}) dt={:.6f}",p->x,p->y,p->z,d[0],d[1],d[2],constrained.x,constrained.y,constrained.z,dt);
    d[0]=constrained.x; d[1]=constrained.y*(constrained.y>0?s.config.jumpScale:1.f); d[2]=constrained.z;
    // Terraria arenas: the second jump in the air owns the vertical speed until it lands.
    if(s.config.terraria && dt>0)
        if(const auto jump=terraria::JumpVelocity()) {
            d[1]=std::max((s.plane.support-p->y)/dt,std::min(*jump,(s.plane.ceiling-p->y)/dt));
            // Steering in the air: the native clip alone gives next to nothing after a standing jump.
            const float along=d[0]*s.plane.right.x+d[2]*s.plane.right.z, want=6.5f*s.inputHorizontal;
            if(s.inputHorizontal!=0 && !s.depthOnly && (along*want<=0 || std::abs(along)<std::abs(want))) {
                const auto v=s.plane.ConstrainDelta(*p,{s.plane.right.x*want*dt,0,s.plane.right.z*want*dt}); d[0]=v.x/dt; d[2]=v.z/dt;
            }
        }
    if(s.held) {
        heldOnFloor=std::abs(p->y-s.plane.support)<.03f && d[1]<=.01f;
        queuedFall.store(-delta[1],std::memory_order_relaxed);
        HoldGrounded(s.physics);
        const auto moved=proxyMotionOriginal(proxy,d.data());
        ++proxyCount;
        HoldGrounded(s.physics);
        return moved;
    }
    ++proxyCount;
    // NR's primary player movement path queues velocity on the Havok
    // character proxy here (4702C6/4702DB), bypassing the conditional solver
    // and NPC position commit. Preserve its native vertical response and W.
    return proxyMotionOriginal(proxy,d.data());
}
uintptr_t SolveHook(uintptr_t physics, uintptr_t out, const float* delta, uintptr_t context, uintptr_t mask, uintptr_t scratch) {
    if (!enabled.load(std::memory_order_acquire)) return solveOriginal(physics, out, delta, context, mask, scratch);
    auto s = CopyLive();
    if (!Matches(s, physics)) return solveOriginal(physics, out, delta, context, mask, scratch);
    ++solveCount;
    const auto p = game::Read<Vec3>(physics+0x70);
    if(p)s=ObservePhysics(physics,*p);
    alignas(16) std::array<float, 4> d{};
    if (!p || !game::SafeCopy(d.data(), delta, sizeof(d))) return solveOriginal(physics, out, delta, context, mask, scratch);
    if (!std::isfinite(d[0]) || !std::isfinite(d[1]) || !std::isfinite(d[2])) return solveOriginal(physics, out, delta, context, mask, scratch);
    Face(s, physics);
    // 47025B feeds this result directly to the Havok velocity queue at
    // 4702C6. Both sides of this solver use metres/second, NOT displacement.
    const float dt=NativeDt(s);
    const auto constrained = s.plane.AdaptVelocity(*p, {d[0], d[1], d[2]},s.inputHorizontal,s.depthOnly,dt);
    d[0] = constrained.x; d[1] = constrained.y; d[2] = constrained.z;
    const auto result = solveOriginal(physics, out, d.data(), context, mask, scratch);
    // Flat-floor collision may contribute a tiny lateral slide. Keep the native
    // result on the plane as well; vertical collision/ground response stays native.
    if (const auto v = game::Read<Vec3>(result+0x10)) Write(result+0x10, s.plane.AdaptVelocity(*p, *v,0,false,dt));
    Face(s, physics);
    return result;
}
uintptr_t ApplyHook(uintptr_t physics) {
    if (enabled.load(std::memory_order_acquire)) {
        auto s = CopyLive();
        if (Matches(s, physics)) {
            ++applyCount;
            // 0x46E200 consumes native pending translation at +0x190, writes
            // position/previous position, then updates both Havok proxies.
            // Constrain the pending displacement, not the character's position.
            const auto p = game::Read<Vec3>(physics+0x70);
            if(p)s=ObservePhysics(physics,*p);
            const auto d = game::Read<Vec3>(physics+0x190);
            if (p && d) Write(physics+0x190, s.plane.AdaptDelta(*p, *d,s.inputHorizontal,s.depthOnly));
            Face(s, physics);
        }
    }
    return applyOriginal(physics);
}
uintptr_t RotateHook(uintptr_t physics, uintptr_t delta, uintptr_t context) {
    const auto result = rotateOriginal(physics, delta, context);
    if (enabled.load(std::memory_order_acquire)) { const auto s = CopyLive(); if (Matches(s, physics)) { ++rotateCount; Face(s, physics); } }
    return result;
}
uintptr_t SetRotationHook(uintptr_t physics, const float* q) {
    if (!enabled.load(std::memory_order_acquire)) return setRotationOriginal(physics, q);
    const auto s = CopyLive();
    if (!Matches(s, physics)) return setRotationOriginal(physics, q);
    const float yaw = s.plane.FacingYaw(s.facing);
    alignas(16) const std::array<float, 4> fixed{0, std::sin(yaw/2), 0, std::cos(yaw/2)};
    const auto result = setRotationOriginal(physics, fixed.data());
    Face(s, physics);
    return result;
}
gunner_zoom::Lens scopeLens;  // under cameraMutex
void ComposeHook(uintptr_t state, float dt, uintptr_t a, uintptr_t b) {
    {
        std::lock_guard lock(cameraMutex);
        if (const auto own = scopeLens.Before(state, game::Read<float>(state+0x50))) Write(state+0x50, *own);
        if (const auto it = cameraNear.find(state); it != cameraNear.end()) Write(state+0x58,it->second.original);
    }
    composeOriginal(state, dt, a, b);
    if (!enabled.load(std::memory_order_acquire)) {
        // Restore only on a native callback for this camera, never through a
        // retained pointer that may have been freed during a world transition.
        std::lock_guard lock(cameraMutex);
        if (auto it = cameraNear.find(state); it != cameraNear.end()) {
            const auto current = game::Read<float>(state+0x58);
            if (current && *current == it->second.applied) Write(state+0x58,it->second.original);
            cameraNear.erase(it);
        }
        if (cameraOverride && game::MainPlayer()) {
            // levelled camera at `position` looking along `forward`; CSPersCam rows right, up, FORWARD, position
            const auto& o = *cameraOverride;
            const float fl = std::max(1e-4f, std::sqrt(o.forward.x * o.forward.x + o.forward.y * o.forward.y + o.forward.z * o.forward.z));
            const float fx = o.forward.x / fl, fy = o.forward.y / fl, fz = o.forward.z / fl;
            const float rl = std::max(1e-4f, std::hypot(fx, fz));
            const float rx = fz / rl, rz = -fx / rl;  // horizontal right
            const float ux = fy * rz, uy = fz * rx - fx * rz, uz = -fy * rx;  // up = forward x right
            const std::array<float, 16> matrix{rx, 0, rz, 0, ux, uy, uz, 0, fx, fy, fz, 0, o.position.x, o.position.y, o.position.z, 1};
            const float aspect = game::Read<float>(state+0x54).value_or(16.f/9);
            Write(state+0x10, matrix);
            Write(state+0x50, o.verticalFov > 0 ? o.verticalFov : 2.f * std::atan(std::tan(o.horizontalFov / 2) / std::max(.1f, aspect)));
        } else if (const auto by = [] {  // the gunner's shoulder view plus the shake of explosions; either one is dropped when nobody renews it
                       const auto now = std::chrono::steady_clock::now();
                       auto v = now - cameraShiftAt < std::chrono::milliseconds(300) ? cameraShift : std::array<float, 3>{};
                       if (now - cameraShakeAt < std::chrono::milliseconds(300)) { v[0] += cameraShake[0]; v[1] += cameraShake[1]; }
                       return v;
                   }(); by[0] != 0 || by[1] != 0 || by[2] != 0 || gunner_zoom::Power() > 1) {
            const auto me = game::MainPlayer();
            const auto at = me ? game::Position(me) : std::nullopt;
            if (auto m = game::Read<std::array<float, 16>>(state+0x10); m && at && std::hypot((*m)[12] - at->x, (*m)[13] - at->y, (*m)[14] - at->z) < 15) {  // the camera behind the player
                for (size_t i = 0; i < 3; ++i) (*m)[12 + i] += (*m)[i] * by[0] + (*m)[4 + i] * by[1] + (*m)[8 + i] * by[2];
                Write(state+0x10, *m);
                if (const auto narrow = scopeLens.After(state, game::Read<float>(state+0x50), true)) Write(state+0x50, *narrow);  // a gun's scope
            }
        }
        return;
    }
    const auto s = CopyLive();
    if (!s.active || !s.player.valid() || game::MainPlayer() != s.player.chr) return;
    // CSPersCam camera-to-world matrix: rows right, up, FORWARD, position.
    // A narrow perspective lens approximates orthographic without changing
    // the projection type expected by the native renderer and effects.
    const Vec3 n{-s.plane.right.z, 0, s.plane.right.x};
    const float aspect=game::Read<float>(state+0x54).value_or(16.f/9);
    const auto shake=hollow_knight::CameraImpulse();
    const auto viewport=FitViewport(s.plane.Along(s.cameraAt)+shake.x,
        s.cameraAt.y-s.plane.origin.y+s.config.height+shake.y,s.config.fov,s.config.distance,aspect,
        s.config.visualBounds[0],s.config.visualBounds[1],s.config.visualBounds[2],s.config.visualBounds[3]);
    const Vec3 center{s.plane.origin.x+s.plane.right.x*viewport.x,
        s.plane.origin.y+viewport.y,s.plane.origin.z+s.plane.right.z*viewport.x};
    const std::array<float, 16> matrix{
        s.plane.right.x, 0, s.plane.right.z, 0,
        0, 1, 0, 0,
        n.x, 0, n.z, 0,
        center.x-n.x*s.config.distance,center.y,center.z-n.z*s.config.distance, 1};
    Write(state+0x10, matrix);
    Write(state+0x50, viewport.fov);
    // Sky separation removes foreground occlusion without aggressive clipping.
    const float clip = .1f;
    if (const auto nativeNear = game::Read<float>(state+0x58)) {
        std::lock_guard lock(cameraMutex);
        cameraNear.try_emplace(state,NearOverride{*nativeNear,clip});
        Write(state+0x58,clip);
    }
}

struct HookSpec { uint32_t rva; std::vector<uint8_t> prologue; void* detour; void** original; };
bool Install(std::string& why) {
    if (installed) return true;
    const std::array<HookSpec, 7> specs{{
        {0xD977F0, {0x48,0x8B,0x81,0xA0,0x00,0x00,0x00,0x48,0x85,0xC0,0x74,0x06}, reinterpret_cast<void*>(&ProxyMotionHook), reinterpret_cast<void**>(&proxyMotionOriginal)},
        {0x4706C8, {0x0F,0x28,0x45,0xC7,0x48,0x8D,0x93,0xE0,0x00,0x00,0x00}, reinterpret_cast<void*>(&Arena2DCommitHook), &Arena2DCommitOriginal},
        {0x46AC70, {0x48,0x89,0x5C,0x24,0x20,0x55,0x56,0x57,0x41,0x54,0x41,0x55}, reinterpret_cast<void*>(&SolveHook), reinterpret_cast<void**>(&solveOriginal)},
        {0x46E200, {0x48,0x8B,0xC4,0x48,0x89,0x58,0x10,0x55}, reinterpret_cast<void*>(&ApplyHook), reinterpret_cast<void**>(&applyOriginal)},
        {0x470980, {0x48,0x8B,0xC4,0x48,0x89,0x58,0x18,0x56}, reinterpret_cast<void*>(&RotateHook), reinterpret_cast<void**>(&rotateOriginal)},
        {0x4680D0, {0x40,0x53,0x48,0x83,0xEC,0x30,0x0F,0x28,0x02}, reinterpret_cast<void*>(&SetRotationHook), reinterpret_cast<void**>(&setRotationOriginal)},
        {0x372800, {0x40,0x55,0x53,0x57,0x41,0x56,0x41,0x57}, reinterpret_cast<void*>(&ComposeHook), reinterpret_cast<void**>(&composeOriginal)}
    }};
    for (const auto& h : specs) {
        std::vector<uint8_t> actual(h.prologue.size());
        if (!game::SafeCopy(actual.data(), reinterpret_cast<void*>(game::Rva(h.rva)), actual.size()) || actual != h.prologue) {
            why = std::format("2D arena unavailable: native hook at {:X} differs from verified NR 1.3.3 bytes", h.rva);
            return false;
        }
    }
    const auto init = MH_Initialize();
    if (init != MH_OK && init != MH_ERROR_ALREADY_INITIALIZED) { why = "2D arena: MinHook initialization failed"; return false; }
    std::vector<void*> created;
    for (const auto& h : specs) {
        void* target = reinterpret_cast<void*>(game::Rva(h.rva));
        const auto result = MH_CreateHook(target, h.detour, h.original);
        if (result != MH_OK) {
            for (void* t : created) MH_RemoveHook(t);
            why = std::format("2D arena: hook {:X} failed ({})", h.rva, MH_StatusToString(result));
            return false;
        }
        created.push_back(target);
    }
    const auto padTarget=game::Read<uintptr_t>(game::Rva(0xD8FC9C)).value_or(0);
    const auto padHook=game::IsPlausiblePointer(padTarget) ?
        MH_CreateHook(reinterpret_cast<void*>(padTarget),reinterpret_cast<void*>(&CapturePad),reinterpret_cast<void**>(&padOriginal)) : MH_ERROR_NOT_EXECUTABLE;
    if(padHook!=MH_OK) {
        for(void* t:created) MH_RemoveHook(t);
        why=std::format("2D arena: controller capture failed ({})",MH_StatusToString(padHook));
        return false;
    }
    created.push_back(reinterpret_cast<void*>(padTarget));
    // Enabling one hook stops every game thread for about 35 ms: all of them in one go, not a 0.3 s hitch at the first fight.
    bool on = true;
    for (void* target : created) on = MH_QueueEnableHook(target) == MH_OK && on;
    if (!on || MH_ApplyQueued() != MH_OK) {
        for (void* t : created) { MH_DisableHook(t); MH_RemoveHook(t); }
        why = "2D arena: enabling native hooks failed; restored original functions";
        return false;
    }
    installed = true;
    platform::log::Info("arena2d: installed verified camera, collision movement, pending translation and rotation hooks");
    return true;
}

Config Load(const std::string& arenaId) {
    if (arenaId.empty() || arenaId.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789_") != std::string::npos)
        throw std::runtime_error("invalid arena identifier");
    std::ifstream in(fs::path(root)/"data/arenas"/(arenaId+".json"));
    const auto j = nlohmann::json::parse(in);
    Config c;
    c.model = j.at("scenery_model"); c.npc = j.at("scenery_npc_param"); c.think = j.at("scenery_think_param");
    c.bossKey=j.value("boss_key",std::string("pure_vessel"));
    if(c.bossKey.empty()||c.bossKey.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789_")!=std::string::npos)
        throw std::runtime_error("invalid arena boss key");
    c.terraria=j.value("backend",std::string())=="terraria";
    c.width = j.at("half_width"); c.angle = j.at("plane_yaw_degrees").get<float>()*std::numbers::pi_v<float>/180;
    c.offset = j.at("entry_offset"); c.spawnX = j.at("spawn_x");
    c.entryHeight=j.value("entry_height",.05f);
    c.floorHeight = j.at("floor_height");
    c.pitFloorHeight = j.value("pit_floor_height", c.floorHeight);
    c.returnFloorHeight = j.at("return_floor_height");
    c.sourceScale = j.at("source_world_scale");
    c.visualScale = j.value("source_visual_scale", c.sourceScale);
    c.streamSettleSeconds = j.value("stream_settle_seconds", 0.0f);
    c.jumpScale = j.value("jump_scale", 1.0f);
    if (!std::isfinite(c.jumpScale) || c.jumpScale < 1 || c.jumpScale > 4) throw std::runtime_error("invalid jump_scale");
    if (!std::isfinite(c.pitFloorHeight) || c.pitFloorHeight > c.floorHeight) throw std::runtime_error("invalid pit floor height");
    if(j.contains("native_center_x")) {
        c.nativeCenterX=j.at("native_center_x").get<float>();
        if(!std::isfinite(*c.nativeCenterX))throw std::runtime_error("invalid native arena centre");
    }
    if(j.contains("native_center_z")) {
        c.nativeCenterZ=j.at("native_center_z").get<float>();
        if(!std::isfinite(*c.nativeCenterZ))throw std::runtime_error("invalid native arena depth centre");
    }
    if (!std::isfinite(c.sourceScale) || c.sourceScale <= 0 || c.sourceScale > 10 ||
        !std::isfinite(c.visualScale) || c.visualScale <= 0 || c.visualScale > 10) throw std::runtime_error("invalid arena/source visual scale");
    c.left = j.value("keyboard_left", 65); c.right = j.value("keyboard_right", 68);
    c.forward = j.value("keyboard_forward",87); c.back = j.value("keyboard_back",83);
    for (int key : {c.left,c.right,c.forward,c.back}) if (key<1 || key>255) throw std::runtime_error("invalid keyboard binding");
    const auto& cam = j.at("camera");
    c.fov = cam.at("vertical_fov_degrees").get<float>()*std::numbers::pi_v<float>/180;
    c.distance = cam.at("distance"); c.height = cam.at("height"); c.follow = cam.at("follow_horizontal"); c.followLimit = cam.at("follow_limit");
    c.followVertical=cam.value("follow_vertical",false);c.verticalFollowLimit=cam.value("vertical_follow_limit",0.f);
    if(j.contains("visual_bounds"))c.visualBounds=j.at("visual_bounds").get<std::array<float,4>>();
    else c.visualBounds={-c.width-1,-1.35f,c.width+1,2*c.height+1.35f};
    for(float v:c.visualBounds)if(!std::isfinite(v))throw std::runtime_error("invalid visual bounds");
    if(c.visualBounds[2]<=c.visualBounds[0] || c.visualBounds[3]<=c.visualBounds[1])throw std::runtime_error("empty visual bounds");
    for (float f : {c.width,c.angle,c.offset,c.spawnX,c.entryHeight,c.floorHeight,c.returnFloorHeight,c.streamSettleSeconds,c.fov,c.distance,c.height,c.followLimit,c.verticalFollowLimit}) if (!std::isfinite(f)) throw std::runtime_error("nonfinite arena setting");
    if (c.width < 2 || c.width > 39 || c.distance < 10 || c.distance > 150 || c.fov < .1f || c.fov > 1.5f || std::abs(c.spawnX) >= c.width || c.entryHeight<0 || c.streamSettleSeconds<0 || c.streamSettleSeconds>10 || c.followLimit < 0 || c.verticalFollowLimit<0 || c.left < 1 || c.left > 255 || c.right < 1 || c.right > 255) throw std::runtime_error("invalid arena settings");
    return c;
}
}  // namespace

extern "C" void Arena2DCommitCandidate(uintptr_t physics, Vec3* candidate) {
    if (!enabled.load(std::memory_order_acquire)) return;
    auto s = CopyLive();
    if(s.active && physics==s.sceneryPhysics) {
        if(auto at=game::Read<Vec3>(reinterpret_cast<uintptr_t>(candidate))) {
            at->y=s.sceneryAt.y;
            Write(reinterpret_cast<uintptr_t>(candidate),*at);
        }
        return;
    }
    if (auto target=game::Read<Vec3>(reinterpret_cast<uintptr_t>(candidate)); target &&
        (s.config.terraria ? terraria::CommitMotion(physics,*target) :
         hollow_knight::CommitMotion(physics,s.plane.origin,s.plane.right,s.plane.halfWidth,*target))) {
        Write(reinterpret_cast<uintptr_t>(candidate),*target);
        return;
    }
    if (!Matches(s,physics)) return;
    ++commitCount;
    const auto from = game::Read<Vec3>(physics+0x70);
    if(from)s=ObservePhysics(physics,*from);
    const auto to = game::Read<Vec3>(reinterpret_cast<uintptr_t>(candidate));
    if (!from || !to) return;
    const auto d = s.plane.AdaptDelta(*from,{to->x-from->x,to->y-from->y,to->z-from->z},s.inputHorizontal,s.depthOnly);
    // Only edit the engine's pending candidate on its stack. The native
    // instruction commits position, flags, rotation and Havok proxies together.
    Write(reinterpret_cast<uintptr_t>(candidate),Vec3{from->x+d.x,from->y+d.y,from->z+d.z});
}

void Init(const std::wstring& dir) { root = dir; hollow_knight::Init(dir); terraria::Init(dir); hk_run::Init(dir); }
bool Active() { return enabled.load(std::memory_order_acquire); }
bool HandlesSkyDisplacement(const Vec3& at) {
    const auto s=CopyLive();
    return Active() && s.player.valid() && game::MainPlayer()==s.player.chr &&
        at.y>=s.config.pitFloorHeight-1 && at.y<=s.plane.ceiling+20 &&
        std::hypot(at.x-s.plane.origin.x,at.z-s.plane.origin.z)<128;
}
bool Busy() { return Active() || waiting; }
std::string Status() { return status; }
std::string BossKey(const std::string& arenaId) {
    try { const auto c = Load(arenaId); return c.terraria ? std::string() : c.bossKey; } catch (const std::exception&) { return {}; }
}
bool Enter(std::string& message, const std::string& arenaId, const DeckFrame* deck) {
    if (Busy()) { message = "A 2D arena is already active or loading"; return false; }
    try {
        auto config = Load(arenaId);
        const auto p = game::MainPlayer(); const auto at = game::Position(p); const auto hp = game::Hp(p);
        if (!p || !at || !hp || (*hp)[0] <= 0 || !game::MainCamera(&*at)) { message = "A living player and active camera are required"; return false; }
        if (!std::isfinite(at->x) || !std::isfinite(at->y) || !std::isfinite(at->z)) {
            message = "Player position unavailable"; return false;
        }
        for (const char* suffix : {".chrbnd.dcx", ".anibnd.dcx", ".behbnd.dcx", "_h.texbnd.dcx"})
            if (!fs::exists(fs::path(root)/"mod/chr"/(config.model+suffix))) { message = "Arena assets missing: run tools/hollow_knight/build_arena.py --install"; return false; }
        if(!fs::exists(fs::path(root)/"mod/material/allmaterial.matbinbnd.dcx")) {
            message="Arena material package missing: rebuild the Hollow Knight arena assets.";return false;
        }
        if (!Install(message)) { status = message; return false; }
        // Without the launcher's reader the pad is read as the game itself sees it: good enough for a run.
        if(!StartPadReader() && !deck) { status=message="Controller reader missing: relaunch using tools/launch_bosslab.bat.";return false; }
        player = game::Track(p); returnAt = lastAt = *at; returnYaw = game::Yaw(p).value_or(0);
        if(deck) {
            returnAt=deck->returnAt;returnYaw=deck->returnYaw;
            const float lift=deck->center.y-config.floorHeight;
            config.floorHeight+=lift;config.pitFloorHeight+=lift;
            config.angle-=deck->yaw;
        }
        platform::log::Info("arena2d: saved return ({:.3f},{:.3f},{:.3f}) yaw {:.3f}",returnAt.x,returnAt.y,returnAt.z,returnYaw);
        Live next; next.player = player; next.physics = game::PhysicsModule(p); next.config = config;
        consumedShift={};
        next.plane = {deck ? deck->center : *at, {std::cos(config.angle),0,std::sin(config.angle)}, config.width};
        // The installed collision deck belongs only to the Sparring Grounds.
        // Outside the training map, use the local deck and source platforms.
        next.portable = deck || !frameShift || at->y < config.returnFloorHeight-.1f ||
                        at->y > config.returnFloorHeight+2.f;
        if (next.portable) {
            // All map decks share the same authored elevation. Let Havok
            // land on the slab so attacks and jumps see a grounded player.
            next.held = !deck;
            next.plane.support = config.pitFloorHeight - (next.held ? 0.f : .35f);
        } else {
            if (config.nativeCenterX) next.plane.origin.x = *config.nativeCenterX + frameShift->x;
            if (config.nativeCenterZ) next.plane.origin.z = *config.nativeCenterZ + frameShift->z;
            next.plane.origin.x -= next.plane.right.z * config.offset;
            next.plane.origin.z += next.plane.right.x * config.offset;
        }
        next.plane.origin.y = next.config.floorHeight;
        if (config.terraria) next.held = true, next.plane.support = next.config.floorHeight;
        if (next.held) {
            // Works without a sky deck: the arena floor itself holds the player.
            const auto flags = game::Read<uint16_t>(next.physics+kGroundFlags);
            groundFlagsKnown = flags && *flags == 0x0101;
            heldOnFloor = false; groundFlagsLost = 0;
            platform::log::Info("arena2d: ground flags on real ground {:04X}: {}", flags.value_or(0xFFFF), groundFlagsKnown ? "used" : "NOT as expected, not used");
        }
        next.plane.ceiling = next.config.floorHeight + config.visualBounds[3] + 1.f;
        platform::log::Info("arena2d: {} floor {:.2f}, pit {:.2f}", next.portable ? "source" : "map",
                            next.config.floorHeight, next.config.pitFloorHeight);
        next.cameraAt = next.plane.origin;
        std::string why;
        // The noncombat scenery host stands at the same floor height. All its
        // visible geometry uses a detached rigid node; no boss AI/attacks are loaded.
        const Vec3 host{next.plane.origin.x-next.plane.right.z*6,next.plane.origin.y,next.plane.origin.z+next.plane.right.x*6};
        next.sceneryAt = host;
        if (!spawner.request({config.model,config.npc,config.think,-1,host}, &why)) { message = why; return false; }
        { std::lock_guard lock(liveMutex); live = next; }
        if (!config.terraria) hollow_knight::Prepare(config.bossKey);
        waiting = true;
        sceneryReady = false;
        activateAt = 0;
        status = message = "Loading "+config.bossKey+" scenery...";
        return true;
    } catch (const std::exception& e) { status = message = std::string("2D arena: ")+e.what(); return false; }
}
float lightAge = -1;  // since the entry; the effect file arrives with the scenery host, so the light goes on a moment later, twice
constexpr int32_t kPlayerLight = 99994800;  // tools/terraria/stage.py: the sky has no light of its own, the character was pure black
std::vector<game::Tracked> gone;  // scenery hosts to give back: the game has room for 76 of ours
void ReleaseGone() {
    std::erase_if(gone,[](const game::Tracked& t){ if(!t.valid())return true; game::SetHp(t.chr,0); return game::chars::ReleaseDebugActor(t); });
}
void Leave(bool returnPlayer) {
    if (Active() && player.valid()) game::RemoveSpEffect(player.chr, kPlayerLight);
    ConsumePhysicsShift();
    hollow_knight::Stop();
    terraria::Stop();
    enabled.store(false, std::memory_order_release);  // hooks immediately become native pass-through
    auto s = CopyLive();
    { std::lock_guard lock(liveMutex); live.active = false; }
    if(sceneryReady) { waiting=false; sceneryReady=false; activateAt=0; }
    if (returnPlayer && s.active && player.valid() && game::MainPlayer() == player.chr) {
        const bool restored=game::SetPosition(player.chr, returnAt);
        NoteTeleport();
        game::SetYaw(player.chr, returnYaw);
        const auto q = game::Read<std::array<float,4>>(s.physics+0x50);
        if (q) Write(s.physics+0x60, *q);
        platform::log::Info("arena2d: return to ({:.3f},{:.3f},{:.3f}), write={}",returnAt.x,returnAt.y,returnAt.z,restored);
    }
    if (scenery.valid()) {
        // Hide the large scenery actor below the ordinary return map before
        // killing it. Subtracting 300 m from its sky position left it hundreds
        // of metres above Sparring Grounds, where it visibly fell after the
        // player had already fallen and triggered Leave().
        const Vec3 hidden{returnAt.x, returnAt.y-300.f, returnAt.z};
        game::SetPosition(scenery.chr,hidden);
        game::SetHp(scenery.chr,0);
        gone.push_back(scenery);
    }
    scenery.reset();
    // A pending creator request must be drained, not abandoned: otherwise a
    // late scenery spawn could be mistaken for the lab's next boss spawn.
    player.reset();
    status = waiting ? "Cancelling arena load..." : "Returned to normal 3D gameplay.";
    platform::log::Info("arena2d: leave (return {})", returnPlayer);
}
void Interrupted() {
    if(!Busy())return;
    const auto s=CopyLive();
    const auto at=game::Position(player.chr);const auto hp=game::Hp(player.chr);
    // WatchLoads runs before Tick. A lateral discontinuity in the sky must
    // not disable all guards and strand a living player above the void.
    const bool recover=s.active && player.valid() && game::MainPlayer()==player.chr && at && hp && (*hp)[0]>0 &&
        std::abs(at->y-s.plane.origin.y)<3;
    Leave(recover);
    status=recover ? "Arena interrupted: safely returned to 3D." : "Arena restrictions released after world transition.";
}
void ShiftPending(const Vec3& shift) {
    if(!waiting || Active())return;
    auto move=[&](Vec3& v){v.x+=shift.x;v.z+=shift.z;};
    move(returnAt);move(lastAt);
    std::lock_guard lock(liveMutex);
    move(live.plane.origin);move(live.cameraAt);move(live.sceneryAt);
}
bool Recenter(const Vec3& previous, const Vec3& current) {
    if (!Active() || !player.valid() || !scenery.valid() || game::MainPlayer()!=player.chr) return false;
    if(ConsumePhysicsShift())return true;
    const auto scene = game::Position(scenery.chr);
    const auto s = CopyLive();
    // Stream-grid shifts are multiples of eight metres, with ordinary movement
    // superimposed. Confirm the scenery moved by the same shift before retaining
    // any anchors; real travel/death must still release the arena.
    if (!scene) return false;
    // Derive the shift from the stationary host, not player travel/root motion.
    const auto detected=StreamShift(previous,current,s.sceneryAt,*scene);
    if (!detected) return false;
    const auto shift=*detected;
    auto translate = [&](Vec3& v) { v.x+=shift.x; v.z+=shift.z; };
    { std::lock_guard lock(liveMutex); translate(live.plane.origin); translate(live.cameraAt); translate(live.sceneryAt);
        translate(live.observedAt);translate(live.shiftTotal); }
    ConsumePhysicsShift();
    platform::log::Info("arena2d: retained sky arena across stream recenter ({:.0f}, {:.0f})",shift.x,shift.z);
    return true;
}
// Mod teleports must not read as re-centres anywhere: the physics hook compares
// against the last observed position (an 8.7 m hazard-respawn move once passed
// as a -8 m re-centre and walked the plane out of the arena).
std::optional<Vec3> WarpFrameShift() { return frameShift; }

void NoteTeleport() {
    ownTeleportFrames = 2;
    if (const auto at = game::Position(game::MainPlayer())) {
        std::lock_guard lock(liveMutex);
        if (live.active) { live.observedAt = *at; live.observed = true; }
    }
}
void Tick(float dt, bool menuOpen) {
    menu = menuOpen;
    if (const auto at = game::Position(game::MainPlayer())) TrackFrame(*at);
    terraria::Pump();
    ReleaseGone();
    hk_run::Tick(dt, menuOpen);  // expeditions: may teleport the player to a sky deck, Enter or Leave
    if (waiting) {
        if(!sceneryReady) {
            uintptr_t created = 0; std::string why;
            const auto state = spawner.poll(created, &why);
            if (state == game::Spawner::State::Done) {
                spawner = {};
                if (!player.valid() || game::MainPlayer() != player.chr) {
                    if (created) { game::SetHp(created,0); gone.push_back(game::Track(created)); }
                    waiting=false;status = "Arena load cancelled; normal controls restored."; return;
                }
                scenery = game::Track(created);
                const auto s = CopyLive();
                game::SetPosition(created,s.sceneryAt);
                sceneryReady=true;
                activateAt=GetTickCount64()+static_cast<ULONGLONG>(s.config.streamSettleSeconds*1000.f);
                status="Waiting for arena streaming before teleport...";
                platform::log::Info("arena2d: scenery spawned; waiting {:.2f}s for map/physics streaming before player teleport",s.config.streamSettleSeconds);
            } else if (state == game::Spawner::State::Failed) { waiting = false; spawner = {}; Leave(false); status = "Arena scenery failed: "+why; }
            return;
        }
        if(!player.valid() || game::MainPlayer()!=player.chr || !scenery.valid()) {
            waiting=false;sceneryReady=false;activateAt=0;
            Leave(false);status="Arena load interrupted before player teleport.";return;
        }
        if(GetTickCount64()<activateAt)return;
        if(const auto s=CopyLive(); !s.config.terraria && !hollow_knight::Ready(s.config.bossKey))return;  // still reading: no stall, the arena opens a moment later
        {
            waiting = false; sceneryReady=false;activateAt=0;
            if (!player.valid() || game::MainPlayer() != player.chr) {
                status = "Arena load cancelled; normal controls restored."; return;
            }
            const auto s = CopyLive();
            if (!(s.config.terraria ? terraria::Start(s.config.bossKey) : hollow_knight::Start(s.config.bossKey))) {
                Leave(false);
                status = s.config.terraria ? "Terraria fight unavailable (is tModLoader installed?). See bosslab.log." : "Hollow Knight encounter failed to load. See bosslab.log.";
                return;
            }
            const float spawnX = hollow_knight::SourceEntryX().value_or(s.config.spawnX);
            const Vec3 spawn{s.plane.origin.x+s.plane.right.x*spawnX,s.plane.origin.y+s.config.entryHeight,s.plane.origin.z+s.plane.right.z*spawnX};
            game::SetYaw(scenery.chr,-s.config.angle);
            if (!game::SetPosition(player.chr,spawn)) { Leave(false); status = "Arena entry teleport failed"; return; }
            NoteTeleport();
            lastAt = spawn;
            { std::lock_guard lock(liveMutex); live.active = true; live.sceneryPhysics = game::PhysicsModule(scenery.chr);
                live.observedAt=spawn;live.observed=true;
                game::SetPosition(scenery.chr,live.sceneryAt); }
            fallSpeed.store(0);
            unsupportedTime = 0;
            enabled.store(true,std::memory_order_release);
            status = s.config.bossKey+" 2D encounter. Ctrl+Backspace returns to 3D.";
            lightAge = 0;
            const auto scene=game::Position(scenery.chr);
            platform::log::Info("arena2d: entered at ({:.2f},{:.2f},{:.2f}); scenery at ({:.2f},{:.2f},{:.2f})",spawn.x,spawn.y,spawn.z,
                scene?scene->x:0.f,scene?scene->y:0.f,scene?scene->z:0.f);
        }
        return;
    }
    if (!Active()) return;
    ConsumePhysicsShift();
    auto p = game::Position(player.chr); const auto hp = game::Hp(player.chr);
    if (!player.valid() || game::MainPlayer() != player.chr || !p || !hp || (*hp)[0] <= 0) { Interrupted(); return; }
    if (lightAge >= 0) {
        const float before = lightAge;
        lightAge += dt;
        for (const float at : {.4f, 2.5f})
            if (before < at && lightAge >= at) { game::RemoveSpEffect(player.chr, kPlayerLight); game::ApplySpEffect(player.chr, kPlayerLight); }
        if (lightAge > 3) lightAge = -1;
    }
    const auto s = CopyLive();
    if (fallSpeed.load(std::memory_order_relaxed) > 18.f && p->y < s.config.floorHeight+.25f &&
        !(s.held && p->y > s.plane.support-.1f))
        unsupportedTime += dt;
    else unsupportedTime = 0;
    if (unsupportedTime > .4f) {
        platform::log::Warn("arena2d: missing ground support, returning before fall timeout");
        Leave(true); status="Sky floor unavailable here. Restored your 3D position."; return;
    }
    if (p->y < s.config.pitFloorHeight-1) {
        Leave(true);status="Player fell below the arena; restored the saved 3D location.";return;
    }
    if(std::hypot(p->x-lastAt.x,p->z-lastAt.z)>8 || std::abs(s.plane.Depth(*p))>.1f || std::abs(s.plane.Along(*p))>s.plane.halfWidth || p->y>s.plane.ceiling) {
        Vec3 safe=s.plane.ClampPosition(*p,.45f,0.f);
        safe.y=std::min(safe.y,s.plane.ceiling);
        if(!game::SetPosition(player.chr,safe)) { Leave(true);status="Arena boundary recovery failed; restored the saved 3D location.";return; }
        NoteTeleport();
        *p=safe;lastAt=safe;
        {std::lock_guard lock(liveMutex);live.observedAt=safe;live.observed=true;}
        platform::log::Warn("arena2d: clamped player back inside the 2D arena instead of exiting (along={:.2f}, depth={:.2f})",s.plane.Along(safe),s.plane.Depth(safe));
        // Something solid pushed the player off the plane: name every lab body near it.
        const float now=float(GetTickCount64())/1000.f;
        if(now-lastClampReport>.5f) {
            lastClampReport=now;
            const auto scene=game::Position(scenery.chr);
            platform::log::Info("arena2d: clamp report player ({:.2f},{:.2f},{:.2f}) scenery ({:.2f},{:.2f},{:.2f}) {}",p->x,p->y,p->z,
                scene?scene->x:0.f,scene?scene->y:0.f,scene?scene->z:0.f,hollow_knight::ProxyReport());
        }
    }
    if(std::abs(p->y-lastY)>2) rising=false;  // teleports (entry, hazard respawn) are not jumps
    else if(p->y>lastY+.002f) { if(!rising) { rising=true; riseFrom=lastY; } }
    else if(rising && p->y<lastY-.002f) {
        rising=false;
        if(lastY-riseFrom>.3f) platform::log::Info("arena2d: jump apex {:.2f} m above take-off (scale {:.2f}, along {:.2f})",lastY-riseFrom,s.config.jumpScale,s.plane.Along(*p));
    }
    lastY=p->y;
    lastAt = *p;
    if (++diagnosticFrames % 120 == 0) platform::log::Info("arena2d: native paths proxy={} solve={} apply={} commit={} rotate={} depth={:.3f} move={:.2f} facing={}",proxyCount.load(),solveCount.load(),applyCount.load(),commitCount.load(),rotateCount.load(),s.plane.Depth(*p),s.inputHorizontal,s.facing);
    if (GetAsyncKeyState(VK_CONTROL)&0x8000 && GetAsyncKeyState(VK_BACK)&0x8000) { Leave(true); return; }
    // Preserve native displacement magnitude and vertical physics, but map the
    // requested direction to screen X before collision. No synthetic combat or
    // jump input is sent. With no directional input, native combat root motion
    // is projected normally (including backward steps).
    float x = 0, y = 0;
    int padSlot=-1, rawLX=0;
    DWORD foregroundProcess=0;
    GetWindowThreadProcessId(GetForegroundWindow(),&foregroundProcess);
    if (foregroundProcess == GetCurrentProcessId()) {
        const bool left = (GetAsyncKeyState(s.config.left)&0x8000)!=0, right = (GetAsyncKeyState(s.config.right)&0x8000)!=0;
        x = float(int(right)-int(left));
        y = float(int((GetAsyncKeyState(s.config.forward)&0x8000)!=0)-int((GetAsyncKeyState(s.config.back)&0x8000)!=0));
    }
    // Native controller input remains live when another desktop window has
    // focus. Apply the same policy here, otherwise native movement is forced
    // toward the last facing while our sampler incorrectly reports zero.
    {
        for (DWORD slot=0;slot<XUSER_MAX_COUNT;slot++) {
            XINPUT_STATE pad{};
            if (ReadGamePad(slot,&pad)!=ERROR_SUCCESS) continue;
            padSlot=int(slot); rawLX=pad.Gamepad.sThumbLX;
            const float px = std::abs(int(pad.Gamepad.sThumbLX))>XINPUT_GAMEPAD_LEFT_THUMB_DEADZONE ? float(pad.Gamepad.sThumbLX)/32768.f : 0;
            const float py = std::abs(int(pad.Gamepad.sThumbLY))>XINPUT_GAMEPAD_LEFT_THUMB_DEADZONE ? float(pad.Gamepad.sThumbLY)/32768.f : 0;
            if (px != 0 || py != 0) { x = px; y = py; break; }
        }
    }
    const int facing = FacingForMovement(s.facing, x);
    if(diagnosticFrames%120==0) platform::log::Info("arena2d: input slot={} LX={} moveX={:.3f} facing={} along={:.3f}",padSlot,rawLX,x,facing,s.plane.Along(*p));
    { std::lock_guard lock(liveMutex);
        if (std::isfinite(dt) && dt>0 && dt<.2f) live.dt=dt;
        live.facing = facing;
        const float magnitude = std::hypot(x,y);
        live.inputHorizontal = magnitude>0 ? x/magnitude : 0;
        live.depthOnly = x==0 && y!=0;
        const float follow = live.config.follow ? std::clamp(live.plane.Along(*p),-live.config.followLimit,live.config.followLimit) : 0;
        const float followY=live.config.followVertical?std::clamp(p->y-live.plane.origin.y,0.f,live.config.verticalFollowLimit):0.f;
        live.cameraAt = {live.plane.origin.x+follow*live.plane.right.x,live.plane.origin.y+followY,live.plane.origin.z+follow*live.plane.right.z};
    }
    Face(CopyLive(),s.physics);
    const auto updated=CopyLive();
    const Vec3 normal{-updated.plane.right.z,0,updated.plane.right.x};
    game::Camera camera;
    camera.right=updated.plane.right;camera.up={0,1,0};camera.forward=normal;
    camera.position={updated.cameraAt.x-normal.x*updated.config.distance,updated.cameraAt.y+updated.config.height,updated.cameraAt.z-normal.z*updated.config.distance};
    camera.fov=updated.config.fov;
    if(const auto native=game::MainCamera(&*p))camera.aspect=native->aspect;
    const auto shake=hollow_knight::CameraImpulse();
    const auto viewport=FitViewport(updated.plane.Along(updated.cameraAt)+shake.x,
        updated.cameraAt.y-updated.plane.origin.y+updated.config.height+shake.y,camera.fov,updated.config.distance,camera.aspect,
        updated.config.visualBounds[0],updated.config.visualBounds[1],updated.config.visualBounds[2],updated.config.visualBounds[3]);
    camera.position={updated.plane.origin.x+updated.plane.right.x*viewport.x-normal.x*updated.config.distance,
        updated.plane.origin.y+viewport.y,updated.plane.origin.z+updated.plane.right.z*viewport.x-normal.z*updated.config.distance};
    camera.fov=viewport.fov;
    if (updated.config.terraria) {
        terraria::Tick(dt,updated.plane.origin,updated.plane.right,updated.config.visualScale,camera);
        // The slab carries the floor; platforms above it are held here. Never pull a jumping player up onto one.
        const auto ground = terraria::SupportHeight(*p);
        const bool platform = ground && *ground > updated.plane.origin.y+.1f && *ground <= p->y+.1f;
        std::lock_guard lock(liveMutex);
        live.plane.support = platform ? std::min(*ground, live.plane.ceiling) : updated.plane.origin.y;
        HoldGrounded(updated.physics);
        static float lowest=0; lowest=std::min(lowest,p->y-updated.plane.origin.y);
        if (diagnosticFrames%120==0) platform::log::Info("arena2d: held floor {} flags {} rewritten {} queued fall {:.2f} lowest feet {:.2f}",heldOnFloor.load(),
            game::Read<uint16_t>(updated.physics+kGroundFlags).value_or(0xFFFF),groundFlagsLost.exchange(0),queuedFall.load(),std::exchange(lowest,0.f));
    }
    else hollow_knight::Tick(dt,updated.plane.origin,updated.plane.right,updated.config.visualScale,updated.config.entryHeight,camera);
    if (updated.portable && !updated.config.terraria) {
        const float pit = updated.config.pitFloorHeight;
        const auto ground = hollow_knight::SupportHeight(*p);
        // Drop support immediately when a platform disappears. Never pull a
        // jumping player up onto the underside of an overhead platform.
        const float support = ground && *ground <= p->y + .1f ? std::max(pit, *ground) : pit;
        std::lock_guard lock(liveMutex);
        live.plane.support = support > pit+.1f ? std::min(support, live.plane.ceiling) : pit-(live.held ? 0.f : .35f);
        if (live.held) HoldGrounded(updated.physics);
    }
    if (!scenery.valid()) { Leave(true); status = "Arena scenery unloaded; restored 3D gameplay."; return; }
    // Radiance removes the sky slab. Its backdrop is scenery, never a falling
    // Troll donor; keep it at the authored anchor even when native motion sleeps.
    if(auto at=game::Position(scenery.chr); at && std::abs(at->y-s.sceneryAt.y)>.01f) {
        at->y=s.sceneryAt.y;
        game::SetPosition(scenery.chr,*at);
    }
    if (const auto health = game::Hp(scenery.chr); health && (*health)[0]<(*health)[1]) game::SetHp(scenery.chr,(*health)[1]);
}
void SetCameraOverride(const std::optional<CameraOverride>& o) {
    std::lock_guard lock(cameraMutex);
    cameraOverride = o;
}

void SetCameraShake(float right, float up) {
    std::lock_guard lock(cameraMutex);
    cameraShake = {right, up};
    cameraShakeAt = std::chrono::steady_clock::now();
}

void SetCameraShift(float right, float up, float forward) {
    std::lock_guard lock(cameraMutex);
    cameraShift = {right, up, forward};
    cameraShiftAt = std::chrono::steady_clock::now();
}

bool InstallHooks(std::string& why) { return Install(why); }

static void RefreshNpcMotor(uintptr_t chr, const std::optional<game::Vec3>& velocity, const std::shared_ptr<mhw::FlightMotor>& motor) {
    std::lock_guard lock(npcMotorMutex);
    const ULONGLONG now = GetTickCount64();
    std::erase_if(npcMotors, [&](const NpcMotor& m) { return m.chr != chr && now - m.stamp > kNpcMotorExpiryMs; });
    const auto it = std::find_if(npcMotors.begin(), npcMotors.end(), [chr](const NpcMotor& m) { return m.chr == chr; });
    if (!velocity || !std::isfinite(velocity->x) || !std::isfinite(velocity->z)) {
        if (it != npcMotors.end()) npcMotors.erase(it);
    } else {
        const uintptr_t physics = game::PhysicsModule(chr);
        if (!physics) {
            if (it != npcMotors.end()) npcMotors.erase(it);
        } else if (it != npcMotors.end()) {
            it->physics = physics;
            it->velocity = *velocity;
            it->motor = motor;
            it->stamp = now;
        } else {
            npcMotors.push_back({chr, physics, *velocity, {}, false, now, motor});
            const uintptr_t player = game::PhysicsModule(game::MainPlayer());
            platform::log::Info("arena2d: npc motor on chr {:X} physics {:X} proxies {:X} / {:X}; player physics {:X} proxies {:X} / {:X}",
                                chr, physics, game::Read<uintptr_t>(physics + 0x98).value_or(0), game::Read<uintptr_t>(physics + 0xA0).value_or(0),
                                player, player ? game::Read<uintptr_t>(player + 0x98).value_or(0) : 0, player ? game::Read<uintptr_t>(player + 0xA0).value_or(0) : 0);
        }
    }
    npcMotorCount.store(int(npcMotors.size()), std::memory_order_release);
}

void SetNpcMotor(uintptr_t chr, const std::shared_ptr<mhw::FlightMotor>& motor) {
    RefreshNpcMotor(chr, motor ? std::optional(game::Vec3{}) : std::nullopt, motor);
}
void SetNpcVelocity(uintptr_t chr, const std::optional<game::Vec3>& velocity) { RefreshNpcMotor(chr, velocity, nullptr); }

std::optional<game::Vec3> NpcVelocityApplied(uintptr_t chr) {
    std::lock_guard lock(npcMotorMutex);
    for (const auto& m : npcMotors)
        if (m.chr == chr && m.seen) return m.applied;
    return std::nullopt;
}

bool ReadPad(Pad& out) {
    // the launcher-owned reader (launch_bosslab.bat) is preferred; it may not be mapped until the first call
    static ULONGLONG nextTry = 0;
    if (!(externalPads && padLock) && GetTickCount64() >= nextTry) {
        nextTry = GetTickCount64() + 5000;
        StartPadReader();
    }
    const bool injecting = GetTickCount64() < padInjectUntil.load();
    for (DWORD slot = 0; slot < XUSER_MAX_COUNT; ++slot) {
        XINPUT_STATE st{};
        if (ReadGamePad(slot, &st) != ERROR_SUCCESS) continue;
        const auto& g = st.Gamepad;
        out = {g.wButtons, g.bLeftTrigger, g.bRightTrigger, g.sThumbLX, g.sThumbLY, g.sThumbRX, g.sThumbRY};
        if (injecting) out.buttons |= padInject.load();
        return true;
    }
    if (injecting && padInjectForce.load()) { out = Pad{}; out.buttons = padInject.load(); return true; }
    return false;
}

namespace {
using PadCapsFn = DWORD(WINAPI*)(DWORD, DWORD, XINPUT_CAPABILITIES*);
PadCapsFn padCapsOriginal = nullptr;
std::atomic<unsigned> padCapsCalls{0};
DWORD WINAPI PretendCaps(DWORD slot, DWORD flags, XINPUT_CAPABILITIES* caps) {
    ++padCapsCalls;
    const DWORD result = padCapsOriginal(slot, flags, caps);
    if (result == ERROR_SUCCESS || slot || !caps || !padPretend.load()) return result;
    *caps = XINPUT_CAPABILITIES{};
    caps->Type = XINPUT_DEVTYPE_GAMEPAD; caps->SubType = XINPUT_DEVSUBTYPE_GAMEPAD;
    caps->Gamepad.wButtons = 0xF3FF; caps->Gamepad.bLeftTrigger = caps->Gamepad.bRightTrigger = 0xFF;
    caps->Gamepad.sThumbLX = caps->Gamepad.sThumbLY = caps->Gamepad.sThumbRX = caps->Gamepad.sThumbRY = -64;
    return ERROR_SUCCESS;
}
}  // namespace

void PretendPad(bool on) {
    for (const wchar_t* dll : {L"xinput1_4.dll", L"xinput1_3.dll", L"xinput9_1_0.dll"})
        if (const HMODULE m = padCapsOriginal ? nullptr : GetModuleHandleW(dll))
            if (void* f = reinterpret_cast<void*>(GetProcAddress(m, "XInputGetCapabilities"));
                f && MH_CreateHook(f, reinterpret_cast<void*>(&PretendCaps), reinterpret_cast<void**>(&padCapsOriginal)) == MH_OK) {
                MH_EnableHook(f);
                platform::log::Info("arena2d: capabilities of {} hooked", dll == std::wstring(L"xinput1_4.dll") ? "xinput1_4" : "an older xinput");
            }
    platform::log::Info("arena2d: {} capability queries so far", padCapsCalls.load());
    std::string why;
    const bool ok = Install(why);
    if (ok) padPretend = on;
    platform::log::Info("arena2d: pretend pad {} ({}{}), {} polls of slot 0 so far", on, ok ? "hooked" : "no hook: ", why, padCalls.load());
}

namespace {
bool PadConnected() {
    std::lock_guard lock(padMutex);
    for (const auto& s : padSamples) if (s.time && s.result == ERROR_SUCCESS && GetTickCount64() - s.time < 500) return true;
    return false;
}
// Without a pad the game misses a short press: the key of the same action instead (the game's defaults). Only the item and the flask:
// the game takes M, Esc and F by itself even inside an Event state, a second press would close the menu again.
}  // namespace
bool PressKey(uint16_t button, int ms) {
    const WORD vk = button == 0x0001 ? 'G' : button == 0x4000 ? '1' : 0;
    DWORD pid = 0;
    GetWindowThreadProcessId(GetForegroundWindow(), &pid);
    if (!vk || pid != GetCurrentProcessId()) return false;
    std::thread([scan = WORD(MapVirtualKeyW(vk, MAPVK_VK_TO_VSC)), ms] {
        auto send = [&](DWORD up) { INPUT i{}; i.type = INPUT_KEYBOARD; i.ki.wScan = scan; i.ki.dwFlags = KEYEVENTF_SCANCODE | up; SendInput(1, &i, sizeof(i)); };
        send(KEYEVENTF_KEYUP);  // it may still be held from the press that asked for this
        Sleep(40); send(0); Sleep(DWORD(ms)); send(KEYEVENTF_KEYUP);
    }).detach();
    return true;
}

bool InjectPad(uint16_t buttons, int ms, bool force) {
    std::string why;
    if (!Install(why)) return false;
    if (force && !PadConnected() && PressKey(buttons, ms)) return true;
    padInjectForce = force;
    padInject = buttons;
    padInjectUntil = GetTickCount64() + ULONGLONG(ms);
    return true;
}

}  // namespace nbl::lab::arena2d
