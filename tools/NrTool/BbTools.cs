// Bloodborne import commands (tools/bloodborne). Bloodborne ships loose PS4 files (dvdroot_ps4/chr/cXXXX.chrbnd.dcx,
// cXXXX_2.tpf.dcx, ...): its TPF textures are PS4-tiled (platform 4) and its FLVERs use the DS1-lineage material
// slots (g_Diffuse / g_Bumpmap / g_Emissive). Smithbox's SoulsFormats deswizzles PS4 textures with DrSwizzler
// (TPF.Texture.Headerize), mip by mip; the model writer is the shared DS1 geometry writer (Ds1Model.Convert) plus the
// Sekiro skeleton ordering (ModelRig).
//
//   game-list <GAME> <game dir> <regex>               files of an archive game (DS3, SDT, ER...) whose path matches
//   game-extract <GAME> <game dir> <path> <out dir>   one file (+ decompressed copy / binder entries) from it
//   bb-tpf <out dir> <tpf|tpf.dcx|binder>...          every texture as a PC DDS + textures.json (platform, format, size)
//   bb-tpf-synth <in tpf/binder> <out .tpf>           PC textures -> PS4-tiled TPF (test fixtures only)
//   bb-model <chrbnd> <texture sources ;> <mtdbnd|-> <donor chrbnd> <out dir> <chrId> <skeleton.json> [reassign.json]
using System.Text.Json;
using Andre.Core;
using Andre.IO.VFS;
using SoulsFormats;

static class BbTools
{
    static readonly JsonSerializerOptions Indented = new() { WriteIndented = true };

    static byte[] Raw(string path) {
        var bytes = File.ReadAllBytes(path);
        return DCX.Is(bytes) ? DCX.Decompress(bytes, out _).ToArray() : bytes;
    }

    static string Magic(byte[] b) => b.Length >= 4 ? System.Text.Encoding.ASCII.GetString(b, 0, 4) : "";

    // Every TPF in a loose TPF, a DCX TPF or a BND3/BND4 binder (chrbnd, texbnd), with the entry it came from.
    public static List<(string from, TPF tpf)> ReadTpfs(string path)
    {
        var raw = Raw(path);
        var magic = Magic(raw);
        if (magic == "TPF\0") return [(Path.GetFileName(path), TPF.Read(raw))];
        IBinder binder = magic switch { "BND4" => BND4.Read(raw), "BND3" => BND3.Read(raw),
            _ => throw new InvalidDataException($"{path}: neither a TPF nor a binder ({magic})") };
        var list = new List<(string, TPF)>();
        foreach (var f in binder.Files) {
            var bytes = f.Bytes.ToArray();
            if (DCX.Is(bytes)) bytes = DCX.Decompress(bytes, out _).ToArray();
            if (Magic(bytes) == "TPF\0") list.Add((f.Name, TPF.Read(bytes)));
        }
        return list;
    }

    // A PC texture equivalent to the source one: PS4 data deswizzled into a full DDS (all mips), PC data unchanged.
    public static TPF.Texture ToPc(TPF.Texture t)
    {
        if (t.Platform == TPF.TPFPlatform.PC) return t;
        byte[] dds = t.Headerize();
        if (Magic(dds) != "DDS ") throw new InvalidDataException($"{t.Name}: headerize produced no DDS");
        var pc = new TPF.Texture(t.Name, t.Format, t.Flags1, dds, TPF.TPFPlatform.PC);
        return pc;
    }

    // Top mip of a DXT5 (BC3) DDS as RGBA8 (colour block always in 4-colour mode, as BC3 defines).
    static byte[] DecodeDxt5(byte[] dds, int start, int w, int h) {
        var rgba = new byte[w * h * 4];
        int o = start;
        var alpha = new int[8]; var col = new int[12];
        for (int by = 0; by < h / 4; ++by)
            for (int bx = 0; bx < w / 4; ++bx, o += 16) {
                int a0 = dds[o], a1 = dds[o + 1];
                alpha[0] = a0; alpha[1] = a1;
                for (int i = 1; i < 7; ++i)
                    alpha[i + 1] = a0 > a1 ? ((7 - i) * a0 + i * a1) / 7 : i < 5 ? ((5 - i) * a0 + i * a1) / 5 : i == 5 ? 0 : 255;
                ulong ai = 0;
                for (int i = 0; i < 6; ++i) ai |= (ulong)dds[o + 2 + i] << (8 * i);
                ushort c0 = BitConverter.ToUInt16(dds, o + 8), c1 = BitConverter.ToUInt16(dds, o + 10);
                void Rgb(ushort c, int k) { col[k] = (c >> 11) * 255 / 31; col[k + 1] = (c >> 5 & 63) * 255 / 63; col[k + 2] = (c & 31) * 255 / 31; }
                Rgb(c0, 0); Rgb(c1, 3);
                for (int k = 0; k < 3; ++k) { col[6 + k] = (2 * col[k] + col[3 + k]) / 3; col[9 + k] = (col[k] + 2 * col[3 + k]) / 3; }
                uint ci = BitConverter.ToUInt32(dds, o + 12);
                for (int p = 0; p < 16; ++p) {
                    int x = bx * 4 + p % 4, y = by * 4 + p / 4, d = (y * w + x) * 4, c = (int)(ci >> (2 * p) & 3) * 3;
                    rgba[d] = (byte)col[c]; rgba[d + 1] = (byte)col[c + 1]; rgba[d + 2] = (byte)col[c + 2];
                    rgba[d + 3] = (byte)alpha[(int)(ai >> (3 * p) & 7)];
                }
            }
        return rgba;
    }

    // RGBA8 -> BC7_UNORM DDS with a full mip chain, through DirectXTex texconv (bundled with soulstruct; env NR_TEXCONV).
    static byte[] EncodeBc7(byte[] rgba, int w, int h, string name) {
        var texconv = Environment.GetEnvironmentVariable("NR_TEXCONV");
        for (var dir = new DirectoryInfo(AppContext.BaseDirectory); string.IsNullOrEmpty(texconv) && dir != null; dir = dir.Parent) {
            var candidate = Path.Combine(dir.FullName, @".venv\Lib\site-packages\soulstruct\base\textures\texconv.exe");
            if (File.Exists(candidate)) texconv = candidate;
        }
        if (string.IsNullOrEmpty(texconv) || !File.Exists(texconv)) throw new FileNotFoundException("texconv.exe not found (set NR_TEXCONV)");
        var work = Directory.CreateTempSubdirectory("nr_bc7_");
        try {
            var header = new byte[128];
            void Put(int at, uint v) => BitConverter.GetBytes(v).CopyTo(header, at);
            System.Text.Encoding.ASCII.GetBytes("DDS ").CopyTo(header, 0);
            Put(4, 124); Put(8, 0x100F); Put(12, (uint)h); Put(16, (uint)w); Put(20, (uint)(w * 4)); Put(28, 1);
            Put(76, 32); Put(80, 0x41); Put(88, 32); Put(92, 0xFF); Put(96, 0xFF00); Put(100, 0xFF0000); Put(104, 0xFF000000);
            Put(108, 0x1000);
            var input = Path.Combine(work.FullName, name + ".dds");
            File.WriteAllBytes(input, [.. header, .. rgba]);
            var outDir = Path.Combine(work.FullName, "out");
            Directory.CreateDirectory(outDir);
            var psi = new System.Diagnostics.ProcessStartInfo(texconv) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
            foreach (var a in new[] { "-nologo", "-y", "-f", "BC7_UNORM", "-m", "0", "-o", outDir, input }) psi.ArgumentList.Add(a);
            using var p = System.Diagnostics.Process.Start(psi)!;
            var log = p.StandardOutput.ReadToEnd() + p.StandardError.ReadToEnd();
            p.WaitForExit();
            var output = Path.Combine(outDir, name + ".dds");
            if (p.ExitCode != 0 || !File.Exists(output)) throw new InvalidDataException($"texconv BC7 {name} failed: {log}");
            var dds = File.ReadAllBytes(output);
            if (DdsInfo(dds) is not (_, _, _, "DX10", 98)) throw new InvalidDataException($"texconv {name}: not BC7_UNORM");
            return dds;
        } finally { work.Delete(true); }
    }

    static (int w, int h, int mips, string fourcc, int dxgi) DdsInfo(byte[] dds) {
        int h = BitConverter.ToInt32(dds, 12), w = BitConverter.ToInt32(dds, 16), mips = BitConverter.ToInt32(dds, 28);
        string fourcc = System.Text.Encoding.ASCII.GetString(dds, 84, 4);
        int dxgi = fourcc == "DX10" ? BitConverter.ToInt32(dds, 128) : 0;
        return (w, h, mips, fourcc, dxgi);
    }

    public static int GameList(string game, string dir, string pattern)
    {
        using var vfs = ArchiveBinderVirtualFileSystem.FromGameFolder(dir, Enum.Parse<Game>(game, true));
        var re = new System.Text.RegularExpressions.Regex(pattern, System.Text.RegularExpressions.RegexOptions.IgnoreCase);
        int n = 0;
        foreach (var (name, header) in vfs.FileHeaders)
            if (name != null && re.IsMatch(name)) { Console.WriteLine($"{name}  {header.PaddedFileSize}"); ++n; }
        Console.WriteLine($"{n} file(s)");
        return 0;
    }

    public static int GameExtract(string game, string dir, string path, string outDir)
    {
        using var vfs = ArchiveBinderVirtualFileSystem.FromGameFolder(dir, Enum.Parse<Game>(game, true));
        var data = vfs.ReadFileOrThrow(path).ToArray();
        Directory.CreateDirectory(outDir);
        File.WriteAllBytes(Path.Combine(outDir, Path.GetFileName(path)), data);
        Console.WriteLine($"{path}: {data.Length} bytes");
        return 0;
    }

    public static int Tpf(string outDir, IEnumerable<string> sources)
    {
        Directory.CreateDirectory(outDir);
        var rows = new List<object>();
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var source in sources)
            foreach (var (from, tpf) in ReadTpfs(source))
                foreach (var t in tpf.Textures) {
                    var pc = ToPc(t);
                    var (w, h, mips, fourcc, dxgi) = DdsInfo(pc.Bytes);
                    // The tiled header must agree with the deswizzled image, or the deswizzle used the wrong layout.
                    if (t.Header != null && (t.Header.Width != w || t.Header.Height != h))
                        throw new InvalidDataException($"{t.Name}: PS4 header {t.Header.Width}x{t.Header.Height} vs DDS {w}x{h}");
                    bool duplicate = !seen.Add(t.Name);
                    if (!duplicate) File.WriteAllBytes(Path.Combine(outDir, t.Name + ".dds"), pc.Bytes);
                    rows.Add(new { name = t.Name, source = Path.GetFileName(source), entry = from, platform = t.Platform.ToString(),
                        format = t.Format, type = t.Type.ToString(), width = w, height = h, mips, fourcc, dxgi,
                        source_bytes = t.Bytes.Length, dds_bytes = pc.Bytes.Length, duplicate,
                        sha1 = Convert.ToHexString(System.Security.Cryptography.SHA1.HashData(pc.Bytes)) });
                }
        File.WriteAllText(Path.Combine(outDir, "textures.json"), JsonSerializer.Serialize(rows, Indented));
        Console.WriteLine($"{rows.Count} texture(s) -> {outDir}");
        return 0;
    }

    public static int TpfSynth(string input, string output)
    {
        var dst = new TPF { Platform = TPF.TPFPlatform.PS4, Encoding = 1, Flag2 = 0 };
        foreach (var (_, tpf) in ReadTpfs(input))
            foreach (var t in tpf.Textures) {
                if (t.Platform != TPF.TPFPlatform.PC) throw new InvalidDataException($"{t.Name}: fixture input must be PC");
                if (dst.Textures.Any(x => x.Name == t.Name)) continue;
                dst.Textures.Add(new TPF.Texture(t.Name, t.Format, t.Flags1, t.Bytes, TPF.TPFPlatform.PS4));
            }
        byte[] bytes = dst.Write();
        // Bloodborne ships its loose texture files as DCX_DFLT (cXXXX_2.tpf.dcx)
        if (output.EndsWith(".dcx", StringComparison.OrdinalIgnoreCase)) bytes = DCX.Compress(bytes, DCX.Type.DCX_DFLT_10000_44_9).ToArray();
        File.WriteAllBytes(output, bytes);
        Console.WriteLine($"{dst.Textures.Count} texture(s) tiled for PS4 -> {output}");
        return 0;
    }

    // DS3-era names for the DS1-lineage slots Ds1Model.Convert reads (Bloodborne uses the short names).
    static readonly Dictionary<string, string> SlotAliases = new(StringComparer.OrdinalIgnoreCase) {
        ["g_Diffuse"] = "g_Diffuse", ["g_DiffuseTexture"] = "g_Diffuse",
        ["g_Bumpmap"] = "g_Bumpmap", ["g_BumpmapTexture"] = "g_Bumpmap",
        ["g_Emissive"] = "g_Emissive", ["g_EmissiveTexture"] = "g_Emissive",
    };

    // Later DS3 shaders ([cinder], [snp] variants: Yhorm, Aldrich, Old Demon King, Abyss Watchers) name their samplers
    // '<shader>_snp_Texture2D_<n>_AlbedoMap_0' etc. Layer 0 albedo / normal and the real emissive layer 1 map onto the
    // DS1-lineage slots; DS3's placeholder system textures (SYSTEX_DummyBurn_*) never count as a texture.
    static string? SuffixSlot(string param, string path)
    {
        // placeholder file names only: real system textures live in the same Other\SysTex folder (holeblack_a)
        if (string.IsNullOrEmpty(path) || Path.GetFileName(path.Replace('\\', '/')).StartsWith("SYSTEX_", StringComparison.OrdinalIgnoreCase)) return null;
        if (param.EndsWith("_AlbedoMap_0", StringComparison.OrdinalIgnoreCase)) return "g_Diffuse";
        if (param.EndsWith("_NormalMap_0", StringComparison.OrdinalIgnoreCase)) return "g_Bumpmap";
        if (param.EndsWith("_EmissiveMap_1", StringComparison.OrdinalIgnoreCase) || param.EndsWith("_EmissiveMap_0", StringComparison.OrdinalIgnoreCase)) return "g_Emissive";
        return null;
    }

    public static int Model(string sourceModel, string textureSources, string materials, string donorModel,
        string output, string character, string skeletonJson, string? reassign)
    {
        Directory.CreateDirectory(output);
        var source = Program.LoadFlver(sourceModel);
        // Bloodborne / DS3 lineage only: Sekiro (0x2001A) and later have their own converters and material conventions.
        if (source.Header.Version >= 0x2001A || source.Header.Version < 0x20010)
            throw new InvalidDataException($"FLVER 0x{source.Header.Version:X} is not a Bloodborne-lineage model");

        var tpf = new TPF { Platform = TPF.TPFPlatform.PC, Encoding = 1, Flag2 = 3 };
        var platforms = new Dictionary<string, int>();
        foreach (var path in textureSources.Split(';', StringSplitOptions.RemoveEmptyEntries))
            foreach (var (_, inner) in ReadTpfs(path))
                foreach (var t in inner.Textures) {
                    if (tpf.Textures.Any(x => x.Name == t.Name)) continue;  // the first source wins (own binder first)
                    tpf.Textures.Add(ToPc(t));
                    platforms[t.Platform.ToString()] = platforms.GetValueOrDefault(t.Platform.ToString()) + 1;
                }

        // MTD defaults fill slots the FLVER leaves empty (shared detail / default textures are named by the MTD).
        var mtds = new Dictionary<string, MTD>(StringComparer.OrdinalIgnoreCase);
        if (materials != "-") {
            var raw = Raw(materials);
            IBinder binder = Magic(raw) == "BND4" ? BND4.Read(raw) : BND3.Read(raw);
            foreach (var f in binder.Files) mtds.TryAdd(Path.GetFileName(f.Name), MTD.Read(f.Bytes.ToArray()));
        }
        var slots = new List<object>();
        foreach (var (m, mi) in source.Materials.Select((m, i) => (m, i))) {
            mtds.TryGetValue(Path.GetFileName(m.MTD), out var mtd);
            var kept = new List<string>();
            foreach (var t in m.Textures) {
                if (!SlotAliases.TryGetValue(t.ParamName, out var slot) && (slot = SuffixSlot(t.ParamName, t.Path)) == null) continue;
                if (string.IsNullOrEmpty(t.Path) && mtd != null)
                    t.Path = mtd.Textures.FirstOrDefault(x => SlotAliases.TryGetValue(x.Type, out var s) && s == slot)?.Path ?? "";
                if (m.Textures.Any(o => o != t && o.ParamName == slot)) continue;  // the short name is already present
                t.ParamName = slot;
                kept.Add($"{slot}={Path.GetFileNameWithoutExtension(t.Path)}");
            }
            slots.Add(new { index = mi, name = m.Name, mtd = m.MTD, mtd_found = mtd != null, slots = kept });
        }

        var converted = Ds1Model.Convert(source, Program.LoadFlver(donorModel), character);
        // Reviewed DS3 material adaptation: an empty native metallic sampler
        // uses the donor's default instead of the source's authored reflectance.
        // Preserve that texture for the armour models reviewed in the roster.
        if (Environment.GetEnvironmentVariable("NR_SOURCE_REFLECTANCE") == "1") {
            for (int i = 0; i < source.Materials.Count; ++i) {
                var reflectance = source.Materials[i].Textures.FirstOrDefault(t =>
                    t.ParamName.Contains("SpecularTexture", StringComparison.OrdinalIgnoreCase) ||
                    t.ParamName.EndsWith("_ReflectanceMap_0", StringComparison.OrdinalIgnoreCase));
                var metallic = converted.Materials[i].Textures.FirstOrDefault(t => t.ParamName.EndsWith("_MetallicMap_0", StringComparison.Ordinal));
                if (reflectance != null && metallic != null && !string.IsNullOrEmpty(reflectance.Path))
                    metallic.Path = reflectance.Path;
            }
        }
        // DS3-era alpha-tested shaders end in _e (C[ARSN]_e.mtd, C[ARSN]_e_Cloth.mtd); the DS1 writer only knows _Alp.
        // Same sampler names, so only the shader changes (glow materials stay glow: no alpha-tested glow variant).
        var alphaTest = new System.Text.RegularExpressions.Regex(@"_e(\.|_)|_Alp", System.Text.RegularExpressions.RegexOptions.IgnoreCase);
        for (int i = 0; i < source.Materials.Count; ++i)
            if (alphaTest.IsMatch(Path.GetFileName(source.Materials[i].MTD)) && converted.Materials[i].MTD == "C[AMSN].mtd")
                converted.Materials[i].MTD = "C[AMSN]_e.mtd";
        // Alpha-blended source materials (_al: C[ARSN]_al, _al_hair, _al_Decal, _em_al_Glow) -> Nightreign's blended
        // C[AMSN]_Alpha (native material C[c2180]_Eyebrow_Transparence, g_BlendMode 2). Drawn opaque they were solid
        // cards; the Angel's translucent glow layer (C[ARSN]_em_al_Glow) became solid full-bright wing planes that blinded
        // the owner (2026-10-26). Nightreign has no blended glow shader (C[AMSN]_GlowDepthFade is opaque), so that layer
        // keeps its translucency and loses its emission; the opaque emissive wing mesh still glows.
        var alphaBlend = new System.Text.RegularExpressions.Regex(@"_al(\.|_)", System.Text.RegularExpressions.RegexOptions.IgnoreCase);
        for (int i = 0; i < source.Materials.Count; ++i) {
            var m = converted.Materials[i];
            if (!alphaBlend.IsMatch(Path.GetFileName(source.Materials[i].MTD)) || m.MTD is not ("C[AMSN].mtd" or "C[AMSN]_Glow[Int].mtd")) continue;
            string Slot(string kind) => m.Textures.FirstOrDefault(t => t.ParamName.EndsWith(kind, StringComparison.Ordinal))?.Path ?? "";
            var (albedo, normal) = (Slot("_AlbedoMap_0"), Slot("_NormalMap_4"));
            m.MTD = "C[c2180]_Eyebrow_Transparence.mtd";
            m.Textures.Clear();
            m.Textures.Add(new FLVER2.Texture { ParamName = "C_AMSN__Alpha_snp_Texture2D_2_AlbedoMap_0", Path = albedo });
            m.Textures.Add(new FLVER2.Texture { ParamName = "C_AMSN__Alpha_snp_Texture2D_0_MetallicMap_0", Path = "" });
            m.Textures.Add(new FLVER2.Texture { ParamName = "C_AMSN__Alpha_snp_Texture2D_7_NormalMap_4", Path = normal });
        }
        // Draw-mask materials (env NR_MATERIAL_MASKS "material=mask;..."): '#NN#<name>' follows NpcParam.modelDispMask<NN>
        // like DS3's mask meshes (DS2 swaps weapon parts at run time: the mirror phantoms carry three weapons)
        foreach (var item in (Environment.GetEnvironmentVariable("NR_MATERIAL_MASKS") ?? "").Split(';', StringSplitOptions.RemoveEmptyEntries)) {
            var (name, mask) = (item.Split('=')[0], int.Parse(item.Split('=')[1]));
            if (mask is < 0 or > 31) throw new InvalidDataException($"draw mask {mask} outside 0-31");
            int hits = 0;
            foreach (var m in converted.Materials.Where(m => string.Equals(m.Name.Trim(), name, StringComparison.OrdinalIgnoreCase))) {
                m.Name = $"#{mask:00}#{m.Name.Trim()}"; ++hits;
            }
            if (hits == 0) throw new InvalidDataException($"draw mask: no material {name}");
        }
        var rig = ModelRig.Apply(converted, skeletonJson, reassign);

        var missing = new List<string>();
        var needed = new HashSet<string>();
        foreach (var material in converted.Materials)
            foreach (var t in material.Textures.Where(t => !string.IsNullOrEmpty(t.Path))) {
                var stem = Path.GetFileNameWithoutExtension(t.Path);
                if (stem.StartsWith("SYSTEX_", StringComparison.OrdinalIgnoreCase)) continue;  // engine system textures (resident in the game)
                // authoring placeholders (Hollow Slave '#04#' -> dummy128): no texture behind them in any binder
                if (System.Text.RegularExpressions.Regex.IsMatch(stem, @"^dummy\d*$", System.Text.RegularExpressions.RegexOptions.IgnoreCase)) { t.Path = ""; continue; }
                // DARK SOULS II armour / weapon parts: a 't_dummy_<kind>' texture on material 'SD_1530_M_Twoside' is
                // the part's own 'SD_1530_M_<kind>', resolved at run time from the part binder (Looking Glass phantoms)
                var dummy = System.Text.RegularExpressions.Regex.Match(stem, @"^t_dummy_([a-z]+)$", System.Text.RegularExpressions.RegexOptions.IgnoreCase);
                if (dummy.Success) {
                    var parts = System.Text.RegularExpressions.Regex.Replace(material.Name, @"^#\d+#", "").Split(' ')[0].Split('_').ToList();
                    for (; parts.Count >= 2; parts.RemoveAt(parts.Count - 1)) {
                        var candidate = string.Join("_", parts) + "_" + dummy.Groups[1].Value;
                        if (tpf.Textures.Any(x => string.Equals(x.Name, candidate, StringComparison.OrdinalIgnoreCase))) {
                            t.Path = t.Path.Replace(stem, candidate); stem = candidate; break;
                        }
                    }
                }
                // roster texture aliases (env NR_TEXTURE_ALIASES "from=to;..."): DS2 FaceGen faces (FG_2001_A_d) are
                // generated at run time; the alias names a real face texture of the same game
                foreach (var alias in (Environment.GetEnvironmentVariable("NR_TEXTURE_ALIASES") ?? "").Split(';', StringSplitOptions.RemoveEmptyEntries))
                    if (string.Equals(alias.Split('=')[0], stem, StringComparison.OrdinalIgnoreCase)) {
                        t.Path = t.Path.Replace(stem, alias.Split('=')[1]); stem = alias.Split('=')[1];
                    }
                var found = tpf.Textures.FirstOrDefault(x => x.Name == stem) ?? tpf.Textures.FirstOrDefault(x => string.Equals(x.Name, stem, StringComparison.OrdinalIgnoreCase));
                if (found != null) {
                    if (found.Name != stem) t.Path = t.Path.Replace(stem, found.Name);  // Corvian 'C2210_body_n' -> packed 'c2210_body_n'
                    needed.Add(found.Name);
                }
                else if (!t.ParamName.Contains("Albedo", StringComparison.OrdinalIgnoreCase) && !t.ParamName.Contains("Diffuse", StringComparison.OrdinalIgnoreCase)) {
                    // dangling secondary map in the source data (Soul of Cinder 'mantle' names c5280_mantle_e; the TPF
                    // holds c5280_mantle_em): the source game draws without it too
                    Console.Error.WriteLine($"bb-model: {material.Name}: source texture {stem} ({t.ParamName}) exists in no binder, dropped");
                    t.Path = "";
                }
                else missing.Add($"{material.Name}: {stem}");
            }
        if (missing.Count > 0)
            throw new InvalidDataException("Missing source textures (add the shared texture binder to the sources): " + string.Join(", ", missing.Distinct()));
        tpf.Textures.RemoveAll(t => !needed.Contains(t.Name));
        // Per-texture emission gain (roster 'emissive_gain', env NR_EMISSIVE_GAIN "stem=linear gain;..."): Nightreign's
        // Glow[Int] blooms a source emissive map at full strength; the Angel's wing map (mean 0.36 linear, 5x any other DS3
        // emissive map) went white and blinded the owner (2026-10-26). BC1 texels are interpolated from the two RGB565
        // block endpoints, so scaling the endpoints scales every texel of every mip; sRGB data takes gain^(1/2.2).
        foreach (var item in (Environment.GetEnvironmentVariable("NR_EMISSIVE_GAIN") ?? "").Split(';', StringSplitOptions.RemoveEmptyEntries)) {
            var (stem, gain) = (item.Split('=')[0], float.Parse(item.Split('=')[1], System.Globalization.CultureInfo.InvariantCulture));
            var tex = tpf.Textures.FirstOrDefault(t => string.Equals(t.Name, stem, StringComparison.OrdinalIgnoreCase))
                ?? throw new InvalidDataException($"emissive gain: no packed texture {stem}");
            var (_, _, _, fourcc, dxgi) = DdsInfo(tex.Bytes);
            if (!(fourcc == "DXT1" || dxgi is 71 or 72) || gain is <= 0 or > 1) throw new InvalidDataException($"emissive gain {stem}: BC1 only, gain in (0, 1]");
            float k = dxgi == 71 ? gain : MathF.Pow(gain, 1 / 2.2f);
            var data = tex.Bytes.ToArray();
            int start = fourcc == "DX10" ? 148 : 128;
            for (int o = start; o + 8 <= data.Length; o += 8) {
                ushort c0 = BitConverter.ToUInt16(data, o), c1 = BitConverter.ToUInt16(data, o + 2);
                ushort Scale(ushort c) => (ushort)(((int)MathF.Round((c >> 11) * k) << 11) | ((int)MathF.Round((c >> 5 & 63) * k) << 5) | (int)MathF.Round((c & 31) * k));
                ushort s0 = Scale(c0), s1 = Scale(c1);
                if (c0 > c1 && s0 <= s1) s0 = (ushort)Math.Min(ushort.MaxValue, s1 + 1);  // keep the 4-colour block mode
                BitConverter.GetBytes(s0).CopyTo(data, o);
                BitConverter.GetBytes(s1).CopyTo(data, o + 2);
            }
            tex.Bytes = data;
            Console.WriteLine($"bb-model: {stem} emission x{gain} (endpoints x{k:0.###})");
        }
        // DARK SOULS II normal maps are swizzled DXT5 ("DXT5nm": X in alpha, Y in green, red a constant 1). Nightreign
        // reads X from red, so every DS2 surface was lit with its normals tipped fully sideways: pale grey / white bodies
        // (owner 2026-10-28: "broken textures" on every DS2 boss). Rebuilt as Nightreign's own layout (BC7, X / Y in red /
        // green, blue 0.5, alpha 1, as native and DS3 normal maps). Detected per texture: only DXT5 maps used as a normal
        // map whose red channel is the constant 1.
        var normalStems = converted.Materials.SelectMany(m => m.Textures)
            .Where(t => t.ParamName.EndsWith("_NormalMap_4", StringComparison.Ordinal) && !string.IsNullOrEmpty(t.Path))
            .Select(t => Path.GetFileNameWithoutExtension(t.Path)).ToHashSet(StringComparer.OrdinalIgnoreCase);
        foreach (var tex in tpf.Textures.Where(t => normalStems.Contains(t.Name)).ToList()) {
            var (w, h, _, fourcc, _) = DdsInfo(tex.Bytes);
            if (fourcc != "DXT5" || w % 4 != 0 || h % 4 != 0) continue;
            var rgba = DecodeDxt5(tex.Bytes, 128, w, h);
            long redSum = 0;
            for (int i = 0; i < w * h; ++i) redSum += rgba[i * 4];
            if (redSum < 250L * w * h) continue;  // red carries data: an ordinary normal map
            for (int i = 0; i < w * h; ++i) {
                rgba[i * 4] = rgba[i * 4 + 3];
                rgba[i * 4 + 2] = 128;
                rgba[i * 4 + 3] = 255;
            }
            tex.Bytes = EncodeBc7(rgba, w, h, tex.Name);
            tex.Format = 107;
            Console.WriteLine($"bb-model: {tex.Name} DXT5nm -> BC7 normal map (X from alpha)");
        }

        var bytes = converted.Write().ToArray();
        ModelRig.CheckReadback(source, converted, FLVER2.Read(bytes), rig.Synthetic.Count);
        File.WriteAllBytes(Path.Combine(output, character + ".flver"), bytes);
        foreach (var lod in new[] { "h", "l" }) {
            var binder = new BND4 { Version = "07D7R6", Format = Binder.Format.IDs | Binder.Format.Names1 | Binder.Format.Names2 | Binder.Format.Compression,
                Unicode = true, Extended = 4 };
            binder.Files.Add(new BinderFile(Binder.FileFlags.Flag1, 100, $@"W:\CL\data\INTERROOT_win64\chr\{character}\{character}_{lod}.tpf", tpf.Write()));
            File.WriteAllBytes(Path.Combine(output, $"{character}_{lod}.texbnd.dcx"), DCX.Compress(binder.Write(), DCX.Type.DCX_KRAK).ToArray());
        }
        File.WriteAllText(Path.Combine(output, "model_report.json"), JsonSerializer.Serialize(new {
            source_version = $"0x{source.Header.Version:X}", nodes = converted.Nodes.Count, synthetic_bones = rig.Synthetic,
            wide_bone_indices = rig.Wide, bone_budget_folded_influences = rig.Folded, animation_bones = rig.AnimationBones,
            meshes = converted.Meshes.Count, dummies = converted.Dummies.Count, textures = tpf.Textures.Count,
            source_texture_platforms = platforms, materials = slots,
            target_materials = converted.Materials.Select(m => new { m.Name, m.MTD, textures = m.Textures.Select(t => $"{t.ParamName}={t.Path}") }),
            limitation = "Source shader looks beyond albedo / normal / emissive (specular, blood / wetness layers) are not carried yet"
        }, Indented));
        Console.WriteLine($"Bloodborne model converted: FLVER 0x{source.Header.Version:X}, {converted.Nodes.Count} nodes, {converted.Meshes.Count} meshes, {tpf.Textures.Count} textures");
        return 0;
    }
}
