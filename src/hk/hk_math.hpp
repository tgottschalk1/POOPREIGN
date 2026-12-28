#pragma once
// Minimal Unity-compatible maths for the Hollow Knight runtime (left-handed, Y up,
// quaternions as x,y,z,w, Euler angles in degrees applied Z, X, Y like Unity).
#include <algorithm>
#include <cmath>
#include <numbers>

namespace nbl::hk {

constexpr float kPi = std::numbers::pi_v<float>;
constexpr float kDeg2Rad = kPi / 180.f;
constexpr float kRad2Deg = 180.f / kPi;

struct Vec2 {
    float x = 0, y = 0;
    Vec2 operator+(Vec2 o) const { return {x + o.x, y + o.y}; }
    Vec2 operator-(Vec2 o) const { return {x - o.x, y - o.y}; }
    Vec2 operator*(float s) const { return {x * s, y * s}; }
    Vec2 operator-() const { return {-x, -y}; }
    Vec2& operator+=(Vec2 o) { x += o.x; y += o.y; return *this; }
    float Length() const { return std::sqrt(x * x + y * y); }
    float Dot(Vec2 o) const { return x * o.x + y * o.y; }
    float Cross(Vec2 o) const { return x * o.y - y * o.x; }
    Vec2 Normalized() const { const float l = Length(); return l > 1e-5f ? Vec2{x / l, y / l} : Vec2{}; }
};

struct Vec3 {
    float x = 0, y = 0, z = 0;
    Vec3 operator+(Vec3 o) const { return {x + o.x, y + o.y, z + o.z}; }
    Vec3 operator-(Vec3 o) const { return {x - o.x, y - o.y, z - o.z}; }
    Vec3 operator*(float s) const { return {x * s, y * s, z * s}; }
    Vec3& operator+=(Vec3 o) { x += o.x; y += o.y; z += o.z; return *this; }
    bool operator==(const Vec3&) const = default;
    float Length() const { return std::sqrt(x * x + y * y + z * z); }
    Vec2 xy() const { return {x, y}; }
};

struct Color {
    float r = 1, g = 1, b = 1, a = 1;
    Color operator*(Color o) const { return {r * o.r, g * o.g, b * o.b, a * o.a}; }
    bool operator==(const Color&) const = default;
};

struct Quat {
    float x = 0, y = 0, z = 0, w = 1;
    Quat operator*(const Quat& b) const {
        return {w * b.x + x * b.w + y * b.z - z * b.y, w * b.y - x * b.z + y * b.w + z * b.x,
                w * b.z + x * b.y - y * b.x + z * b.w, w * b.w - x * b.x - y * b.y - z * b.z};
    }
    Quat Inverse() const { return {-x, -y, -z, w}; }
    Vec3 Rotate(Vec3 p) const {
        const float tx = 2 * (y * p.z - z * p.y), ty = 2 * (z * p.x - x * p.z), tz = 2 * (x * p.y - y * p.x);
        return {p.x + w * tx + y * tz - z * ty, p.y + w * ty + z * tx - x * tz, p.z + w * tz + x * ty - y * tx};
    }
    // Unity Quaternion.Euler: rotation about Z, then X, then Y (applied as Y * X * Z).
    static Quat Euler(Vec3 deg) {
        const auto axis = [](float angle, float ax, float ay, float az) {
            const float h = angle * kDeg2Rad * .5f, s = std::sin(h);
            return Quat{ax * s, ay * s, az * s, std::cos(h)};
        };
        return axis(deg.y, 0, 1, 0) * axis(deg.x, 1, 0, 0) * axis(deg.z, 0, 0, 1);
    }
    // Unity Quaternion.eulerAngles (degrees in [0, 360)).
    Vec3 EulerAngles() const {
        const auto wrap = [](float a) { a = std::fmod(a, 360.f); return a < 0 ? a + 360.f : a; };
        const float sinx = 2 * (w * x - y * z);
        Vec3 e;
        if (std::abs(sinx) >= .9999f) {
            // Gimbal lock (R = Ry*Rx*Rz with cos x = 0): fold the remainder into Y.
            const float sa = sinx > 0 ? 1.f : -1.f;
            e.x = 90.f * sa;
            e.y = std::atan2(sa * 2 * (x * y - w * z), 1 - 2 * (y * y + z * z)) * kRad2Deg;
            e.z = 0;
        } else {
            e.x = std::asin(std::clamp(sinx, -1.f, 1.f)) * kRad2Deg;
            e.y = std::atan2(2 * (w * y + x * z), 1 - 2 * (x * x + y * y)) * kRad2Deg;
            e.z = std::atan2(2 * (w * z + x * y), 1 - 2 * (x * x + z * z)) * kRad2Deg;
        }
        return {wrap(e.x), wrap(e.y), wrap(e.z)};
    }
    static Quat AngleZ(float deg) { return Euler({0, 0, deg}); }
};

// Column-major affine 3x4 (rotation*scale, translation).
struct Affine {
    float m[3][4] = {{1, 0, 0, 0}, {0, 1, 0, 0}, {0, 0, 1, 0}};
    static Affine TRS(Vec3 t, Quat r, Vec3 s) {
        Affine a;
        const Vec3 cx = r.Rotate({s.x, 0, 0}), cy = r.Rotate({0, s.y, 0}), cz = r.Rotate({0, 0, s.z});
        a.m[0][0] = cx.x; a.m[1][0] = cx.y; a.m[2][0] = cx.z;
        a.m[0][1] = cy.x; a.m[1][1] = cy.y; a.m[2][1] = cy.z;
        a.m[0][2] = cz.x; a.m[1][2] = cz.y; a.m[2][2] = cz.z;
        a.m[0][3] = t.x; a.m[1][3] = t.y; a.m[2][3] = t.z;
        return a;
    }
    Vec3 Point(Vec3 p) const {
        return {m[0][0] * p.x + m[0][1] * p.y + m[0][2] * p.z + m[0][3],
                m[1][0] * p.x + m[1][1] * p.y + m[1][2] * p.z + m[1][3],
                m[2][0] * p.x + m[2][1] * p.y + m[2][2] * p.z + m[2][3]};
    }
    Vec3 Vector(Vec3 p) const {
        return {m[0][0] * p.x + m[0][1] * p.y + m[0][2] * p.z, m[1][0] * p.x + m[1][1] * p.y + m[1][2] * p.z,
                m[2][0] * p.x + m[2][1] * p.y + m[2][2] * p.z};
    }
    Affine Inverse() const {
        const float a = m[0][0], b = m[0][1], c = m[0][2], d = m[1][0], e = m[1][1], f = m[1][2], g = m[2][0], h = m[2][1], i = m[2][2];
        const float A = e * i - f * h, B = -(d * i - f * g), C = d * h - e * g;
        float det = a * A + b * B + c * C;
        if (std::abs(det) < 1e-12f) det = det < 0 ? -1e-12f : 1e-12f;
        const float inv = 1.f / det;
        Affine r;
        r.m[0][0] = A * inv; r.m[0][1] = -(b * i - c * h) * inv; r.m[0][2] = (b * f - c * e) * inv;
        r.m[1][0] = B * inv; r.m[1][1] = (a * i - c * g) * inv; r.m[1][2] = -(a * f - c * d) * inv;
        r.m[2][0] = C * inv; r.m[2][1] = -(a * h - b * g) * inv; r.m[2][2] = (a * e - b * d) * inv;
        const Vec3 t{m[0][3], m[1][3], m[2][3]};
        const Vec3 it = r.Vector(t);
        r.m[0][3] = -it.x; r.m[1][3] = -it.y; r.m[2][3] = -it.z;
        return r;
    }
    Affine operator*(const Affine& b) const {
        Affine r;
        for (int i = 0; i < 3; i++)
            for (int j = 0; j < 4; j++) {
                r.m[i][j] = m[i][0] * b.m[0][j] + m[i][1] * b.m[1][j] + m[i][2] * b.m[2][j] + (j == 3 ? m[i][3] : 0.f);
            }
        return r;
    }
};

inline float Lerp(float a, float b, float t) { return a + (b - a) * t; }
inline float Clamp01(float v) { return std::clamp(v, 0.f, 1.f); }
inline bool Approximately(float a, float b) {
    return std::abs(b - a) < std::max(1e-6f * std::max(std::abs(a), std::abs(b)), 1.1754944e-38f * 8);
}
inline float DeltaAngle(float current, float target) {
    float d = std::fmod(target - current, 360.f);
    if (d < 0) d += 360.f;
    if (d > 180.f) d -= 360.f;
    return d;
}
inline float MoveTowards(float current, float target, float maxDelta) {
    if (std::abs(target - current) <= maxDelta) return target;
    return current + (target > current ? maxDelta : -maxDelta);
}

}  // namespace nbl::hk
