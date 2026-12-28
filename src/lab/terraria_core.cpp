#include "lab/terraria_core.hpp"
#include <windows.h>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <format>
#include <fstream>

namespace nbl::lab::terraria {
namespace {
constexpr uint32_t kMagic = 0x4254524E, kVersion = 3, kFrames = 3, kRing = 64;
constexpr size_t kInput = 256, kStrikes = 512, kHurts = 2048, kSounds = 4096, kFrameAt = 16384, kStride = 131072, kSize = kFrameAt + kStride * kFrames;
constexpr int kMaxNpcs = 200, kMaxProjectiles = 900;
HANDLE ending = nullptr;  // the last worker, while Windows still takes it down
void Fence() { std::atomic_thread_fence(std::memory_order_seq_cst); }

constexpr float kTau = 6.2831853f, kQuarter = kTau / 4;
struct Point { float x, y; };
Point operator+(Point a, Point b) { return {a.x + b.x, a.y + b.y}; }
Point operator*(Point a, float k) { return {a.x * k, a.y * k}; }
Point Turn(Point p, float r) { const float c = std::cos(r), n = std::sin(r); return {p.x * c - p.y * n, p.x * n + p.y * c}; }
float Lerp(float a, float b, float t) { return a + (b - a) * t; }
// 0 at `from`, 1 at `to`, held outside; from may lie above to.
float Ramp(float from, float to, float v) { return std::clamp((v - from) / (to - from), 0.f, 1.f); }

// Colours as the game blends them: rgb is laid on, a is what it hides. a = 0 is pure light.
struct Ink {
    float r = 1, g = 1, b = 1, a = 1;
    Ink operator*(float k) const { return {r * k, g * k, b * k, a * k}; }
    Ink Light(float k = 0) const { return {r, g, b, a * k}; }
};
constexpr Ink kWhite{};
Ink Mix(Ink x, Ink y, float t) { return {Lerp(x.r, y.r, t), Lerp(x.g, y.g, t), Lerp(x.b, y.b, t), Lerp(x.a, y.a, t)}; }
Ink Hsl(float h, float s, float l) {
    h -= std::floor(h);
    const float c = (1 - std::abs(2 * l - 1)) * s, m = l - c / 2;
    auto one = [&](float k) { const float t = std::abs(std::fmod(h * 6 + k, 6.f) - 3) - 1; return m + c * std::clamp(t, 0.f, 1.f); };
    return {one(0), one(4), one(2), 1};
}

// Sheets of the owner's game laid as quads. A sheet that is not there is left out.
struct Pen {
    std::vector<Sprite>& out; const SheetSize& size; bool behind = false;
    struct Cell { int columns = 1, rows = 1, column = 0, row = 0; float inset = 0; };  // inset: rows left out at top and bottom
    static constexpr Point kMiddle{-1e6f, 0};
    std::optional<Size> Of(const std::string& sheet) const { const auto z = size(sheet); return z && z->width > 0 && z->height > 0 ? z : std::nullopt; }
    // Mirroring turns the picture inside its frame; the pivot stays where it is.
    bool Rect(const std::string& sheet, Point at, float x, float y, float w, float h, Point pivot, float turn, Point scale, Ink ink, bool flip) const {
        const auto z = Of(sheet);
        if (!z || w <= 0 || h <= 0) return false;
        const float light = std::max({ink.r, ink.g, ink.b, 0.f}), alpha = std::clamp(std::max(light, ink.a), 0.f, 1.f);
        if (alpha < .004f) return true;
        Sprite s; s.sheet = sheet; s.behind = behind; s.light = ink.a < light * .5f;
        s.u0 = x / float(z->width); s.u1 = (x + w) / float(z->width); s.v0 = y / float(z->height); s.v1 = (y + h) / float(z->height);
        if (flip) std::swap(s.u0, s.u1);
        if (pivot.x == kMiddle.x) pivot = {w / 2, h / 2};
        auto tone = [&](float c) { return uint8_t(std::clamp(c / alpha, 0.f, 1.f) * 255); };
        s.r = tone(ink.r); s.g = tone(ink.g); s.b = tone(ink.b); s.a = uint8_t(alpha * 255);
        const float px[4] = {0, w, w, 0}, py[4] = {0, 0, h, h};
        for (int i = 0; i < 4; i++) {
            const Point p = at + Turn({(px[i] - pivot.x) * scale.x, (py[i] - pivot.y) * scale.y}, turn);
            s.corner[size_t(i) * 2] = p.x; s.corner[size_t(i) * 2 + 1] = p.y;
        }
        out.push_back(std::move(s));
        return true;
    }
    bool Draw(const std::string& sheet, Point at, Cell c = {}, Point pivot = kMiddle, float turn = 0, float scale = 1, Ink ink = {}, bool flip = false, float stretch = 1) const {
        const auto z = Of(sheet);
        if (!z) return false;
        const float w = float(z->width / c.columns), h = float(z->height / c.rows);
        const int column = std::clamp(c.column, 0, c.columns - 1), row = std::clamp(c.row, 0, c.rows - 1);
        return Rect(sheet, at, float(column) * w, float(row) * h + c.inset, w, h - 2 * c.inset, pivot, turn, {scale, scale * stretch}, ink, flip);
    }
    // Links every `step` from a towards b until less than `stop` is left; the last one is cut short when `cut`.
    void Chain(const char* sheet, Point a, Point b, float step, float stop, bool cut = false, float alpha = 1) const {
        const auto z = Of(sheet);
        const float dx = b.x - a.x, dy = b.y - a.y, length = std::hypot(dx, dy);
        if (!z || length > 4000 || length < 1) return;
        const Point way{dx / length, dy / length};
        const float turn = std::atan2(dy, dx) - kQuarter;
        for (float left = length, at = 0; left > stop || cut;) {
            const float part = left > stop ? step : left - stop + step;
            if (part <= 0) break;
            at += part;
            Rect(sheet, a + way * at, 0, 0, float(z->width), std::min(part, float(z->height)), {float(z->width) / 2, float(z->height) / 2}, turn, {1, 1}, kWhite * alpha, false);
            if (left <= stop) break;
            left = length - at;
        }
    }
};
const Npc* Find(const Frame& f, int type, int slot = -1) {
    for (const auto& n : f.npcs) if (n.type == type && (slot < 0 || n.slot == slot)) return &n;
    return nullptr;
}
// Skeletron's hands, Prime's arms: from the wrist towards a point beside the head, then towards the head (ai0 side, ai1 head).
void Bones(const Frame& f, const Npc& n, const Pen& pen) {
    const auto* head = Find(f, n.type == 36 ? 35 : 127, int(n.ai[1]));
    if (!head) return;
    const float side = n.ai[0];
    const char* sheet = n.type == 36 ? "Arm_Bone" : "Arm_Bone_2";
    Point at{n.x - 5 * side, n.y - float(n.height) / 2 + 20};
    for (const bool upper : {false, true}) {
        const float dx = head->x - at.x - (upper ? 50 : 200) * side, dy = head->y - at.y + (upper ? 80 : 130), k = (upper ? 60 : 92) / std::max(1.f, std::hypot(dx, dy));
        at = {at.x + dx * k, at.y + dy * k};
        pen.Draw(sheet, at, {}, Pen::kMiddle, std::atan2(dy, dx) - kQuarter);
        at = {at.x + dx * k / 2, at.y + dy * k / 2};
    }
}
// Where the pupil of a Moon Lord eye sits inside its white.
Point Pupil(const Npc& n, Point aim, float reachX, float reachY) {
    const float dx = aim.x - n.x, dy = aim.y - n.y, d = std::max(1.f, std::hypot(dx, dy)), k = std::min(1.f, d / 400);
    const float x = dx / d, y = dy / d, edge = 1 / std::max(.0001f, std::sqrt(x * x / (reachX * reachX) + y * y / (reachY * reachY)));
    return {n.x + x * edge * k / 2, n.y + y * edge * k / 2};
}
void MoonLord(const Frame& f, const Npc& n, const Pen& pen, Point aim) {
    const Ink ink = kWhite * (1 - float(std::clamp(n.alpha, 0, 255)) / 255);
    const Point at{n.x, n.y};
    const int row = std::max(0, n.frameY);
    if (n.type == 398) {  // upper arms, both halves of the torso, the heart's wreath and the heart
        for (const auto& hand : f.npcs) {
            if (hand.type != 397 || int(hand.ai[3]) != n.slot) continue;
            const float side = hand.ai[2] == 0 ? -1.f : 1.f;
            const Point shoulder{n.x + 220 * side, n.y - 60}, half = (Point{hand.x, hand.y + 76} + shoulder * -1) * .5f;
            const float bend = std::acos(std::min(1.f, std::hypot(half.x, half.y) / 340)) * -side;
            pen.Draw("Extra_14", shoulder, {}, {side < 0 ? 76.f : 172 - 76.f, 66}, std::atan2(half.y, half.x) - bend - kQuarter, 1, ink, side > 0);
        }
        if (const auto z = pen.Of("Extra_13")) {
            pen.Draw("Extra_13", at, {}, {float(z->width), 278}, 0, 1, ink);
            pen.Draw("Extra_13", at, {}, {0, 278}, 0, 1, ink, true);
        }
        pen.Draw("Extra_16", at, {}, {112, 101}, 0, 1, ink);
        pen.Draw("NPC_398", at, {.rows = 5, .row = row}, Pen::kMiddle, 0, 1, ink);
    } else if (n.type == 397) {
        const float side = n.ai[2] == 0 ? -1.f : 1.f; const bool flip = side > 0;
        if (const auto* core = Find(f, 398, int(n.ai[3]))) {
            const Point wrist{n.x, n.y + 76}, half = (Point{core->x + 220 * side, core->y - 60} + wrist * -1) * .5f;
            const float bend = std::acos(std::min(1.f, std::hypot(half.x, half.y) / 340)) * -side;
            pen.Draw("Extra_15", wrist, {}, {flip ? 128 - 60.f : 60, 30}, std::atan2(half.y, half.x) + bend - kQuarter, 1, ink, flip);
        }
        const Point hole{flip ? 54 - 26.f : 26, 42};
        if (n.ai[0] == -2) pen.Draw("Extra_26", at, {.rows = 4, .row = int(n.ai[1]) / 8}, {hole.x - 4, hole.y - 4}, 0, 1, ink, flip);
        else {
            pen.Draw("Extra_17", at, {}, hole, 0, 1, ink, flip);
            pen.Draw("Extra_19", Pupil(n, aim, 30, 66) + Point{-side, 3}, {}, Pen::kMiddle, 0, 1, ink);
        }
        pen.Draw("NPC_397", at, {.rows = 4, .row = row}, {flip ? 246 - 120.f : 120, 180}, 0, 1, ink, flip);
    } else {
        if (n.ai[0] < 0) pen.Draw("Extra_26", at, {.rows = 4, .row = int(n.ai[1]) / 8}, {23, 38}, n.rotation, 1, ink);
        else {
            pen.Draw("Extra_18", at, {}, {19, 34}, n.rotation, 1, ink);
            pen.Draw("Extra_19", Pupil(n, aim, 27, 59), {}, Pen::kMiddle, n.rotation, 1, ink);
        }
        const int sway = int(f.tick) / 8 % 8;  // eight frames, three to a row, kept at half size in the sheet
        pen.Draw("NPC_396", at, {.columns = 3, .rows = 3, .column = sway % 3, .row = sway / 3}, {95.5f, 65}, n.rotation, 2, ink);
        pen.Draw("Extra_29", at + Turn({0, 4}, n.rotation), {.rows = 4, .row = n.ai[0] < 0 || n.Hittable() ? 0 : 3}, Pen::kMiddle, n.rotation, 1, ink);
        bool open = false;
        for (const auto& p : f.projectiles) open |= p.type == 455 || p.type == 456;
        pen.Draw("Extra_25", at + Turn({0, 214}, n.rotation), {.rows = 3, .row = open ? 2 : 0}, Pen::kMiddle, n.rotation, 1, ink);
    }
}
// Arms of the Empress by attack and time in it: {left, right}.
std::array<int, 2> Arms(const Npc& n) {
    const float t = n.ai[1];
    const auto cast = [&](float end) { return t < 6 || t >= end ? 2 : 3; };
    switch (int(n.ai[0])) {
        case 0: return t < 106 ? std::array{1, 1} : t < 110 ? std::array{2, 2} : std::array{0, 0};
        case 2: case 11: return {cast(65), 0};
        case 4: case 10: return {cast(54), cast(54)};
        case 5: return {0, cast(54)};
        case 6: return t >= 180 ? std::array{0, 0} : std::array{cast(174), cast(174)};
        case 7: return t < 60 ? std::array{3, 0} : t < 120 ? std::array{3, 3} : t < 180 ? std::array{4, 3} : t < 240 ? std::array{4, 4} : std::array{2, 2};
        case 8: case 9: {
            const int pose = t < 10 ? 2 : t < 20 ? 3 : t < 30 ? 2 : 5;
            std::array<int, 2> arm{pose, pose};  // one stays folded, the other leads
            const size_t folded = n.ai[3] == 1 ? 0 : 1;
            if (t < 30) arm[folded] = 1; else arm[folded] = 6;
            return arm;
        }
        default: return {0, 0};
    }
}
void Empress(const Frame& f, const Npc& n, const Pen& pen) {
    const int act = int(n.ai[0]), wing = int(f.tick) / 4 % 11, rows = std::max(1, n.frameCount);
    const float t = n.ai[1], time = float(f.tick) / 60, s = n.scale;
    const bool second = n.ai[3] == 1 || n.ai[3] == 3, flip = n.direction == 1;
    const auto arm = Arms(n);
    const Point middle{n.x, n.y};
    auto body = [&](Point at, Ink ink, bool plain) {
        pen.Draw("Extra_159", at, {.rows = 11, .row = wing}, Pen::kMiddle, n.rotation, 2 * s, ink, flip);
        // Rainbow over the wings: sixteen upright strips of the white copy, each in its own hue.
        const auto z = pen.Of("Extra_157_white");
        if (z && !plain) {
            const float w = float(z->width) / 16, h = float(z->height / 11);
            for (int i = 0; i < 16; i++) {
                const float hue = std::abs(float(i) - 7.5f) / 20 - time / 6;
                pen.Rect("Extra_157_white", at, float(flip ? 15 - i : i) * w, float(wing) * h, w, h, {float(z->width) / 2 - float(i) * w, h / 2}, n.rotation, {2 * s, 2 * s}, Hsl(hue, 1, .68f) * ink.a, flip);
            }
        } else pen.Draw("Extra_157", at, {.rows = 11, .row = wing}, Pen::kMiddle, n.rotation, 2 * s, ink, flip);
        if (second) pen.Draw("Extra_187", at, {.rows = 8, .row = int(f.tick) / 4 % 8}, Pen::kMiddle, n.rotation, s, ink, flip);
    };
    auto front = [&](Point at, Ink ink) {
        pen.Draw("NPC_636", at, {.rows = rows, .row = n.frameY}, Pen::kMiddle, n.rotation, s, ink, flip);
        if (second && ink.a > .5f) {
            const float beat = std::sin(time * kTau / 2) * .5f + .5f;
            for (int i = 0; i < 4; i++) pen.Draw("Extra_188", at + Turn({Lerp(2, 8, beat), 0}, n.rotation + kTau * (float(i) / 4 + .125f)), {}, Pen::kMiddle, n.rotation, s, Hsl(beat * .08f + .6f, 1, .5f).Light() * (.1f * ink.a), flip);  // faint: laid over her, not added
        }
        const bool leftLast = arm[0] == 5;
        for (const bool left : {!leftLast, leftLast}) pen.Draw(left ? "Extra_158" : "Extra_160", at, {.rows = 7, .row = arm[left ? 0 : 1]}, Pen::kMiddle, n.rotation, s, ink, flip);
    };
    float solid = 1 - float(std::clamp(n.alpha, 0, 255)) / 255;
    if (act == 8 || act == 9 || act == 10) {  // she splits into bright copies while she dashes or changes
        const bool dash = act != 10;
        const float spread = dash ? Ramp(0, 30, t) * Ramp(90, 30, t) : Ramp(30, 90, t) * Ramp(165, 90, t);
        const float show = dash ? Ramp(0, 30, t) * Ramp(90, 70, t) : Ramp(0, 60, t) * Ramp(180, 120, t), fade = dash ? Ramp(0, 15, t) * Ramp(45, 30, t) : show;
        for (int i = dash ? -3 : -4; i <= (dash ? 7 : 4); i++) {
            if (!i) continue;
            Point at = middle; Ink ink = kWhite * (.8f * show);
            if (dash && i > 3) {
                const float k = Ramp(30, 70, t);
                if (k <= 0) continue;
                at = middle + Point{n.vx, n.vy} * (-3 * float(i - 4) * k); ink = Hsl((float(i) + 5) / 10, 1, .75f) * (.8f * show * (1 - fade));
            } else if (dash) {
                at = middle + Turn({250 * spread, 0}, kTau * (float(i) / 7 + t / 180)); ink = Hsl((float(i) + 5) / 10, 1, .75f) * (.8f * show);
            } else if (t < 90) at.x += 200 * float(i) * spread;
            else { const Point p = Turn({1, 0}, (float(i < 0 ? i + 1 : i) + .5f) * kTau / 8 + kTau * time * 60 / 90); at = middle + Point{p.x * 600 * spread, p.y * 150 * spread}; }
            ink.a /= 3;
            body(at, ink, true); front(at, ink);
        }
        solid *= 1 - fade;
    }
    if (solid <= .004f) return;
    body(middle, kWhite * solid, false); front(middle, kWhite * solid);
}
// How far Queen Slime's core and crown ride on each frame of the gel.
constexpr int8_t kGelRise[24] = {0, -10, 0, 10, 18, 10, -10, -14, -14, -16, -18, 20, 18, 18, 18, 18, 0, 0, 0, 0, -14, -18, -22, -18};
void QueenSlime(const Frame& f, const Npc& n, const Pen& pen, const std::vector<TrailPoint>* past) {
    // The worker's coloured copy; the plain sheet only holds shades.
    const char* gel = pen.Of("NPC_657_gel") ? "NPC_657_gel" : "NPC_657";
    const auto z = pen.Of(gel);
    if (!z) return;
    const int frame = std::clamp(n.frameY, 0, 31);
    const bool flip = n.direction != 1;
    const Point feet{n.x, n.y + float(n.height) / 2};
    const Pen::Cell cell{.columns = 2, .rows = 16, .column = frame / 16, .row = frame % 16, .inset = 2};
    const Point pivot{float(z->width) / 4, float(z->height / 16) - 4};
    const float rise = frame < 24 ? float(kGelRise[frame]) : 0, alpha = 1 - float(std::clamp(n.alpha, 0, 255)) / 255;
    auto turned = [&](Point p) { return feet + Turn(p + feet * -1, n.rotation); };
    if (n.life * 2 <= n.lifeMax)
        for (const bool right : {false, true}) {
            const float flap = std::clamp(n.vy, -6.f, 6.f) * (right ? -.1f : .1f);
            pen.Draw("Extra_185", turned({n.x + (right ? 2.f : 0.f), n.y}), {.rows = 4, .row = int(f.tick) / 6 % 4}, {right ? 0.f : 176, 145}, n.rotation + flap, .8f, kWhite, right);
        }
    if (past && n.ai[0] == 4 && n.vy != 0)
        for (size_t i = std::min<size_t>(8, past->size()); i-- > 1;) {
            const auto& p = (*past)[i];
            const float k = n.ai[2] == 1 ? 1.5f : .25f;
            const Point was{p.x, p.y + float(n.height) / 2};
            pen.Draw(gel, was + (feet + was * -1) * -k, cell, pivot, n.rotation, n.scale, kWhite * (.7f * (1 - float(i) / 8)), flip);
        }
    pen.Draw("Extra_186", turned({n.x, n.y + rise}), {}, Pen::kMiddle, n.rotation, 1, kWhite, flip);
    pen.Draw(gel, feet + Point{0, 2}, cell, pivot, n.rotation, n.scale, kWhite * alpha, flip);
    pen.Draw("Extra_177", turned({n.x, n.y - float(n.height) / 2 - 12 + rise}), {}, Pen::kMiddle, n.rotation, 1, kWhite, flip);
}
void Deerclops(const Frame& f, const Npc& n, const Pen& pen) {
    const auto z = pen.Of("NPC_668");
    if (!z) return;
    const float w = float(z->width / 5) - 2, h = float(z->height / 5) - 2, alpha = 1 - float(std::clamp(n.alpha, 0, 255)) / 255, time = float(f.tick) / 60;
    const int frame = std::clamp(n.frameY, 0, 24);
    const bool right = n.direction == 1;
    const Point feet{n.x, n.y + float(n.height) / 2}, pivot{right ? 106 : w - 106, h - 4};
    auto draw = [&](Point at, Ink ink) { pen.Rect("NPC_668", at, float(frame / 5) * (w + 2), float(frame % 5) * (h + 2), w, h, pivot, n.rotation, {n.scale, n.scale}, ink, !right); };
    Ink ink = kWhite * alpha;
    if (n.ai[0] == 7 || n.ai[0] == 8) {  // steps through the shadows
        float k = Ramp(20, 60, n.ai[1]) * 2;
        if (k > 1) k = 2 - k;
        ink = Mix(ink, {.2f, 0, .63f, 1}, k) * (1 - k);
        if (k > 0) for (int i = 0; i < 5; i++) draw(feet + Turn({80 * k * k, 0}, kTau * float(i) / 5 + time * 6) + Turn({(80 + 30 * float(i)) * k * k, 0}, kTau * float(i) / 5 + time * 1.5f * float(i)), ink * .5f);
    }
    draw(feet, ink);
}
// Bodies the game keeps a row of old pictures of.
int Ghosts(int type) {
    switch (type) {
        case 4: case 125: case 126: case 127: case 128: case 129: case 130: case 131: case 139: case 370: case 372: case 373: case 439: case 440: case 522: case 657: return 10;
        default: return 0;
    }
}
int ShotGhosts(int type) {
    switch (type) {
        case 452: case 454: case 462: return 10;
        case 466: return 40;
        case 872: return 60;
        case 873: return 40;
        default: return type == 923 || type == 919 ? 1 : 0;  // only their age counts
    }
}

void Body(const Frame& f, const Npc& n, const Trails& trails, const Pen& to, Point aim) {
    Pen pen = to;
    pen.behind = (n.type >= 13 && n.type <= 15) || (n.type >= 134 && n.type <= 136);  // worms pass behind the ground
    const auto found = trails.points.find(n.slot);
    const auto* past = found == trails.points.end() ? nullptr : &found->second;
    const float time = float(f.tick) / 60, alpha = 1 - float(std::clamp(n.alpha, 0, 255)) / 255;
    if (n.type >= 396 && n.type <= 398) return MoonLord(f, n, pen, aim);
    if (n.type == 636) return Empress(f, n, pen);
    if (n.type == 657) return QueenSlime(f, n, pen, past);
    if (n.type == 668) return Deerclops(f, n, pen);
    if (n.type == 36 || (n.type >= 128 && n.type <= 131)) Bones(f, n, pen);
    else if (n.type == 247 || n.type == 248) {
        if (const auto* body = Find(f, 245)) pen.Chain("Chain21", {n.x, n.y}, {body->x + (n.type == 247 ? -70.f : 66.f) * n.scale, body->y - 7 * n.scale}, 16 * n.scale, 16);
    } else if (n.type == 263 || n.type == 264) {
        const Npc* hold = n.type == 264 && n.ai[3] > 0 ? Find(f, 263, int(n.ai[3]) - 1) : nullptr;
        if (!hold) hold = Find(f, 262);
        if (hold) pen.Chain(n.type == 263 ? "Chain26" : "Chain27", {n.x, n.y}, {hold->x, hold->y}, 16, 32, true);
    } else if (n.type == 125 || n.type == 126) {  // one sinew between the twins, behind both
        const auto* twin = Find(f, 251 - n.type);
        if (twin && twin->slot < n.slot && std::hypot(twin->x - n.x, twin->y - n.y) < 2000) pen.Chain("Chain12", {n.x, n.y}, {twin->x, twin->y}, 28, 40);
    } else if (n.type == 50) {
        pen.Draw("Ninja", {n.x - n.vx * 2, n.y - n.vy + (n.frameY == 1 ? 2.f : n.frameY == 3 ? -2.f : n.frameY == 4 ? -6.f : 0.f)}, {}, Pen::kMiddle, n.vx * .05f);
    }
    const std::string sheet = std::format("NPC_{}", n.type);
    const auto z = pen.Of(sheet);
    if (!z) return;
    const int rows = std::max(1, n.type == 35 || n.type == 36 ? 2 : n.frameCount);  // Skeletron's second row: seasonal look
    const Pen::Cell cell{.rows = rows, .row = n.type == 35 || n.type == 36 ? 0 : std::clamp(n.frameY, 0, rows - 1)};
    const float h = float(z->height / rows);
    Point pivot{float(z->width) / 2, h / 2};
    float lift = n.drawY;
    if (n.type == 4 || n.type == 125 || n.type == 126) pivot = {55, 107};  // long bodies turn about the eye
    else if (n.type == 262) { pivot.y = 77; lift += 26; }
    else if (n.type == 264) { pivot.y = 21; lift += 2; }
    else if (n.type == 266) lift += 50 * n.scale;
    else if (n.type == 400) pivot = {40, 40};
    // Most frames stand on the bottom of the body box; these hang on its middle.
    const bool middle = n.type == 267 || (n.type >= 370 && n.type <= 373) || n.type == 400 || n.type == 439 || n.type == 440 || (n.type >= 454 && n.type <= 459) || n.type == 522;
    const Point off{(pivot.x - float(z->width) / 2) * n.scale, middle ? (n.type == 400 ? 0 : lift) : float(n.height) / 2 - h * n.scale + 4 + pivot.y * n.scale + lift};
    const Point at = Point{n.x, n.y} + off;
    const bool flip = n.direction == 1;
    auto draw = [&](const std::string& name, Point where, Ink ink, float scale) { return pen.Draw(name, where, cell, pivot, n.rotation, scale, ink, flip); };
    auto ghosts = [&](const std::string& name, int from, int to, int step, auto ink) {
        if (past) for (int i = to; i >= from; i -= step) if (size_t(i) < past->size()) pen.Draw(name, Point{(*past)[size_t(i)].x, (*past)[size_t(i)].y} + off, cell, pivot, n.rotation, n.scale, ink(i), flip);
    };
    Ink ink = kWhite * alpha;
    if (n.color >> 24) {  // slimes: the pale sheet, then once more in their colour
        const float cover = float(n.color >> 24) / 255;
        auto part = [&](int shift) { return alpha * (1 - cover) + float(n.color >> shift & 255) / 255; };
        ink = {part(0), part(8), part(16), 1 - (1 - alpha) * (1 - cover)};
        // Their colour shines more than a laid quad can; thin ones are made denser so the hue survives.
        if (const float strong = std::max({ink.r, ink.g, ink.b}); ink.a < .8f && strong > ink.a) ink.a = (ink.a + std::min(1.f, strong)) / 2;
        for (float* c : {&ink.r, &ink.g, &ink.b}) *c = std::min(*c, ink.a);
    }
    if (n.type == 370) {  // Fishron: paler with each phase, eyes alight from the second on
        const float turn = n.ai[0] == 4 ? Ramp(120, 180, n.ai[2]) : 0;
        const Ink shade = n.ai[0] > 9 ? Ink{.4f, .8f, .4f, 1} : n.ai[0] > 4 ? Ink{.5f, .7f, .5f, 1} : Mix(kWhite, {.5f, .7f, .5f, 1}, turn);
        ink = {shade.r * alpha, shade.g * alpha, shade.b * alpha, alpha};
        const int count = n.ai[0] == -1 ? 0 : n.ai[0] == 0 || n.ai[0] == 5 || n.ai[0] == 10 ? 7 : 10;
        const Ink tail = n.ai[0] == 1 ? Mix(ink, Ink{0, 0, 1, 1} * alpha, .5f) : ink;
        ghosts(sheet, 1, count - 1, 2, [&](int i) { return tail * (float(count - i) / 15); });
        float ring = 0, reach = 0;
        const float t = n.ai[2];
        if ((n.ai[0] == 3 || n.ai[0] == 8) && t > 60) { ring = (1 - std::cos((t - 60) / 30 * kTau)) / 3; reach = 40; }
        else if ((n.ai[0] == 4 || n.ai[0] == 9) && t > 120) { ring = (1 - std::cos((t - 120) / 60 * kTau)) / 3; reach = 60; }
        else if (n.ai[0] == 12) { ring = (1 - std::cos(t / 30 * kTau)) / 3; reach = 20; }
        if (reach > 0) for (int i = 0; i < 6; i++) draw(sheet, at + Turn({reach * ring, 0}, kTau * float(i) / 6 + n.rotation), ink * (1 - ring), n.scale);
        draw(sheet, at, ink, n.scale);
        if (n.ai[0] < 4) return;
        float glow = n.ai[0] == 4 ? turn : 1;
        if (n.ai[0] == 12) { float k = t / 30; if (k > .5f) k = 1 - k; glow = 1 - 2 * k; }
        ghosts("DukeFishron", 1, count - 1, 1, [&](int i) { return Ink{1, 1, 0, 1} * (glow * float(count - i) / 15); });
        draw("DukeFishron", at, Ink{1, 1, .5f, 1} * glow, n.scale);
        return;
    }
    if (n.type == 439 || n.type == 440) {
        if (n.type == 440) ink = kWhite * (.71f * alpha);
        const Pen::Cell shade{.rows = 2, .row = cell.row >= 4 ? 1 : 0};
        const int count = n.ai[0] == -1 && n.ai[1] >= 320 && n.ai[1] < 960 ? 6 : n.ai[0] == 1 ? 4 : 0;
        if (past) for (int i = 1; i < count; i += 2) if (size_t(i) < past->size()) {
            Ink g = ink * (float(count - i) / float(count)); g.a = std::min(g.a, .39f);
            pen.Draw("Extra_30", Point{(*past)[size_t(i)].x, (*past)[size_t(i)].y} + off, shade, Pen::kMiddle, n.rotation, n.scale, g, flip);
        }
        if (n.ai[0] == 5 && n.ai[1] >= 0 && n.ai[1] < 30) {
            const float k = (1 - std::cos(n.ai[1] / 30 * kTau / 2)) / 2;
            for (int i = 0; i < 4; i++) pen.Draw("Extra_30", at + Turn({70 * k, 0}, kTau * float(i) / 4 + n.rotation), shade, Pen::kMiddle, n.rotation, n.scale, ink * (1 - k), flip);
        }
    } else if (n.type == 522) {
        if (past) for (size_t i = past->size(); i-- > 1;) { const float k = 1 - float(i) / float(past->size()); pen.Draw(sheet, {(*past)[i].x, (*past)[i].y}, {}, Pen::kMiddle, (*past)[i].rotation, n.scale * Lerp(.3f, .8f, k), Ink{1, 1, 1, .4f} * k, flip); }
        pen.Draw("Extra_57", at, {}, Pen::kMiddle, 0, n.scale, kWhite.Light());
        return;
    } else if ((n.type >= 125 && n.type <= 131) || (n.type == 139 && n.ai[3] == 0))
        ghosts(sheet, 1, 9, 2, [&](int i) { return ink * (float(10 - i) / 20); });
    if (alpha > 0) draw(sheet, at, ink, n.scale);
    const float pulse = .87f + .13f * std::sin(time * 5);  // the game's breathing text colour
    const Point lit = at;
    switch (n.type) {
        case 4: if (n.ai[0] == 3 && n.ai[1] >= 4) ghosts(sheet, 1, 9, 1, [&](int i) { return ink * (.5f * float(10 - i) / 20); }); break;
        case 50: {
            constexpr float ride[6] = {2, -6, 2, 10, 2, 0};
            pen.Draw("Extra_39", {n.x, n.y - (70 - ride[std::clamp(cell.row, 0, 5)]) * n.scale}, {}, Pen::kMiddle, 0, 1, kWhite, flip);
            break;
        }
        case 125: draw("Eye_Laser", lit, kWhite.Light(), n.scale); break;
        case 127: pen.Draw("Bone_Eyes", lit, {.rows = 3, .row = cell.row % 3}, pivot, n.rotation, n.scale, Ink{.78f, .78f, .78f, 0}, flip); break;
        case 131: draw("Bone_Laser", lit, {.78f, .78f, .78f, 0}, n.scale); break;
        case 134: case 135: case 136: draw(n.type == 134 ? "Dest1" : n.type == 135 ? "Dest2" : "Dest3", lit, kWhite.Light() * alpha, n.scale); break;
        case 139: draw("Probe", lit, kWhite.Light(), n.scale); break;
        case 245: if (n.alpha == 0) draw("GolemLights3", lit, kWhite.Light() * pulse, n.scale); break;
        case 246: case 249:
            if (cell.row < 2) {
                if (const auto e = pen.Of("GolemLights1")) pen.Rect("GolemLights1", {n.x - 20, n.y - (n.type == 249 ? 47.f : 27.f)}, 0, 0, float(e->width), float(e->height / 2), {0, 0}, 0, {1, 1}, kWhite.Light() * pulse, false);
                pen.Draw("Extra_107", lit, {.rows = 2, .row = n.type == 249 ? cell.row : 0}, pivot, n.rotation, n.scale, kWhite.Light() * pulse, flip);
                if (n.type == 249) pen.Draw("Extra_106", lit, {.rows = 8, .row = int(f.tick) / 4 % 4 * 2 + cell.row}, pivot, n.rotation, n.scale, kWhite.Light() * pulse, flip);
            } else if (const auto e = pen.Of("GolemLights2"))
                pen.Rect("GolemLights2", {n.x + (cell.row < 4 ? 26.f : -38.f), n.y - 28}, 0, cell.row < 4 ? 0.f : float(e->height / 2), float(e->width), float(e->height / 4), {0, 0}, 0, {1, 1}, kWhite.Light() * pulse, false);
            break;
        case 247: case 248:  // the fist flares while it charges and as it flies
            if (n.ai[0] == 1) for (int i = 0; i < 3; i++) { const float k = Ramp(float(i * 5), float(i * 5 + 15), n.ai[1]); draw(sheet, at, kWhite.Light() * (k * .35f), n.scale * Lerp(2, 1.1f + .1f * float(i), k)); }
            else if (n.ai[0] == 2) {
                const float k = Ramp(30, 0, n.ai[1]) * .5f;
                for (int i = 0; i < 3; i++) draw(sheet, at + Point{n.vx, n.vy} * (-2 * float(i)), kWhite.Light() * (k * (1 - float(i) / 3)), n.scale);
            }
            break;
        case 400: pen.Draw("Extra_19", Pupil(n, aim, 30, 30), {}, Pen::kMiddle, n.rotation, 1, kWhite * alpha); break;
        default: break;
    }
}

// Colour of a shot as the game lays it on: many are light and hide nothing.
Ink ShotInk(const Projectile& p) {
    const float o = 1 - float(std::clamp(p.alpha, 0, 255)) / 255;
    switch (p.type) {
        case 83: case 100: case 259: return p.alpha < 200 ? kWhite.Light() * o : Ink{0, 0, 0, 0};
        case 84: case 462: case 464: return p.type == 84 && p.alpha >= 200 ? Ink{0, 0, 0, 0} : p.type == 84 ? kWhite.Light() * o : kWhite * o;
        case 96: case 258: return {.78f, .78f, .78f, .1f};
        case 102: return p.alpha < 255 ? Ink{.78f, .78f, .78f, .1f} : Ink{0, 0, 0, 0};
        case 465: return kWhite.Light() * o;
        case 454: case 452: case 467: case 872: case 873: return kWhite * o;
        default: return kWhite * o;
    }
}
void Shot(const Frame& f, const Projectile& p, const Trails& trails, const Pen& pen) {
    const std::string sheet = std::format("Projectile_{}", p.type);
    const auto z = pen.Of(sheet);
    if (!z) return;
    const auto found = trails.shots.find(p.identity);
    const Trails::Shot* past = found != trails.shots.end() && found->second.type == p.type ? &found->second : nullptr;
    const float age = past ? float(f.tick - past->born) : 60, time = float(f.tick) / 60, o = 1 - float(std::clamp(p.alpha, 0, 255)) / 255;
    const Point at{p.x, p.y};
    const bool flip = p.direction == -1;
    const int rows = std::max(1, p.frameCount);
    const Pen::Cell cell{.rows = rows, .row = std::clamp(p.frame, 0, rows - 1)};
    const Ink ink = ShotInk(p);
    auto old = [&](size_t i) { return Point{past->points[i].x, past->points[i].y}; };
    if (p.type == 455) {  // Phantasmal Deathray: head, running middle pieces, tip
        const Point way = Turn({0, 1}, p.rotation);
        const float length = p.width > 40 ? float(p.width) : 2400.f, h = float(z->height), s = p.scale;
        const Ink ray = kWhite.Light() * .9f;
        pen.Draw(sheet, at, {}, Pen::kMiddle, p.rotation, s, ray);
        const auto mid = pen.Of("Extra_21"), end = pen.Of("Extra_22");
        if (!mid || !end) return;
        Point here = at + way * (h * s / 2);
        const float left = length - (h / 2 + float(end->height)) * s;
        const int first = p.timeLeft / 3 % 5;
        for (float done = 0; done + 1 < left;) {  // whole turns of the six pieces in one quad
            const int piece = done == 0 ? first : 0;
            const float part = std::min(left - done, float((6 - piece) * 16)), src = float(piece * 16);
            pen.Rect("Extra_21", here, 0, src, float(mid->width), part, {float(mid->width) / 2, 0}, p.rotation, {s, s}, ray, false);
            here = here + way * (part * s); done += part * s;
        }
        pen.Draw("Extra_22", here, {}, {float(end->width) / 2, 0}, p.rotation, s, ray);
        return;
    }
    if (p.type == 456) {  // Moon Lord's tongue: from the mouth to its tip
        const auto* head = Find(f, 396, std::abs(int(p.ai[0])) - 1);
        pen.Draw(sheet, at, {.rows = 4, .row = cell.row}, Pen::kMiddle, p.rotation, p.scale, ink);
        if (!head) return;
        const float dx = head->x - p.x, dy = head->y + 216 - p.y, length = std::hypot(dx, dy);
        if (length < 1) return;
        const Point way{dx / length, dy / length};
        const float half = float(z->height / 4) / 2, left = length - half - 28;
        Point here = at + way * half;
        for (float done = 0; done + 1 < left && done < 4000; done += 28) {
            const float part = std::min(28.f, left - done);
            pen.Rect("Extra_23", here, 0, 0, 22, part, {11, part}, p.rotation, {p.scale, p.scale}, ink, false);
            here = here + way * part;
        }
        const float cap = std::min(28.f, 28 + std::min(0.f, left));
        if (cap > 0) pen.Rect("Extra_24", here, 0, 0, 22, cap, {11, 28}, p.rotation, {p.scale, p.scale}, kWhite, false);
        return;
    }
    if (p.type == 466) {  // lightning: a thick line through its old places, three widths
        if (!past) return;
        for (const auto& [wide, tone] : {std::pair{.6f, Ink{.45f, .8f, .86f, 0}}, {.4f, Ink{.44f, .98f, 1, 0}}, {.2f, Ink{1, 1, 1, 0}}})
            for (size_t i = 1; i < past->points.size(); i++) {
                const Point a = old(i), b = old(i - 1);
                const float dx = b.x - a.x, dy = b.y - a.y;
                pen.Rect("Extra_33", a, 0, 8, 22, 6, {11, 0}, std::atan2(dy, dx) - kQuarter, {wide * p.scale, std::hypot(dx, dy) / 6}, tone * .6f, false);
            }
        return;
    }
    if (p.type == 464 && p.ai[1] != 1) {  // ice mist gathering: six shards draw in
        const float turn = std::atan2(p.vy, p.vx), k = std::fmod(p.ai[0], 45.f) / 45;
        pen.Draw(sheet, at, cell, Pen::kMiddle, p.rotation, p.scale, ink, flip);
        for (int i = 0; i < 6; i++) {
            const float a = kTau * float(i) / 6;
            pen.Draw("Extra_35", at + Turn(Turn({0, -720}, turn) * k, a), {.rows = 3, .row = i % 3}, Pen::kMiddle, a + turn + kTau / 2, p.scale, ink, flip);
        }
        return;
    }
    if (p.type == 490) {  // the cultists' ritual circle: two wheels against each other
        for (const float s : {1.f, .42f}) {
            pen.Draw(sheet, at, {}, Pen::kMiddle, p.rotation, p.scale * s, ink);
            pen.Draw("Extra_34", at, {}, Pen::kMiddle, -p.rotation, p.scale * s, ink);
        }
        return;
    }
    if (p.type == 872 || p.type == 873) {  // Empress: lasting rainbow and bolts, a tail in their hue and a white heart
        const Ink hue = Hsl(p.ai[1] + .5f, 1, .5f) * o;
        const bool bolt = p.type == 873;
        const Pen::Cell heart = bolt ? cell : Pen::Cell{.columns = 2}, tail = bolt ? cell : Pen::Cell{.columns = 2, .column = 1};
        const size_t length = bolt ? 39 : 60, step = bolt ? 4 : 5;
        if (past) for (size_t i = std::min(length, past->points.size()) / step * step; i >= step; i -= step) {
            if (i >= past->points.size()) continue;
            const float k = float(length - i) / float(length);
            const Ink tone = bolt ? hue.Light(.5f) * (k * Ramp(0, 20, float(p.timeLeft)) * .8f) : Hsl(p.ai[1] + .5f + float(i) / 160, 1, .5f).Light(.6f) * (.75f * k * o);
            pen.Draw(sheet, old(i), tail, Pen::kMiddle, past->points[i].rotation, bolt ? Lerp(p.scale, 1.4f, float(i) / 40) : p.scale, tone, flip);
        }
        pen.Draw(sheet, at, heart, Pen::kMiddle, p.rotation, bolt ? p.scale : p.scale * .9f, bolt ? Ink{1, 1, 1, .5f} * o : kWhite.Light() * o, flip);
        if (!bolt) return;
        pen.Draw(sheet, at, heart, Pen::kMiddle, p.rotation, p.scale * .9f, hue.Light() * .5f, flip);
        const float star = Ramp(15, 30, float(p.timeLeft)) * Ramp(240, 200, float(p.timeLeft)) * (1 + .2f * std::cos(time * 2 * kTau * 3)) * .8f;
        if (star > 0) for (const bool flat : {true, false}) if (const auto e = pen.Of("Extra_98"))
            pen.Rect("Extra_98", at, 0, 0, float(e->width), float(e->height), Pen::kMiddle, flat ? kQuarter : 0, {.5f * star, (flat ? 5.f : 2.f) * star}, hue.Light() * (.5f * star), false);
        return;
    }
    if (p.type == 919) {  // ethereal lance: a thin line warns, then the blade flies
        const Ink hue = Hsl(p.ai[1] + .5f, 1, .5f);
        const float warn = Ramp(60, 55, age) * Ramp(0, 10, age), show = Ramp(10, 60, age), size = Lerp(.7f, 1, Ramp(55, 60, age));
        if (warn > 0) for (const auto& [reach, k] : {std::pair{1800.f, 1.f}, {3600.f, .3f}}) pen.Rect("Extra_178", at, 0, 0, 512, 2, {0, 1}, p.rotation, {reach / 512, 2}, hue.Light() * (warn * k), false);
        const float fast = std::min(1.f, std::hypot(p.vx, p.vy));
        if (fast > 0) for (int i = 6; i > 0; i--) pen.Draw(sheet, at + Turn({-20 * float(i) * fast, 0}, p.rotation), {}, Pen::kMiddle, p.rotation, size, hue.Light() * (show * (1 - float(i) / 6)));
        pen.Draw(sheet, at, {}, Pen::kMiddle, p.rotation, size * 1.1f, hue.Light(.5f) * show);
        pen.Draw(sheet, at, {}, Pen::kMiddle, p.rotation, size, Ink{1, 1, 1, .5f} * Ramp(0, 20, age));
        return;
    }
    if (p.type == 923) {  // sun dance: one ray, wide colour under a white core
        const float hue = p.ai[0] / kTau + age / 180, show = Ramp(0, 30, age) * Ramp(180, 150, age), wide = Ramp(40, 60, age);
        const float w = float(z->width), h = float(z->height / 2), y = Lerp(.25f, .7f, wide);
        auto ray = [&](int row, float s, Ink tone) { pen.Rect(sheet, at, 0, float(row) * h, w, h, {w * .03f, h / 2}, p.rotation, {s * p.scale, s * y * p.scale}, tone, false); };
        ray(1, 1.2f, Mix(Hsl(hue + .3f, 1, Lerp(.3f, .66f, wide)), kWhite, .1f).Light(.5f) * (show * .75f));
        ray(1, 1.1f, Mix(Hsl(hue + .15f, 1, Lerp(.3f, .5f, wide)), kWhite, .1f).Light(.5f) * (show * .75f));
        ray(0, 1, kWhite * (show * .5f));
        ray(1, 1, kWhite * (show * wide));
        return;
    }
    if (p.type == 874) {  // her aurora: ribbons that swing from side to side
        const float turn = std::fmod(time, 10.f) / 10, show = Ramp(0, 60, float(p.timeLeft)) * Ramp(210, 150, float(p.timeLeft)) * Lerp(.2f, .5f, Ramp(0, 60, float(p.timeLeft)) * Ramp(210, 90, float(p.timeLeft)));
        const float full = 800.f / float(z->width);
        for (int i = 0; i < 15; i += 2) {
            const float swing = std::sin(turn * kTau + kQuarter + float(i) / 2), s = .3f * full * (.8f + .2f * float(i + 1) / 15);
            pen.Rect(sheet, at + Point{swing * (300 - 3 * float(i)), std::sin(turn * kTau * 2 + kTau / 6 + float(i)) * 30 - 3 * float(i)}, 0, 0, float(z->width), float(z->height), Pen::kMiddle,
                     kQuarter - swing * kTau / 8 * .3f + kTau / 2 * float(i), {s * 3, s * 6}, Hsl((swing * .5f + .5f) * .6f + turn, 1, .5f).Light(.25f) * (show * 1.4f), false);
        }
        return;
    }
    if (p.type == 961) {  // Deerclops' ice spike grows out of the ground along its rotation
        const float thick = Ramp(30, 25, p.ai[0]), h = float(z->height / 5);
        pen.Draw("Extra_98", at + Point{p.vx, p.vy} * (-.5f * p.scale), {}, Pen::kMiddle, p.rotation + kQuarter, p.scale * .9f, Ink{.26f, .07f, .07f, 1} * o);
        pen.Rect(sheet, at, 0, float(cell.row) * h, float(z->width), h, {16, h / 2}, p.rotation, {p.scale, p.scale * thick}, ink, flip);
        const float glow = Ramp(20, 0, p.ai[0]) * .5f;
        if (glow > 0) pen.Rect(sheet, at, 0, float(cell.row) * h, float(z->width), h, {16, h / 2}, p.rotation, {p.scale, p.scale * thick}, kWhite.Light() * (glow * o), flip);
        return;
    }
    if (p.type == 454 || p.type == 452 || p.type == 462) {  // phantasmal shots drag smaller copies of themselves
        const int count = p.type == 452 ? 10 : p.type == 454 ? 5 : 7, step = p.type == 452 ? 3 : 1; const float small = p.type == 452 ? .5f : .2f;
        const Pen::Cell own = p.type == 452 ? Pen::Cell{.rows = rows} : cell;
        if (past) for (int i = count - 1; i > 0; i -= step) if (size_t(i) < past->points.size())
            pen.Draw(sheet, old(size_t(i)), own, Pen::kMiddle, past->points[size_t(i)].rotation, Lerp(p.scale, small, float(i) / 15), ink * (float(count - i) / 15), flip);
        pen.Draw(sheet, at, own, Pen::kMiddle, p.rotation, p.scale, ink, flip);
        return;
    }
    // These hang on the middle of their frame; every other shot on the middle of its box, its picture running on below.
    switch (p.type) {
        case 384: case 385: case 386: case 464: case 465: case 467: case 468: case 719: case 921: case 926: case 962: case 965:
            if (p.type == 921) for (const float k : {.25f, .75f}) pen.Draw(sheet, at + Point{p.vx, p.vy} * (-4 * k), cell, Pen::kMiddle, p.rotation, p.scale, ink * ((1 - k) * .75f), flip);
            pen.Draw(sheet, at, cell, Pen::kMiddle, p.rotation, p.scale, ink, flip);
            return;
        default: break;
    }
    const Point pivot{float(z->width) / 2, float(p.height) / 2}, where{p.x - float(p.width) / 2 + float(z->width) / 2, p.y};
    if (p.type == 920) for (const float k : {.25f, .75f}) pen.Draw(sheet, where + Point{p.vx, p.vy} * (-4 * k), cell, pivot, p.rotation, p.scale, ink * ((1 - k) * .75f), flip);
    pen.Draw(sheet, where, cell, pivot, p.rotation, p.scale, ink, flip);
}
}  // namespace

bool Worker::Start(const Setup& setup, std::string& why) {
    const auto& [tml, save, content, cache, world, arena, rect, entry, boss] = setup;
    if (Running()) return true;
    Stop();
    // The worker resolves a relative path inside the Steam install, which must stay untouched.
    for (const auto* p : {&tml, &save, &content, &cache})
        if (!std::filesystem::path(*p).is_absolute()) { why = "worker folders must be absolute"; return false; }
    std::error_code ec;
    if (!std::filesystem::exists(tml + L"\\tModLoader.dll", ec) || !std::filesystem::exists(tml + L"\\dotnet\\dotnet.exe", ec)) { why = "tModLoader is not installed (Steam, free with Terraria; start it once)"; return false; }
    if (!std::filesystem::exists(content + L"\\Images", ec)) { why = "Terraria is not installed"; return false; }
    if (!std::filesystem::exists(save + L"\\Mods\\NightreignBridge.tmod", ec)) { why = "NightreignBridge.tmod is missing from the package"; return false; }
    std::filesystem::create_directories(save + L"\\Worlds", ec);
    std::filesystem::create_directories(cache, ec);
    if (ending) { WaitForSingleObject(ending, 1000); CloseHandle(ending); ending = nullptr; }  // it may still hold the save folder's files
    const std::wstring name = std::format(L"Local\\NightreignTerraria_{}_{}", GetCurrentProcessId(), GetTickCount64());
    mapping_ = CreateFileMappingW(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE, 0, DWORD(kSize), name.c_str());
    base_ = mapping_ ? static_cast<uint8_t*>(MapViewOfFile(mapping_, FILE_MAP_ALL_ACCESS, 0, 0, kSize)) : nullptr;
    job_ = CreateJobObjectW(nullptr, nullptr);
    if (!base_ || !job_) { why = "shared memory unavailable"; Stop(); return false; }
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limit{};
    limit.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    SetInformationJobObject(job_, JobObjectExtendedLimitInformation, &limit, sizeof(limit));
    std::wstring env;
    auto* const own = GetEnvironmentStringsW();
    for (const wchar_t* e = own; e && *e; e += wcslen(e) + 1)
        if (wcsncmp(e, L"NR_", 3) != 0 && _wcsnicmp(e, L"DOTNET_", 7) != 0) env.append(e).push_back(0);
    if (own) FreeEnvironmentStringsW(own);
    env.append(L"NR_BRIDGE_NAME=" + name).push_back(0);
    env.append(std::format(L"NR_PARENT_PID={}", GetCurrentProcessId())).push_back(0);
    env.append(L"NR_TERRARIA_CONTENT=" + content).push_back(0);
    env.append(L"NR_CACHE=" + cache).push_back(0);
    if (boss) env.append(std::format(L"NR_BOSS={}", boss)).push_back(0);
    if (!arena.empty()) env.append(L"NR_ARENA=" + arena).push_back(0);
    if (!world.empty()) {
        env.append(L"NR_ARENA_RECT=" + std::wstring(rect.begin(), rect.end())).push_back(0);
        env.append(L"NR_ARENA_ENTRY=" + std::wstring(entry.begin(), entry.end())).push_back(0);
    }
    env.push_back(0);
    std::wstring line = std::format(L"\"{0}\\dotnet\\dotnet.exe\" tModLoader.dll -server -nosteam -noupnp -ip 127.0.0.1 -players 1 -savedirectory \"{1}\" "
        L"-tmlsavedirectory \"{1}\" -world \"{2}\"{3}", tml, save, world.empty() ? save + L"\\Worlds\\NightreignArena.wld" : world,
        world.empty() ? L" -autocreate 1 -worldname NightreignArena -difficulty 0" : L"");
    // The server reads its console: give it an open pipe that never speaks, and drop what it prints.
    SECURITY_ATTRIBUTES inherit{sizeof(inherit), nullptr, TRUE};
    HANDLE in = nullptr, inWrite = nullptr;
    CreatePipe(&in, &inWrite, &inherit, 0);
    SetHandleInformation(inWrite, HANDLE_FLAG_INHERIT, 0);
    HANDLE out = CreateFileW((save + L"\\worker_console.log").c_str(), GENERIC_WRITE, FILE_SHARE_READ, &inherit, CREATE_ALWAYS, 0, nullptr);
    STARTUPINFOW si{};
    si.cb = sizeof(si); si.dwFlags = STARTF_USESTDHANDLES; si.hStdInput = in; si.hStdOutput = si.hStdError = out;
    PROCESS_INFORMATION pi{};
    const bool ok = CreateProcessW(nullptr, line.data(), nullptr, nullptr, TRUE, CREATE_NO_WINDOW | CREATE_SUSPENDED | CREATE_UNICODE_ENVIRONMENT,
                                   env.data(), tml.c_str(), &si, &pi) != 0;
    const DWORD error = GetLastError();
    CloseHandle(in);
    if (out != INVALID_HANDLE_VALUE) CloseHandle(out);
    if (!ok) { CloseHandle(inWrite); why = std::format("tModLoader did not start (error {})", error); Stop(); return false; }
    AssignProcessToJobObject(job_, pi.hProcess);
    ResumeThread(pi.hThread);
    CloseHandle(pi.hThread);
    process_ = pi.hProcess;
    hurts_ = sounds_ = 0;
    return true;  // inWrite stays open for the life of this process
}
void Worker::Stop() {
    if (base_) reinterpret_cast<Input*>(base_ + kInput)->flags = 2;
    if (process_) { if (ending) CloseHandle(ending); ending = process_; }
    if (job_) CloseHandle(job_);  // ends the worker if it is still there
    if (base_) UnmapViewOfFile(base_);
    if (mapping_) CloseHandle(mapping_);
    process_ = job_ = mapping_ = nullptr; base_ = nullptr;
}
bool Worker::Running() const { return process_ && WaitForSingleObject(process_, 0) == WAIT_TIMEOUT; }
const Header* Worker::Head() const { return reinterpret_cast<const Header*>(base_); }
State Worker::GetState() const {
    if (!base_ || !Running()) return State::Error;
    if (Head()->magic != kMagic) return State::Loading;
    return Head()->version == kVersion ? State(Head()->state) : State::Error;
}
void Worker::SetPlayer(float x, float y, float vx, float vy, int facing, int hp, int hpMax, bool paused, bool immune) {
    if (!base_) return;
    auto& in = *reinterpret_cast<Input*>(base_ + kInput);
    in.x = x; in.y = y; in.vx = vx; in.vy = vy; in.facing = facing; in.hp = hp; in.hpMax = hpMax; in.immune = immune; in.flags = paused ? 1 : 0;
    in.seq++;
}
void Worker::Begin(int boss, int difficulty) {
    if (!base_) return;
    auto& in = *reinterpret_cast<Input*>(base_ + kInput);
    in.cmd = 1; in.boss = boss; in.difficulty = difficulty;
    hurts_ = Head()->hurtWrite; sounds_ = Head()->soundWrite;
    Fence(); in.cmdSeq++;
}
void Worker::EndFight() {
    if (!base_) return;
    auto& in = *reinterpret_cast<Input*>(base_ + kInput);
    in.cmd = 2; Fence(); in.cmdSeq++;
}
bool Worker::CommandDone() const { return base_ && Head()->cmdDone == reinterpret_cast<const Input*>(base_ + kInput)->cmdSeq; }
void Worker::Hit(const Npc& target, int damage, int direction) {
    if (!base_) return;
    auto& in = *reinterpret_cast<Input*>(base_ + kInput);
    reinterpret_cast<Strike*>(base_ + kStrikes)[in.strikeWrite % kRing] = {target.slot, target.type, damage, direction};
    Fence(); in.strikeWrite++;
}
bool Worker::Read(Frame& out) const {
    if (!base_) return false;
    for (int attempt = 0; attempt < 4; attempt++) {
        const uint8_t* at = base_ + kFrameAt + kStride * (Head()->latest % kFrames);
        FrameHead h, again;
        std::memcpy(&h, at, sizeof(h));
        if (h.seqA != h.seqB || h.npcs < 0 || h.npcs > kMaxNpcs || h.projectiles < 0 || h.projectiles > kMaxProjectiles) continue;
        out.npcs.resize(size_t(h.npcs)); out.projectiles.resize(size_t(h.projectiles));
        std::memcpy(out.npcs.data(), at + sizeof(h), out.npcs.size() * sizeof(Npc));
        std::memcpy(out.projectiles.data(), at + sizeof(h) + kMaxNpcs * sizeof(Npc), out.projectiles.size() * sizeof(Projectile));
        Fence();
        std::memcpy(&again, at, sizeof(again));
        if (again.seqA != h.seqA) continue;
        // A position that is no number must never reach a native body.
        std::erase_if(out.npcs, [](const Npc& n) { return !std::isfinite(n.x) || !std::isfinite(n.y) || !std::isfinite(n.vx) || !std::isfinite(n.vy); });
        std::erase_if(out.projectiles, [](const Projectile& p) { return !std::isfinite(p.x) || !std::isfinite(p.y) || !std::isfinite(p.vx) || !std::isfinite(p.vy); });
        out.tick = h.tick; out.day = h.day != 0;
        return true;
    }
    return false;
}
std::vector<Hurt> Worker::TakeHurts() {
    std::vector<Hurt> out;
    if (!base_) return out;
    const uint32_t end = Head()->hurtWrite;
    if (end - hurts_ > kRing) hurts_ = end - kRing;
    for (; hurts_ != end; hurts_++) out.push_back(reinterpret_cast<const Hurt*>(base_ + kHurts)[hurts_ % kRing]);
    return out;
}
std::vector<SoundOut> Worker::TakeSounds() {
    std::vector<SoundOut> out;
    if (!base_) return out;
    const uint32_t end = Head()->soundWrite;
    if (end - sounds_ > kRing) sounds_ = end - kRing;
    for (; sounds_ != end; sounds_++) { out.push_back(reinterpret_cast<const SoundOut*>(base_ + kSounds)[sounds_ % kRing]); out.back().path[111] = 0; }
    return out;
}

bool ArenaGrid::Load(const std::wstring& file) {
    std::ifstream in(std::filesystem::path(file), std::ios::binary);
    int32_t head[5]{};
    if (!in.read(reinterpret_cast<char*>(head), sizeof(head)) || head[0] != 0x5241524E || head[3] <= 0 || head[4] <= 0 || int64_t(head[3]) * head[4] > 1 << 21) return false;
    left = head[1]; top = head[2]; width = head[3]; height = head[4];
    tiles.resize(size_t(width) * size_t(height));
    return bool(in.read(reinterpret_cast<char*>(tiles.data()), std::streamsize(tiles.size() * sizeof(ArenaTile))));
}
const ArenaTile* ArenaGrid::At(int x, int y) const {
    return x < left || y < top || x >= left + width || y >= top + height || tiles.empty() ? nullptr : &tiles[size_t(y - top) * size_t(width) + size_t(x - left)];
}
std::optional<float> ArenaGrid::Support(float x, float y, float halfBody, bool dropping) const {
    const int x0 = int(std::floor((x - halfBody) / 16)), x1 = int(std::floor((x + halfBody) / 16));
    for (int row = std::max(top, int(std::floor(y / 16))); row < top + height; row++)
        for (int column = x0; column <= x1; column++) {
            const auto* t = At(column, row);
            if (!t || !t->solid || (dropping && t->solid == 2)) continue;
            const float surface = float(row * 16 + (t->shape & 8 ? 8 : 0));
            if (surface >= y - 4) return surface;  // feet already inside a platform are passing through it
        }
    return {};
}
int NearestStrike(const std::vector<std::pair<int, int>>& strikes, float damage) {
    int best = -1; float off = 1e9f;
    for (const auto& [d, request] : strikes)
        if (const float o = std::abs(float(d) - damage); o < off) { off = o; best = request; }
    return best;
}

void Trails::Add(const Frame& f) {
    for (auto it = points.begin(); it != points.end();)
        it = std::any_of(f.npcs.begin(), f.npcs.end(), [&](const Npc& n) { return n.slot == it->first && Ghosts(n.type); }) ? std::next(it) : points.erase(it);
    for (const auto& n : f.npcs) {
        const int keep = Ghosts(n.type);
        if (!keep) continue;
        auto& p = points[n.slot];
        if (!p.empty() && std::hypot(p[0].x - n.x, p[0].y - n.y) > 300) p.clear();  // moved in one step: no ghosts across the arena
        p.insert(p.begin(), {n.x, n.y, n.rotation});
        if (p.size() > size_t(keep)) p.resize(size_t(keep));
    }
    for (const auto& p : f.projectiles) {
        const int keep = ShotGhosts(p.type);
        if (!keep) continue;
        auto& s = shots[p.identity];
        if (s.type != p.type || f.tick < s.seen || f.tick - s.seen > 30) s = {p.type, f.tick, f.tick, {}};
        s.seen = f.tick;
        s.points.insert(s.points.begin(), {p.x, p.y, p.rotation});
        if (s.points.size() > size_t(keep)) s.points.resize(size_t(keep));
    }
    std::erase_if(shots, [&](const auto& s) { return s.second.seen != f.tick; });
}

std::vector<Sprite> BuildSprites(const Frame& f, const Trails& trails, const SheetSize& size, std::array<float, 2> player) {
    std::vector<Sprite> out;
    const Pen pen{out, size};
    const Point aim{player[0], player[1]};
    // Moon Lord's parts are one picture of their own, behind everything else: body, hands, head.
    for (const int part : {398, 397, 396})
        for (const auto& n : f.npcs) if (n.type == part && n.alpha < 255) Body(f, n, trails, pen, aim);
    // Later slots go behind, so a worm's head covers its body.
    for (auto it = f.npcs.rbegin(); it != f.npcs.rend(); ++it) {
        const Npc& n = *it;
        if (n.Hidden() || (n.type >= 396 && n.type <= 398)) continue;
        if (n.alpha >= 255 && n.type != 370) continue;  // Fishron's eyes stay in the dark
        Body(f, n, trails, pen, aim);
    }
    for (auto& s : out) s.body = true;
    // The deathray and the lightning are drawn by hand in the game: their alpha stays at 255.
    for (const auto& p : f.projectiles) if (p.alpha < 255 || p.type == 455 || p.type == 466) Shot(f, p, trails, pen);
    return out;
}
}  // namespace nbl::lab::terraria
