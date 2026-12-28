using System.Numerics;
using System.Text.Json;
using SoulsFormats;

// Effect models (FXR model particles): a source game's sNNNNN.flver rebuilt on a native Nightreign effect model (its
// header, skeleton set, buffer layouts and GX list), so the model particle actions of converted effects have something
// to draw. One node named after the new id, vertices baked to model space (static models only; animated effect models
// need their anibnd and are not converted), each material on the native S[A] effect material with its remapped albedo.
static class FxModel
{
    const string Albedo = "M_A__snp_Texture2D_0_AlbedoMap_0";

    // fx-model-textures <source.flver> <out.json>: the texture stems each material uses (ids to allocate / pack)
    public static int Textures(string input, string output)
    {
        var src = FLVER2.Read(input);
        var materials = src.Materials.Select(m => new
        {
            name = m.Name, mtd = m.MTD,
            textures = m.Textures.Where(t => !string.IsNullOrEmpty(t.Path))
                .Select(t => new { param = t.ParamName, stem = Path.GetFileNameWithoutExtension(t.Path) }).ToArray()
        }).ToArray();
        File.WriteAllText(output, JsonSerializer.Serialize(new { version = $"0x{src.Header.Version:X}", meshes = src.Meshes.Count,
            nodes = src.Nodes.Count, vertices = src.Meshes.Sum(m => m.Vertices.Count), materials }, new JsonSerializerOptions { WriteIndented = true }));
        return 0;
    }

    // fx-model <source.flver> <native template.flver> <out.flver> <new id> <albedo.json {source stem: new texture name}> <report.json>
    public static int Run(string input, string template, string output, string idText, string albedoJson, string report, string? skeletonJson = null)
    {
        int id = int.Parse(idText);
        if (id < 10000 || id > 99999) throw new InvalidDataException("effect model ids are 5-digit");
        var src = FLVER2.Read(input);
        var dst = FLVER2.Read(template);
        var albedo = JsonSerializer.Deserialize<Dictionary<string, string>>(File.ReadAllText(albedoJson))!;
        if (dst.Meshes.Count == 0 || dst.Materials.Count == 0 || dst.Nodes.Count != 1)
            throw new InvalidDataException("template must be a one-node native effect model");

        // world transform of every source node (FLVER node transforms are local to the parent)
        var world = new Matrix4x4[src.Nodes.Count];
        for (int i = 0; i < src.Nodes.Count; i++)
        {
            var chain = new List<int>();
            for (int n = i; n >= 0 && chain.Count < 256; n = src.Nodes[n].ParentIndex) chain.Add(n);
            var m = Matrix4x4.Identity;
            foreach (int n in chain) m *= src.Nodes[n].ComputeLocalTransform();  // row vectors: child first
            world[i] = m;
        }

        var tplMaterial = dst.Materials[0];
        var tplMesh = dst.Meshes[0];
        var tplVertex = tplMesh.Vertices[0];
        bool animated = skeletonJson != null;
        if (animated) {
            dst.Nodes.Clear(); dst.Nodes.AddRange(src.Nodes);
            dst.Dummies.Clear(); dst.Dummies.AddRange(src.Dummies);
        }
        dst.Materials.Clear();
        var missing = new List<string>();
        foreach (var sm in src.Materials)
        {
            var stem = sm.Textures.Where(t => !string.IsNullOrEmpty(t.Path) && (t.ParamName.Contains("Diffuse", StringComparison.OrdinalIgnoreCase) || t.ParamName.Contains("Albedo", StringComparison.OrdinalIgnoreCase)))
                .Select(t => Path.GetFileNameWithoutExtension(t.Path)).FirstOrDefault()
                ?? sm.Textures.Where(t => !string.IsNullOrEmpty(t.Path)).Select(t => Path.GetFileNameWithoutExtension(t.Path)).FirstOrDefault() ?? "";
            string path = "";
            if (stem.Length > 0)
            {
                if (albedo.TryGetValue(stem, out var mapped)) path = mapped + ".tif";
                else missing.Add(stem);
            }
            var nm = new FLVER2.Material { Name = sm.Name, MTD = tplMaterial.MTD, GXIndex = tplMaterial.GXIndex, Index = dst.Materials.Count };
            foreach (var t in tplMaterial.Textures)
                nm.Textures.Add(new FLVER2.Texture { ParamName = t.ParamName, Path = t.ParamName == Albedo ? path : t.Path });
            dst.Materials.Add(nm);
        }
        if (missing.Count > 0) throw new InvalidDataException("unmapped effect model textures: " + string.Join(", ", missing.Distinct()));

        dst.Meshes.Clear();
        var min = new Vector3(float.MaxValue);
        var max = new Vector3(float.MinValue);
        foreach (var sm in src.Meshes)
        {
            var mesh = new FLVER2.Mesh { MaterialIndex = sm.MaterialIndex, NodeIndex = animated ? sm.NodeIndex : 0,
                Dynamic = animated ? (byte)1 : tplMesh.Dynamic, UseBoneWeights = animated || tplMesh.UseBoneWeights };
            if (animated) {
                foreach (var semantic in new[] { FLVER.LayoutSemantic.Position, FLVER.LayoutSemantic.Normal, FLVER.LayoutSemantic.Tangent,
                         FLVER.LayoutSemantic.BoneIndices, FLVER.LayoutSemantic.BoneWeights, FLVER.LayoutSemantic.VertexColor, FLVER.LayoutSemantic.UV }) {
                    int layout = dst.BufferLayouts.FindIndex(l => l.Count == 1 && l[0].Semantic == semantic &&
                        (semantic != FLVER.LayoutSemantic.BoneIndices || l[0].Type == FLVER.LayoutType.UByte4));
                    if (layout < 0) throw new InvalidDataException($"Native effect donor lacks skinned layout {semantic}");
                    mesh.VertexBuffers.Add(new FLVER2.VertexBuffer(layout));
                }
            } else foreach (var vb in tplMesh.VertexBuffers) mesh.VertexBuffers.Add(new FLVER2.VertexBuffer(vb.LayoutIndex));
            var lo = new Vector3(float.MaxValue);
            var hi = new Vector3(float.MinValue);
            foreach (var v in sm.Vertices)
            {
                // the node a vertex follows: its heaviest bone (mesh-local index), else the mesh's own node
                int node = sm.NodeIndex;
                float best = 0;
                for (int k = 0; k < 4; k++)
                    if (v.BoneWeights[k] > best)
                    {
                        best = v.BoneWeights[k];
                        int local = v.BoneIndices[k];
                        node = sm.BoneIndices.Count > 0 && local < sm.BoneIndices.Count ? sm.BoneIndices[local] : local;
                    }
                var m = !animated && node >= 0 && node < world.Length ? world[node] : Matrix4x4.Identity;
                var nv = new FLVER.Vertex
                {
                    Position = Vector3.Transform(v.Position, m),
                    Normal = Vector3.Normalize(Vector3.TransformNormal(v.Normal, m) is var n && n.LengthSquared() > 1e-12f ? n : Vector3.UnitY),
                    NormalW = v.NormalW,
                };
                nv.Tangents.Add(v.Tangents.Count > 0 ? v.Tangents[0] : new Vector4(1, 0, 0, 1));
                foreach (var c in tplVertex.Colors) nv.Colors.Add(v.Colors.Count > 0 ? v.Colors[0] : new FLVER.VertexColor(1f, 1f, 1f, 1f));
                var uv = v.UVs.Count > 0 ? v.UVs[0] : Vector3.Zero;
                foreach (var _ in tplVertex.UVs) nv.UVs.Add(uv);
                for (int k = 0; k < 4; k++)
                {
                    int local = v.BoneIndices[k];
                    nv.BoneIndices[k] = animated ? (sm.BoneIndices.Count > 0 && local < sm.BoneIndices.Count ? sm.BoneIndices[local] : local) : tplVertex.BoneIndices[k];
                    nv.BoneWeights[k] = animated ? v.BoneWeights[k] : tplVertex.BoneWeights[k];
                }
                if (animated && Enumerable.Range(0, 4).Sum(k => nv.BoneWeights[k]) < 1e-5f) {
                    nv.BoneIndices[0] = Math.Max(0, sm.NodeIndex); nv.BoneWeights[0] = 1;
                }
                mesh.Vertices.Add(nv);
                lo = Vector3.Min(lo, nv.Position);
                hi = Vector3.Max(hi, nv.Position);
            }
            if (mesh.Vertices.Count == 0) continue;
            min = Vector3.Min(min, lo);
            max = Vector3.Max(max, hi);
            mesh.BoundingBox = new FLVER2.Mesh.BoundingBoxes { Min = (hi - lo) * 0.5f, Max = Vector3.Zero, Unk = (hi + lo) * 0.5f };
            foreach (var fs in sm.FaceSets.Where(f => (f.Flags & FLVER2.FaceSet.FSFlags.MotionBlur) == 0))
                mesh.FaceSets.Add(new FLVER2.FaceSet(fs.Flags, false, fs.CullBackfaces, fs.Unk06, fs.Triangulate(false, false)));
            dst.Meshes.Add(mesh);
        }
        if (dst.Meshes.Count == 0) throw new InvalidDataException("effect model has no vertices");
        var name = $"s{id:D5}";
        if (animated) {
            ModelRig.Apply(dst, skeletonJson!, null);
            if (dst.Meshes.Any(m => m.Vertices.Any(v => Enumerable.Range(0, 4).Any(k => v.BoneWeights[k] > 0 && v.BoneIndices[k] > 255))))
                throw new InvalidDataException("Animated effect model exceeds native bone-index budget");
        } else dst.Nodes[0].Name = name;
        dst.Nodes[0].BoundingBoxMin = min;
        dst.Nodes[0].BoundingBoxMax = max;
        dst.Header.BoundingBoxMin = min;
        dst.Header.BoundingBoxMax = max;

        var bytes = dst.Write();
        var check = FLVER2.Read(bytes);
        if (check.Meshes.Count != dst.Meshes.Count || check.Meshes.Sum(m => m.Vertices.Count) != src.Meshes.Sum(m => m.Vertices.Count) ||
            check.Header.Version != dst.Header.Version)
            throw new InvalidDataException("effect model readback differs");
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(output))!);
        File.WriteAllBytes(output, bytes);
        File.WriteAllText(report, JsonSerializer.Serialize(new
        {
            id, name, animated, nodes = check.Nodes.Count, source = Path.GetFileName(input), source_version = $"0x{src.Header.Version:X}", version = $"0x{check.Header.Version:X}",
            meshes = check.Meshes.Count, vertices = check.Meshes.Sum(m => m.Vertices.Count), materials = check.Materials.Select(m => new { m.Name, m.MTD, textures = m.Textures.Select(t => t.Path).Where(p => p.Length > 0) }),
            bounds = new[] { min.X, min.Y, min.Z, max.X, max.Y, max.Z }
        }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"effect model {name}: {check.Meshes.Count} meshes, {check.Meshes.Sum(m => m.Vertices.Count)} vertices");
        return 0;
    }
}
