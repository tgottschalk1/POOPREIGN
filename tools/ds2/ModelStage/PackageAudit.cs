using System.Text.Json;
using SoulsFormats;

static class PackageAudit
{
    public static void Run(string live, string staged, string model, string report)
    {
        if (!Path.GetFullPath(report).Contains(Path.DirectorySeparatorChar + "extracted" + Path.DirectorySeparatorChar,
                                               StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("Audit output must stay under extracted/");
        var rows = new List<object>();
        foreach (string kind in new[] { "chrbnd", "anibnd", "behbnd" })
        {
            string name = $"{model}.{kind}.dcx";
            BND4 Read(string dir) => BND4.Read(DCX.Decompress(File.ReadAllBytes(Path.Combine(dir, name))).ToArray());
            var before = Read(live); var after = Read(staged);
            int[] allowed = kind == "chrbnd" ? [200, 300, 500] : kind == "anibnd" ? [4000000] : [];
            if (!before.Files.Select(f => (f.ID, f.Name)).SequenceEqual(after.Files.Select(f => (f.ID, f.Name))))
                throw new InvalidDataException($"{name}: binder entries changed");
            var changed = before.Files.Zip(after.Files).Where(p => !p.First.Bytes.Span.SequenceEqual(p.Second.Bytes.Span))
                .Select(p => p.First.ID).ToArray();
            if (changed.Except(allowed).Any()) throw new InvalidDataException($"{name}: unexpected changed entries {string.Join(",", changed)}");
            rows.Add(new { name, entries = before.Files.Count, changed, preserved = before.Files.Count - changed.Length });
        }
        File.WriteAllText(report, JsonSerializer.Serialize(new { status = "PASS", binders = rows }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"{model}: binder payload preservation PASS");
    }
}
