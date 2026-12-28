using System.Security.Cryptography;
using System.Text.Json;
using SoulsFormats;

// ds2-param-json <dir of loose DS2 .param files (NrTool ds2-regulation)> <out dir>
// Every DARK SOULS II SotFS param that matches a Smithbox DS2S paramdef (by param type, exact row size) -> <name>.json
// with all rows and fields, read-only source data for tools/ds2. Params without a matching paramdef are listed, never
// guessed.
static class Ds2Params
{
    public static int Run(string paramDir, string outDir)
    {
        var defsDir = Path.Combine(Directory.GetCurrentDirectory(), "Assets", "PARAM", "DS2S", "Defs");
        var defs = Directory.GetFiles(defsDir, "*.xml").Select(f => PARAMDEF.XmlDeserialize(f)).GroupBy(d => d.ParamType)
                            .ToDictionary(g => g.Key, g => g.ToList());
        Directory.CreateDirectory(outDir);
        int written = 0;
        var skipped = new List<string>();
        foreach (var path in Directory.GetFiles(paramDir, "*.param").Order()) {
            var name = Path.GetFileNameWithoutExtension(path);
            var param = PARAM.Read(path);
            var def = defs.GetValueOrDefault(param.ParamType ?? "")?.FirstOrDefault(d => d.GetRowSize() == param.DetectedSize);
            if (def == null || !(Careful(param, def) || TryApply(param, def))) {
                skipped.Add($"{name} ({param.ParamType}, {param.DetectedSize} bytes)");
                // raw rows as plain s32 words (i0, i1, ...) so a reader can still take fields it has verified itself
                // (the 16-byte generator regist rows: EnemyId, HighLogicId, LowLogicId, ...)
                if (param.DetectedSize > 0 && param.DetectedSize % 4 == 0) {
                    var words = new PARAMDEF { ParamType = param.ParamType, DataVersion = def?.DataVersion ?? 0, BigEndian = false, Unicode = true, FormatVersion = def?.FormatVersion ?? 104 };
                    for (int w = 0; w < param.DetectedSize / 4; w++)
                        words.Fields.Add(new PARAMDEF.Field(words, PARAMDEF.DefType.s32, $"i{w}"));
                    param.ApplyParamdef(words);
                    File.WriteAllText(Path.Combine(outDir, name + ".raw.json"), JsonSerializer.Serialize(new { game = "DS2S", param = name,
                        type = param.ParamType, row_size = param.DetectedSize,
                        rows = param.Rows.Select(r => new { id = r.ID, fields = r.Cells.ToDictionary(c => c.Def.InternalName, c => c.Value) }).ToList() }));
                }
                continue;
            }
            var rows = param.Rows.Select(r => new { id = r.ID, name = r.Name,
                fields = r.Cells.ToDictionary(c => c.Def.InternalName, c => c.Value) }).ToList();
            File.WriteAllText(Path.Combine(outDir, name + ".json"), JsonSerializer.Serialize(new { game = "DS2S", param = name,
                type = param.ParamType, source_sha256 = Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(path))).ToLowerInvariant(),
                rows }, new JsonSerializerOptions { WriteIndented = false }));
            ++written;
        }
        File.WriteAllText(Path.Combine(outDir, "_skipped.json"), JsonSerializer.Serialize(skipped, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"{written} DS2 params exported, {skipped.Count} without a matching paramdef -> {outDir}");
        return 0;
    }

    // Smithbox's XML defs leave DataVersion 0, so the careful check can fail on the version alone; the param type and
    // the exact row size already matched above.
    static bool Careful(PARAM param, PARAMDEF def)
    {
        try { return param.ApplyParamdefCarefully(def); } catch (InvalidDataException) { return false; }
    }

    static bool TryApply(PARAM param, PARAMDEF def)
    {
        try { param.ApplyParamdef(def); return true; } catch (Exception) { return false; }
    }
}
