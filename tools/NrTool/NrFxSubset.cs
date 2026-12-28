// Copy reviewed native effects verbatim into a character-scoped loading bundle.
using System.Text.Json;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using SoulsFormats;

static class NrFxSubset
{
    public static int Run(string template, string source, string config, string output, string report)
    {
        using var cfg = JsonDocument.Parse(File.ReadAllText(config));
        var effects = cfg.RootElement.GetProperty("effects").EnumerateArray().Select(x => x.GetInt32()).ToArray();
        if (effects.Length == 0 || effects.Any(x => x <= 0) || effects.Distinct().Count() != effects.Length)
            throw new InvalidDataException("Native effect IDs must be positive and distinct");
        var dst = BND4.Read(DCX.Decompress(File.ReadAllBytes(template), out DCX.Type type).ToArray());
        var src = BND4.Read(DCX.Decompress(File.ReadAllBytes(source), out _).ToArray());
        var effectFlags = dst.Files.First(x => x.Name.EndsWith(".fxr", StringComparison.OrdinalIgnoreCase)).Flags;
        var resourceFlags = dst.Files.First(x => x.Name.EndsWith(".ffxreslist", StringComparison.OrdinalIgnoreCase)).Flags;
        var dependencyFlags = new[] { ".tpf", ".flver" }.ToDictionary(
            suffix => suffix, suffix => dst.Files.FirstOrDefault(x => x.Name.EndsWith(suffix, StringComparison.OrdinalIgnoreCase))?.Flags);
        dst.Files.Clear();
        var evidence = new List<object>();
        var dependencies = new SortedSet<string>(StringComparer.OrdinalIgnoreCase);
        for (int i = 0; i < effects.Length; ++i)
        {
            foreach (var suffix in new[] { ".fxr", ".ffxreslist" })
            {
                string name = $"f{effects[i]:D9}{suffix}";
                var matches = src.Files.Where(x => Path.GetFileName(x.Name).Equals(name, StringComparison.OrdinalIgnoreCase)).ToArray();
                if (matches.Length != 1) throw new InvalidDataException($"Native effect dependency {name}: expected one source file");
                var original = matches[0];
                dst.Files.Add(new BinderFile(suffix == ".fxr" ? effectFlags : resourceFlags,
                    i + (suffix == ".fxr" ? 0 : 400000), original.Name, original.Bytes.ToArray()));
                evidence.Add(new { name, bytes = original.Bytes.Length, sha256 = Convert.ToHexString(SHA256.HashData(original.Bytes.Span)) });
                if (suffix == ".ffxreslist")
                {
                    var listBytes = original.Bytes.ToArray();
                    if (listBytes.Any(value => value > 127 || value == 0))
                        throw new InvalidDataException($"Unsupported native resource-list encoding: {name}");
                    foreach (string resource in Encoding.ASCII.GetString(listBytes).Split(['\r', '\n'], StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
                    {
                        if (!Regex.IsMatch(resource, @"^[A-Za-z0-9_]+\.(tif|tpf|flver)$", RegexOptions.IgnoreCase))
                            throw new InvalidDataException($"Unreviewed native effect resource: {resource}");
                        dependencies.Add(resource.EndsWith(".tif", StringComparison.OrdinalIgnoreCase)
                            ? Path.ChangeExtension(resource, ".tpf") : resource);
                    }
                }
            }
        }
        var dependencyEvidence = new List<object>();
        int textureIndex = 0, modelIndex = 0;
        foreach (string name in dependencies)
        {
            var matches = src.Files.Where(x => Path.GetFileName(x.Name).Equals(name, StringComparison.OrdinalIgnoreCase)).ToArray();
            if (matches.Length == 0)
            {   // not in the character binder: a common-bank resource (resident with sfxbnd_commoneffects), shared by reference
                dependencyEvidence.Add(new { name, resident = true });
                continue;
            }
            if (matches.Length != 1) throw new InvalidDataException($"Native effect resource {name}: expected one source file");
            var original = matches[0];
            string extension = Path.GetExtension(name).ToLowerInvariant();
            var flags = dependencyFlags[extension] ?? throw new InvalidDataException($"Native template lacks {extension} resource flags");
            int id = extension == ".tpf" ? 100000 + textureIndex++ : 200000 + modelIndex++;
            dst.Files.Add(new BinderFile(flags, id, original.Name, original.Bytes.ToArray()));
            var item = new { name, bytes = original.Bytes.Length, sha256 = Convert.ToHexString(SHA256.HashData(original.Bytes.Span)) };
            evidence.Add(item); dependencyEvidence.Add(item);
        }
        dst.Files.Sort((left, right) => left.ID.CompareTo(right.ID));
        var bytes = DCX.Compress(dst.Write(), type).ToArray();
        var check = BND4.Read(DCX.Decompress(bytes, out _).ToArray());
        if (check.Files.Count != dst.Files.Count || check.Files.Where((x, i) => x.ID != dst.Files[i].ID || x.Name != dst.Files[i].Name || x.Flags != dst.Files[i].Flags || !x.Bytes.Span.SequenceEqual(dst.Files[i].Bytes.Span)).Any())
            throw new InvalidDataException("Native VFX bundle readback failed");
        Directory.CreateDirectory(Path.GetDirectoryName(output)!);
        File.WriteAllBytes(output, bytes);
        File.WriteAllText(report, JsonSerializer.Serialize(new { effects, files = evidence, resource_dependencies = dependencyEvidence,
            limitations = "Bit-exact native effects and listed resources; nested effect references and attachment/lifecycle still require runtime verification." },
            new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Native character VFX bundle: {effects.Length} effects, {check.Files.Count} verified files");
        return 0;
    }
}
