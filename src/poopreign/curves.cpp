#include "poopreign/curves.hpp"

#include <algorithm>
#include <cmath>
#include <fstream>

namespace nbl::poopreign {

float Curve::Eval(float loop) const {
    if (points.empty()) return 0;
    float v;
    if (loop <= points.front().first) {
        v = points.front().second;
    } else if (loop >= points.back().first) {
        const auto& [x1, y1] = points.back();
        float slope = 0;
        if (points.size() > 1) {
            const auto& [x0, y0] = points[points.size() - 2];
            slope = x1 > x0 ? (y1 - y0) / (x1 - x0) : 0;
        }
        const float d = loop - x1;
        switch (after) {
            case After::Clamp: v = y1; break;
            case After::Linear: v = y1 + slope * d; break;
            case After::Soft:  // keeps the last slope at first, then levels off toward max (or y1 + 3 x slope)
                if (std::isfinite(max) && max > y1 && slope > 0) v = max - (max - y1) * std::exp(-slope * d / (max - y1));
                else v = y1 + slope * d;
                break;
        }
    } else {
        v = points.back().second;
        for (size_t i = 1; i < points.size(); ++i)
            if (loop <= points[i].first) {
                const auto& [x0, y0] = points[i - 1];
                const auto& [x1, y1] = points[i];
                v = y0 + (y1 - y0) * (loop - x0) / std::max(1e-6f, x1 - x0);
                break;
            }
    }
    return std::clamp(v, min, max);
}

Curve Curve::Parse(const nlohmann::json& j) {
    Curve c;
    for (const auto& p : j.at("points")) c.points.push_back({p.at(0).get<float>(), p.at(1).get<float>()});
    std::sort(c.points.begin(), c.points.end());
    const std::string after = j.value("after", std::string("clamp"));
    c.after = after == "linear" ? After::Linear : after == "soft" ? After::Soft : After::Clamp;
    if (j.contains("min")) c.min = j["min"].get<float>();
    if (j.contains("max")) c.max = j["max"].get<float>();
    return c;
}

float Curves::Get(const std::string& name, int loop, float fallback) const {
    const auto it = curves.find(name);
    return it == curves.end() || it->second.points.empty() ? fallback : it->second.Eval(float(loop));
}

void Curves::Load(const nlohmann::json& curvesDoc, const nlohmann::json& configDoc) {
    curves.clear();
    const auto list = curvesDoc.value("curves", nlohmann::json::object());  // items() on a temporary dangles
    for (const auto& [name, j] : list.items()) {
        try {
            curves[name] = Curve::Parse(j);
        } catch (const std::exception& e) {
            errors.push_back("curve " + name + ": " + e.what());
        }
    }
    const auto perf = configDoc.value("performance", nlohmann::json::object());
    performance.maxDllActors = perf.value("max_dll_actors", performance.maxDllActors);
    performance.maxRoamingGroups = perf.value("max_roaming_groups", performance.maxRoamingGroups);
    performance.maxFieldBosses = perf.value("max_extra_field_bosses", performance.maxFieldBosses);
    performance.maxPoiExtraGroups = perf.value("max_poi_extra_groups", performance.maxPoiExtraGroups);
}

Curves Curves::LoadFiles(const std::filesystem::path& dataDir) {
    Curves c;
    auto read = [&](const char* name) {
        std::ifstream in(dataDir / name);
        if (!in) {
            c.errors.push_back(std::string("missing ") + name);
            return nlohmann::json::object();
        }
        try {
            return nlohmann::json::parse(in, nullptr, true, true);
        } catch (const std::exception& e) {
            c.errors.push_back(std::string(name) + ": " + e.what());
            return nlohmann::json::object();
        }
    };
    c.Load(read("curves.json"), read("config.json"));
    return c;
}

}  // namespace nbl::poopreign
