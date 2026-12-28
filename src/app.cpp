// NightreignBossLab.dll bootstrap (background thread started by DllMain). Nothing touches the game unless the
// running exe is exactly the Nightreign build the RVAs were found for.
#include <windows.h>

#include <exception>
#include <filesystem>
#include <format>

#include "game/memory.hpp"
#include "game/rtti.hpp"
#include "game/rva.hpp"
#include "game/singleton.hpp"
#include "game/task.hpp"
#include "lab/lab.hpp"
#include "platform/d3d12_overlay.hpp"
#include "platform/log.hpp"

namespace nbl::app {

namespace log = platform::log;
namespace fs = std::filesystem;

namespace {
// Called by the game's own code: a C++ exception that leaves these ends the game.
template <class F> void Guarded(const char* what, int& left, F&& f) {
    try { f(); return; }
    catch (const std::exception& e) { if (left > 0) { --left; log::Warn("{}: this frame was given up: {}", what, e.what()); } return; }
    catch (...) {}
    if (left > 0) { --left; log::Warn("{}: this frame was given up: {}", what, "unknown exception"); }
}
void FrameTask(float dt) { static int left = 20; Guarded("tick", left, [&] { lab::Tick(dt); }); }
void DrawOverlay() { static int left = 20; Guarded("overlay", left, [] { lab::Draw(); }); }

// Return addresses of the faulting thread, by the exe's own unwind data. No C++ objects here: __try.
int WalkStack(const CONTEXT* from, uintptr_t* out, int max) {
    int n = 0;
    CONTEXT c = *from;
    __try {
        while (n < max && c.Rip) {
            DWORD64 image = 0;
            const auto entry = RtlLookupFunctionEntry(c.Rip, &image, nullptr);
            if (entry) {
                void* data = nullptr;
                DWORD64 frame = 0;
                RtlVirtualUnwind(UNW_FLAG_NHANDLER, image, c.Rip, entry, &c, &data, &frame, nullptr);
            } else {  // leaf function: the return address is on top
                c.Rip = *reinterpret_cast<const DWORD64*>(c.Rsp);
                c.Rsp += 8;
            }
            if (c.Rip) out[n++] = uintptr_t(c.Rip);
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
    return n;
}

// Diagnostic: log serious exceptions (first chance) with RVAs before the game's own handler ends the process
// silently. C++ exceptions, thread-name and debug-print notifications are ignored; at most 40 entries per run.
LONG CALLBACK LogException(EXCEPTION_POINTERS* ep) {
    static volatile LONG count = 0;
    const DWORD code = ep->ExceptionRecord->ExceptionCode;
    if (code == 0xE06D7363 || code == 0x406D1388 || code == 0x40010006 || code == 0x4001000A || code == DBG_CONTROL_C) return EXCEPTION_CONTINUE_SEARCH;
    const uintptr_t base = game::ModuleBase();
    const auto addr = reinterpret_cast<uintptr_t>(ep->ExceptionRecord->ExceptionAddress);
    const bool inExe = addr >= base && addr < base + 0x7C5D600;
    if (!inExe) return EXCEPTION_CONTINUE_SEARCH;  // our own guarded memory probes fault in system code - expected
    if (InterlockedIncrement(&count) > 40) return EXCEPTION_CONTINUE_SEARCH;
    std::string extra;
    if (code == EXCEPTION_ACCESS_VIOLATION && ep->ExceptionRecord->NumberParameters >= 2)
        extra = std::format(" ({} 0x{:X})", ep->ExceptionRecord->ExceptionInformation[0] ? "write" : "read", ep->ExceptionRecord->ExceptionInformation[1]);
    const auto* c = ep->ContextRecord;
    log::Error("exception 0x{:08X} at {}{:X}{} | rax {:X} rbx {:X} rcx {:X} rdx {:X} r8 {:X} r9 {:X} rsp {:X}", code, inExe ? "nightreign.exe+0x" : "0x",
               inExe ? addr - base : addr, extra, c->Rax, c->Rbx, c->Rcx, c->Rdx, c->R8, c->R9, c->Rsp);
    uintptr_t frames[16]{};
    std::string stack;
    const int n = WalkStack(c, frames, 16);
    for (int i = 0; i < n; i++) stack += frames[i] >= base && frames[i] < base + 0x7C5D600 ? std::format(" +{:X}", frames[i] - base) : std::format(" {:X}", frames[i]);
    log::Error("  called from:{} | rsi {:X} rdi {:X} r12 {:X} r14 {:X} r15 {:X}", stack, c->Rsi, c->Rdi, c->R12, c->R14, c->R15);
    platform::overlay::ReportGpu();
    return EXCEPTION_CONTINUE_SEARCH;
}

bool ExeMatches(std::string& why) {
    const uintptr_t base = game::ModuleBase();
    const auto* dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(base);
    const auto* nt = reinterpret_cast<const IMAGE_NT_HEADERS64*>(base + dos->e_lfanew);
    why = std::format("TimeDateStamp 0x{:X} (expected 0x{:X}), SizeOfImage 0x{:X} (expected 0x{:X})", nt->FileHeader.TimeDateStamp,
                      game::rva::kExpectedTimeDateStamp, nt->OptionalHeader.SizeOfImage, game::rva::kExpectedSizeOfImage);
    return nt->FileHeader.TimeDateStamp == game::rva::kExpectedTimeDateStamp && nt->OptionalHeader.SizeOfImage == game::rva::kExpectedSizeOfImage;
}
}  // namespace

void Bootstrap(void* module) {
    wchar_t path[MAX_PATH]{};
    GetModuleFileNameW(static_cast<HMODULE>(module), path, MAX_PATH);
    const fs::path dll(path);
    const fs::path root = dll.parent_path().parent_path();  // <project>/bin/NightreignBossLab.dll -> <project>
    fs::create_directories(root / "logs");
    log::Init((root / "logs" / "bosslab.log").wstring());
    wchar_t exe[MAX_PATH]{};
    GetModuleFileNameW(nullptr, exe, MAX_PATH);
    log::Info("==== POOPREIGN {} (with Boss Lab developer tools) ({}) pid {} | exe {} | root {}", NBL_VERSION, __DATE__ " " __TIME__, GetCurrentProcessId(),
              fs::path(exe).string(), root.string());
    std::string why;
    if (!ExeMatches(why)) {
        log::Error("version guard: unsupported nightreign.exe ({}). Boss Lab stays INERT: no hooks, no game memory access.", why);
        return;
    }
    AddVectoredExceptionHandler(1, LogException);
    log::Info("version guard: OK - ELDEN RING NIGHTREIGN 1.3.3 ({})", why);
    platform::overlay::InstallDepthHooks();  // before the renderer creates its depth buffers (RoR2 effect occlusion)
    if (!game::singletons::Initialize(180000)) {
        log::Error("bootstrap: singletons unavailable - inert");
        return;
    }
    for (const char* cls : {"WorldChrManImp@CS", "PlayerIns@CS", "EnemyIns@CS", "ChrIns@CS", "CSDebugChrCreator@CS",
                            "CSChrDataModule@CS", "CSChrPhysicsModule@CS", "CSFeManImp@CS"})
        game::rtti::Vtable(cls);
    lab::Init(root.wstring());
    if (!game::task::Register(game::rva::kTaskGroupFrameBegin, &FrameTask, "boss lab")) {
        log::Error("bootstrap: could not register the frame task - inert");
        return;
    }
    if (!platform::overlay::Install(&DrawOverlay)) log::Warn("bootstrap: overlay hooks failed (no menu; hotkeys still work)");
    log::Info("bootstrap: complete. F1 = POOPREIGN menu (Boss Lab test mode inside) (F2 spawn, F3 despawn, F4 reset fight, F5 heal boss, F6 kill boss, "
              "F7 reset player, F8 invincible, F9 boss AI, F10 arena here, F11 dump creator, F12 reload, PgUp/PgDn select)");
}

}  // namespace nbl::app
