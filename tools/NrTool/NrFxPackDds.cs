using System.Text;
using System.Text.Json;
using SoulsFormats;

// fx-pack-dds <template ffxbnd.dcx> <config.json> <output ffxbnd.dcx> <report.json> [native ffxbnd.dcx...]
// Packs converted effects (tools/fx/fxr_build.mjs) with their textures as a character effect binder. Unlike fx-pack
// (original FromSoftware TPFs), the textures arrive as DDS files and are wrapped in single-texture PC TPFs with the
// native effect texture format byte (BC7 = 102, as Nightreign's own _a effect textures). config.json:
//   {"textures": [{"dds": "path", "name": "s98100_a"}], "effects": [{"input": "f870000001.fxr", "id": 870000001,
//                                                                     "textures": ["s98100_a"]}]}
// A texture shared by several characters (same RoR2 material) keeps one id and may appear in several imported
// binders; it must never collide with a native name (the native binders are listed after the report path).
static class NrFxPackDds
{
    static byte TpfFormat(byte[] dds)
    {
        if (dds.Length < 148 || Encoding.ASCII.GetString(dds, 0, 4) != "DDS ") throw new InvalidDataException("Not a DDS file");
        string fourcc = Encoding.ASCII.GetString(dds, 84, 4);
        if (fourcc == "DXT1") return 0;
        if (fourcc == "DXT5") return 5;
        if (fourcc != "DX10") throw new InvalidDataException($"Unsupported DDS pixel format {fourcc}");
        int dxgi = BitConverter.ToInt32(dds, 128);
        return dxgi switch { 98 or 99 => 102, 71 or 72 => 0, 77 or 78 => 5, 80 => 103, 83 => 104, _ => throw new InvalidDataException($"Unsupported DXGI format {dxgi}") };
    }

    public static int Run(string template, string config, string output, string report, string[] natives)
    {
        var dst = BND4.Read(DCX.Decompress(File.ReadAllBytes(template), out DCX.Type compression).ToArray());
        var fxFlags = dst.Files.First(f => f.Name.EndsWith(".fxr")).Flags;
        var texFlags = dst.Files.First(f => f.Name.EndsWith(".tpf")).Flags;
        var listFlags = dst.Files.First(f => f.Name.EndsWith(".ffxreslist")).Flags;
        var native = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var file in natives)
            foreach (var entry in BND4.Read(DCX.Decompress(File.ReadAllBytes(file), out _).ToArray()).Files)
                native.Add(Path.GetFileName(entry.Name));
        using var doc = JsonDocument.Parse(File.ReadAllText(config));
        dst.Files.Clear();
        var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        int index = 0;
        foreach (var item in doc.RootElement.GetProperty("textures").EnumerateArray())
        {
            string name = item.GetProperty("name").GetString()!;
            if (!System.Text.RegularExpressions.Regex.IsMatch(name, @"^s[0-9]{5}_a$") || !names.Add(name))
                throw new InvalidDataException($"Unsafe or duplicate texture name {name}");
            if (native.Contains(name + ".tpf")) throw new InvalidDataException($"Texture {name} collides with a native effect texture");
            byte[] dds = File.ReadAllBytes(item.GetProperty("dds").GetString()!);
            var tpf = new TPF { Platform = TPF.TPFPlatform.PC, Encoding = 1, Flag2 = 3 };
            tpf.Textures.Add(new TPF.Texture(name, TpfFormat(dds), 0, dds, TPF.TPFPlatform.PC));
            byte[] bytes = tpf.Write();
            var check = TPF.Read(bytes).Textures.Single();
            if (check.Name != name || !check.Bytes.AsSpan().SequenceEqual(dds)) throw new InvalidDataException("TPF readback changed the texture");
            dst.Files.Add(new BinderFile(texFlags, 100000 + index++, @"N:\GR\data\INTERROOT_win64\sfx\tex\" + name + ".tpf", bytes));
        }
        index = 0;
        var ids = new HashSet<int>();
        foreach (var item in doc.RootElement.GetProperty("effects").EnumerateArray())
        {
            int id = item.GetProperty("id").GetInt32();
            if (id <= 0 || id > 999999999 || !ids.Add(id)) throw new InvalidDataException("Invalid or duplicate effect id");
            byte[] bytes = File.ReadAllBytes(item.GetProperty("input").GetString()!);
            if (Encoding.ASCII.GetString(bytes, 0, 4) != "FXR\0" || BitConverter.ToInt32(bytes, 12) != id)
                throw new InvalidDataException($"Effect {id} lacks a native header / matching id");
            string basename = $"f{id:D9}";
            if (native.Contains(basename + ".fxr")) throw new InvalidDataException($"Effect {id} collides with a native effect");
            dst.Files.Add(new BinderFile(fxFlags, index, @"N:\GR\data\INTERROOT_win64\sfx\effect\" + basename + ".fxr", bytes));
            var resources = item.GetProperty("textures").EnumerateArray().Select(t => t.GetString()!).Distinct().Order().ToArray();
            if (resources.Any(r => !names.Contains(r))) throw new InvalidDataException($"Effect {id} uses a texture that is not packed");
            dst.Files.Add(new BinderFile(listFlags, 400000 + index++, @"N:\GR\data\INTERROOT_win64\sfx\reslist\" + basename + ".ffxreslist",
                Encoding.ASCII.GetBytes(string.Join("\r\n", resources.Select(r => r + ".tif")) + (resources.Length > 0 ? "\r\n" : ""))));
        }
        dst.Files.Sort((a, b) => a.ID.CompareTo(b.ID));
        byte[] packed = DCX.Compress(dst.Write(), compression).ToArray();
        var readback = BND4.Read(DCX.Decompress(packed, out _).ToArray());
        if (readback.Files.Count != dst.Files.Count) throw new InvalidDataException("Effect binder readback failed");
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(output))!);
        File.WriteAllBytes(output, packed);
        File.WriteAllText(report, JsonSerializer.Serialize(new { effects = ids.Order(), textures = names.Order(), files = dst.Files.Count },
            new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Effect binder: {ids.Count} effects, {names.Count} textures");
        return 0;
    }
}
