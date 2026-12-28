// Unity Physics2D subset: gravity/velocity integration, push-out of dynamic
// bodies from static/kinematic colliders, contact normals for CheckCollisionSide,
// trigger/collision enter/stay/exit messages and raycasts.
#include "hk/hk_core.hpp"
#include "hk/hk_behaviours.hpp"
#include "hk/hk_fsm.hpp"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <span>

namespace nbl::hk {

namespace {
constexpr float kSkin = .01f;  // Physics2DSettings default contact offset

bool PointInPolygon(Vec2 p, const std::vector<Vec2>& poly) {
    bool inside = false;
    for (size_t i = 0, j = poly.size() - 1; i < poly.size(); j = i++) {
        const Vec2 a = poly[i], b = poly[j];
        if (((a.y > p.y) != (b.y > p.y)) && (p.x < (b.x - a.x) * (p.y - a.y) / (b.y - a.y) + a.x)) inside = !inside;
    }
    return inside;
}
bool SegmentsIntersect(Vec2 p, Vec2 p2, Vec2 q, Vec2 q2) {
    const Vec2 r = p2 - p, s = q2 - q;
    const float d = r.Cross(s);
    if (std::abs(d) < 1e-9f) return false;
    const float t = (q - p).Cross(s) / d, u = (q - p).Cross(r) / d;
    return t >= 0 && t <= 1 && u >= 0 && u <= 1;
}
float SegmentDistance(Vec2 p, Vec2 a, Vec2 b) {
    const Vec2 ab = b - a;
    const float len = ab.Dot(ab);
    const float t = len > 0 ? std::clamp((p - a).Dot(ab) / len, 0.f, 1.f) : 0.f;
    return (a + ab * t - p).Length();
}
template <class F> void Edges(std::span<const Vec2> pts, bool closed, F&& f) {
    if (pts.size() < 2) return;
    for (size_t i = 0; i + 1 < pts.size(); i++) f(pts[i], pts[i + 1]);
    if (closed && pts.size() > 2) f(pts.back(), pts.front());
}
bool PolyPoly(const std::vector<Vec2>& a, bool ac, const std::vector<Vec2>& b, bool bc) {
    bool hit = false;
    Edges(a, ac, [&](Vec2 p, Vec2 p2) {
        if (hit) return;
        Edges(b, bc, [&](Vec2 q, Vec2 q2) { if (!hit && SegmentsIntersect(p, p2, q, q2)) hit = true; });
    });
    if (hit) return true;
    if (bc && b.size() > 2 && !a.empty() && PointInPolygon(a[0], b)) return true;
    if (ac && a.size() > 2 && !b.empty() && PointInPolygon(b[0], a)) return true;
    return false;
}
bool CirclePoly(Vec2 c, float r, const std::vector<Vec2>& poly, bool closed) {
    if (closed && poly.size() > 2 && PointInPolygon(c, poly)) return true;
    bool hit = false;
    Edges(poly, closed, [&](Vec2 a, Vec2 b) { if (!hit && SegmentDistance(c, a, b) <= r) hit = true; });
    return hit;
}

bool ShapesOverlap(const Shape2& a, const Shape2& b) {
    if (!a.bounds.Overlaps(b.bounds)) return false;
    for (const auto& pa : a.polygons) {
        for (const auto& pb : b.polygons) if (PolyPoly(pa, true, pb, true)) return true;
        for (const auto& cb : b.chains) if (PolyPoly(pa, true, cb, false)) return true;
        for (const auto& [c, r] : b.circles) if (CirclePoly(c, r, pa, true)) return true;
    }
    for (const auto& ca : a.chains) {
        for (const auto& pb : b.polygons) if (PolyPoly(ca, false, pb, true)) return true;
        for (const auto& cb : b.chains) if (PolyPoly(ca, false, cb, false)) return true;
        for (const auto& [c, r] : b.circles) if (CirclePoly(c, r, ca, false)) return true;
    }
    for (const auto& [c, r] : a.circles) {
        for (const auto& pb : b.polygons) if (CirclePoly(c, r, pb, true)) return true;
        for (const auto& cb : b.chains) if (CirclePoly(c, r, cb, false)) return true;
        for (const auto& [c2, r2] : b.circles) if ((c - c2).Length() <= r + r2) return true;
    }
    return false;
}

// SAT penetration of a convex body polygon against a convex piece (polygon or segment).
// Returns false if separated; otherwise `mtv` moves the body out.
bool Penetration(std::span<const Vec2> body, std::span<const Vec2> other, bool otherClosed, Vec2 bodyCenter, Vec2& mtv, const Vec2* from = nullptr) {
    // Continuous detection for edges: a body that crossed a segment this step
    // returns to the side it came from, even when the far exit is shorter.
    if (!otherClosed && from && other.size() == 2) {
        const Vec2 e = other[1] - other[0];
        const Vec2 n = Vec2{-e.y, e.x}.Normalized();
        if (n.Length() > 0) {
            float amin = 1e30f, amax = -1e30f;
            for (const Vec2 p : body) { const float d = p.Dot(n); amin = std::min(amin, d); amax = std::max(amax, d); }
            const float s = other[0].Dot(n);
            const float side = from->Dot(n) - s;
            // Only when the segment's span covers the body (not a corner graze).
            const Vec2 t = e.Normalized();
            float tmin = 1e30f, tmax = -1e30f;
            for (const Vec2 p : body) { const float d = p.Dot(t); tmin = std::min(tmin, d); tmax = std::max(tmax, d); }
            const float e0 = std::min(other[0].Dot(t), other[1].Dot(t)), e1 = std::max(other[0].Dot(t), other[1].Dot(t));
            const bool spans = (tmin + tmax) * .5f >= e0 && (tmin + tmax) * .5f <= e1;
            if (spans && amax > s && amin < s && std::abs(side) > 1e-4f) {
                mtv = side > 0 ? n * (s - amin) : n * (s - amax);
                return true;
            }
        }
    }
    static thread_local std::vector<Vec2> axes;  // keeps its memory: this runs thousands of times per step
    axes.clear();
    auto addAxes = [&](std::span<const Vec2> pts, bool closed) {
        Edges(pts, closed, [&](Vec2 a, Vec2 b) {
            const Vec2 e = b - a;
            const Vec2 n = Vec2{-e.y, e.x}.Normalized();
            if (n.Length() > 0) axes.push_back(n);
        });
    };
    addAxes(body, true);
    addAxes(other, otherClosed);
    // Push-out depth per axis is the shorter of the two exits. Plain interval
    // overlap is always zero on a segment's own normal (an edge has no
    // thickness), which let bodies pass straight through EdgeCollider2D terrain.
    float best = 1e30f;
    Vec2 bestAxis;
    for (const Vec2 axis : axes) {
        float amin = 1e30f, amax = -1e30f, bmin = 1e30f, bmax = -1e30f;
        for (const Vec2 p : body) { const float d = p.Dot(axis); amin = std::min(amin, d); amax = std::max(amax, d); }
        for (const Vec2 p : other) { const float d = p.Dot(axis); bmin = std::min(bmin, d); bmax = std::max(bmax, d); }
        if (amax <= bmin || bmax <= amin) return false;
        const float up = bmax - amin, down = amax - bmin;  // move body +axis / -axis
        float depth = std::min(up, down);
        Vec2 dir = up <= down ? axis : -axis;
        if (std::abs(up - down) < 1e-5f) {
            // Symmetric case: leave towards the side of the body's centre.
            Vec2 oc;
            for (const Vec2 p : other) oc += p;
            oc = oc * (1.f / float(other.size()));
            dir = (bodyCenter - oc).Dot(axis) >= 0 ? axis : -axis;
        }
        if (depth < best) { best = depth; bestAxis = dir; }
    }
    mtv = bestAxis * best;
    return true;
}

std::array<Vec2, 12> CircleToPolygon(Vec2 c, float r) {
    static const std::array<Vec2, 12> unit = [] {
        std::array<Vec2, 12> u;
        for (int i = 0; i < 12; i++) {
            const float a = float(i) * (2 * kPi / 12);
            u[size_t(i)] = {std::cos(a), std::sin(a)};
        }
        return u;
    }();
    std::array<Vec2, 12> out;
    for (size_t i = 0; i < 12; i++) out[i] = {c.x + unit[i].x * r, c.y + unit[i].y * r};
    return out;
}

// The solid outline of a body: its polygons, circles as twelve-gons. Reuses the memory of out.
void BodyPolygons(const Shape2& shape, std::vector<std::vector<Vec2>>& out) {
    out.resize(shape.polygons.size() + shape.circles.size());
    size_t n = 0;
    for (const auto& p : shape.polygons) out[n++].assign(p.begin(), p.end());
    for (const auto& [c, r] : shape.circles) { const auto p = CircleToPolygon(c, r); out[n++].assign(p.begin(), p.end()); }
}

bool IsConvex(const std::vector<Vec2>& p) {
    if (p.size() < 4) return true;
    int sign = 0;
    for (size_t i = 0; i < p.size(); i++) {
        const Vec2 a = p[i], b = p[(i + 1) % p.size()], c = p[(i + 2) % p.size()];
        const float cr = (b - a).Cross(c - b);
        if (std::abs(cr) < 1e-7f) continue;
        const int s = cr > 0 ? 1 : -1;
        if (sign && s != sign) return false;
        sign = s;
    }
    return true;
}

void Dispatch(World& w, GameObject* target, Collider2D* other, ProxyListener::Kind kind) {
    if (!Alive(target)) return;
    std::vector<Component*> list;
    for (auto& c : target->components) list.push_back(c.get());
    for (Component* c : list) {
        if (!c->enabledActive && c->IsBehaviour()) continue;
        switch (kind) {
            case ProxyListener::Kind::TriggerEnter: c->OnTriggerEnter2D(other); break;
            case ProxyListener::Kind::TriggerStay: c->OnTriggerStay2D(other); break;
            case ProxyListener::Kind::TriggerExit: c->OnTriggerExit2D(other); break;
            default: break;
        }
        if (!Alive(target)) return;
    }
    if (auto it = w.proxies.find(target); it != w.proxies.end()) {
        auto listeners = it->second;
        for (auto& l : listeners)
            if (l.kind == kind) l.fn(other, nullptr);
    }
}
void DispatchCollision(World& w, GameObject* target, const Collision2D& c, ProxyListener::Kind kind) {
    if (!Alive(target)) return;
    std::vector<Component*> list;
    for (auto& comp : target->components) list.push_back(comp.get());
    for (Component* comp : list) {
        if (!comp->enabledActive && comp->IsBehaviour()) continue;
        switch (kind) {
            case ProxyListener::Kind::CollisionEnter: comp->OnCollisionEnter2D(c); break;
            case ProxyListener::Kind::CollisionStay: comp->OnCollisionStay2D(c); break;
            case ProxyListener::Kind::CollisionExit: comp->OnCollisionExit2D(c); break;
            default: break;
        }
        if (!Alive(target)) return;
    }
    if (auto it = w.proxies.find(target); it != w.proxies.end()) {
        auto listeners = it->second;
        for (auto& l : listeners)
            if (l.kind == kind) l.fn(c.collider, &c);
    }
}
}  // namespace

void Collider2D::Awake() {
    auto& list = go->world->colliders;
    if (std::find(list.begin(), list.end(), this) == list.end()) list.push_back(this);
}

Rigidbody2D* Collider2D::AttachedRigidbody() const {
    for (const GameObject* g = go; g; g = g->parent)
        if (auto* rb = g->Get<Rigidbody2D>()) return rb;
    return nullptr;
}

void Collider2D::WorldShape(Shape2& s) const {
    s.bounds = {};
    s.circles.clear();
    if (kind != Kind::Box && kind != Kind::Polygon) s.polygons.clear();
    if (kind != Kind::Edge) s.chains.clear();
    const Affine m = go->LocalToWorld();
    auto pt = [&](Vec2 p) { const Vec3 w = m.Point({p.x, p.y, 0}); return Vec2{w.x, w.y}; };
    switch (kind) {
        case Kind::Box: {
            const Vec2 h = size * .5f;
            s.polygons.resize(1);
            const Vec2 poly[4] = {pt(offset + Vec2{-h.x, -h.y}), pt(offset + Vec2{h.x, -h.y}), pt(offset + Vec2{h.x, h.y}), pt(offset + Vec2{-h.x, h.y})};
            for (auto p : poly) s.bounds.Add(p);
            s.polygons[0].assign(poly, poly + 4);
            break;
        }
        case Kind::Circle: {
            const Vec3 ls = go->LossyScale();
            const float r = radius * std::max(std::abs(ls.x), std::abs(ls.y));
            const Vec2 c = pt(offset);
            s.circles.push_back({c, r});
            s.bounds.Add(c - Vec2{r, r});
            s.bounds.Add(c + Vec2{r, r});
            break;
        }
        case Kind::Polygon: {
            size_t n = 0;
            for (const auto& path : paths) {
                if (n == s.polygons.size()) s.polygons.emplace_back();
                auto& poly = s.polygons[n];
                poly.clear();
                for (const Vec2 p : path) { poly.push_back(pt(p + offset)); s.bounds.Add(poly.back()); }
                if (poly.size() >= 3) n++;
            }
            s.polygons.resize(n);
            break;
        }
        case Kind::Edge: {
            size_t n = 0;
            for (const auto& path : paths) {
                if (n == s.chains.size()) s.chains.emplace_back();
                auto& chain = s.chains[n];
                chain.clear();
                for (const Vec2 p : path) { chain.push_back(pt(p + offset)); s.bounds.Add(chain.back()); }
                if (chain.size() >= 2) n++;
            }
            s.chains.resize(n);
            if (s.bounds.Valid()) {
                s.bounds.min = s.bounds.min - Vec2{edgeRadius + kSkin, edgeRadius + kSkin};
                s.bounds.max = s.bounds.max + Vec2{edgeRadius + kSkin, edgeRadius + kSkin};
            }
            break;
        }
    }
}

void World::ForgetCollider(Collider2D* c) {
    std::erase(colliders, c);
    std::erase_if(triggerPairs, [&](const auto& p) { return p.first.a == c || p.first.b == c; });
    std::erase_if(collisionPairs, [&](const auto& p) { return p.first.a == c || p.first.b == c; });
}

void World::PhysicsStep(float dt) {
    // Active colliders this step.
    struct Entry { Collider2D* c; Rigidbody2D* rb; Shape2 shape; };
    static thread_local std::vector<Entry> pool;  // the shapes keep their memory from step to step
    auto gather = [&] {
        size_t n = 0;
        for (Collider2D* c : colliders)
            if (c->enabled && Alive(c->go) && c->go->ActiveInHierarchy()) {
                Rigidbody2D* rb = c->AttachedRigidbody();
                if (rb && !rb->simulated) continue;
                if (n == pool.size()) pool.emplace_back();
                pool[n].c = c;
                pool[n].rb = rb;
                c->WorldShape(pool[n++].shape);
            }
        return std::span<Entry>(pool.data(), n);
    };

    // 1. Integrate bodies.
    std::vector<Rigidbody2D*> bodies;
    for (const auto& o : objects) {
        if (o->destroyed || o->prefabAsset || !o->ActiveInHierarchy()) continue;
        if (auto* rb = o->Get<Rigidbody2D>(); rb && rb->simulated && rb->bodyType != 2) bodies.push_back(rb);
    }
    for (Rigidbody2D* rb : bodies) {
        if (rb->go == hero) continue;  // driven by the Nightreign player
        rb->contacts.clear();
        if (rb->bodyType == 0) {
            rb->velocity += gravity * (rb->gravityScale * dt);
            if (rb->drag > 0) rb->velocity = rb->velocity * (1.f / (1.f + rb->drag * dt));
        }
        if (rb->constraints & 1) rb->velocity.x = 0;
        if (rb->constraints & 2) rb->velocity.y = 0;
        Vec3 p = rb->go->Position();
        p.x += rb->velocity.x * dt;
        p.y += rb->velocity.y * dt;
        rb->stepMotion = rb->velocity * dt;
        rb->go->SetPosition(p);
        if (!(rb->constraints & 4) && rb->angularVelocity != 0) {
            if (rb->bodyType == 0 && rb->angularDrag > 0) rb->angularVelocity *= 1.f / (1.f + rb->angularDrag * dt);
            rb->go->SetRotation(Quat::AngleZ(rb->angularVelocity * dt) * rb->go->Rotation());
        }
    }

    std::span<Entry> entries = gather();

    // 2. Resolve dynamic bodies against static/kinematic solids.
    std::unordered_map<PairKey, Vec2, PairHash> touching;  // body collider, other -> normal
    std::vector<size_t> solids;  // what a dynamic body can rest on; nothing below changes these conditions
    for (size_t i = 0; i < entries.size(); i++)
        if (!entries[i].c->isTrigger && !(entries[i].rb && entries[i].rb->bodyType == 0)) solids.push_back(i);
    std::vector<size_t> own;
    static thread_local std::vector<std::vector<Vec2>> bodyPolys;
    static thread_local Shape2 probe;
    for (Rigidbody2D* rb : bodies) {
        if (rb->bodyType != 0 || rb->go == hero) continue;
        own.clear();
        for (size_t i = 0; i < entries.size(); i++) if (entries[i].rb == rb && !entries[i].c->isTrigger) own.push_back(i);
        if (own.empty()) continue;
        for (int iteration = 0; iteration < 3; iteration++) {
            bool moved = false;
            for (const size_t ownIndex : own) {
                Entry& self = entries[ownIndex];
                self.c->WorldShape(self.shape);
                BodyPolygons(self.shape, bodyPolys);
                static const char* dbg = std::getenv("HKSIM_PHYS");
                if (dbg && rb->go->name == dbg)
                    std::fprintf(stderr, "phys %s self %s bounds %.2f,%.2f..%.2f,%.2f vel %.2f,%.2f\n", rb->go->name.c_str(), self.c->go->name.c_str(),
                                 self.shape.bounds.min.x, self.shape.bounds.min.y, self.shape.bounds.max.x, self.shape.bounds.max.y, rb->velocity.x, rb->velocity.y);
                for (const size_t solidIndex : solids) {
                    Entry& other = entries[solidIndex];
                    Bounds2 grown = self.shape.bounds;
                    grown.min = grown.min - Vec2{kSkin, kSkin};
                    grown.max = grown.max + Vec2{kSkin, kSkin};
                    if (!grown.Overlaps(other.shape.bounds)) continue;
                    if (!LayersCollide(self.c->go->layer, other.c->go->layer) || Ignored(self.c, other.c)) continue;
                    for (const auto& body : bodyPolys) {
                        Vec2 center;
                        for (Vec2 p : body) center += p;
                        center = center * (1.f / float(body.size()));
                        Vec2 best;
                        float depth = 0;
                        const Vec2 from = center - rb->stepMotion;
                        auto test = [&](std::span<const Vec2> piece, bool closed) {
                            Vec2 mtv;
                            if (Penetration(body, piece, closed, center, mtv, &from) && mtv.Length() > depth) { depth = mtv.Length(); best = mtv; }
                        };
                        for (const auto& poly : other.shape.polygons) {
                            if (IsConvex(poly)) test(poly, true);
                            else Edges(poly, true, [&](Vec2 a, Vec2 b) { const Vec2 piece[2] = {a, b}; test(piece, false); });
                        }
                        for (const auto& chain : other.shape.chains) Edges(chain, false, [&](Vec2 a, Vec2 b) { const Vec2 piece[2] = {a, b}; test(piece, false); });
                        for (const auto& [c, r] : other.shape.circles) test(CircleToPolygon(c, r), true);
                        if (depth <= 0) continue;
                        const Vec2 n = best.Normalized();
                        // Leave Unity's resting gap (half the 0.01 contact offset) so
                        // short edge raycasts (CheckCollisionSide) start outside terrain.
                        best += n * (kSkin * .5f);
                        Vec3 p = rb->go->Position();
                        p.x += best.x;
                        p.y += best.y;
                        rb->go->SetPosition(p);
                        const float into = rb->velocity.Dot(n);
                        if (into < 0) rb->velocity = rb->velocity - n * into;
                        touching[{self.c, other.c}] = n;
                        rb->contacts.push_back({self.c, other.c, n, center - n * (body.size() ? 0.f : 0.f)});
                        moved = true;
                        self.c->WorldShape(self.shape);
                        BodyPolygons(self.shape, bodyPolys);
                    }
                }
            }
            if (!moved) break;
        }
        // Resting contact: report surfaces within the skin distance as touching.
        for (const size_t ownIndex : own) {
            Entry& self = entries[ownIndex];
            self.c->WorldShape(self.shape);
            probe = self.shape;
            for (auto& poly : probe.polygons) {
                Vec2 c;
                for (auto p : poly) c += p;
                c = c * (1.f / float(poly.size()));
                for (auto& p : poly) p = c + (p - c) * 1.f + (p - c).Normalized() * (kSkin * 2);
            }
            probe.bounds.min = probe.bounds.min - Vec2{kSkin * 2, kSkin * 2};
            probe.bounds.max = probe.bounds.max + Vec2{kSkin * 2, kSkin * 2};
            for (const size_t solidIndex : solids) {
                Entry& other = entries[solidIndex];
                if (!probe.bounds.Overlaps(other.shape.bounds)) continue;
                if (!LayersCollide(self.c->go->layer, other.c->go->layer) || Ignored(self.c, other.c)) continue;
                if (touching.contains({self.c, other.c}) || !ShapesOverlap(probe, other.shape)) continue;
                // Normal: from the other shape's nearest bounds face towards the body.
                const Bounds2& a = self.shape.bounds;
                const Bounds2& b = other.shape.bounds;
                const float dx1 = a.min.x - b.max.x, dx2 = b.min.x - a.max.x, dy1 = a.min.y - b.max.y, dy2 = b.min.y - a.max.y;
                Vec2 n{0, 1};
                float m = std::abs(dy1);
                if (std::abs(dy2) < m) { m = std::abs(dy2); n = {0, -1}; }
                if (std::abs(dx1) < m) { m = std::abs(dx1); n = {1, 0}; }
                if (std::abs(dx2) < m) { n = {-1, 0}; }
                touching[{self.c, other.c}] = n;
                rb->contacts.push_back({self.c, other.c, n, self.shape.bounds.Center() - Vec2{n.x * a.Extents().x, n.y * a.Extents().y}});
            }
        }
    }

    // Capture damage before collision/trigger callbacks can disable a hitter
    // or recycle a projectile. Unity's DamageHero sees that same contact.
    const auto hit = HeroHazard();
    if (hit.source && (!heroContact.source ||
        (hit.RespawnsHero() && !heroContact.RespawnsHero()))) heroContact = hit;

    // 3. Collision messages for touching pairs.
    for (const auto& [key, normal] : touching) {
        const bool fresh = !collisionPairs.contains(key);
        collisionPairs[key] = frame;
        Rigidbody2D* rbA = key.a->AttachedRigidbody();
        Rigidbody2D* rbB = key.b->AttachedRigidbody();
        Collision2D toA;
        toA.gameObject = key.b->go;
        toA.collider = key.b;
        toA.otherCollider = key.a;
        toA.rigidbody = rbB;
        toA.contacts.push_back({key.a->WorldBounds().Center() - normal * key.a->WorldBounds().Extents().Length(), normal, key.b, key.a});
        toA.relativeVelocity = rbA ? rbA->velocity : Vec2{};
        Collision2D toB = toA;
        toB.gameObject = key.a->go;
        toB.collider = key.a;
        toB.otherCollider = key.b;
        toB.rigidbody = rbA;
        toB.contacts[0].normal = -normal;
        const auto kind = fresh ? ProxyListener::Kind::CollisionEnter : ProxyListener::Kind::CollisionStay;
        DispatchCollision(*this, key.a->go, toA, kind);
        if (rbA && rbA->go != key.a->go) DispatchCollision(*this, rbA->go, toA, kind);
        DispatchCollision(*this, key.b->go, toB, kind);
        if (rbB && rbB->go != key.b->go) DispatchCollision(*this, rbB->go, toB, kind);
    }
    std::vector<PairKey> ended;
    for (const auto& [key, seen] : collisionPairs)
        if (seen != frame || !touching.contains(key)) ended.push_back(key);
    for (const PairKey& key : ended) {
        collisionPairs.erase(key);
        if (!Alive(key.a->go) || !Alive(key.b->go)) continue;
        Collision2D toA;
        toA.gameObject = key.b->go;
        toA.collider = key.b;
        toA.otherCollider = key.a;
        Collision2D toB = toA;
        toB.gameObject = key.a->go;
        toB.collider = key.a;
        toB.otherCollider = key.b;
        DispatchCollision(*this, key.a->go, toA, ProxyListener::Kind::CollisionExit);
        if (auto* rb = key.a->AttachedRigidbody(); rb && rb->go != key.a->go) DispatchCollision(*this, rb->go, toA, ProxyListener::Kind::CollisionExit);
        DispatchCollision(*this, key.b->go, toB, ProxyListener::Kind::CollisionExit);
        if (auto* rb = key.b->AttachedRigidbody(); rb && rb->go != key.b->go) DispatchCollision(*this, rb->go, toB, ProxyListener::Kind::CollisionExit);
    }

    // 4. Triggers. Shapes are recomputed after resolution.
    entries = gather();
    std::unordered_map<PairKey, bool, PairHash> overlapping;
    std::vector<Bounds2> boxes(entries.size());  // side by side: nearly every pair is told apart by these alone
    for (size_t i = 0; i < entries.size(); i++) boxes[i] = entries[i].shape.bounds;
    for (size_t i = 0; i < entries.size(); i++) {
        for (size_t j = i + 1; j < entries.size(); j++) {
            if (!boxes[i].Overlaps(boxes[j])) continue;
            const Entry& a = entries[i];
            const Entry& b = entries[j];
            if (!a.c->isTrigger && !b.c->isTrigger) continue;
            if (!a.rb && !b.rb) continue;
            if (a.rb && a.rb == b.rb) continue;
            if (!LayersCollide(a.c->go->layer, b.c->go->layer)) continue;
            if (!ShapesOverlap(a.shape, b.shape)) continue;
            PairKey key = a.c < b.c ? PairKey{a.c, b.c} : PairKey{b.c, a.c};
            overlapping[key] = true;
        }
    }
    auto send = [&](const PairKey& key, ProxyListener::Kind kind) {
        Collider2D* a = key.a;
        Collider2D* b = key.b;
        Dispatch(*this, a->go, b, kind);
        if (Alive(a->go)) if (auto* rb = a->AttachedRigidbody(); rb && rb->go != a->go) Dispatch(*this, rb->go, b, kind);
        if (!Alive(b->go)) return;
        Dispatch(*this, b->go, a, kind);
        if (Alive(b->go)) if (auto* rb = b->AttachedRigidbody(); rb && rb->go != b->go) Dispatch(*this, rb->go, a, kind);
    };
    for (const auto& [key, v] : overlapping) {
        const bool fresh = !triggerPairs.contains(key);
        triggerPairs[key] = frame;
        send(key, fresh ? ProxyListener::Kind::TriggerEnter : ProxyListener::Kind::TriggerStay);
    }
    std::vector<PairKey> exits;
    for (const auto& [key, seen] : triggerPairs)
        if (!overlapping.contains(key)) exits.push_back(key);
    for (const PairKey& key : exits) {
        triggerPairs.erase(key);
        if (Alive(key.a->go) && Alive(key.b->go)) send(key, ProxyListener::Kind::TriggerExit);
    }
}

World::HeroHit World::HeroHazard() const {
    HeroHit out;
    if (!heroBox || !heroBox->ActiveInHierarchy()) return out;
    const Collider2D* box = heroBox->Get<Collider2D>();
    if (!box || !box->enabled) return out;
    const Shape2 heroShape = box->WorldShape();
    for (Collider2D* c : colliders) {
        if (!c->enabled || !Alive(c->go) || !LayersCollide(heroBox->layer, c->go->layer) || !c->go->ActiveInHierarchy() || c->go == hero || c->go == heroBox) continue;
        int damage = 0, hazard = 1;
        if (Ignored(box, c)) continue;
        if (const auto* rb = c->AttachedRigidbody(); rb && !rb->simulated) continue;
        if (FsmComponent* f = FindFsm(c->go, "damages_hero")) {
            if (Var* v = f->fsm->FindVar(VarType::Int, "damageDealt", false)) damage = v->value.i;
            if (Var* v = f->fsm->FindVar(VarType::Int, "hazardType", false)) hazard = v->value.i;
        } else if (auto* dh = c->go->Get<DamageHero>()) {
            if (!dh->enabled) continue;  // Silksong SetDamageHero (HK never disables it)
            damage = dh->damageDealt;
            hazard = dh->hazardType;
        } else continue;
        if (damage <= 0) continue;
        if (!ShapesOverlap(heroShape, c->WorldShape())) continue;
        const HeroHit hit{c->go, damage, hazard, c->go->Position().x > heroBox->Position().x ? 1 : -1};
        if (hit.RespawnsHero()) return hit;
        if (!out.source || (out.hazardType == 0 && hazard != 0)) out = hit;
    }
    return out;
}

bool World::Raycast(Vec2 origin, Vec2 dir, float distance, uint32_t layerMask, RayHit& hit, bool hitTriggers) const {
    const Vec2 d = dir.Normalized();
    if (d.Length() == 0) return false;
    if (distance <= 0 || distance > 1e6f) distance = 1e6f;
    const Vec2 end = origin + d * distance;
    float best = 2;
    for (Collider2D* c : colliders) {
        if (!c->enabled || !Alive(c->go) || !((layerMask >> (c->go->layer & 31)) & 1u)) continue;
        if ((c->isTrigger && !hitTriggers) || !c->go->ActiveInHierarchy()) continue;
        if (const auto* rb = c->AttachedRigidbody(); rb && !rb->simulated) continue;
        const Shape2 s = c->WorldShape();
        // queriesStartInColliders=false: ignore shapes containing the origin.
        bool inside = false;
        for (const auto& poly : s.polygons) if (PointInPolygon(origin, poly)) inside = true;
        for (const auto& [cc, r] : s.circles) if ((origin - cc).Length() < r) inside = true;
        if (inside) continue;
        auto segment = [&](Vec2 a, Vec2 b) {
            const Vec2 r = end - origin, e = b - a;
            const float den = r.Cross(e);
            if (std::abs(den) < 1e-9f) return;
            const float t = (a - origin).Cross(e) / den, u = (a - origin).Cross(r) / den;
            if (t < 0 || t > 1 || u < 0 || u > 1 || t >= best) return;
            best = t;
            Vec2 n = Vec2{-e.y, e.x}.Normalized();
            if (n.Dot(d) > 0) n = -n;
            hit = {c, origin + r * t, n, t * distance, t};
        };
        for (const auto& poly : s.polygons) Edges(poly, true, segment);
        for (const auto& chain : s.chains) Edges(chain, false, segment);
        for (const auto& [cc, r] : s.circles) {
            const Vec2 f = origin - cc;
            const Vec2 rr = end - origin;
            const float A = rr.Dot(rr), B = 2 * f.Dot(rr), C = f.Dot(f) - r * r;
            const float disc = B * B - 4 * A * C;
            if (disc < 0 || A == 0) continue;
            const float t = (-B - std::sqrt(disc)) / (2 * A);
            if (t < 0 || t > 1 || t >= best) continue;
            best = t;
            const Vec2 p = origin + rr * t;
            hit = {c, p, (p - cc).Normalized(), t * distance, t};
        }
    }
    return best <= 1;
}

bool World::GroundBelow(Vec2 feet, float below) const {
    RayHit hit;
    return Raycast({feet.x, feet.y + .5f}, {0, -1}, .5f + below, 1u << 8, hit);
}

bool World::SupportsSurface(float center, float top, float width) const {
    const float inset = std::max(0.f, width * .5f - .1f);
    for (float x : {center - inset, center, center + inset}) {
        RayHit hit;
        if (!Raycast({x, top + .08f}, {0, -1}, .16f, 1u << 8, hit) ||
            hit.normal.y < .5f || std::abs(hit.point.y - top) > .04f) return false;
    }
    return true;
}

std::vector<Collider2D*> World::OverlapPoint(Vec2 p, uint32_t layerMask) const {
    std::vector<Collider2D*> out;
    Shape2 point;
    point.circles.push_back({p, .001f});
    point.bounds.Add(p);
    for (Collider2D* c : colliders) {
        if (!c->enabled || !Alive(c->go) || !c->go->ActiveInHierarchy()) continue;
        if (!((layerMask >> (c->go->layer & 31)) & 1u)) continue;
        if (ShapesOverlap(point, c->WorldShape())) out.push_back(c);
    }
    return out;
}

}  // namespace nbl::hk
