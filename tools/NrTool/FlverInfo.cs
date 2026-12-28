using SoulsFormats;

static class FlverInfo
{
    // Materials (shader + texture slots), vertex layouts, bones and meshes of a FLVER (from a binder or loose file)
    public static void Print(FLVER2 f, string label)
    {
        Console.WriteLine($"## {label}: FLVER2 0x{f.Header.Version:X} unicode {f.Header.Unicode} bigEndian {f.Header.BigEndian}");
        for (int i = 0; i < f.Materials.Count; i++)
        {
            var m = f.Materials[i];
            Console.WriteLine($"  mat {i}: '{m.Name}' mtd '{m.MTD}' gx {m.GXIndex} idx {m.Index}");
            foreach (var t in m.Textures) Console.WriteLine($"      tex {t.ParamName} = {t.Path}");
        }
        for (int i = 0; i < f.BufferLayouts.Count; i++)
            Console.WriteLine($"  layout {i}: " + string.Join(", ", f.BufferLayouts[i].Select(x => $"{x.Semantic}{x.Index}:{x.Type}")));
        for (int i = 0; i < f.Meshes.Count; i++)
        {
            var m = f.Meshes[i];
            Console.WriteLine($"  mesh {i}: mat {m.MaterialIndex} node {m.NodeIndex} verts {m.Vertices.Count} buffers [{string.Join(",", m.VertexBuffers.Select(b => b.LayoutIndex))}] facesets {m.FaceSets.Count} boneIdx {m.BoneIndices?.Count}");
        }
        Console.WriteLine("  bones: " + string.Join(" ", f.Nodes.Take(30).Select(b => b.Name)) + (f.Nodes.Count > 30 ? " ..." : ""));
        if (Environment.GetEnvironmentVariable("FLVER_ALL_NODES") == "1")
        {
            // every node: index, name, parent, and whether a vertex weight / mesh / dummy uses it
            var used = new HashSet<int>();
            foreach (var m in f.Meshes)
            {
                used.Add(m.NodeIndex);
                foreach (var v in m.Vertices)
                    for (int k = 0; k < 4; k++)
                        if (v.BoneWeights[k] > 0) used.Add(m.BoneIndices != null && m.BoneIndices.Count > 0 ? m.BoneIndices[v.BoneIndices[k]] : v.BoneIndices[k]);
            }
            foreach (var d in f.Dummies) { used.Add(d.AttachBoneIndex); used.Add(d.ParentBoneIndex); }
            for (int i = 0; i < f.Nodes.Count; i++)
                Console.WriteLine($"  node {i} {f.Nodes[i].Name} parent {f.Nodes[i].ParentIndex} flags {f.Nodes[i].Flags}{(used.Contains(i) ? " USED" : "")}");
        }
        foreach (var dummy in f.Dummies)
            Console.WriteLine($"  dummy {dummy.ReferenceID}: parent {dummy.ParentBoneIndex} attach {dummy.AttachBoneIndex} follow {dummy.FollowAttachBone} position {dummy.Position} forward {dummy.Forward} upward {dummy.Upward} useUp {dummy.UseUpwardVector}");
        if (f.GXLists != null) Console.WriteLine($"  gxlists {f.GXLists.Count}");
        if (f.Skeletons != null)
        {
            var b = f.Skeletons.BaseSkeleton; var a = f.Skeletons.AllSkeletons;
            Console.WriteLine($"  skeletons: base {b.Count} all {a.Count} nodes {f.Nodes.Count}; base[0..4] " + string.Join(" ", b.Take(5).Select(x => $"n{x.NodeIndex}/p{x.ParentIndex}")) +
                              $"; base nodes are bones-only: {b.All(x => (f.Nodes[x.NodeIndex].Flags & FLVER.Node.NodeFlags.Bone) != 0)}; parents match node parents: {b.All(x => x.ParentIndex < 0 ? f.Nodes[x.NodeIndex].ParentIndex < 0 : b[x.ParentIndex].NodeIndex == f.Nodes[x.NodeIndex].ParentIndex)}");
        }
    }
}
