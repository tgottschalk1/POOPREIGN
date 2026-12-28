#include "game/spawner.hpp"

#include <format>

#include "game/layout.hpp"
#include "game/chars.hpp"
#include "game/memory.hpp"
#include "game/rtti.hpp"
#include "platform/log.hpp"

namespace nbl::game {

namespace log = platform::log;

namespace {
template <typename T>
bool Write(uintptr_t addr, const T& v) {
    return IsPlausiblePointer(addr) && SafeCopy(reinterpret_cast<void*>(addr), &v, sizeof(T));
}
bool IsChr(uintptr_t p) {
    return p && (rtti::Is(p, "EnemyIns@CS") || rtti::Is(p, "ChrIns@CS") || rtti::Is(p, "PlayerIns@CS"));
}
}  // namespace

bool Spawner::request(const SpawnRequest& r, std::string* why) {
    const uintptr_t c = DebugCreator();
    const Layout& l = L();
    if (!c) {
        if (why) *why = "debug character creator not found (discovery incomplete)";
        return false;
    }
    if(!chars::EnsureDebugCapacity(256,why) && chars::DebugRoom()<4)return false;  // it only grows while empty: until then its free places do
    if (Read<uint8_t>(c + static_cast<size_t>(l.creatorSpawn)).value_or(1) != 0) {
        if (why) *why = "creator busy (spawn flag already set)";
        return false;
    }
    const uintptr_t init = c + static_cast<size_t>(l.creatorInit);
    wchar_t name[0x20]{};
    for (size_t i = 0; i < r.model.size() && i < 0x1F; ++i) name[i] = static_cast<wchar_t>(r.model[i]);
    const float pos[4] = {r.pos.x, r.pos.y, r.pos.z, 0.0f};
    bool ok = SafeCopy(reinterpret_cast<void*>(init + static_cast<size_t>(l.initPos)), pos, sizeof(pos));
    ok = ok && Write<int32_t>(init + static_cast<size_t>(l.initNpcParam), r.npcParam);
    ok = ok && Write<int32_t>(init + static_cast<size_t>(l.initThinkParam), r.thinkParam);
    ok = ok && Write<int32_t>(init + static_cast<size_t>(l.initEventEntity), 0);
    ok = ok && Write<int32_t>(init + static_cast<size_t>(l.initTalkId), 0);
    ok = ok && SafeCopy(reinterpret_cast<void*>(init + static_cast<size_t>(l.initName)), name, sizeof(name));
    ok = ok && Write<int32_t>(init + static_cast<size_t>(l.initCharaInit), r.charaInitParam);
    if (!ok) {
        if (why) *why = "writing the creator's init data failed";
        return false;
    }
    // A retired debug slot may reuse both its pointer and handle. Clear the
    // creator's verified output field before each request; pointer inequality
    // cannot distinguish a fresh character from an earlier freed allocation.
    if(!Write<uintptr_t>(c + static_cast<size_t>(l.creatorLastCreated),0)) {
        if(why)*why="clearing the creator output failed";
        return false;
    }
    before_ = 0;
    if (!Write<uint8_t>(c + static_cast<size_t>(l.creatorSpawn), 1)) {
        if (why) *why = "setting the spawn flag failed";
        return false;
    }
    state_ = State::Waiting;
    frames_ = 0;
    ++total_;
    log::Info("spawn #{}: {} npcParam {} think {} charaInit {} at ({:.2f}, {:.2f}, {:.2f})", total_, r.model, r.npcParam,
              r.thinkParam, r.charaInitParam, r.pos.x, r.pos.y, r.pos.z);
    return true;
}

Spawner::State Spawner::poll(uintptr_t& out, std::string* why) {
    if (state_ != State::Waiting) return state_;
    const uintptr_t c = DebugCreator();
    const Layout& l = L();
    ++frames_;
    const uintptr_t last = c ? Read<uintptr_t>(c + static_cast<size_t>(l.creatorLastCreated)).value_or(0) : 0;
    if (last && last != before_ && IsChr(last)) {
        out = last;
        state_ = State::Done;
        log::Info("spawn #{}: character 0x{:X} after {} frame(s), handle 0x{:016X}", total_, last, frames_, Handle(last));
        return state_;
    }
    if (frames_ > 600) {  // ~10 s: a slow first load of a model still fits, anything longer is a failure
        const bool flag = c && Read<uint8_t>(c + static_cast<size_t>(l.creatorSpawn)).value_or(0) != 0;
        if (why) *why = std::format("no character after {} frames (spawn flag {}; last created 0x{:X})", frames_,
                                    flag ? "still set" : "cleared", last);
        if (flag && c) Write<uint8_t>(c + static_cast<size_t>(l.creatorSpawn), 0);
        state_ = State::Failed;
    }
    return state_;
}

}  // namespace nbl::game
