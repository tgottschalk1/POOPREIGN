using System.Text.Json;
using System.Text.RegularExpressions;
using SoulsFormats;

// Append self-contained native clips to an existing animation bank. Preserve
// every original entry, including compendia and division metadata, verbatim.
static class NrAppendAnims
{
    public static int Run(string input, string clipsDir, string output, string report)
    {
        if (Path.GetFullPath(input) == Path.GetFullPath(output))
            throw new InvalidDataException("Animation staging must not overwrite its input");
        var binder = BND4.Read(DCX.Decompress(File.ReadAllBytes(input), out DCX.Type compression).ToArray());
        var before = binder.Files.Select(f => (f.ID, f.Name, f.Flags, bytes: f.Bytes.ToArray())).ToList();
        var template = binder.Files.First(f => f.ID >= 1000000000);
        string folder = template.Name[..(template.Name.LastIndexOf('\\') + 1)];
        var added = new List<int>();
        foreach (var path in Directory.GetFiles(clipsDir, "a*.hkx").OrderBy(p => p))
        {
            var match = Regex.Match(Path.GetFileName(path), @"^a(\d{3})_(\d{6})\.hkx$");
            if (!match.Success) throw new InvalidDataException($"Invalid clip filename {Path.GetFileName(path)}");
            int id = 1000000000 + int.Parse(match.Groups[1].Value) * 1000000 + int.Parse(match.Groups[2].Value);
            string name = folder + Path.GetFileName(path);
            if (binder.Files.Any(f => f.ID == id || f.Name == name)) throw new InvalidDataException($"Animation collision {id}");
            // Also validates native self-contained HKX, rejecting compendium references.
            NrHavok.Serializer().Read(new MemoryStream(File.ReadAllBytes(path)));
            binder.Files.Add(new BinderFile(template.Flags, id, name, File.ReadAllBytes(path)));
            added.Add(id);
        }
        if (added.Count == 0) throw new InvalidDataException("No clips supplied");
        binder.Files.Sort((a, b) => a.ID.CompareTo(b.ID));
        var bytes = DCX.Compress(binder.Write(), compression).ToArray();
        var check = BND4.Read(DCX.Decompress(bytes).ToArray());
        foreach (var old in before)
        {
            var actual = check.Files.Single(f => f.ID == old.ID);
            if (actual.Name != old.Name || actual.Flags != old.Flags || !actual.Bytes.Span.SequenceEqual(old.bytes))
                throw new InvalidDataException($"Existing animation bank entry changed: {old.ID}");
        }
        if (check.Files.Count != before.Count + added.Count) throw new InvalidDataException("Animation bank count mismatch");
        File.WriteAllBytes(output, bytes);
        File.WriteAllText(report, JsonSerializer.Serialize(new { status = "STAGED_NOT_INSTALLED", added,
            preserved_entries = before.Count, load_rules = "Unmodified; destination bank must already be registered by native main binder" }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Appended {added.Count} clips; preserved {before.Count} original entries");
        return 0;
    }
}
