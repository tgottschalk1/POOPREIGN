// simplify <in.bin> <out.bin> <target triangles>: quadric half-edge collapse. Vertices are only ever merged onto existing
// ones, so uvs / normals stay valid; uv seams collapse along the seam only (a second, looser round may cross them).
// in : i32 n, i32 t, n * (f32 pos[3], f32 uv[2], i32 material), t * i32[3]        out: i32 t, t * i32[3]
using System.Numerics;

static class Simplify
{
    struct Quad
    {
        public double a, b, c, d, e, f, g, h, i, j;
        public static Quad Plane(Vector3 n, double w, double k) => new() { a = k * n.X * n.X, b = k * n.X * n.Y, c = k * n.X * n.Z, d = k * n.X * w, e = k * n.Y * n.Y, f = k * n.Y * n.Z, g = k * n.Y * w, h = k * n.Z * n.Z, i = k * n.Z * w, j = k * w * w };
        public void Add(in Quad q) { a += q.a; b += q.b; c += q.c; d += q.d; e += q.e; f += q.f; g += q.g; h += q.h; i += q.i; j += q.j; }
        public readonly double At(Vector3 p) => a * p.X * p.X + 2 * b * p.X * p.Y + 2 * c * p.X * p.Z + 2 * d * p.X + e * p.Y * p.Y + 2 * f * p.Y * p.Z + 2 * g * p.Y + h * p.Z * p.Z + 2 * i * p.Z + j;
    }

    public static int Run(string input, string output, int target)
    {
        using var r = new BinaryReader(new MemoryStream(File.ReadAllBytes(input)));
        int n = r.ReadInt32(), t = r.ReadInt32();
        var pos = new Vector3[n]; var uv = new Vector2[n]; var mat = new int[n];
        for (int i = 0; i < n; ++i) { pos[i] = new(r.ReadSingle(), r.ReadSingle(), r.ReadSingle()); uv[i] = new(r.ReadSingle(), r.ReadSingle()); mat[i] = r.ReadInt32(); }
        var tri = new int[t][]; for (int i = 0; i < t; ++i) tri[i] = [r.ReadInt32(), r.ReadInt32(), r.ReadInt32()];
        // position groups (per material); identical wedges are welded first
        var keyOf = new Dictionary<(int, int, int, int), int>(); var wedge = new Dictionary<(int, int, int), int>();
        var lo = pos.Aggregate(Vector3.Min); var hi = pos.Aggregate(Vector3.Max); float size = (hi - lo).Length(), grid = 20000 / size;
        var grp = new int[n]; var weld = new int[n]; var gp = new List<Vector3>();
        for (int i = 0; i < n; ++i) {
            var q = (pos[i] - lo) * grid; var k = ((int)MathF.Round(q.X), (int)MathF.Round(q.Y), (int)MathF.Round(q.Z), mat[i]);
            if (!keyOf.TryGetValue(k, out grp[i])) { grp[i] = keyOf[k] = gp.Count; gp.Add(pos[i]); }
            var w = (grp[i], (int)MathF.Round(uv[i].X * 2048), (int)MathF.Round(uv[i].Y * 2048));
            if (!wedge.TryGetValue(w, out weld[i])) weld[i] = wedge[w] = i;
        }
        int g = gp.Count, live = 0;
        var alive = new bool[t]; var of = new List<int>[g]; for (int i = 0; i < g; ++i) of[i] = [];
        var seen = new HashSet<(int, int, int)>();
        for (int i = 0; i < t; ++i) {
            for (int k = 0; k < 3; ++k) tri[i][k] = weld[tri[i][k]];
            int a = grp[tri[i][0]], b = grp[tri[i][1]], c = grp[tri[i][2]];
            if (a == b || b == c || a == c) continue;
            alive[i] = true; ++live; of[a].Add(i); of[b].Add(i); of[c].Add(i);
        }
        var quad = new Quad[g];
        Vector3 Cross(int i) => Vector3.Cross(gp[grp[tri[i][1]]] - gp[grp[tri[i][0]]], gp[grp[tri[i][2]]] - gp[grp[tri[i][0]]]);
        var edges = new Dictionary<(int, int), int>();
        for (int i = 0; i < t; ++i) if (alive[i]) {
            var c = Cross(i); float area = c.Length(); if (area <= 0) continue; var nn = c / area;
            var q = Quad.Plane(nn, -Vector3.Dot(nn, gp[grp[tri[i][0]]]), area);
            for (int k = 0; k < 3; ++k) { quad[grp[tri[i][k]]].Add(q); int a = grp[tri[i][k]], b = grp[tri[i][(k + 1) % 3]]; var e = a < b ? (a, b) : (b, a); edges[e] = edges.GetValueOrDefault(e) + 1; }
        }
        for (int i = 0; i < t; ++i) if (alive[i]) for (int k = 0; k < 3; ++k) {   // open borders keep their outline
            int a = grp[tri[i][k]], b = grp[tri[i][(k + 1) % 3]];
            if (edges[a < b ? (a, b) : (b, a)] != 1) continue;
            var ed = gp[b] - gp[a]; var nn = Vector3.Cross(ed, Cross(i)); float l = nn.Length(); if (l <= 0) continue; nn /= l;
            var q = Quad.Plane(nn, -Vector3.Dot(nn, gp[a]), ed.LengthSquared() * 3); quad[a].Add(q); quad[b].Add(q);
        }
        var version = new int[g]; var gone = new bool[g];
        for (int round = 0; round < 3 && live > target; ++round) {
            var heap = new PriorityQueue<(int from, int to, int va, int vb), double>();
            void Push(int a, int b) { var q = quad[a]; q.Add(quad[b]); double len = (gp[a] - gp[b]).LengthSquared();
                heap.Enqueue((a, b, version[a], version[b]), Math.Max(0, q.At(gp[b])) + len * size * size * 1e-9); }
            void PushAll(int a, bool both) { var nb = new HashSet<int>(); foreach (int i in of[a]) if (alive[i]) foreach (int v in tri[i]) if (grp[v] != a) nb.Add(grp[v]); foreach (int b in nb) { Push(a, b); if (both) Push(b, a); } }
            for (int i = 0; i < g; ++i) if (!gone[i]) PushAll(i, false);
            while (live > target && heap.TryDequeue(out var e, out _)) {
                var (a, b, va, vb) = e;
                if (gone[a] || gone[b] || version[a] != va || version[b] != vb) continue;
                var map = new Dictionary<int, int>(); bool ok = true;
                foreach (int i in of[a]) if (alive[i]) {   // wedges joined by a shared triangle
                    int wa = -1, wb = -1; foreach (int v in tri[i]) { if (grp[v] == a) wa = v; if (grp[v] == b) wb = v; }
                    if (wb >= 0) map.TryAdd(wa, wb);
                }
                foreach (int i in of[a]) { if (!alive[i]) continue;
                    int wa = tri[i].First(v => grp[v] == a); if (tri[i].Any(v => grp[v] == b)) continue;
                    if (!map.ContainsKey(wa)) {
                        if (round == 0) { ok = false; break; }
                        int best = -1; float bd = round == 1 ? 0.05f : 1e9f;
                        foreach (int j in of[b]) if (alive[j]) foreach (int v in tri[j]) if (grp[v] == b) { float d = Vector2.Distance(uv[v], uv[wa]); if (d < bd) { bd = d; best = v; } }
                        if (best < 0) { ok = false; break; } map[wa] = best;
                    }
                    var before = Cross(i); var p = new Vector3[3]; for (int k = 0; k < 3; ++k) p[k] = grp[tri[i][k]] == a ? gp[b] : gp[grp[tri[i][k]]];
                    var after = Vector3.Cross(p[1] - p[0], p[2] - p[0]);
                    if (Vector3.Dot(before, after) < 0.2f * before.Length() * after.Length()) { if (round < 2) { ok = false; break; } }
                }
                if (!ok) continue;
                foreach (int i in of[a]) { if (!alive[i]) continue;
                    if (tri[i].Any(v => grp[v] == b)) { alive[i] = false; --live; continue; }
                    for (int k = 0; k < 3; ++k) if (grp[tri[i][k]] == a) tri[i][k] = map[tri[i][k]];
                    of[b].Add(i);
                }
                gone[a] = true; quad[b].Add(quad[a]); ++version[b]; of[a].Clear(); of[b].RemoveAll(i => !alive[i]);
                PushAll(b, true);
            }
        }
        if (live > target) {  // thousands of loose cards: drop the smallest triangles
            var left = Enumerable.Range(0, t).Where(i => alive[i]).OrderBy(i => Cross(i).LengthSquared()).Take(live - target).ToList();
            foreach (int i in left) { alive[i] = false; --live; }
        }
        using var o = new BinaryWriter(File.Create(output));
        o.Write(live); for (int i = 0; i < t; ++i) if (alive[i]) foreach (int v in tri[i]) o.Write(v);
        return 0;
    }
}
