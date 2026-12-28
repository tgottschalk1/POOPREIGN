// DARK SOULS REMASTERED character model -> ELDEN RING NIGHTREIGN model (Milestone 3).
//
// Input : DSR cXXXX.chrbnd.dcx (FLVER2 0x2000C + chrtpfbhd) and cXXXX.chrtpfbdt (textures), from the user's install.
// Donor : a Nightreign character's chrbnd (FLVER2 0x20021) - only its header flags, buffer layouts and GX list are reused.
// Output: cXXXX.flver for Nightreign + cXXXX_h / _l texbnd (TPF) with the DSR textures.
//
// What changes (all verified against real Nightreign files, docs/DISCOVERIES.md):
//   * FLVER 0x2000C interleaved buffers + per-mesh bone palettes -> 0x20021 one-attribute-per-buffer streams (the
//     donor's layouts 0 Position, 1 Normal, 2 Tangent, 9 BoneIndices UByte4, 5 BoneWeights, 4 UV Short4) with global
//     bone indices
//   * triangle strips (+ MotionBlur face sets) -> triangle lists per LOD
//   * node flags (Bone / Mesh / DummyOwner) that DS1 leaves at 0
//   * mesh bounds as Nightreign stores them: centre + half extents
//   * DS1 MTD materials (g_Diffuse / g_Bumpmap paths) -> the generic Nightreign MATBIN C[AMSN] (texture paths empty in
//     the matbin, so the FLVER's own paths are used): AlbedoMap = DS1 diffuse, NormalMap = DS1 normal
//   * textures: DSR TPF entries (DDS) repacked in a Nightreign texbnd; names kept (c2250_body, c2250_body_n, ...)
using System.Numerics;
using System.Text;
using SoulsFormats;
using System.Text.Json;

static class Ds1Model
{
    const string AmsnMtd = "C[AMSN].mtd";
    const string AmsnAlphaMtd = "C[AMSN]_e.mtd";
    const string Albedo = "C_AMSN__snp_Texture2D_2_AlbedoMap_0";
    const string Metallic = "C_AMSN__snp_Texture2D_0_MetallicMap_0";
    const string Normal = "C_AMSN__snp_Texture2D_7_NormalMap_4";
    // Emissive source materials (an emission map; RoR2 _EmTex x _EmColor x _EmPower baked into it) -> C[AMSN]_Glow[Int]:
    // the same AMSN shading plus an EmissiveMap (GXFT_Emissive) so glowing eyes / organs / magma stay lit in the dark.
    const string GlowMtd = "C[AMSN]_Glow[Int].mtd";
    const string GlowAlbedo = "C_AMSN__Glow_Int__snp_Texture2D_2_AlbedoMap_0";
    const string GlowMetallic = "C_AMSN__Glow_Int__snp_Texture2D_0_MetallicMap_0";
    const string GlowNormal = "C_AMSN__Glow_Int__snp_Texture2D_7_NormalMap_4";
    const string GlowEmissive = "C_AMSN__Glow_Int__snp_Texture2D_1_EmissiveMap";

    public static int Run(string dsrChrbnd, string dsrTpfBdt, string donorChrbnd, string outDir, string chrId, string? textureSpec = null)
    {
        Directory.CreateDirectory(outDir);
        var dsrBnd = BND3.Read(DCX.Decompress(File.ReadAllBytes(dsrChrbnd), out _).ToArray());
        var src = FLVER2.Read(dsrBnd.Files.First(f => f.Name.EndsWith(".flver", StringComparison.OrdinalIgnoreCase)).Bytes.ToArray());
        var donor = Program.LoadFlver(donorChrbnd);

        var dst = Convert(src, donor, chrId);
        var flverBytes = dst.Write();
        File.WriteAllBytes(Path.Combine(outDir, chrId + ".flver"), flverBytes.ToArray());
        var check = FLVER2.Read(flverBytes.ToArray());  // round trip: what we wrote must read back
        Console.WriteLine($"flver: 0x{check.Header.Version:X}, {check.Nodes.Count} nodes, {check.Meshes.Count} meshes, " +
                          $"{check.Meshes.Sum(m => m.Vertices.Count)} vertices, {check.Materials.Count} materials, {check.Dummies.Count} dummies");

        // textures: DSR chrtpfbhd (inside the chrbnd) + chrtpfbdt (loose) = BXF3 of TPFs
        List<BinderFile> Textures(BND3 binder, string bdt) {
            var header = binder.Files.FirstOrDefault(f => f.Name.EndsWith(".chrtpfbhd", StringComparison.OrdinalIgnoreCase));
            return header != null ? BXF3.Read(header.Bytes, File.ReadAllBytes(bdt)).Files
                : binder.Files.Where(f => f.Name.EndsWith(".tpf", StringComparison.OrdinalIgnoreCase) || f.Name.EndsWith(".tpf.dcx", StringComparison.OrdinalIgnoreCase)).ToList();
        }
        var textureFiles = Textures(dsrBnd, dsrTpfBdt);
        if (textureSpec != null) {
            using var spec = JsonDocument.Parse(File.ReadAllText(textureSpec));
            foreach (var item in spec.RootElement.EnumerateArray()) {
                if (item.TryGetProperty("tpf", out var rawTexture)) {
                    var path = rawTexture.GetString()!;
                    textureFiles.Add(new BinderFile(Binder.FileFlags.Flag1, 0, path, File.ReadAllBytes(path)));
                } else
                    textureFiles.AddRange(Textures(BND3.Read(item.GetProperty("binder").GetString()!), item.GetProperty("bdt").GetString()!));
            }
        }
        if (textureFiles.Count == 0) throw new InvalidDataException("No embedded or split textures; configure the source texture binder");
        var tpf = new TPF { Platform = TPF.TPFPlatform.PC, Encoding = 1, Flag2 = 3 };
        foreach (var f in textureFiles)
        {
            var inner = TPF.Read(f.Bytes.ToArray());
            foreach (var t in inner.Textures)
            {
                if (tpf.Textures.Any(x => x.Name == t.Name)) continue;
                tpf.Textures.Add(t);
                Console.WriteLine($"texture {t.Name} format {t.Format} {t.Bytes.Length} bytes (from {f.Name})");
            }
        }
        foreach (var material in src.Materials)
            foreach (var texture in material.Textures.Where(t => t.ParamName is "g_Diffuse" or "g_Bumpmap")) {
                var name = Path.GetFileNameWithoutExtension(texture.Path);
                if (!string.IsNullOrEmpty(name) && !tpf.Textures.Any(t => t.Name == name))
                    throw new InvalidDataException($"Missing texture {name}; configure import.texture_sources for shared DS1 textures");
            }
        foreach (var lod in new[] { "_h", "_l" })
        {
            var bnd = new BND4 { Version = "07D7R6", Format = Binder.Format.IDs | Binder.Format.Names1 | Binder.Format.Names2 | Binder.Format.Compression,
                                 Unicode = true, Extended = 4 };
            bnd.Files.Add(new BinderFile(Binder.FileFlags.Flag1, 100, $@"W:\CL\data\INTERROOT_win64\chr\{chrId}\{chrId}{lod}.tpf", tpf.Write()));
            File.WriteAllBytes(Path.Combine(outDir, $"{chrId}{lod}.texbnd.dcx"), DCX.Compress(bnd.Write(), DCX.Type.DCX_KRAK).ToArray());
        }
        return 0;
    }

    // DS1 helper bones can have Japanese names; non-ASCII runs -> "JP" (same rule as tools/convert/ds1_skeleton_export.py)
    public static string AsciiName(string name) => System.Text.RegularExpressions.Regex.Replace(name, "[^\x20-\x7e]+", "JP");

    public static FLVER2 Convert(FLVER2 src, FLVER2 donor, string chrId)
    {
        var dst = new FLVER2();
        dst.Header.Version = donor.Header.Version;
        dst.Header.Unicode = donor.Header.Unicode;
        dst.Header.BigEndian = false;
        dst.Header.Unk5D = donor.Header.Unk5D;
        dst.Header.Unk74 = donor.Header.Unk74;
        dst.Header.Unk68 = donor.Header.Unk68;
        dst.GXLists.Clear();
        foreach (var gx in donor.GXLists) dst.GXLists.Add(gx);
        dst.BufferLayouts.Clear();
        foreach (var l in donor.BufferLayouts) dst.BufferLayouts.Add(l);
        // the donor's single-attribute layouts used by its plain skinned meshes
        int Layout(FLVER.LayoutSemantic s, FLVER.LayoutType t) =>
            dst.BufferLayouts.FindIndex(l => l.Count == 1 && l[0].Semantic == s && l[0].Type == t);
        var streams = new[] {
            Layout(FLVER.LayoutSemantic.Position, FLVER.LayoutType.Float3), Layout(FLVER.LayoutSemantic.Normal, FLVER.LayoutType.UByte4),
            Layout(FLVER.LayoutSemantic.Tangent, FLVER.LayoutType.UByte4), Layout(FLVER.LayoutSemantic.BoneIndices, FLVER.LayoutType.UByte4),
            Layout(FLVER.LayoutSemantic.BoneWeights, FLVER.LayoutType.UByte4Norm), Layout(FLVER.LayoutSemantic.UV, FLVER.LayoutType.Short4) };
        if (streams.Any(i => i < 0)) throw new InvalidOperationException("donor lacks a plain skinned layout set");

        // nodes: DS1 bones keep names / transforms; Nightreign flags them
        var meshNodes = new HashSet<int>(src.Meshes.Select(m => m.NodeIndex));
        var dummyOwners = new HashSet<int>(src.Dummies.Select(d => (int)d.ParentBoneIndex));
        foreach (var n in src.Nodes)
        {
            int i = dst.Nodes.Count;
            var flags = FLVER.Node.NodeFlags.Bone;
            if (meshNodes.Contains(i)) flags = FLVER.Node.NodeFlags.Mesh;
            if (dummyOwners.Contains(i)) flags |= FLVER.Node.NodeFlags.DummyOwner;
            n.Flags = flags;
            n.Name = AsciiName(n.Name);
            dst.Nodes.Add(n);
        }
        foreach (var d in src.Dummies) dst.Dummies.Add(d);
        // FLVER >= 0x2001A: skeleton set = one entry per node, same order and hierarchy as the nodes (as in the donor)
        dst.Skeletons = new FLVER2.SkeletonSet();
        foreach (var list in new[] { dst.Skeletons.BaseSkeleton, dst.Skeletons.AllSkeletons })
            for (int i = 0; i < dst.Nodes.Count; i++)
            {
                var n = dst.Nodes[i];
                list.Add(new FLVER2.SkeletonSet.Bone(i) { ParentIndex = n.ParentIndex, FirstChildIndex = n.FirstChildIndex,
                                                          NextSiblingIndex = n.NextSiblingIndex, PreviousSiblingIndex = n.PreviousSiblingIndex });
            }

        // materials -> generic C[AMSN] with the DS1 textures. Material.Index must be unique per texture set: the game
        // keys a material's texture binding on it (all-0 made every material use the first material's textures - M5
        // texture bug). DS1 alpha-tested materials (*_Alp.mtd: fur cards, straps) -> C[AMSN]_e (same shader, g_AlphaRef 50).
        foreach (var (m, mi) in src.Materials.Select((m, i) => (m, i)))
        {
            string Tex(string param) => Path.GetFileNameWithoutExtension(m.Textures.FirstOrDefault(t => t.ParamName == param)?.Path ?? "") is var s && s.Length > 0 ? s + ".tif" : "";
            bool alpha = m.MTD.Contains("_Alp", StringComparison.OrdinalIgnoreCase);
            string emissive = Tex("g_Emissive");
            bool glow = emissive.Length > 0 && !alpha;  // no alpha-tested glow variant: cut-out wins (holes matter more)
            var nm = new FLVER2.Material { Name = m.Name, MTD = glow ? GlowMtd : alpha ? AmsnAlphaMtd : AmsnMtd, GXIndex = dst.GXLists.Count > 0 ? 0 : -1, Index = mi };
            nm.Textures.Add(new FLVER2.Texture { ParamName = glow ? GlowAlbedo : Albedo, Path = Tex("g_Diffuse") });
            // metallic map: empty (the template default) unless the source material carries one (g_Metallic)
            nm.Textures.Add(new FLVER2.Texture { ParamName = glow ? GlowMetallic : Metallic, Path = Tex("g_Metallic") });
            nm.Textures.Add(new FLVER2.Texture { ParamName = glow ? GlowNormal : Normal, Path = Tex("g_Bumpmap") });
            if (glow) nm.Textures.Add(new FLVER2.Texture { ParamName = GlowEmissive, Path = emissive });
            dst.Materials.Add(nm);
        }

        var min = new Vector3(float.MaxValue);
        var max = new Vector3(float.MinValue);
        foreach (var sm in src.Meshes)
        {
            var mesh = new FLVER2.Mesh { MaterialIndex = sm.MaterialIndex, NodeIndex = sm.NodeIndex, Dynamic = 1, UseBoneWeights = true };
            foreach (var s in streams) mesh.VertexBuffers.Add(new FLVER2.VertexBuffer(s));
            var lo = new Vector3(float.MaxValue);
            var hi = new Vector3(float.MinValue);
            foreach (var v in sm.Vertices)
            {
                var nv = new FLVER.Vertex();
                nv.Position = v.Position;
                nv.Normal = v.Normal;
                nv.NormalW = v.NormalW;
                nv.Tangents.Add(v.Tangents.Count > 0 ? v.Tangents[0] : new Vector4(1, 0, 0, 1));
                var uv = v.UVs.Count > 0 ? v.UVs[0] : Vector3.Zero;
                nv.UVs.Add(uv);
                nv.UVs.Add(uv);  // Short4 = two UV sets
                bool weighted = sm.Vertices.Count > 0 && Math.Abs(v.BoneWeights[0] + v.BoneWeights[1] + v.BoneWeights[2] + v.BoneWeights[3]) > 1e-4f;
                for (int k = 0; k < 4; k++)
                {
                    int local = v.BoneIndices[k];
                    int global = sm.BoneIndices.Count > 0 && local < sm.BoneIndices.Count ? sm.BoneIndices[local] : local;
                    nv.BoneIndices[k] = weighted || k == 0 ? global : 0;
                    nv.BoneWeights[k] = weighted ? v.BoneWeights[k] : (k == 0 ? 1f : 0f);
                }
                mesh.Vertices.Add(nv);
                lo = Vector3.Min(lo, v.Position);
                hi = Vector3.Max(hi, v.Position);
            }
            min = Vector3.Min(min, lo);
            max = Vector3.Max(max, hi);
            mesh.BoundingBox = new FLVER2.Mesh.BoundingBoxes { Min = (hi - lo) * 0.5f, Max = Vector3.Zero, Unk = (hi + lo) * 0.5f };
            // one triangle list per LOD level (motion blur variants dropped)
            foreach (var fs in sm.FaceSets.Where(f => (f.Flags & FLVER2.FaceSet.FSFlags.MotionBlur) == 0))
            {
                var tri = fs.Triangulate(false, false);
                mesh.FaceSets.Add(new FLVER2.FaceSet(fs.Flags, false, fs.CullBackfaces, fs.Unk06, tri));
            }
            dst.Meshes.Add(mesh);
        }
        dst.Header.BoundingBoxMin = min;
        dst.Header.BoundingBoxMax = max;
        return dst;
    }
}
