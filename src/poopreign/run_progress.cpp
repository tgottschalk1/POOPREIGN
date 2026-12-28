#include "poopreign/run_progress.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <nlohmann/json.hpp>

namespace nbl::poopreign {
namespace {
RunProgress g_progress;
progress::Constants g_constants;
std::filesystem::path g_file;
double g_unsaved = 0;
}  // namespace

const RunProgress& Progress() { return g_progress; }

namespace progress {

Constants Constants::FromJson(const nlohmann::json& roguelike) {
    Constants c;
    if (!roguelike.is_object() || !roguelike.contains("coefficient")) return c;
    const auto& j = roguelike["coefficient"];
    c.perMinute = std::max(0., j.value("per_minute", c.perMinute));
    c.perLoop = std::max(1., j.value("per_loop", c.perLoop));
    c.saveEverySeconds = std::max(1., j.value("save_every_seconds", c.saveEverySeconds));
    return c;
}

double Coefficient(const Constants& c, double seconds, int loop) {
    return (1 + c.perMinute * std::max(0., seconds) / 60) * std::pow(c.perLoop, std::max(1, loop) - 1);
}

RunProgress Advance(const Constants& c, RunProgress p, const Sample& s, double dt) {
    p.inExpedition = s.inExpedition;
    p.solo = s.solo;
    p.loop = std::max(1, s.loop);
    if (s.inExpedition) p.day = std::clamp(s.day, 1, 3);
    if (s.inExpedition && !s.loading && !s.paused && !s.dead && dt > 0) p.seconds += std::min(dt, .25);
    p.coefficient = Coefficient(c, p.seconds, p.loop);
    return p;
}

bool Save() {
    g_unsaved = 0;
    if (g_file.empty()) return false;
    std::error_code ec;
    std::filesystem::create_directories(g_file.parent_path(), ec);
    auto tmp = g_file;
    tmp += ".tmp";
    {
        std::ofstream out(tmp, std::ios::binary | std::ios::trunc);
        out << nlohmann::json{{"version", 1}, {"seconds", g_progress.seconds}, {"loop", g_progress.loop}, {"day", g_progress.day}}.dump(1);
        if (!out.good()) return false;
    }
    std::filesystem::rename(tmp, g_file, ec);
    return !ec;
}

void Configure(const Constants& c, const std::filesystem::path& saveFile) {
    g_constants = c;
    g_file = saveFile;
    g_progress = {};
    std::ifstream in(saveFile, std::ios::binary);
    if (in) {
        const auto j = nlohmann::json::parse(in, nullptr, false);
        if (j.is_object()) try {
            const double seconds = j.value("seconds", 0.);
            g_progress.seconds = std::isfinite(seconds) ? std::max(0., seconds) : 0;
            g_progress.loop = std::max(1, j.value("loop", 1));
            g_progress.day = std::clamp(j.value("day", 1), 1, 3);
        } catch (const nlohmann::json::exception&) { g_progress = {}; }
    }
    g_progress.coefficient = Coefficient(c, g_progress.seconds, g_progress.loop);
}

void Update(const Sample& s, double dt) {
    const int loop = g_progress.loop;
    const double before = g_progress.seconds;
    g_progress = Advance(g_constants, g_progress, s, dt);
    g_unsaved += g_progress.seconds - before;
    if (g_progress.loop != loop || g_unsaved >= g_constants.saveEverySeconds) Save();
}

void Follow(double seconds) {
    if (std::abs(g_progress.seconds - seconds) > 2) g_progress.seconds = seconds;
}

void Reset() {
    g_progress = {};
    Save();
}

}  // namespace progress
}  // namespace nbl::poopreign
