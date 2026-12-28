// unity-model <model.json> <textures dir> <donor chrbnd> <out dir> <chrId>
// Risk of Rain 2 (Unity) skinned model (tools/ror2/ror2_extract.py, already in Nightreign model space) -> Nightreign
// FLVER + _h/_l texbnd. A source FLVER2 is assembled (nodes = bind pose, global bone indices, materials with
// g_Diffuse/g_Bumpmap, dummies) and converted by the same verified path as the DS1 imports (Ds1Model.Convert: donor
// buffer layouts, C[AMSN] materials). Node Euler angles use the FLVER order (S * Rx * Rz * Ry * T); every node's
// world matrix is recomputed from the written FLVER and compared with the intended bind pose. Triangle winding is
// matched to the donor's measured front-face convention.
using System.Numerics;
using System.Text.Json;
using SoulsFormats;

static class UnityModel
{
    static float[] F(JsonElement e) => e.EnumerateArray().Select(x => (float)x.GetDouble()).ToArray();

    static Vector3 EulerFromQuaternion(Quaternion q)
    {
        // column-vector R = Ry * Rz * Rx  (System.Numerics row-vector: Rx * Rz * Ry)
        var m = Matrix4x4.CreateFromQuaternion(q);   // row-vector convention: element [r,c] = column-vector [c,r]
        float r10 = m.M12, r11 = m.M22, r12 = m.M32, r00 = m.M11, r20 = m.M13;
        float z = MathF.Asin(Math.Clamp(r10, -1f, 1f));
        float x, y;
        if (MathF.Abs(r10) < 0.9999f) { x = MathF.Atan2(-r12, r11); y = MathF.Atan2(-r20, r00); }
        else { x = 0; y = MathF.Atan2(m.M31, m.M33); }
        return new Vector3(x, y, z);
    }

    static Matrix4x4 Local(FLVER.Node n) =>
        Matrix4x4.CreateScale(n.Scale) * Matrix4x4.CreateRotationX(n.Rotation.X) * Matrix4x4.CreateRotationZ(n.Rotation.Z) *
        Matrix4x4.CreateRotationY(n.Rotation.Y) * Matrix4x4.CreateTranslation(n.Translation);

    static float WindingSign(IEnumerable<(Vector3 a, Vector3 b, Vector3 c, Vector3 n)> faces)
    {
        double s = 0; int k = 0;
        foreach (var (a, b, c, n) in faces) { s += Math.Sign(Vector3.Dot(Vector3.Cross(b - a, c - a), n)); if (++k > 20000) break; }
        return (float)Math.Sign(s);
    }

    public static int Run(string modelJson, string textureDir, string donorChrbnd, string outDir, string chrId)
    {
        Directory.CreateDirectory(outDir);
        using var doc = JsonDocument.Parse(File.ReadAllText(modelJson));
        var j = doc.RootElement;
        var donor = Program.LoadFlver(donorChrbnd);
        // donor front-face convention: sign of (face normal . vertex normal) for its triangle lists
        var donorFaces = donor.Meshes.SelectMany(m => m.FaceSets.Take(1).SelectMany(fs => {
            var idx = fs.Triangulate(false, false);
            return Enumerable.Range(0, idx.Count / 3).Select(t => (m.Vertices[idx[3 * t]].Position, m.Vertices[idx[3 * t + 1]].Position,
                m.Vertices[idx[3 * t + 2]].Position, m.Vertices[idx[3 * t]].Normal));
        }));
        float donorSign = WindingSign(donorFaces);

        var src = new FLVER2();
        src.Header.Version = 0x2000C;
        var nodes = j.GetProperty("nodes").EnumerateArray().ToList();
        var bindWorld = new List<Matrix4x4>();
        foreach (var n in nodes)
        {
            var t = F(n.GetProperty("t")); var q = F(n.GetProperty("q")); var s = F(n.GetProperty("s"));
            var node = new FLVER.Node { Name = n.GetProperty("name").GetString()!, Translation = new Vector3(t[0], t[1], t[2]),
                Rotation = EulerFromQuaternion(Quaternion.Normalize(new Quaternion(q[0], q[1], q[2], q[3]))), Scale = new Vector3(s[0], s[1], s[2]),
                ParentIndex = (short)n.GetProperty("parent").GetInt32(), FirstChildIndex = -1, NextSiblingIndex = -1, PreviousSiblingIndex = -1 };
            src.Nodes.Add(node);
            var intended = Matrix4x4.CreateScale(node.Scale) * Matrix4x4.CreateFromQuaternion(new Quaternion(q[0], q[1], q[2], q[3])) * Matrix4x4.CreateTranslation(node.Translation);
            bindWorld.Add(node.ParentIndex < 0 ? intended : intended * bindWorld[node.ParentIndex]);
        }
        // meshes hang on their own unskinned node after the animation bones (as in native/Sekiro models)
        int meshNode = src.Nodes.Count;
        src.Nodes.Add(new FLVER.Node { Name = chrId, Scale = Vector3.One, ParentIndex = 0, FirstChildIndex = -1, NextSiblingIndex = -1, PreviousSiblingIndex = -1 });
        bindWorld.Add(bindWorld[0]);
        for (int i = src.Nodes.Count - 1; i >= 0; --i)  // sibling links
        {
            int p = src.Nodes[i].ParentIndex;
            if (p < 0) continue;
            src.Nodes[i].NextSiblingIndex = src.Nodes[p].FirstChildIndex;
            if (src.Nodes[p].FirstChildIndex >= 0) src.Nodes[src.Nodes[p].FirstChildIndex].PreviousSiblingIndex = (short)i;
            src.Nodes[p].FirstChildIndex = (short)i;
        }
        // Euler round trip of the bind pose
        var world = new Matrix4x4[src.Nodes.Count];
        float worst = 0;
        for (int i = 0; i < src.Nodes.Count; ++i)
        {
            world[i] = src.Nodes[i].ParentIndex < 0 ? Local(src.Nodes[i]) : Local(src.Nodes[i]) * world[src.Nodes[i].ParentIndex];
            var a = world[i]; var b = bindWorld[i];
            // rotation/scale terms absolute; translations relative to the node's distance (float32 over long chains)
            float rot = new[] { a.M11 - b.M11, a.M12 - b.M12, a.M13 - b.M13, a.M21 - b.M21, a.M22 - b.M22, a.M23 - b.M23,
                a.M31 - b.M31, a.M32 - b.M32, a.M33 - b.M33 }.Max(MathF.Abs);
            float trans = new[] { a.M41 - b.M41, a.M42 - b.M42, a.M43 - b.M43 }.Max(MathF.Abs) / Math.Max(1f, new Vector3(b.M41, b.M42, b.M43).Length() / 2);
            worst = Math.Max(worst, Math.Max(rot, trans));
        }
        // model.json "euler_tolerance": a rig with slightly sheared / scaled nodes (HD2 cyborg elite: 0.018)
        float tol = j.TryGetProperty("euler_tolerance", out var tolEl) ? tolEl.GetSingle() : 2e-3f;
        if (worst > tol) throw new InvalidDataException($"Node Euler conversion error {worst}");
        if (worst > 2e-3f) Console.WriteLine($"  node Euler conversion error {worst} (accepted, tolerance {tol})");

        var twoSided = new List<bool>();  // Unity _Cull Off: both faces drawn (cloth, armour plates, wings)
        foreach (var m in j.GetProperty("materials").EnumerateArray())
        {
            string Tex(string k) => m.TryGetProperty(k, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString()! + ".tif" : "";
            // alpha cut-out (Unity _EnableCutout) -> the alpha-tested AMSN variant (Ds1Model.Convert keys on "_Alp")
            bool cutout = m.TryGetProperty("alpha_cutoff", out var cut) && cut.ValueKind == JsonValueKind.Number;
            var mat = new FLVER2.Material { Name = m.GetProperty("name").GetString()!, MTD = cutout ? "C[AMSN]_Alp.mtd" : "C[AMSN].mtd" };
            mat.Textures.Add(new FLVER2.Texture { ParamName = "g_Diffuse", Path = Tex("albedo") });
            mat.Textures.Add(new FLVER2.Texture { ParamName = "g_Bumpmap", Path = Tex("normal") });
            if (Tex("emissive").Length > 0) mat.Textures.Add(new FLVER2.Texture { ParamName = "g_Emissive", Path = Tex("emissive") });
            // optional metallic map (single channel, as native _m: BC4) - HELLDIVERS 2 bots' bare metal (2026-11-07)
            if (Tex("metallic").Length > 0) mat.Textures.Add(new FLVER2.Texture { ParamName = "g_Metallic", Path = Tex("metallic") });
            src.Materials.Add(mat);
            twoSided.Add(m.TryGetProperty("cull", out var cull) && cull.ValueKind == JsonValueKind.Number && cull.GetDouble() == 0);
        }
        int flipped = 0;
        foreach (var me in j.GetProperty("meshes").EnumerateArray())
        {
            var mesh = new FLVER2.Mesh { MaterialIndex = me.GetProperty("material").GetInt32(), NodeIndex = meshNode, Dynamic = 1 };
            var P = me.GetProperty("positions").EnumerateArray().Select(F).ToList();
            var N = me.GetProperty("normals").EnumerateArray().Select(F).ToList();
            var T = me.GetProperty("tangents").EnumerateArray().Select(F).ToList();
            var UV = me.GetProperty("uvs").EnumerateArray().Select(F).ToList();
            var BI = me.GetProperty("bone_indices").EnumerateArray().Select(e => e.EnumerateArray().Select(x => x.GetInt32()).ToArray()).ToList();
            var BW = me.GetProperty("bone_weights").EnumerateArray().Select(F).ToList();
            for (int v = 0; v < P.Count; ++v)
            {
                var vert = new FLVER.Vertex { Position = new Vector3(P[v][0], P[v][1], P[v][2]), Normal = Vector3.Normalize(new Vector3(N[v][0], N[v][1], N[v][2])), NormalW = 127 };
                vert.Tangents.Add(new Vector4(T[v][0], T[v][1], T[v][2], T[v][3] < 0 ? -1 : 1));
                vert.UVs.Add(new Vector3(UV[v][0], UV[v][1], 0));
                float total = BW[v].Sum();
                for (int k = 0; k < 4; ++k)
                {
                    vert.BoneIndices[k] = BI[v][k];
                    vert.BoneWeights[k] = total > 0 ? BW[v][k] / total : (k == 0 ? 1 : 0);
                }
                mesh.Vertices.Add(vert);
            }
            var tris = me.GetProperty("triangles").EnumerateArray().Select(t => t.EnumerateArray().Select(x => x.GetInt32()).ToArray()).ToList();
            float sign = WindingSign(tris.Select(t => (mesh.Vertices[t[0]].Position, mesh.Vertices[t[1]].Position, mesh.Vertices[t[2]].Position, mesh.Vertices[t[0]].Normal)));
            bool flip = sign != 0 && donorSign != 0 && sign != donorSign;
            if (flip) flipped++;
            var indices = tris.SelectMany(t => flip ? new[] { t[0], t[2], t[1] } : t).ToList();
            bool cullBack = !(mesh.MaterialIndex < twoSided.Count && twoSided[mesh.MaterialIndex]);
            mesh.FaceSets.Add(new FLVER2.FaceSet(FLVER2.FaceSet.FSFlags.None, false, cullBack, 0, indices));
            src.Meshes.Add(mesh);
        }
        // Native Nightreign dummies are FollowAttachBone = true (every c4660 hit / effect point); without it the engine keeps
        // a dummy at its bind spot (MHW Rathalos 2026-11-01: tail / bite volumes stayed where the bind pose had them, only
        // the 10 m roar sphere ever hit). Opt-in per model ("dummy_follow": true) until the other rosters are re-tested.
        bool follow = j.TryGetProperty("dummy_follow", out var df) && df.ValueKind == JsonValueKind.True;
        foreach (var d in j.GetProperty("dummies").EnumerateArray())
        {
            var p = F(d.GetProperty("position")); var f = F(d.GetProperty("forward")); var up = F(d.GetProperty("up"));
            src.Dummies.Add(new FLVER.Dummy { Position = new Vector3(p[0], p[1], p[2]), Forward = new Vector3(f[0], f[1], f[2]),
                Upward = new Vector3(up[0], up[1], up[2]), UseUpwardVector = true, ReferenceID = (short)d.GetProperty("id").GetInt32(),
                ParentBoneIndex = 0, AttachBoneIndex = (short)d.GetProperty("bone").GetInt32(), FollowAttachBone = follow });
        }
        var dst = Ds1Model.Convert(src, donor, chrId);
        var bytes = dst.Write();
        var check = FLVER2.Read(bytes.ToArray());
        if (check.Nodes.Count != src.Nodes.Count || check.Meshes.Count != src.Meshes.Count || check.Dummies.Count != src.Dummies.Count)
            throw new InvalidDataException("Model readback lost structure");
        File.WriteAllBytes(Path.Combine(outDir, chrId + ".flver"), bytes.ToArray());

        var tpf = new TPF { Platform = TPF.TPFPlatform.PC, Encoding = 1, Flag2 = 3 };
        foreach (var (name, info) in j.GetProperty("textures").EnumerateObject().Select(p => (p.Name, p.Value)))
            tpf.Textures.Add(new TPF.Texture(name, (byte)info.GetProperty("tpf_format").GetInt32(), 0,
                File.ReadAllBytes(Path.Combine(textureDir, name + ".dds")), TPF.TPFPlatform.PC));
        foreach (var lod in new[] { "_h", "_l" })
        {
            var bnd = new BND4 { Version = "07D7R6", Format = Binder.Format.IDs | Binder.Format.Names1 | Binder.Format.Names2 | Binder.Format.Compression,
                Unicode = true, Extended = 4 };
            bnd.Files.Add(new BinderFile(Binder.FileFlags.Flag1, 100, $@"W:\CL\data\INTERROOT_win64\chr\{chrId}\{chrId}{lod}.tpf", tpf.Write()));
            File.WriteAllBytes(Path.Combine(outDir, $"{chrId}{lod}.texbnd.dcx"), DCX.Compress(bnd.Write(), DCX.Type.DCX_KRAK).ToArray());
        }
        File.WriteAllText(Path.Combine(outDir, "model_report.json"), JsonSerializer.Serialize(new {
            nodes = check.Nodes.Count, meshes = check.Meshes.Count, vertices = check.Meshes.Sum(m => m.Vertices.Count),
            dummies = check.Dummies.Count, textures = tpf.Textures.Count, euler_max_error = worst, donor_winding = donorSign, flipped_meshes = flipped
        }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Unity model converted: {check.Nodes.Count} nodes, {check.Meshes.Count} meshes, {tpf.Textures.Count} textures, euler err {worst:E1}, flipped {flipped}");
        return 0;
    }
}
