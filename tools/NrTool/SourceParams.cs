// Read-only schema-aware source parameter export. No source or native game writes.
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.RegularExpressions;
using SoulsFormats;

static class SourceParams
{
    public static int Export(string binderPath, string game, string name, string rowPattern, string output,
                             string? fieldPattern = null, string? valuePattern = null)
    {
        // SDT: Sekiro (reviewed). BB: Bloodborne gameparam.parambnd.dcx. DS3: the Bloodborne import's test fixture.
        // Every param must still match its Smithbox paramdef (ApplyParamdefCarefully) or the export stops.
        if (game is not ("SDT" or "BB" or "DS3")) throw new ArgumentException("Supported schemas: SDT, BB, DS3");
        var raw = File.ReadAllBytes(binderPath);
        if (DCX.Is(raw)) raw = DCX.Decompress(raw, out _).ToArray();
        IBinder bnd = System.Text.Encoding.ASCII.GetString(raw, 0, 4) == "BND4" ? BND4.Read(raw) : BND3.Read(raw);
        var file = bnd.Files.Single(f => Path.GetFileNameWithoutExtension(f.Name) == name);
        var param = PARAM.Read(file.Bytes);
        // Paramdef file names do not always match the param name (Bullet -> BulletParam, SpEffectParam -> SpEffect).
        var defs = Path.Combine(Directory.GetCurrentDirectory(), "Assets", "PARAM", game, "Defs");
        var schemas = new[] { name.StartsWith("AtkParam_", StringComparison.Ordinal) ? "AtkParam" : name, name + "Param",
                              name.EndsWith("Param") ? name[..^5] : name };
        var defPath = schemas.Select(n => Path.Combine(defs, n + ".xml")).FirstOrDefault(File.Exists)
            ?? throw new FileNotFoundException($"No paramdef for {name} in {defs}");
        var def = PARAMDEF.XmlDeserialize(defPath);
        // Smithbox's DS3 / BB XML defs leave DataVersion 0, so the careful check fails on the version alone: for those
        // schemas require the same param type and the exact row size instead (as bb-identify does). SDT stays careful.
        bool applied = param.ApplyParamdefCarefully(def);
        if (!applied && game != "SDT" && def.ParamType == param.ParamType && def.GetRowSize() == param.DetectedSize) {
            param.ApplyParamdef(def);
            applied = true;
        }
        if (!applied) throw new InvalidDataException($"Source {name} does not match {defPath} ({def.ParamType} {def.GetRowSize()} bytes vs " +
                                                     $"{param.ParamType} {param.DetectedSize} bytes)");
        var regex = new Regex(rowPattern, RegexOptions.CultureInvariant, TimeSpan.FromSeconds(2));
        var fieldRegex = fieldPattern == null ? null : new Regex(fieldPattern, RegexOptions.CultureInvariant, TimeSpan.FromSeconds(2));
        var valueRegex = valuePattern == null ? null : new Regex(valuePattern, RegexOptions.CultureInvariant, TimeSpan.FromSeconds(2));
        var rows = param.Rows.Where(r => regex.IsMatch(r.ID.ToString(System.Globalization.CultureInfo.InvariantCulture)))
            .Where(r => fieldRegex == null || r.Cells.Any(c => fieldRegex.IsMatch(c.Def.InternalName) &&
                valueRegex!.IsMatch(Convert.ToString(c.Value, System.Globalization.CultureInfo.InvariantCulture) ?? "")))
            .Select(r => new { id = r.ID, name = r.Name,
                fields = r.Cells.ToDictionary(c => c.Def.InternalName, c => c.Value) }).ToList();
        if (rows.Count == 0) throw new InvalidDataException($"No {name} rows match {rowPattern}");
        Directory.CreateDirectory(Path.GetDirectoryName(output)!);
        File.WriteAllText(output, JsonSerializer.Serialize(new { game, param = name, type = param.ParamType,
            source_sha256 = Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(binderPath))).ToLowerInvariant(),
            entry_sha256 = Convert.ToHexString(SHA256.HashData(file.Bytes.Span)).ToLowerInvariant(), rows },
            new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Exported {rows.Count} actual source {name} rows using {game} schema to {output}");
        return 0;
    }
}
