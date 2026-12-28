#pragma once
// Recurring tasks on the game's own task system, so Boss Lab logic runs on the game's frame. Mirrors
// fromsoftware-rs `shared/src/task.rs` RecurringTask (vtable: get_runtime_class, destructor, execute).
#include <cstdint>

namespace nbl::game::task {

using FrameFn = void (*)(float deltaSeconds);

// Registers `fn` in the given CSTaskGroupIndex (see layout.hpp). Up to 4 tasks. Requires the CSTask singleton.
bool Register(uint32_t group, FrameFn fn, const char* name);

}  // namespace nbl::game::task
