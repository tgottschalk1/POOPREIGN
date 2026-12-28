// DS1-only staging adapter. Reuse the existing converter in memory, then choose
// a lossless native bone-index stream BEFORE serialization (not after truncation).
using System.Text.Json;
using SoulsFormats;

static class Program
{
    public static FLVER2 LoadFlver(string path)
    {
        byte[] bytes = DCX.Decompress(File.ReadAllBytes(path), out _).ToArray();
        if (FLVER2.Is(bytes)) return FLVER2.Read(bytes);
        var bnd = BND3.Is(bytes) ? (BinderReader) new BND3Reader(bytes) : new BND4Reader(bytes);
        using (bnd) return FLVER2.Read(bnd.ReadFile(bnd.Files.First(f => f.Name.EndsWith(".flver", StringComparison.OrdinalIgnoreCase))));
    }

    static int Main(string[] args)
    {
        try { return Run(args); }
        catch (Exception error) { Console.Error.WriteLine(error.Message); return 1; }
    }

    static int Run(string[] args)
    {
        if (args.Length > 0 && args[0] == "--visuals") return Visuals.Run(args.Skip(1).ToArray());
        if (args.Length > 0 && args[0] == "--verify") return Visuals.Verify(args.Skip(1).ToArray());
        if (args.Length != 5) throw new ArgumentException("source.chrbnd donor.chrbnd output.flver report.json current.chrbnd");
        // Callers must provide the workspace root explicitly through cwd.
        string extracted = Path.GetFullPath(Path.Combine(Environment.CurrentDirectory, "extracted")) + Path.DirectorySeparatorChar;
        foreach (var path in args.Skip(2).Take(2))
            if (!Path.GetFullPath(path).StartsWith(extracted, StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("Staged outputs must remain under workspace extracted/");
        // SoulsFormats resolves Oodle beside Smithbox's working directory.
        Directory.SetCurrentDirectory(Path.Combine(Environment.CurrentDirectory, "tools/smithbox"));
        var source = LoadFlver(args[0]);
        var expectedModel = Ds1Model.Convert(source, LoadFlver(args[1]), "DS1 staged repair");
        var converted = LoadFlver(args[4]);
        if (!converted.Nodes.Select(n => n.Name).SequenceEqual(expectedModel.Nodes.Select(n => n.Name)) || converted.Meshes.Count != expectedModel.Meshes.Count)
            throw new InvalidDataException("Current model structure differs from the source conversion; review before repairing");
        long repaired = 0;
        for (int m = 0; m < converted.Meshes.Count; m++) {
            var actual = converted.Meshes[m]; var expected = expectedModel.Meshes[m];
            if (actual.BoneIndices.Count != 0 || actual.Vertices.Count != expected.Vertices.Count)
                throw new InvalidDataException("Current vertex order or bone palette differs");
            for (int v = 0; v < actual.Vertices.Count; v++) {
                if (actual.Vertices[v].Position != expected.Vertices[v].Position)
                    throw new InvalidDataException("Current vertex positions differ; review before repairing");
                for (int k = 0; k < 4; k++) {
                    int index = expected.Vertices[v].BoneIndices[k];
                    if (actual.Vertices[v].BoneIndices[k] != index) repaired++;
                    actual.Vertices[v].BoneIndices[k] = index;
                }
            }
        }
        int max = converted.Meshes.SelectMany(m => m.Vertices).SelectMany(v => Enumerable.Range(0, 4).Select(k => v.BoneIndices[k])).DefaultIfEmpty(0).Max();
        if (max > ushort.MaxValue) throw new InvalidDataException("Source bone index exceeds UShort4");
        bool wide = max > byte.MaxValue;
        if (wide) {
            // Native c4900 uses UShort4. UShort2 loses the other two influences.
            int narrow = converted.BufferLayouts.FindIndex(l => l.Count == 1 && l[0].Semantic == FLVER.LayoutSemantic.BoneIndices && l[0].Type == FLVER.LayoutType.UByte4);
            int index = converted.BufferLayouts.FindIndex(l => l.Count == 1 && l[0].Semantic == FLVER.LayoutSemantic.BoneIndices && l[0].Type == FLVER.LayoutType.UShort4);
            if (narrow < 0) throw new InvalidDataException("Expected DS1 converter's UByte4 bone stream");
            if (index < 0) {
                var layout = new FLVER2.BufferLayout();
                layout.Add(new FLVER.LayoutMember(converted.BufferLayouts[narrow][0]) { Type = FLVER.LayoutType.UShort4 });
                converted.BufferLayouts.Add(layout);
                index = converted.BufferLayouts.Count - 1;
            }
            foreach (var mesh in converted.Meshes)
                foreach (var buffer in mesh.VertexBuffers)
                    if (buffer.LayoutIndex == narrow) buffer.LayoutIndex = index;
        }
        var bytes = converted.Write();
        var check = FLVER2.Read(bytes);
        long influences = 0, high = 0;
        for (int m = 0; m < converted.Meshes.Count; m++) {
            var expected = converted.Meshes[m]; var actual = check.Meshes[m];
            if (actual.Vertices.Count != expected.Vertices.Count) throw new InvalidDataException("Vertex count changed");
            for (int v = 0; v < expected.Vertices.Count; v++)
                for (int k = 0; k < 4; k++) {
                    int node = expected.Vertices[v].BoneIndices[k];
                    if (node != actual.Vertices[v].BoneIndices[k]) throw new InvalidDataException($"Skin index changed at {m}/{v}/{k}");
                    if (node < 0 || node >= check.Nodes.Count) throw new InvalidDataException("Skin node out of range");
                    influences++;
                    if (node > 255 && expected.Vertices[v].BoneWeights[k] > 0) high++;
                }
        }
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(args[2]))!);
        File.WriteAllBytes(args[2], bytes);
        File.WriteAllText(args[3], JsonSerializer.Serialize(new { status = "STAGED_GAMEPLAY_PENDING", nodes = check.Nodes.Count,
            meshes = check.Meshes.Count, wide, maximum_bone_index = max, checked_indices = influences, repaired_indices = repaired,
            weighted_indices_above_255 = high, preserved_current_dummies = check.Dummies.Count,
            limitations = "Original converter material adaptations retained. Source FXR v1, cloth and live skinning remain unverified." }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"{check.Nodes.Count} nodes; {influences} indices roundtrip; {high} weighted high indices preserved; wide={wide}");
        return 0;
    }
}
