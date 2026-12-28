#include "game/singleton_scan.hpp"

#include <algorithm>
#include <array>
#include <cstring>
#include <optional>

namespace nbl::game::scan {

namespace {

constexpr uint8_t kCall = 0xE8, kMovEdx = 0xBA, kJneShort = 0x75;
constexpr std::array<uint8_t, 2> kJne{0x0F, 0x85};
constexpr std::array<uint8_t, 3> kLeaRcx{0x48, 0x8D, 0x0D}, kLeaR8{0x4C, 0x8D, 0x05}, kLeaR9{0x4C, 0x8D, 0x0D},
    kMovR9{0x4C, 0x8B, 0xC8};
constexpr uint8_t kRexW = 0x48, kRexWrxb = 0x4F;
constexpr uint8_t kRexMask = static_cast<uint8_t>(~(kRexWrxb ^ kRexW));

enum class Op : uint8_t { MovEdx, LeaRcx, LeaR8, LeaR9, MovR9 };
struct Ins {
    Op op;
    uint32_t pos;
    uint32_t next() const { return pos + (op == Op::MovEdx ? 5u : op == Op::MovR9 ? 3u : 7u); }
};

bool Match(std::span<const uint8_t> t, size_t pos, const auto& pat) {
    return pos + pat.size() <= t.size() && std::memcmp(t.data() + pos, pat.data(), pat.size()) == 0;
}

std::optional<uint32_t> CondJump(std::span<const uint8_t> t, uint32_t pos) {
    if (pos >= 2 && t[pos - 2] == kJneShort) return pos - 2;
    if (pos >= 6 && Match(t, pos - 6, kJne)) return pos - 6;
    return std::nullopt;
}

// `mov reg, [rip+disp32]; test reg, reg; jne` ending at `jnePos`. Returns the position of the mov's disp32.
std::optional<uint32_t> TestAndMov(std::span<const uint8_t> t, uint32_t jnePos) {
    if (jnePos < 3) return std::nullopt;
    const uint32_t pos = jnePos - 3;
    const uint8_t rex = t[pos], modrm = t[pos + 2];
    const uint8_t rexb = rex & 1, mod = modrm & 0xC0, r1 = modrm & 7, r2 = (modrm >> 3) & 7;
    if ((rex & kRexMask) != kRexW || mod != 0xC0 || r1 != r2) return std::nullopt;
    for (uint32_t pad = 0; pad <= 3; ++pad) {
        if (pos < 7 + pad) return std::nullopt;
        const uint32_t p = pos - 7 - pad;
        const uint8_t mrex = t[p], mmodrm = t[p + 2];
        if ((mrex & kRexMask) == kRexW && (mmodrm & 0xC0) == 0 && (mmodrm & 7) == 5 && ((mrex >> 2) & 1) == rexb &&
            ((mmodrm >> 3) & 7) == r1)
            return p + 3;
    }
    return std::nullopt;
}

uint32_t RipTarget(std::span<const uint8_t> t, uint32_t textRva, uint32_t dispPos) {
    int32_t disp;
    std::memcpy(&disp, t.data() + dispPos, 4);
    return static_cast<uint32_t>(textRva + dispPos + 4 + disp);
}

enum class Kind { None, Derived, Fd4 };
struct Candidate {
    Kind kind = Kind::None;
    uint32_t pos = 0;      // first instruction of the 4-instruction group
    uint32_t capture = 0;  // Derived: position of lea r9 disp32 (name string)
};

Candidate Classify(std::span<const uint8_t> t, uint32_t movEdxPos) {
    std::vector<Ins> ins{{Op::MovEdx, movEdxPos}};
    ins.reserve(4);
    while (ins.size() < 4) {  // forward
        const uint32_t n = ins.back().next();
        if (n + 3 > t.size()) return {};
        if (Match(t, n, kLeaRcx)) ins.push_back({Op::LeaRcx, n});
        else if (Match(t, n, kLeaR8)) ins.push_back({Op::LeaR8, n});
        else if (Match(t, n, kLeaR9)) ins.push_back({Op::LeaR9, n});
        else if (Match(t, n, kMovR9)) ins.push_back({Op::MovR9, n});
        else if (t[n] == kCall) break;
        else return {};
    }
    while (ins.size() < 4) {  // backward
        const uint32_t p = ins.front().pos;
        if (p < 7) return {};
        const uint32_t prev = p - 7;
        if (Match(t, prev, kLeaRcx)) ins.insert(ins.begin(), {Op::LeaRcx, prev});
        else if (Match(t, prev, kLeaR8)) ins.insert(ins.begin(), {Op::LeaR8, prev});
        else if (Match(t, prev, kLeaR9)) ins.insert(ins.begin(), {Op::LeaR9, prev});
        else if (Match(t, prev + 4, kMovR9)) ins.insert(ins.begin(), {Op::MovR9, prev + 4});
        else return {};
    }
    unsigned mask = 0;
    uint32_t r9 = 0;
    for (const Ins& i : ins) {
        if (i.op == Op::LeaRcx) mask |= 1;
        if (i.op == Op::LeaR8) mask |= 2;
        if (i.op == Op::LeaR9) { mask |= 4; r9 = i.pos + 3; }
        if (i.op == Op::MovR9) mask |= 8;
    }
    if (mask == 7) return {Kind::Derived, ins[0].pos, r9};
    if (mask == 11) return {Kind::Fd4, ins[0].pos, 0};
    return {};
}

}  // namespace

Result ScanSingletons(std::span<const uint8_t> t, uint32_t textRva, uint32_t dataRva, uint32_t dataSize) {
    Result r;
    auto inData = [&](uint32_t rva) { return rva >= dataRva && rva - dataRva < dataSize && rva % 8 == 0; };
    auto seenDerived = [&](uint32_t a) {
        return std::any_of(r.derived.begin(), r.derived.end(), [&](const auto& d) { return d.staticRva == a; });
    };
    auto seenFd4 = [&](uint32_t a) {
        return std::any_of(r.fd4.begin(), r.fd4.end(), [&](const auto& d) { return d.staticRva == a; });
    };

    for (size_t i = 0; i < t.size(); ++i) {
        if (t[i] != kMovEdx) continue;
        const Candidate c = Classify(t, static_cast<uint32_t>(i));
        if (c.kind == Kind::Derived) {
            const auto j = CondJump(t, c.pos);
            if (!j) continue;
            const auto m = TestAndMov(t, *j);
            if (!m) continue;
            const uint32_t addr = RipTarget(t, textRva, *m);
            if (inData(addr) && !seenDerived(addr)) r.derived.push_back({addr, RipTarget(t, textRva, c.capture)});
        } else if (c.kind == Kind::Fd4) {
            for (uint32_t pad = 0; pad <= 1; ++pad) {
                if (c.pos < 5 + pad) break;
                const uint32_t call = c.pos - (5 + pad);
                if (t[call] != kCall) continue;
                if (call < 7) break;
                const uint32_t lea = call - 7;
                if (!Match(t, lea, kLeaRcx)) continue;
                const auto j = CondJump(t, lea);
                if (!j) continue;
                const auto m = TestAndMov(t, *j);
                if (!m) continue;
                const uint32_t addr = RipTarget(t, textRva, *m);
                if (!inData(addr) || seenFd4(addr)) break;
                if (r.getNameRva == 0) {
                    const uint32_t fn = RipTarget(t, textRva, call + 1);
                    if (fn < textRva || fn - textRva >= t.size()) break;  // as in find.rs: skip candidate
                    r.getNameRva = fn;
                }
                r.fd4.push_back({addr, RipTarget(t, textRva, lea + 3)});
                break;
            }
        }
    }
    return r;
}

}  // namespace nbl::game::scan
