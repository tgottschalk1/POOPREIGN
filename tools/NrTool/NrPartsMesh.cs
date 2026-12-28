using System.Numerics;
using System.Text.Json;
using SoulsFormats;

/// parts-skin <ours.partsbnd.dcx> <native.partsbnd.dcx> <skin.json> <out.partsbnd.dcx>
/// Our weapon mesh on a native weapon's skeleton: its nodes, dummies and animations are taken over, so a bow still bends and draws.
/// skin.json [{"p": [x, y, z], "b": ["bone name", ...], "w": [weight, ...]}, ...]: weights by vertex position (0.1 mm)
internal static class NrPartsMesh
{
    public static int Skin(string ours, string native, string skinPath, string output)
    {
        static (int, int, int) Key(float x, float y, float z) => ((int)MathF.Round(x * 1e4f), (int)MathF.Round(y * 1e4f), (int)MathF.Round(z * 1e4f));
        using var doc = JsonDocument.Parse(File.ReadAllBytes(skinPath)); var skin = new Dictionary<(int, int, int), (string[] B, float[] W)>();
        foreach (var e in doc.RootElement.EnumerateArray())
        {
            var p = e.GetProperty("p").EnumerateArray().Select(v => v.GetSingle()).ToArray();
            skin[Key(p[0], p[1], p[2])] = (e.GetProperty("b").EnumerateArray().Select(v => v.GetString()!).ToArray(), e.GetProperty("w").EnumerateArray().Select(v => v.GetSingle()).ToArray());
        }
        var bnd = BND4.Read(DCX.Decompress(File.ReadAllBytes(ours), out DCX.Type type).ToArray());
        var don = BND4.Read(DCX.Decompress(File.ReadAllBytes(native), out _).ToArray());
        var file = bnd.Files.First(f => f.ID == 200); var fl = FLVER2.Read(file.Bytes.ToArray()); var dn = FLVER2.Read(don.Files.First(f => f.ID == 200).Bytes.ToArray());
        var names = dn.Nodes.Select(n => n.Name).ToList(); var dm = dn.Meshes[0];
        int Layout(FLVER.LayoutSemantic s) { int i = fl.BufferLayouts.FindIndex(l => l.Count == 1 && l[0].Semantic == s && (s != FLVER.LayoutSemantic.BoneIndices || l[0].Type == FLVER.LayoutType.UByte4)); return i >= 0 ? i : throw new InvalidDataException($"no layout {s}"); }
        fl.Nodes.Clear(); foreach (var n in dn.Nodes) fl.Nodes.Add(n);
        fl.Dummies.Clear(); foreach (var d in dn.Dummies) fl.Dummies.Add(d);
        fl.Skeletons = dn.Skeletons; int missing = 0;
        foreach (var mesh in fl.Meshes)
        {
            mesh.NodeIndex = dm.NodeIndex; mesh.Dynamic = dm.Dynamic; mesh.UseBoneWeights = dm.UseBoneWeights; mesh.BoneIndices.Clear();
            mesh.VertexBuffers.Clear();
            foreach (var s in new[] { FLVER.LayoutSemantic.Position, FLVER.LayoutSemantic.Normal, FLVER.LayoutSemantic.Tangent, FLVER.LayoutSemantic.BoneIndices, FLVER.LayoutSemantic.BoneWeights, FLVER.LayoutSemantic.UV })
                mesh.VertexBuffers.Add(new FLVER2.VertexBuffer(Layout(s)));
            foreach (var v in mesh.Vertices)
            {
                if (!skin.TryGetValue(Key(v.Position.X, v.Position.Y, v.Position.Z), out var k)) { missing++; continue; }
                for (int i = 0; i < 4; i++) { v.BoneIndices[i] = i < k.B.Length ? names.IndexOf(k.B[i]) : 0; v.BoneWeights[i] = i < k.B.Length ? k.W[i] : 0; if (v.BoneIndices[i] < 0) throw new InvalidDataException("unknown bone " + k.B[i]); }
            }
        }
        if (missing > 0) throw new InvalidDataException($"{missing} vertices without weights");
        file.Bytes = fl.Write(); bnd.Files.RemoveAll(f => f.ID == 400);
        var anim = don.Files.First(f => f.ID == 400); bnd.Files.Add(anim); bnd.Files = bnd.Files.OrderBy(f => f.ID).ToList();
        File.WriteAllBytes(output, DCX.Compress(bnd.Write(), type).ToArray());
        var back = FLVER2.Read(file.Bytes.ToArray());
        Console.WriteLine($"parts-skin: {Path.GetFileName(output)}: {back.Meshes.Sum(m => m.Vertices.Count)} vertices on {back.Nodes.Count} nodes, {back.Dummies.Count} dummies, animations {anim.Bytes.Length / 1024} KB");
        return 0;
    }
}
