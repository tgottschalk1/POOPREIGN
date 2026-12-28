// Actual Sekiro BND4 FLVER/TPF and source MTD texture defaults -> native model streams.
// Shared geometry writer is reused; source materials need a distinct adapter.
using System.Text.Json;
using SoulsFormats;

static class SekiroModel
{
    static byte[] Raw(string path) {
        var bytes = File.ReadAllBytes(path);
        return DCX.Is(bytes) ? DCX.Decompress(bytes, out _).ToArray() : bytes;
    }
    public static int Run(string sourceModel, string sourceTextures, string sourceMaterials,
        string donorModel, string output, string character, string skeletonJson, IEnumerable<string> sharedTextures)
    {
        Directory.CreateDirectory(output);
        var source = Program.LoadFlver(sourceModel);
        if (source.Header.Version != 0x2001A) throw new InvalidDataException("Expected reviewed Sekiro FLVER 0x2001A");
        // ';'-separated texture binders: a character's own binder first, then reviewed variant binders
        // (e.g. Owl c5060 -> c5069/c5061, Isshin c5400 -> c5409/c5408). The first binder wins on name clashes.
        var tpf = new TPF { Platform = TPF.TPFPlatform.PC, Encoding = 1, Flag2 = 3 };
        foreach (var (binderPath, binderIndex) in sourceTextures.Split(';', StringSplitOptions.RemoveEmptyEntries).Select((p, i) => (p, i)))
            foreach (var texture in BND4.Read(Raw(binderPath)).Files.Where(f => f.Name.EndsWith(".tpf")).SelectMany(f => TPF.Read(f.Bytes.ToArray()).Textures)) {
                if (tpf.Textures.Any(t => t.Name == texture.Name)) {
                    if (binderIndex == 0) throw new InvalidDataException("Duplicate source texture " + texture.Name);
                    continue;
                }
                tpf.Textures.Add(texture);
            }
        var ownTextureNames = tpf.Textures.Select(t => t.Name).ToHashSet();
        foreach (var path in sharedTextures)
            foreach (var texture in TPF.Read(Raw(path)).Textures)
                if (!tpf.Textures.Any(t => t.Name == texture.Name)) tpf.Textures.Add(texture);
        var needed = new HashSet<string>(ownTextureNames);
        var materialFiles = BND4.Read(Raw(sourceMaterials)).Files.GroupBy(f => Path.GetFileName(f.Name), StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => g.ToList(), StringComparer.OrdinalIgnoreCase);
        var converted = Ds1Model.Convert(source, Program.LoadFlver(donorModel), character);
        // Sekiro's FLVER node order differs from its actual animation skeleton (ModelRig: animation bones first,
        // skeleton hierarchy, bone budget, 16-bit bone indices for large rigs).
        var rig = ModelRig.Apply(converted, skeletonJson, Environment.GetEnvironmentVariable("SEKIRO_BONE_REASSIGN"));
        var (synthetic, folded, wide) = (rig.Synthetic, rig.Folded, rig.Wide);
        var report = new List<object>();
        for (int i = 0; i < source.Materials.Count; ++i) {
            var src = source.Materials[i];
            var name = Path.GetFileName(src.MTD);
            if (!materialFiles.TryGetValue(name, out var matches)) throw new InvalidDataException("Missing source MTD " + name);
            var file = matches[0];
            if (matches.Any(f => !f.Bytes.Span.SequenceEqual(file.Bytes.Span)))
                throw new InvalidDataException("Conflicting source MTD defaults for " + name);
            var mtd = MTD.Read(file.Bytes.ToArray());
            var fallbacks = new List<string>();
            string Texture(string role) {
                // Sekiro MTDs: base albedo is slot 7 ("..._7_AlbedoMap"), base normal slot 0 (8 for fur shells);
                // low slots of Detail/Blend shaders are generic tiling detail maps (FC_A_0000_*, *_tiling_*, *_Cracked_*)
                // that must never become the base colour. Score every candidate that resolves to a loaded texture.
                string kind = role.Split('_')[0];
                static int Index(string param) { var m = System.Text.RegularExpressions.Regex.Match(param, @"_(\d+)_"); return m.Success ? int.Parse(m.Groups[1].Value) : 99; }
                var candidates = src.Textures.Where(t => t.ParamName.Contains(kind)).Select(t => (param: t.ParamName, path: t.Path))
                    .Concat(mtd.Textures.Where(t => t.Type.Contains(kind)).Select(t => (param: t.Type, path: t.Path)))
                    .Select(c => (c.param, stem: Path.GetFileNameWithoutExtension(c.path ?? "")))
                    .Where(c => c.stem.Length > 0 && tpf.Textures.Any(t => t.Name == c.stem)).ToList();
                int Score((string param, string stem) c) {
                    int score = 0, slot = Index(c.param);
                    if (kind == "AlbedoMap" && slot == 7) score += 50;
                    if (kind == "NormalMap" && (slot == 0 || slot == 8)) score += 50;
                    if (c.param.Contains(role)) score += 30;
                    if (ownTextureNames.Contains(c.stem)) score += 20;
                    if (c.stem.StartsWith("FC_", StringComparison.OrdinalIgnoreCase) ||
                        System.Text.RegularExpressions.Regex.IsMatch(c.stem, "tiling|cracked|detail|blend0", System.Text.RegularExpressions.RegexOptions.IgnoreCase)) score -= 60;
                    return score;
                }
                string? stem = candidates.OrderByDescending(Score).ThenBy(c => Index(c.param)).Select(c => c.stem).FirstOrDefault();
                if (stem == null) {
                    // Unresolvable decal/detail layer: reuse the character's first own texture of the same kind.
                    string suffix = kind == "NormalMap" ? "_n" : "_a";
                    stem = tpf.Textures.Select(t => t.Name).Where(n => ownTextureNames.Contains(n)).FirstOrDefault(n => n.EndsWith(suffix, StringComparison.OrdinalIgnoreCase))
                        ?? throw new InvalidDataException($"Missing {role} texture for {name}");
                    fallbacks.Add($"{role}->{stem}");
                }
                needed.Add(stem);
                return stem + ".tif";
            }
            var albedo = Texture("AlbedoMap_0");
            var normal = Texture("NormalMap");
            var material = converted.Materials[i];
            material.MTD = name.Contains("_e", StringComparison.OrdinalIgnoreCase) ? "C[AMSN]_e.mtd" : "C[AMSN].mtd";
            material.Textures.First(t => t.ParamName.EndsWith("AlbedoMap_0")).Path = albedo;
            material.Textures.First(t => t.ParamName.Contains("NormalMap")).Path = normal;
            var ghostConfig = Environment.GetEnvironmentVariable("SEKIRO_GHOST_TEXTURES");
            if (name == "c7020_arm_test.mtd" && !string.IsNullOrEmpty(ghostConfig)) {
                using var ghost = JsonDocument.Parse(File.ReadAllText(ghostConfig));
                foreach (var kind in new[] { "a", "em" }) {
                    string stem = $"c7020_arm_native_{kind}";
                    tpf.Textures.Add(new TPF.Texture(stem, 102, 0, File.ReadAllBytes(ghost.RootElement.GetProperty(kind).GetString()!), TPF.TPFPlatform.PC));
                    needed.Add(stem);
                }
                material.MTD = "C[AMSN]_Glow[Int].mtd";
                foreach (var texture in material.Textures)
                    texture.ParamName = texture.ParamName.Replace("C_AMSN__", "C_AMSN__Glow_Int__");
                albedo = "c7020_arm_native_a.tif";
                material.Textures.First(t => t.ParamName.EndsWith("AlbedoMap_0")).Path = albedo;
                material.Textures.Add(new FLVER2.Texture { ParamName = "C_AMSN__Glow_Int__snp_Texture2D_1_EmissiveMap", Path = "c7020_arm_native_em.tif" });
            }
            report.Add(new { index = i, source_mtd = name, albedo, normal, target_mtd = material.MTD,
                source_textures = mtd.Textures.Select(t => new { t.Type, t.Path }),
                source_parameters = mtd.Params.Select(p => new { p.Name, p.Value }),
                fallbacks, limitation = "Source SSS/blend/reflectance/cloth shaders require further adaptation" });
        }
        var bytes = converted.Write().ToArray();
        tpf.Textures.RemoveAll(t => !needed.Contains(t.Name));
        var check = FLVER2.Read(bytes);
        if (check.Nodes.Count != source.Nodes.Count + synthetic.Count || check.Meshes.Count != source.Meshes.Count || check.Dummies.Count != source.Dummies.Count)
            throw new InvalidDataException("Model readback lost source structure");
        for (int m = 0; m < converted.Meshes.Count; ++m)
            for (int v = 0; v < converted.Meshes[m].Vertices.Count; ++v)
                for (int k = 0; k < 4; ++k)
                    if (check.Meshes[m].Vertices[v].BoneIndices[k] != converted.Meshes[m].Vertices[v].BoneIndices[k])
                        throw new InvalidDataException($"Bone index readback mismatch mesh {m} vertex {v} (wide={wide})");
        File.WriteAllBytes(Path.Combine(output, character + ".flver"), bytes);
        foreach (var lod in new[] { "h", "l" }) {
            var binder = new BND4 { Version = "07D7R6", Format = Binder.Format.IDs | Binder.Format.Names1 | Binder.Format.Names2 | Binder.Format.Compression,
                Unicode = true, Extended = 4 };
            binder.Files.Add(new BinderFile(Binder.FileFlags.Flag1, 100, $@"W:\CL\data\INTERROOT_win64\chr\{character}\{character}_{lod}.tpf", tpf.Write()));
            File.WriteAllBytes(Path.Combine(output, $"{character}_{lod}.texbnd.dcx"), DCX.Compress(binder.Write(), DCX.Type.DCX_KRAK).ToArray());
        }
        File.WriteAllText(Path.Combine(output, "model_report.json"), JsonSerializer.Serialize(new {
            nodes = check.Nodes.Count, synthetic_bones = synthetic, wide_bone_indices = wide, bone_budget_folded_influences = folded, animation_bones = rig.AnimationBones, node_order = "Original HKX bones first; all mesh/dummy/parent/skin indices remapped",
            meshes = check.Meshes.Count, textures = tpf.Textures.Count,
            materials = report, cloth_physics = "PENDING: original source cloth is extracted, not yet converted"
        }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Sekiro model converted: {check.Nodes.Count} nodes, {check.Meshes.Count} meshes, {tpf.Textures.Count} original textures");
        return 0;
    }
}
