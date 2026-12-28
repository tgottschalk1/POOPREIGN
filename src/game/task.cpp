#include "game/task.hpp"

#include <array>

#include "game/memory.hpp"
#include "game/rva.hpp"
#include "game/singleton.hpp"
#include "platform/log.hpp"

namespace nbl::game::task {

namespace {

struct RecurringTask {
    const void* const* vftable;
    uint64_t unk8;
    FrameFn fn;
};

uintptr_t TaskGetRuntimeClass(RecurringTask*) { return 0; }  // never called by the game (upstream: unimplemented)
void TaskDestructor(RecurringTask*) {}                      // never freed: lives for the process lifetime
void TaskExecute(RecurringTask* self, const uint8_t* data) {
    const float dt = data ? *reinterpret_cast<const float*>(data + 0x08 /* FD4TaskData: FD4Time { vftable; f32 time } */) : 0.0f;
    self->fn(dt);
}

const void* const kVtable[3] = {reinterpret_cast<const void*>(&TaskGetRuntimeClass),
                                reinterpret_cast<const void*>(&TaskDestructor),
                                reinterpret_cast<const void*>(&TaskExecute)};

std::array<RecurringTask, 4> g_tasks{};
size_t g_count = 0;

}  // namespace

bool Register(uint32_t group, FrameFn fn, const char* name) {
    const uintptr_t csTask = singletons::Instance("CSTask");
    if (!csTask || g_count >= g_tasks.size()) {
        platform::log::Error("task: cannot register '{}' (CSTask {:X}, {} registered)", name, csTask, g_count);
        return false;
    }
    // never call into the game unless the function is exactly the one found offline
    const auto* code = reinterpret_cast<const uint8_t*>(Rva(rva::kRegisterTask));
    std::array<uint8_t, rva::kRegisterTaskPrologue.size()> got{};
    if (!SafeCopy(got.data(), code, got.size()) || got != rva::kRegisterTaskPrologue) {
        platform::log::Error("task: RegisterTask at RVA 0x{:X} does not have the expected prologue - not registering '{}'",
                             rva::kRegisterTask, name);
        return false;
    }
    RecurringTask& t = g_tasks[g_count++];
    t = {kVtable, 0, fn};
    using RegisterFn = void (*)(uintptr_t csTaskImp, uint32_t group, RecurringTask* task);
    reinterpret_cast<RegisterFn>(Rva(rva::kRegisterTask))(csTask, group, &t);
    platform::log::Info("task: registered '{}' in task group {}", name, group);
    return true;
}

}  // namespace nbl::game::task
