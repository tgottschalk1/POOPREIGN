#include "game/params.hpp"

#include <algorithm>
#include <cstring>
#include <filesystem>
#include <format>
#include <fstream>
#include <map>
#include <mutex>
#include <unordered_map>
#include <nlohmann/json.hpp>
#include "game/memory.hpp"
#include "game/rtti.hpp"
#include "game/singleton.hpp"
#include "platform/log.hpp"

namespace nbl::game::params {
namespace {
namespace fs = std::filesystem;

struct Field { int offset = 0, bit = -1, bits = 0; std::string type; };
struct Check { int row; std::string field; double value; };
struct Def {
    int rowSize = 0, count = 0, last = 0;
    std::vector<int> first;
    std::unordered_map<std::string, Field> fields;
    std::vector<Check> checks;
};
struct Table {
    uintptr_t header = 0;
    std::unordered_map<int, uintptr_t> rows;  // row id -> row data
    std::vector<int> ids;
    bool verified = false;
};

std::mutex g_mutex;
std::map<std::string, Def> g_defs;
std::map<std::string, Table> g_tables;
std::map<std::tuple<std::string, int, std::string>, int64_t> g_original;

int Size(const std::string& t) {
    if (t == "s8" || t == "u8" || t == "dummy8") return 1;
    if (t == "s16" || t == "u16") return 2;
    if (t == "s64" || t == "u64" || t == "f64") return 8;
    return 4;
}

// A PARAM image in memory: u16 row count at +0x0A, rows {s32 id, pad, s64 data offset, s64 name offset} from +0x40
// (the 64-bit ER / NR layout). True when `h` is the table `def` describes.
bool Matches(uintptr_t h, const Def& def) {
    const auto count = Read<uint16_t>(h + 0x0A);
    if (!count || *count != uint16_t(def.count)) return false;  // u16 wraps for huge tables: the ids decide
    for (size_t i = 0; i < def.first.size(); ++i) {
        const auto id = Read<int32_t>(h + 0x40 + i * 0x18);
        if (!id || *id != def.first[i]) return false;
    }
    const auto lastId = Read<int32_t>(h + 0x40 + size_t(def.count - 1) * 0x18);
    return lastId && *lastId == def.last;
}

std::string CapName(uintptr_t cap) {
    const auto text = ReadPtr(cap + 0x18);
    const auto len = Read<uint64_t>(cap + 0x28);
    if (!text || !len || *len == 0 || *len > 64) return {};
    std::string out;
    for (uint64_t i = 0; i < *len; ++i) {
        const auto ch = Read<uint16_t>(*text + uintptr_t(i) * 2);
        if (!ch || *ch < 0x20 || *ch > 0x7E) return {};
        out += char(*ch);
    }
    return out;
}

uintptr_t FindHeader(uintptr_t obj, const Def& def, int depth) {
    for (uintptr_t o = 0; o < 0x100; o += 8) {
        const auto p = ReadPtr(obj + o);
        if (!p) continue;
        if (Matches(*p, def)) return *p;
        if (depth > 1)
            if (const uintptr_t h = FindHeader(*p, def, depth - 1)) return h;
    }
    return 0;
}

std::optional<int64_t> ReadField(uintptr_t row, const Field& f) {
    const uintptr_t a = row + uintptr_t(f.offset);
    int64_t v = 0;
    if (f.type == "s8") { const auto x = Read<int8_t>(a); if (!x) return std::nullopt; v = *x; }
    else if (f.type == "u8" || f.type == "dummy8") { const auto x = Read<uint8_t>(a); if (!x) return std::nullopt; v = *x; }
    else if (f.type == "s16") { const auto x = Read<int16_t>(a); if (!x) return std::nullopt; v = *x; }
    else if (f.type == "u16") { const auto x = Read<uint16_t>(a); if (!x) return std::nullopt; v = *x; }
    else if (f.type == "u32") { const auto x = Read<uint32_t>(a); if (!x) return std::nullopt; v = *x; }
    else if (f.type == "f32") { const auto x = Read<float>(a); if (!x) return std::nullopt; v = int64_t(*x); }
    else { const auto x = Read<int32_t>(a); if (!x) return std::nullopt; v = *x; }
    if (f.bits > 0) v = (v >> f.bit) & ((int64_t(1) << f.bits) - 1);
    return v;
}

bool WriteField(uintptr_t row, const Field& f, int64_t value) {
    void* a = reinterpret_cast<void*>(row + uintptr_t(f.offset));
    if (!IsPlausiblePointer(uintptr_t(a))) return false;
    if (f.bits > 0) {
        const auto cur = Read<uint32_t>(uintptr_t(a));
        if (!cur) return false;
        const int width = Size(f.type) * 8;
        const uint32_t mask = uint32_t(((uint64_t(1) << f.bits) - 1) << f.bit) & (width >= 32 ? 0xFFFFFFFFu : ((1u << width) - 1));
        const uint32_t v = (*cur & ~mask) | ((uint32_t(value) << f.bit) & mask);
        return SafeCopy(a, &v, size_t(Size(f.type)));
    }
    if (f.type == "f32") { const float x = float(value); return SafeCopy(a, &x, 4); }
    const int n = Size(f.type);
    return SafeCopy(a, &value, size_t(n));  // little endian: the low bytes
}
}  // namespace

bool Init(const std::wstring& root) {
    std::ifstream in(fs::path(root) / "data/poopreign/params.json");
    if (!in) {
        platform::log::Warn("params: data/poopreign/params.json missing");
        return false;
    }
    try {
        const auto j = nlohmann::json::parse(in);
        const auto list = j.at("params");
        std::lock_guard lock(g_mutex);
        for (const auto& [name, p] : list.items()) {
            Def d;
            d.rowSize = p.at("row_size").get<int>();
            d.count = p.at("fingerprint").at("count").get<int>();
            d.first = p["fingerprint"].at("first").get<std::vector<int>>();
            d.last = p["fingerprint"].at("last").get<int>();
            const auto fields = p.at("fields");
            for (const auto& [fname, f] : fields.items())
                d.fields[fname] = {f.at("offset").get<int>(), f.value("bit", -1), f.value("bits", 0), f.at("type").get<std::string>()};
            for (const auto& c : p.value("checks", nlohmann::json::array()))
                d.checks.push_back({c.at("row").get<int>(), c.at("field").get<std::string>(), c.at("value").get<double>()});
            g_defs[name] = std::move(d);
        }
    } catch (const std::exception& e) {
        platform::log::Warn("params: params.json: {}", e.what());
        return false;
    }
    return true;
}

int Locate(std::string* report) {
    std::lock_guard lock(g_mutex);
    const uintptr_t repo = singletons::Instance("SoloParamRepository");
    if (!repo || !rtti::Vtable("ParamResCap@CS")) {
        if (report) *report = "SoloParamRepository / ParamResCap not available yet";
        return 0;
    }
    // ParamResCap objects referenced from the repository (an array of entries in ER; scanned, not assumed)
    std::vector<uintptr_t> caps;
    for (uintptr_t off = 0; off < 0x10000; off += 8)
        if (const auto p = ReadPtr(repo + off); p && rtti::Is(*p, "ParamResCap@CS") &&
                                                std::find(caps.begin(), caps.end(), *p) == caps.end())
            caps.push_back(*p);
    int found = 0;
    for (auto& [name, def] : g_defs) {
        auto& t = g_tables[name];
        if (t.verified) {
            ++found;
            continue;
        }
        t = {};
        // the res cap named like the param (UTF-16 name at +0x18, length at +0x28 - seen in the layout dump); the PARAM
        // image hangs a few pointers below it (+0x80 -> a file res cap -> ...): a bounded search, the fingerprint decides
        const auto cap = std::find_if(caps.begin(), caps.end(), [&](uintptr_t c) { return CapName(c) == name; });
        if (cap != caps.end()) t.header = FindHeader(*cap, def, 3);
        if (!t.header) continue;
        for (int i = 0; i < def.count; ++i) {
            const auto id = Read<int32_t>(t.header + 0x40 + size_t(i) * 0x18);
            const auto data = Read<int64_t>(t.header + 0x40 + size_t(i) * 0x18 + 8);
            if (!id || !data) break;
            t.rows[*id] = t.header + uintptr_t(*data);
            t.ids.push_back(*id);
        }
        // the paramdef layout must reproduce the regulation's own values before anything may be written
        int ok = 0;
        for (const auto& c : def.checks) {
            const auto row = t.rows.find(c.row);
            const auto f = def.fields.find(c.field);
            if (row == t.rows.end() || f == def.fields.end()) continue;
            if (f->second.type == "f32") {
                const auto v = Read<float>(row->second + uintptr_t(f->second.offset));
                ok += v && std::abs(*v - float(c.value)) < 1e-3f;
            } else if (const auto v = ReadField(row->second, f->second); v && *v == int64_t(c.value)) {
                ++ok;
            }
        }
        t.verified = int(t.ids.size()) == def.count && ok == int(def.checks.size());
        platform::log::Info("params: {} at {:#x}: {} rows, checks {}/{}{}", name, t.header, t.ids.size(), ok, def.checks.size(),
                            t.verified ? "" : " - NOT VERIFIED, writes refused");
        found += t.verified;
    }
    if (report) *report = std::format("{} of {} params verified ({} res caps)", found, g_defs.size(), caps.size());
    // layout diagnosis (once): the first res caps' fields as qwords / UTF-16 text, and what their pointers point to
    static bool dumped = false;
    if (!found && !caps.empty() && !dumped) {
        dumped = true;
        for (size_t c = 0; c < std::min<size_t>(caps.size(), 3); ++c) {
            std::string line;
            for (uintptr_t o = 0; o < 0x100; o += 8) line += std::format(" {:X}:{:x}", o, Read<uint64_t>(caps[c] + o).value_or(0));
            platform::log::Info("params: rescap {} {:#x}{}", c, caps[c], line);
            for (uintptr_t o = 0x08; o < 0x100; o += 8) {
                const auto p = ReadPtr(caps[c] + o);
                if (!p) continue;
                std::string text, words;
                for (int i = 0; i < 32; ++i) {
                    const auto ch = Read<uint16_t>(*p + uintptr_t(i) * 2).value_or(0);
                    if (ch < 0x20 || ch > 0x7E) break;
                    text += char(ch);
                }
                for (uintptr_t k = 0; k < 0x60; k += 8) words += std::format(" {:x}", Read<uint64_t>(*p + k).value_or(0));
                platform::log::Info("params:   +{:X} -> {:#x} '{}'{}", o, *p, text, words);
            }
        }
    }
    return found;
}

bool Ready(const std::string& param) {
    std::lock_guard lock(g_mutex);
    const auto it = g_tables.find(param);
    return it != g_tables.end() && it->second.verified;
}

std::vector<int> RowIds(const std::string& param) {
    std::lock_guard lock(g_mutex);
    const auto it = g_tables.find(param);
    return it == g_tables.end() ? std::vector<int>{} : it->second.ids;
}

std::optional<int64_t> Get(const std::string& param, int row, const std::string& field) {
    std::lock_guard lock(g_mutex);
    const auto t = g_tables.find(param);
    const auto d = g_defs.find(param);
    if (t == g_tables.end() || !t->second.verified || d == g_defs.end()) return std::nullopt;
    const auto r = t->second.rows.find(row);
    const auto f = d->second.fields.find(field);
    if (r == t->second.rows.end() || f == d->second.fields.end()) return std::nullopt;
    return ReadField(r->second, f->second);
}

std::optional<float> GetFloat(const std::string& param, int row, const std::string& field) {
    std::lock_guard lock(g_mutex);
    const auto t = g_tables.find(param);
    const auto d = g_defs.find(param);
    if (t == g_tables.end() || !t->second.verified || d == g_defs.end()) return std::nullopt;
    const auto r = t->second.rows.find(row);
    const auto f = d->second.fields.find(field);
    if (r == t->second.rows.end() || f == d->second.fields.end() || f->second.type != "f32") return std::nullopt;
    return Read<float>(r->second + uintptr_t(f->second.offset));
}

bool Set(const std::string& param, int row, const std::string& field, int64_t value) {
    std::lock_guard lock(g_mutex);
    const auto t = g_tables.find(param);
    const auto d = g_defs.find(param);
    if (t == g_tables.end() || !t->second.verified || d == g_defs.end()) return false;
    const auto r = t->second.rows.find(row);
    const auto f = d->second.fields.find(field);
    if (r == t->second.rows.end() || f == d->second.fields.end()) return false;
    const auto key = std::make_tuple(param, row, field);
    if (!g_original.count(key)) {
        const auto cur = ReadField(r->second, f->second);
        if (!cur) return false;
        g_original[key] = *cur;
    }
    return WriteField(r->second, f->second, value);
}

int RestoreAll() {
    std::lock_guard lock(g_mutex);
    int n = 0;
    for (const auto& [key, value] : g_original) {
        const auto& [param, row, field] = key;
        const auto t = g_tables.find(param);
        const auto d = g_defs.find(param);
        if (t == g_tables.end() || d == g_defs.end()) continue;
        const auto r = t->second.rows.find(row);
        const auto f = d->second.fields.find(field);
        if (r != t->second.rows.end() && f != d->second.fields.end() && WriteField(r->second, f->second, value)) ++n;
    }
    g_original.clear();
    return n;
}

size_t Changed() {
    std::lock_guard lock(g_mutex);
    size_t n = 0;
    for (const auto& [key, value] : g_original) {
        const auto& [param, row, field] = key;
        const auto t = g_tables.find(param);
        const auto d = g_defs.find(param);
        if (t == g_tables.end() || d == g_defs.end()) continue;
        const auto r = t->second.rows.find(row);
        const auto f = d->second.fields.find(field);
        if (r != t->second.rows.end() && f != d->second.fields.end())
            if (const auto v = ReadField(r->second, f->second); v && *v != value) ++n;
    }
    return n;
}

}  // namespace nbl::game::params
