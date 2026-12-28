// ModelDump <jobs.json> <material binders ;-separated, first wins>
// Codex model exporter, reading half (tools/codex/models.py is the other half). Every job is
//   {"out": "<dir>", "model": "c1234", "roots": ["<mod root with chr/>", ...], "idle": [3000, 0]}
// Files come from the first root that has them, else from the installed game. Writes into out:
//   info.json (materials, meshes, nodes with bind matrices, skeleton, one clip's spline data) + geo.bin + N.tex
using System.Numerics;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using Andre.Core;
using Andre.IO.VFS;
using HKLib.hk2018;
using SoulsFormats;

static class ModelDump
{
    static readonly string GameDir = Environment.GetEnvironmentVariable("NR_GAME_DIR") ?? @"C:\Program Files (x86)\Steam\steamapps\common\ELDEN RING NIGHTREIGN\Game";
    static ArchiveBinderVirtualFileSystem? vfs;
    static ArchiveBinderVirtualFileSystem Nr => vfs ??= ArchiveBinderVirtualFileSystem.FromGameFolder(GameDir, Game.NR);
    static readonly Dictionary<string, MATBIN> matbins = new(StringComparer.OrdinalIgnoreCase);
    static readonly Dictionary<string, BinderFile> matfiles = new(StringComparer.OrdinalIgnoreCase);

    static byte[] Undcx(byte[] d)
    {
        if (!DCX.Is(d)) return d;
        for (int i = 0; i < 0x60; ++i) if (d[i] == 'K' && d[i + 1] == 'R' && d[i + 2] == 'A' && d[i + 3] == 'K') { d[i + 8] = 6; break; }  // other levels: same codec, unknown to the reader
        if (Encoding.ASCII.GetString(d, 0x28, 4) == "DFLT") {
            using var z = new System.IO.Compression.ZLibStream(new MemoryStream(d, 0x4C, d.Length - 0x4C), System.IO.Compression.CompressionMode.Decompress);
            using var ms = new MemoryStream(); z.CopyTo(ms); return ms.ToArray();
        }
        return DCX.Decompress(d, out DCX.Type _).ToArray();
    }
    static byte[]? Find(string[] roots, string rel)
    {
        foreach (var r in roots) { var p = Path.Combine(r, rel); if (File.Exists(p)) return Undcx(File.ReadAllBytes(p)); }
        try { return Undcx(Nr.ReadFileOrThrow("/" + rel).ToArray()); } catch { return null; }
    }
    static IBinder Bnd(byte[] raw) => Encoding.ASCII.GetString(raw, 0, 4) == "BND4" ? BND4.Read(raw) : BND3.Read(raw);
    static string Leaf(string s) => s.Replace('/', '\\').Split('\\').Last();
    static string Stem(string s) => Regex.Replace(Leaf(s), @"\.[^.]+$", "");

    static int Main(string[] args)
    {
        if (args[0] == "simplify") return Simplify.Run(args[1], args[2], int.Parse(args[3]));
        foreach (var p in args[1].Split(';')) {
            byte[]? raw = p == "game" ? Find([], "material/allmaterial.matbinbnd.dcx") : File.Exists(p) ? Undcx(File.ReadAllBytes(p)) : null;
            if (raw != null) foreach (var f in Bnd(raw).Files) matfiles.TryAdd(Stem(f.Name), f);
        }
        using var doc = JsonDocument.Parse(File.ReadAllText(args[0]));
        foreach (var j in doc.RootElement.EnumerateArray()) {
            string o = j.GetProperty("out").GetString()!, model = j.GetProperty("model").GetString()!;
            try { Job(o, model, j.GetProperty("roots").EnumerateArray().Select(x => x.GetString()!).ToArray(), j.GetProperty("idle").EnumerateArray().Select(x => x.GetInt32()).ToArray()); Console.WriteLine($"OK {o}"); }
            catch (Exception e) { Console.WriteLine($"FAIL {o} {e.GetType().Name}: {e.Message.Replace('\n', ' ')}"); }
            Console.Out.Flush();
        }
        return 0;
    }

    static hkaAnimationContainer Container(byte[] raw, byte[]? compendium)
    {
        var ser = NrHavok.Serializer();
        if (compendium != null) ser.LoadCompendium(new MemoryStream(compendium));
        var root = (hkRootLevelContainer)ser.Read(new MemoryStream(raw));
        return root.m_namedVariants.Select(v => v.m_variant).OfType<hkaAnimationContainer>().First();
    }

    static object? Clip(string[] roots, string model, int[] idle, out object? skeleton)
    {
        skeleton = null;
        string d = model[1..];
        // variants (c4501, c2279...) keep their skeleton / clips in the base character's binder
        var names = new[] { model, "c" + d[..3] + "0", "c" + d[..2] + "00" }.Distinct();
        foreach (var n in names) {
            var bases = new List<IBinder>();
            foreach (var suffix in new[] { "", "_div00", "_div01", "_div02", "_div03", "_div04" }) {
                var raw = Find(roots, $"chr/{n}{suffix}.anibnd.dcx");
                if (raw != null) bases.Add(Bnd(raw)); else if (suffix != "") break;
            }
            if (bases.Count == 0) continue;
            if (skeleton == null) {
                var sk = bases.SelectMany(b => b.Files).FirstOrDefault(f => Leaf(f.Name).Equals("skeleton.hkx", StringComparison.OrdinalIgnoreCase));
                if (sk != null) {
                    var s = Container(sk.Bytes.ToArray(), null).m_skeletons[0];
                    skeleton = new { bones = s.m_bones.Select((b, i) => new { name = b.m_name, parent = (int)s.m_parentIndices[i],
                        t = V(s.m_referencePose[i].m_translation), r = Q(s.m_referencePose[i].m_rotation), s = V(s.m_referencePose[i].m_scale) }).ToList() };
                }
            }
            var clips = new Dictionary<int, (BinderFile f, IBinder b)>();
            foreach (var b in bases) foreach (var f in b.Files) {
                var m = Regex.Match(Leaf(f.Name), @"^a(\d+)_(\d+)\.hkx$", RegexOptions.IgnoreCase);
                if (m.Success && f.Bytes.Length > 0) clips.TryAdd(int.Parse(m.Groups[1].Value) * 1000000 + int.Parse(m.Groups[2].Value), (f, b));
            }
            foreach (int id in idle.Concat(clips.Keys.Where(k => k % 1000000 is 0 or 20 or 10 or 200 or 201 or 7001).OrderBy(k => k)).Concat(clips.Keys.Where(k => k % 1000000 is >= 2000 and < 4000).OrderBy(k => k).Take(1))) {
                if (!clips.TryGetValue(id, out var c)) continue;
                try {
                    var comp = c.b.Files.FirstOrDefault(f => f.Name.EndsWith(".compendium", StringComparison.OrdinalIgnoreCase));
                    var con = Container(c.f.Bytes.ToArray(), comp?.Bytes.ToArray());
                    if (con.m_animations[0] is not hkaSplineCompressedAnimation a) continue;
                    var bind = con.m_bindings[0];
                    if (bind.m_blendHint != 0) continue;
                    return new { id, from = n, tracks = a.m_numberOfTransformTracks, blocks = a.m_numBlocks, floats = a.m_numberOfFloatTracks, additive = (int)bind.m_blendHint,
                        frames = a.m_numFrames, map = bind.m_transformTrackToBoneIndices.Select(x => (int)x).ToArray(), data = Convert.ToBase64String(a.m_data.ToArray()) };
                } catch (Exception e) { Console.WriteLine($"note {model} clip {id}: {e.Message.Split('\n')[0]}"); }
            }
        }
        return null;
    }
    static float[] V(Vector4 v) => [v.X, v.Y, v.Z];
    static float[] Q(Quaternion v) => [v.X, v.Y, v.Z, v.W];

    static void Job(string o, string model, string[] roots, int[] idle)
    {
        Directory.CreateDirectory(o);
        var raw = Find(roots, $"chr/{model}.chrbnd.dcx") ?? throw new FileNotFoundException(model);
        var chr = Bnd(raw);
        var flver = FLVER2.Read(chr.Files.First(f => f.Name.EndsWith(".flver", StringComparison.OrdinalIgnoreCase)).Bytes.ToArray());

        var world = new Matrix4x4[flver.Nodes.Count]; var done = new bool[flver.Nodes.Count];
        Matrix4x4 W(int i) {
            if (done[i]) return world[i];
            var l = flver.Nodes[i].ComputeLocalTransform();
            done[i] = true;
            return world[i] = flver.Nodes[i].ParentIndex >= 0 ? l * W(flver.Nodes[i].ParentIndex) : l;
        }

        // textures: own binder plus the base character's
        var tex = new Dictionary<string, byte[]>(StringComparer.OrdinalIgnoreCase);
        var loaded = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        void LoadTpf(byte[] b) { foreach (var t in TPF.Read(b).Textures) tex.TryAdd(t.Name, t.Bytes.ToArray()); }
        void LoadTex(string c) {
            if (!loaded.Add(c)) return;
            var r = Find(roots, $"chr/{c}_h.texbnd.dcx") ?? Find(roots, $"chr/{c}_l.texbnd.dcx");
            if (r != null) foreach (var f in Bnd(r).Files.Where(f => f.Name.EndsWith(".tpf", StringComparison.OrdinalIgnoreCase))) LoadTpf(f.Bytes.ToArray());
        }
        foreach (var f in chr.Files.Where(f => f.Name.EndsWith(".tpf", StringComparison.OrdinalIgnoreCase))) LoadTpf(f.Bytes.ToArray());
        LoadTex(model);

        var written = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        int Tex(string path) {
            if (path == "") return -1;
            string s = Stem(path);
            if (written.TryGetValue(s, out int n)) return n;
            if (!tex.ContainsKey(s)) foreach (Match m in Regex.Matches(path, @"c\d{4}")) LoadTex(m.Value);
            if (!tex.ContainsKey(s)) { LoadTex(model[..4] + "0"); }
            if (!tex.TryGetValue(s, out var dds)) return written[s] = -1;
            n = written.Values.Count(v => v >= 0);
            File.WriteAllBytes(Path.Combine(o, n + ".tex"), Trim(dds));
            return written[s] = n;
        }
        var mats = flver.Materials.Select(m => {
            matfiles.TryGetValue(Stem(m.MTD), out var mf);
            MATBIN? mb = null; try { if (mf != null) mb = MATBIN.Read(mf.Bytes.ToArray()); } catch { }
            var own = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase); foreach (var t in m.Textures) own.TryAdd(t.ParamName, t.Path ?? "");
            var slots = new List<(string, string, float[]?)>();
            if (mb != null) foreach (var s in mb.Samplers) slots.Add((s.Type, own.TryGetValue(s.Type, out var p) && p != "" ? p : s.Path ?? "", [s.Unk14.X, s.Unk14.Y]));
            foreach (var kv in own) if (!slots.Any(s => s.Item1.Equals(kv.Key, StringComparison.OrdinalIgnoreCase))) slots.Add((kv.Key, kv.Value, null));
            return new { name = m.Name, mtd = Stem(m.MTD), shader = mb == null ? "" : Leaf(mb.ShaderPath),
                pars = mb == null ? null : mb.Params.Where(p => p.Value is float[] || p.Value is float || p.Value is bool || p.Value is int).ToDictionary(p => p.Name, p => (object)p.Value),
                slots = slots.Select(s => new { type = s.Item1, path = Leaf(s.Item2), scale = s.Item3,
                    tex = Regex.IsMatch(s.Item1, "albedo|diffuse|emissive", RegexOptions.IgnoreCase) || Regex.IsMatch(Stem(s.Item2), "_(a|d)$", RegexOptions.IgnoreCase) ? Tex(s.Item2) : -1 }).ToList() };
        }).ToList();

        using var geo = new BinaryWriter(File.Create(Path.Combine(o, "geo.bin")));
        var meshes = new List<object>();
        foreach (var mesh in flver.Meshes) {
            var fs = mesh.FaceSets.FirstOrDefault(f => f.Flags == FLVER2.FaceSet.FSFlags.None) ?? mesh.FaceSets.FirstOrDefault();
            if (fs == null || mesh.Vertices.Count == 0) continue;
            var tri = fs.Triangulate(mesh.Vertices.Count < ushort.MaxValue);
            int uvs = Math.Min(4, mesh.Vertices[0].UVs.Count);
            meshes.Add(new { mat = mesh.MaterialIndex, verts = mesh.Vertices.Count, tris = tri.Count / 3, uvs, node = mesh.NodeIndex, cull = fs.CullBackfaces });
            bool indexed = mesh.VertexBuffers.Any(b => flver.BufferLayouts[b.LayoutIndex].Any(x => x.Semantic == FLVER.LayoutSemantic.BoneIndices));
            foreach (var v in mesh.Vertices) {
                geo.Write(v.Position.X); geo.Write(v.Position.Y); geo.Write(v.Position.Z);
                geo.Write(v.Normal.X); geo.Write(v.Normal.Y); geo.Write(v.Normal.Z);
                var w = new float[4]; float total = 0;
                for (int k = 0; k < 4; ++k) total += w[k] = v.BoneWeights[k];
                if (total <= 0) { w[0] = total = 1; }
                for (int k = 0; k < 4; ++k) {
                    int l = indexed ? v.BoneIndices[k] : k == 0 ? v.NormalW : 0;
                    if (mesh.BoneIndices.Count > 0 && l < mesh.BoneIndices.Count) l = mesh.BoneIndices[l];
                    geo.Write((float)Math.Clamp(l, 0, flver.Nodes.Count - 1));
                }
                for (int k = 0; k < 4; ++k) geo.Write(w[k] / total);
                for (int k = 0; k < 4; ++k) { var u = k < v.UVs.Count ? v.UVs[k] : default; geo.Write(u.X); geo.Write(u.Y); }
                geo.Write(v.Colors.Count > 0 ? v.Colors[0].A : 1f);
            }
            for (int i = 0; i + 2 < tri.Count; i += 3) for (int k = 0; k < 3; ++k) geo.Write(tri[i + k]);
        }
        object? skeleton = null, clip = null;
        try { clip = Clip(roots, model, idle, out skeleton); } catch (Exception e) { Console.WriteLine($"note {model} anim: {e.Message.Split('\n')[0]}"); }
        var nodes = flver.Nodes.Select((n, i) => { var m = W(i); return new { name = n.Name, parent = (int)n.ParentIndex, bind = new[] {
            m.M11, m.M12, m.M13, m.M14, m.M21, m.M22, m.M23, m.M24, m.M31, m.M32, m.M33, m.M34, m.M41, m.M42, m.M43, m.M44 } }; }).ToList();
        File.WriteAllText(Path.Combine(o, "info.json"), JsonSerializer.Serialize(new { model, mats, meshes, nodes, skeleton, clip },
            new JsonSerializerOptions { NumberHandling = System.Text.Json.Serialization.JsonNumberHandling.AllowNamedFloatingPointLiterals }));
    }

    // "<format> <w> <h>\n" + the first mip that is at most 512 wide / high
    static byte[] Trim(byte[] d)
    {
        int h = BitConverter.ToInt32(d, 12), w = BitConverter.ToInt32(d, 16), mips = Math.Max(1, BitConverter.ToInt32(d, 28)), flags = BitConverter.ToInt32(d, 80), off = 128;
        string f = Encoding.ASCII.GetString(d, 84, 4);
        if ((flags & 4) == 0) f = "RGB" + BitConverter.ToInt32(d, 88) + "_" + BitConverter.ToUInt32(d, 92).ToString("X");
        else if (f == "DX10") { f = "DXGI" + BitConverter.ToInt32(d, 128); off = 148; }
        int block = f is "DXT1" or "ATI1" or "BC4U" or "DXGI71" or "DXGI72" or "DXGI70" or "DXGI80" or "DXGI79" ? 8 : 16;
        int pixel = f.StartsWith("RGB") ? BitConverter.ToInt32(d, 88) / 8 : f is "DXGI28" or "DXGI29" or "DXGI87" or "DXGI91" ? 4 : 0;
        int Size(int a, int b) => pixel > 0 ? a * b * pixel : (a + 3) / 4 * ((b + 3) / 4) * block;
        while (mips > 1 && Math.Max(w, h) > 512) { off += Size(w, h); w = Math.Max(1, w / 2); h = Math.Max(1, h / 2); --mips; }
        var head = Encoding.ASCII.GetBytes($"{f} {w} {h}\n");
        int n = Math.Min(Size(w, h), d.Length - off);
        return head.Concat(d.Skip(off).Take(n)).ToArray();
    }
}
