using System.Text.Json;
using SoulsFormats;

// matbin-remap <plan.json>: rewrite materials of an allmaterial archive onto a vanilla Nightreign template material.
// ELDEN RING boss materials whose shader Nightreign does not ship (C[c4520]_Dragon, C[c2200]_Body, ...) render nothing;
// Nightreign recompiled every shader bundle (other permutation set, _cloth bundles reduced to a metaparam), so source
// shader bundles cannot be transplanted. The template keeps its own shader, parameters and sampler keys; only the
// sampler texture paths change (the plan's paths, template paths kept when they start with a "keep" prefix, others
// cleared) and the source path stays the original material's. Plan:
//   {"archive": in.dcx, "out": out.dcx, "keep": ["AAT"], "remaps": [{"name", "template", "samplers": {type: path}}]}
static class MatbinRemap
{
    public static int Run(byte[] vanillaArchive, string planPath)
    {
        using var doc = JsonDocument.Parse(File.ReadAllText(planPath));
        var plan = doc.RootElement;
        var raw = DCX.Decompress(File.ReadAllBytes(plan.GetProperty("archive").GetString()!), out DCX.Type type).ToArray();
        var bnd = BND4.Read(raw);
        var templates = BND4.Read(DCX.Decompress(vanillaArchive, out _).ToArray());
        string Stem(string name) => Path.GetFileNameWithoutExtension(name.Replace('\\', '/'));
        var entries = bnd.Files.GroupBy(f => Stem(f.Name).ToLowerInvariant()).ToDictionary(g => g.Key, g => g.First());  // stems repeat across folders
        var tmpl = templates.Files.GroupBy(f => Stem(f.Name).ToLowerInvariant()).ToDictionary(g => g.Key, g => g.First());
        var keep = plan.TryGetProperty("keep", out var k) ? k.EnumerateArray().Select(x => x.GetString()!).ToArray() : Array.Empty<string>();
        int done = 0;
        foreach (var r in plan.GetProperty("remaps").EnumerateArray())
        {
            var name = r.GetProperty("name").GetString()!;
            if (!entries.TryGetValue(name.ToLowerInvariant(), out var entry)) throw new Exception("no material " + name);
            var tname = r.GetProperty("template").GetString()!;
            if (!tmpl.TryGetValue(tname.ToLowerInvariant(), out var tfile)) throw new Exception("no template " + tname);
            var orig = MATBIN.Read(entry.Bytes.ToArray());
            var m = MATBIN.Read(tfile.Bytes.ToArray());
            m.SourcePath = orig.SourcePath;
            var paths = r.GetProperty("samplers").EnumerateObject().ToDictionary(p => p.Name, p => p.Value.GetString() ?? "");
            foreach (var s in m.Samplers)
            {
                if (paths.TryGetValue(s.Type, out var p)) s.Path = p;
                else if (!keep.Any(prefix => Path.GetFileName(s.Path.Replace('\\', '/')).StartsWith(prefix, StringComparison.OrdinalIgnoreCase))) s.Path = "";
            }
            var unknown = paths.Keys.Where(t => m.Samplers.All(s => s.Type != t)).ToList();
            if (unknown.Count > 0) throw new Exception($"{name}: template {tname} has no sampler {string.Join(", ", unknown)}");
            entry.Bytes = m.Write();
            done++;
        }
        File.WriteAllBytes(plan.GetProperty("out").GetString()!, DCX.Compress(bnd.Write(), type).ToArray());
        Console.WriteLine($"matbin-remap: {done} materials -> {plan.GetProperty("out").GetString()}");
        return 0;
    }
}
