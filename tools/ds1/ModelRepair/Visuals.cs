// DS1-only offline material/geometry evidence and conservative alpha-pass repair.
using System.Numerics;
using System.Text.Json;
using SoulsFormats;

static class Visuals
{
    static string Stem(string p) => Path.GetFileNameWithoutExtension(p.Replace('\\', '/'));
    static object Value(object? o) => o is System.Collections.IEnumerable list && o is not string
        ? list.Cast<object>().ToArray() : o ?? "";
    static readonly JsonSerializerOptions Json = new() { WriteIndented = true, IncludeFields = true };

    public static int Verify(string[] args)
    {
        if (args.Length != 3) throw new ArgumentException("--verify original.chrbnd staged.chrbnd report.json");
        string root = Environment.CurrentDirectory;
        if (!Path.GetFullPath(args[2]).StartsWith(Path.Combine(root, "extracted") + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("Verification report must stay under extracted/");
        Directory.SetCurrentDirectory(Path.Combine(root, "tools/smithbox"));
        var before = BND4.Read(args[0]); var after = BND4.Read(args[1]);
        if (before.Files.Count != after.Files.Count) throw new InvalidDataException("Binder entry count changed");
        foreach (var f in before.Files) {
            var check = after.Files.Single(x => x.ID == f.ID);
            if (check.Name != f.Name || check.Flags != f.Flags || f.ID != 200 && !check.Bytes.Span.SequenceEqual(f.Bytes.Span))
                throw new InvalidDataException($"Non-model payload changed: {f.ID}");
        }
        var a = Program.LoadFlver(args[0]); var b = Program.LoadFlver(args[1]);
        if (JsonSerializer.Serialize(a.Nodes, Json) != JsonSerializer.Serialize(b.Nodes, Json) ||
            JsonSerializer.Serialize(a.Dummies, Json) != JsonSerializer.Serialize(b.Dummies, Json) ||
            JsonSerializer.Serialize(a.GXLists, Json) != JsonSerializer.Serialize(b.GXLists, Json) ||
            a.Meshes.Count != b.Meshes.Count || a.Materials.Count != b.Materials.Count)
            throw new InvalidDataException("Node/dummy/material/GX/mesh structure changed");
        for (int i = 0; i < a.Meshes.Count; i++) {
            var x = a.Meshes[i]; var y = b.Meshes[i];
            if (x.Vertices.Count != y.Vertices.Count || x.MaterialIndex != y.MaterialIndex || x.NodeIndex != y.NodeIndex ||
                JsonSerializer.Serialize(x.BoundingBox, Json) != JsonSerializer.Serialize(y.BoundingBox, Json) ||
                JsonSerializer.Serialize(x.FaceSets, Json) != JsonSerializer.Serialize(y.FaceSets, Json))
                throw new InvalidDataException("Mesh/topology/bounds changed");
            for (int v = 0; v < x.Vertices.Count; v++) {
                var p = x.Vertices[v]; var q = y.Vertices[v];
                if (p.Position != q.Position || p.Normal != q.Normal || p.NormalW != q.NormalW ||
                    !p.UVs.SequenceEqual(q.UVs) || !p.Tangents.SequenceEqual(q.Tangents) ||
                    Enumerable.Range(0,4).Any(k => p.BoneWeights[k] != q.BoneWeights[k]))
                    throw new InvalidDataException("Vertex data changed outside repaired indices");
            }
        }
        for (int i = 0; i < a.Materials.Count; i++) {
            var x = a.Materials[i]; var y = b.Materials[i];
            if (x.Name != y.Name || x.Index != y.Index || x.GXIndex != y.GXIndex ||
                JsonSerializer.Serialize(x.Textures, Json) != JsonSerializer.Serialize(y.Textures, Json) ||
                x.MTD != y.MTD && !(x.MTD == "C[AMSN].mtd" && y.MTD == "C[AMSN]_e.mtd"))
                throw new InvalidDataException("Unreviewed material change");
        }
        File.WriteAllText(args[2], JsonSerializer.Serialize(new { status = "OFFLINE_PASSED_GAMEPLAY_PENDING",
            unchanged_payload_ids = before.Files.Where(f => f.ID != 200).Select(f => f.ID),
            nodes = a.Nodes.Count, dummies = a.Dummies.Count, meshes = a.Meshes.Count,
            vertices = a.Meshes.Sum(m => m.Vertices.Count),
            preserved = "All non-FLVER binder bytes; node transforms, dummies/death mist, GX, topology, bounds, positions, normals, tangents, UVs, weights, texture bindings" }, Json));
        Console.WriteLine($"Verified preserved model/payloads: {a.Meshes.Count} meshes, {a.Dummies.Count} dummies");
        return 0;
    }

    public static int Run(string[] args)
    {
        // source current installed-texbnd source-mtdbnd report [staged-output.flver]
        if (args.Length is not (5 or 6)) throw new ArgumentException("--visuals source current texbnd mtdbnd report [output.flver]");
        string root = Environment.CurrentDirectory;
        foreach (var p in args.Skip(4))
            if (!Path.GetFullPath(p).StartsWith(Path.Combine(root, "extracted") + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("Visual outputs must stay under extracted/");
        Directory.SetCurrentDirectory(Path.Combine(root, "tools/smithbox"));
        var source = Program.LoadFlver(args[0]); var current = Program.LoadFlver(args[1]);
        var mtds = BND3.Read(args[3]).Files.GroupBy(f => Stem(f.Name), StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => MTD.Read(g.First().Bytes.ToArray()), StringComparer.OrdinalIgnoreCase);
        var textureBinder = BND4.Read(args[2]);
        var installedTextures = textureBinder.Files.Where(f => f.Name.EndsWith(".tpf", StringComparison.OrdinalIgnoreCase))
            .SelectMany(f => TPF.Read(f.Bytes.ToArray()).Textures).ToDictionary(t => t.Name, StringComparer.OrdinalIgnoreCase);
        var textures = installedTextures.Keys.ToHashSet(StringComparer.OrdinalIgnoreCase);
        var sourceBinder = BND3.Read(args[0]);
        var header = sourceBinder.Files.FirstOrDefault(f => f.Name.EndsWith(".chrtpfbhd", StringComparison.OrdinalIgnoreCase));
        string textureData = args[0].Replace(".chrbnd.dcx", ".chrtpfbdt", StringComparison.OrdinalIgnoreCase);
        var sourceTextureFiles = header == null ? sourceBinder.Files.Where(f => f.Name.EndsWith(".tpf", StringComparison.OrdinalIgnoreCase)).ToList()
            : BXF3.Read(header.Bytes, File.ReadAllBytes(textureData)).Files;
        var sourceTextures = sourceTextureFiles.SelectMany(f => TPF.Read(f.Bytes.ToArray()).Textures)
            .GroupBy(t => t.Name, StringComparer.OrdinalIgnoreCase).ToDictionary(g => g.Key, g => g.First(), StringComparer.OrdinalIgnoreCase);
        var rows = new List<object>();
        foreach (var (m, i) in source.Materials.Select((m, i) => (m, i))) {
            var sm = mtds[Stem(m.MTD)];
            var meshes = source.Meshes.Select((mesh, index) => (mesh, index)).Where(x => x.mesh.MaterialIndex == i).ToArray();
            rows.Add(new { index = i, name = m.Name, source_mtd = Stem(m.MTD), source_shader = sm.ShaderPath,
                parameters = sm.Params.ToDictionary(p => p.Name, p => Value(p.Value)),
                textures = m.Textures.Select(t => new { slot = t.ParamName, path = t.Path, installed = textures.Contains(Stem(t.Path)),
                    source_dds_equal = installedTextures.TryGetValue(Stem(t.Path), out var it) && sourceTextures.TryGetValue(Stem(t.Path), out var st)
                        && it.Bytes.AsSpan().SequenceEqual(st.Bytes) }),
                current_mtd = i < current.Materials.Count ? current.Materials[i].MTD : "MISSING",
                meshes = meshes.Select(x => new { x.index, vertices = x.mesh.Vertices.Count,
                    min = x.mesh.Vertices.Select(v => v.Position).Aggregate(Vector3.Min),
                    max = x.mesh.Vertices.Select(v => v.Position).Aggregate(Vector3.Max),
                    cull = x.mesh.FaceSets.Select(f => f.CullBackfaces),
                    coincident = source.Meshes.Select((other, j) => (other, j)).Where(o => o.j != x.index && o.other.Vertices.Count == x.mesh.Vertices.Count &&
                        o.other.Vertices.Select(v => v.Position).SequenceEqual(x.mesh.Vertices.Select(v => v.Position))).Select(o => o.j) }) });
        }
        var changes = new List<object>();
        if (args.Length == 6) {
            if (source.Materials.Count != current.Materials.Count || source.Meshes.Count != current.Meshes.Count)
                throw new InvalidDataException("Material/mesh order differs from the source");
            for (int i = 0; i < source.Materials.Count; i++) {
                var src = source.Materials[i]; var dst = current.Materials[i];
                var mtd = mtds[Stem(src.MTD)];
                int blend = Convert.ToInt32(mtd.Params.Single(p => p.Name == "g_BlendMode").Value);
                if (blend != 1 || dst.MTD != "C[AMSN].mtd") continue;
                // DS1 _Edge is alpha BLENDED, not opaque. Native alpha testing
                // retains the original holes without a new unsupported shader.
                // This is an explicit cutout adaptation, not a DS1 blend port.
                var diffuse = src.Textures.Single(t => t.ParamName == "g_Diffuse");
                if (!textures.Contains(Stem(diffuse.Path))) throw new InvalidDataException("Alpha material texture missing");
                if (dst.Textures.Single(t => t.ParamName.EndsWith("AlbedoMap_0")).Path != Stem(diffuse.Path) + ".tif")
                    throw new InvalidDataException("Current diffuse mapping differs; review before editing");
                dst.MTD = "C[AMSN]_e.mtd";
                changes.Add(new { material = i, source = Stem(src.MTD), source_blend = blend,
                    before = "C[AMSN].mtd", after = dst.MTD, texture = Stem(diffuse.Path) });
            }
            byte[] bytes = current.Write(); var check = FLVER2.Read(bytes);
            if (check.Nodes.Count != current.Nodes.Count || check.Dummies.Count != current.Dummies.Count || check.Meshes.Count != current.Meshes.Count)
                throw new InvalidDataException("Visual repair changed model structure");
            for (int i = 0; i < current.Meshes.Count; i++) {
                var a = current.Meshes[i]; var b = check.Meshes[i];
                if (!a.Vertices.Select(v => v.Position).SequenceEqual(b.Vertices.Select(v => v.Position)) ||
                    !a.Vertices.SelectMany(v => v.UVs).SequenceEqual(b.Vertices.SelectMany(v => v.UVs)) ||
                    !a.FaceSets.SelectMany(f => f.Indices).SequenceEqual(b.FaceSets.SelectMany(f => f.Indices)))
                    throw new InvalidDataException("Visual repair changed geometry/UVs/topology");
                for (int v = 0; v < a.Vertices.Count; v++)
                    for (int k = 0; k < 4; k++)
                        if (a.Vertices[v].BoneIndices[k] != b.Vertices[v].BoneIndices[k] || a.Vertices[v].BoneWeights[k] != b.Vertices[v].BoneWeights[k])
                            throw new InvalidDataException("Visual repair changed skin data");
            }
            File.WriteAllBytes(args[5], bytes);
        }
        File.WriteAllText(args[4], JsonSerializer.Serialize(new { nodes = source.Nodes.Count, meshes = source.Meshes.Count,
            vertices = source.Meshes.Sum(m => m.Vertices.Count), installed_meshes = current.Meshes.Count, materials = rows, changes,
            limitation = "DS1 soft alpha blending adapted to native cutouts. Source FXR1 and secondary cloth physics remain unsupported." }, Json));
        Console.WriteLine($"DS1 visual audit: {source.Meshes.Count} meshes, {source.Materials.Count} materials; {changes.Count} cutout repairs");
        return 0;
    }
}
