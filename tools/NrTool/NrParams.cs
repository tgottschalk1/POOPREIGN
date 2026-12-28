// param-dump <param name> <row id> [field regex]   : rows of Nightreign's own regulation.bin (read-only)
// param-build <spec.json> <out regulation.bin>      : copy of the game's regulation.bin with rows added / changed per spec
//   spec: { "rows": [ { "param": "NpcParam", "id": 22500000, "copy_from": 46000000, "set": { "hp": 3500, ... } } ] }
// The game's own regulation.bin is only read; the output goes to the me3 package (mod/regulation.bin), which me3
// serves instead of the game's file. Field names: Smithbox's NR paramdefs (Assets/PARAM/NR/Defs).
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Security.Cryptography;
using SoulsFormats;

static class NrParams
{
    static readonly string Regulation = Environment.GetEnvironmentVariable("NR_REGULATION") ?? Path.Combine(Environment.GetEnvironmentVariable("NR_GAME_DIR")
        ?? @"C:\Program Files (x86)\Steam\steamapps\common\ELDEN RING NIGHTREIGN\Game", "regulation.bin");

    static (BND4 bnd, Dictionary<string, (BinderFile file, PARAM param)> parms) Load(IEnumerable<string> names, string? basePath = null)
    {
        var bnd = SFUtil.DecryptNightreignRegulation(basePath ?? Regulation);
        var defsDir = Path.Combine(Directory.GetCurrentDirectory(), "Assets", "PARAM", "NR", "Defs");
        var outp = new Dictionary<string, (BinderFile, PARAM)>();
        foreach (var name in names.Distinct())
        {
            var f = bnd.Files.First(x => Path.GetFileNameWithoutExtension(x.Name).Equals(name, StringComparison.OrdinalIgnoreCase));
            var p = PARAM.Read(f.Bytes.ToArray());
            var defPath = Path.Combine(defsDir, Path.GetFileNameWithoutExtension(f.Name) + ".xml");
            if (!File.Exists(defPath)) defPath = Path.Combine(defsDir, Path.GetFileNameWithoutExtension(f.Name).Split('_')[0] + ".xml");  // AtkParam_Npc -> AtkParam
            var def = PARAMDEF.XmlDeserialize(defPath);
            p.ApplyParamdef(def);
            outp[name] = (f, p);
        }
        return (bnd, outp);
    }

    public static int Find(string param, string fieldPattern, string valuePattern)
    {
        var (_, ps) = Load(new[] { param });
        var fields = new Regex(fieldPattern, RegexOptions.IgnoreCase);
        var values = new Regex(valuePattern, RegexOptions.IgnoreCase);
        int matches = 0;
        foreach (var row in ps[param].param.Rows)
        {
            var found = row.Cells.Where(cell => fields.IsMatch(cell.Def.InternalName)
                && values.IsMatch(Convert.ToString(cell.Value, System.Globalization.CultureInfo.InvariantCulture) ?? "")).ToList();
            if (found.Count == 0) continue;
            Console.WriteLine($"{param} row {row.ID}: " + string.Join(", ", found.Select(cell => $"{cell.Def.InternalName}={cell.Value}")));
            matches++;
        }
        Console.WriteLine($"{matches} matching rows");
        return 0;
    }

    // param-json <param name> <out.json>: every row (id, name, all fields) of Nightreign's own regulation.bin
    public static int Json(string param, string outPath)
    {
        var (_, ps) = Load(new[] { param });
        var p = ps[param].param;
        var rows = p.Rows.Select(r => new Dictionary<string, object?> {
            ["id"] = r.ID, ["name"] = r.Name,
            ["fields"] = r.Cells.ToDictionary(c => c.Def.InternalName, c => c.Value is byte[] b ? Convert.ToHexString(b) : c.Value) });
        File.WriteAllText(outPath, JsonSerializer.Serialize(new { param, type = p.ParamType, row_size = p.DetectedSize, rows }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"{param}: {p.Rows.Count} rows -> {outPath}");
        return 0;
    }

    // basePath: read an arbitrary regulation instead of the installed game's. Needed to inspect a candidate frozen
    // base (backups/sekiro_roster_base/regulation.bin) before it is accepted; everything else keeps the old default.
    public static int Dump(string param, int id, string? filter, string? basePath = null)
    {
        var (_, ps) = Load(new[] { param }, basePath);
        var p = ps[param].param;
        if (id == 0)  // list ids matching the filter regex
        {
            var rxIds = new Regex(filter ?? ".");
            var ids = p.Rows.Where(r => rxIds.IsMatch(r.ID.ToString())).Select(r => r.ID).ToList();
            Console.WriteLine(string.Join(" ", ids.Take(200)));
            // A silent cut reads as "those ids are absent" to a caller probing for presence (the freeze guard in
            // build_sekiro_regulation.py). Say so instead; the caller chunks its probes to stay under the cap.
            if (ids.Count > 200)
                Console.Error.WriteLine($"param-dump: {ids.Count} ids matched, truncated at 200 ({ids.Count - 200} not listed)");
            return 0;
        }
        var row = p.Rows.FirstOrDefault(r => r.ID == id);
        if (row == null) { Console.WriteLine($"{param}: no row {id} ({p.Rows.Count} rows)"); return 1; }
        var rx = filter != null ? new Regex(filter, RegexOptions.IgnoreCase) : null;
        Console.WriteLine($"{param} ({p.ParamType}) row {id} '{row.Name}'");
        foreach (var c in row.Cells)
            if (rx == null || rx.IsMatch(c.Def.InternalName)) Console.WriteLine($"  {c.Def.InternalName} = {c.Value}");
        return 0;
    }

    public static int Build(string specPath, string outPath, string? basePath = null, string? preservationReport = null)
    {
        using var doc = JsonDocument.Parse(File.ReadAllText(specPath));
        var rows = doc.RootElement.GetProperty("rows").EnumerateArray().ToList();
        var keys = new HashSet<(string, int)>();
        foreach (var r in rows)
            if (!keys.Add((r.GetProperty("param").GetString()!, r.GetProperty("id").GetInt32())))
                throw new InvalidDataException("Duplicate param row in specification");
        if (basePath != null && Path.GetFullPath(basePath).Equals(Path.GetFullPath(outPath), StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("Append output must differ from its preserved base regulation");
        var (bnd, ps) = Load(rows.Select(r => r.GetProperty("param").GetString()!), basePath);
        string Snapshot(PARAM.Row r) => JsonSerializer.Serialize(new { r.Name, values = r.Cells.Select(c => c.Value).ToArray() });
        var oldRows = basePath == null ? null : ps.ToDictionary(x => x.Key,
            x => x.Value.param.Rows.ToDictionary(r => r.ID, Snapshot));
        var oldFiles = basePath == null ? null : bnd.Files.ToDictionary(f => f.ID, f => f.Bytes.ToArray());
        // Append may modify an existing row only when the spec marks it "amend_existing" (explicit, reviewed
        // corrections such as disabling a receiver); only its listed fields change and every other row is verified.
        var amended = new HashSet<(string, int)>();
        foreach (var r in rows)
        {
            var (file, p) = ps[r.GetProperty("param").GetString()!];
            int id = r.GetProperty("id").GetInt32();
            var row = p.Rows.FirstOrDefault(x => x.ID == id);
            bool amend = r.TryGetProperty("amend_existing", out var am) && am.GetBoolean();
            if (amend && row == null) throw new InvalidDataException($"amend_existing row {p.ParamType} {id} does not exist");
            if (amend) amended.Add((r.GetProperty("param").GetString()!, id));
            if (basePath != null && row != null && !amend)
                throw new InvalidDataException($"Append may not replace any existing {p.ParamType} row {id}");
            if (row != null && !amend && (!r.TryGetProperty("allow_existing", out var allow) || !allow.GetBoolean()))
                throw new InvalidDataException($"Import would replace vanilla {p.ParamType} row {id}; allow_existing must be explicit");
            if (row == null)
            {
                int from = r.GetProperty("copy_from").GetInt32();
                var src = p.Rows.First(x => x.ID == from);
                row = new PARAM.Row(id, r.TryGetProperty("name", out var nm) ? nm.GetString() : src.Name, p.AppliedParamdef);
                for (int i = 0; i < src.Cells.Count; i++) row.Cells[i].Value = src.Cells[i].Value;
                p.Rows.Add(row);
            }
            if (r.TryGetProperty("set", out var set))
                foreach (var kv in set.EnumerateObject())
                {
                    var cell = row.Cells.FirstOrDefault(c => c.Def.InternalName == kv.Name) ?? throw new KeyNotFoundException($"{p.ParamType}: no field {kv.Name}");
                    cell.Value = Convert.ChangeType(kv.Value.ValueKind == JsonValueKind.Number ? kv.Value.GetDouble() : kv.Value.ValueKind == JsonValueKind.True ? 1 : kv.Value.ValueKind == JsonValueKind.False ? 0 : (object)kv.Value.GetString()!, cell.Value.GetType());
                }
        }
        foreach (var (file, p) in ps.Values)
        {
            p.Rows.Sort((a, b) => a.ID.CompareTo(b.ID));
            file.Bytes = p.Write();
        }
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(outPath))!);
        SFUtil.EncryptNightreignRegulation(outPath, bnd, DCX.Type.DCX_KRAK);
        // verify
        var check = SFUtil.DecryptNightreignRegulation(outPath);
        foreach (var (name, (_, expected)) in ps)
        {
            var f = check.Files.First(x => Path.GetFileNameWithoutExtension(x.Name).Equals(name, StringComparison.OrdinalIgnoreCase));
            var actual = PARAM.Read(f.Bytes.ToArray());
            actual.ApplyParamdef(expected.AppliedParamdef);
            if (oldRows != null)
                foreach (var (oldId, snapshot) in oldRows[name])
                    if (!amended.Contains((name, oldId)) && Snapshot(actual.Rows.Single(r => r.ID == oldId)) != snapshot)
                        throw new InvalidDataException($"Existing row changed during append: {name} {oldId}");
            foreach (var r in rows.Where(r => r.GetProperty("param").GetString() == name))
            {
                int id = r.GetProperty("id").GetInt32();
                var wanted = expected.Rows.Single(x => x.ID == id);
                var found = actual.Rows.Single(x => x.ID == id);
                // PARAM serialization normalizes reserved bitfields in donor rows.
                // Verify every field specified by the import, rather than opaque padding.
                if (r.TryGetProperty("set", out var fields))
                    foreach (var field in fields.EnumerateObject())
                        if (!Equals(wanted.Cells.Single(c => c.Def.InternalName == field.Name).Value,
                                    found.Cells.Single(c => c.Def.InternalName == field.Name).Value))
                            throw new InvalidDataException($"Round-trip mismatch: {name} {id} {field.Name}");
            }
        }
        if (oldFiles != null)
        {
            var changed = ps.Values.Select(v => v.file.ID).ToHashSet();
            if (check.Files.Count != oldFiles.Count) throw new InvalidDataException("Existing binder entry count changed");
            foreach (var f in check.Files.Where(f => !changed.Contains(f.ID)))
                if (!f.Bytes.Span.SequenceEqual(oldFiles[f.ID])) throw new InvalidDataException($"Untouched parameter entry changed: {f.Name}");
            File.WriteAllText(preservationReport!, JsonSerializer.Serialize(new {
                status = "EXISTING_ROWS_AND_UNTOUCHED_ENTRIES_VERIFIED", added_rows = rows.Count - amended.Count,
                amended_rows = amended.Select(a => $"{a.Item1} {a.Item2}").ToArray(),
                preserved_rows = oldRows!.Sum(x => x.Value.Count), untouched_entries = oldFiles.Count - changed.Count,
                base_sha256 = Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(basePath!))).ToLowerInvariant(),
                output_sha256 = Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(outPath))).ToLowerInvariant()
            }, new JsonSerializerOptions { WriteIndented = true }));
        }
        Console.WriteLine($"wrote {outPath}: {rows.Count} rows verified field-by-field; re-read {check.Files.Count} params");
        return 0;
    }

    public static int Check(string specPath)
    {
        using var doc = JsonDocument.Parse(File.ReadAllText(specPath));
        var rows = doc.RootElement.GetProperty("rows").EnumerateArray().ToList();
        var (_, ps) = Load(rows.Select(r => r.GetProperty("param").GetString()!));
        var collisions = new List<object>();
        foreach (var r in rows)
        {
            string name = r.GetProperty("param").GetString()!;
            int id = r.GetProperty("id").GetInt32();
            if (r.TryGetProperty("amend_existing", out var amend) && amend.GetBoolean()) continue;  // verified by append
            if (ps[name].param.Rows.Any(row => row.ID == id) &&
                (!r.TryGetProperty("allow_existing", out var allow) || !allow.GetBoolean()))
                collisions.Add(new { param = name, id });
        }
        Console.WriteLine(JsonSerializer.Serialize(new { collisions }));
        return collisions.Count == 0 ? 0 : 1;
    }
}
