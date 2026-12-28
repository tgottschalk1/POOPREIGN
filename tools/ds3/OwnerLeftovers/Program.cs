// Incremental asset edits only. Outputs must stay in extracted/.
using System.Numerics;
using System.Text.Json;
using SoulsFormats;

static class Program
{
    static int Main(string[] args)
    {
        try { Run(args); return 0; }
        catch (Exception ex) { Console.Error.WriteLine(ex); return 1; }
    }

    static void Run(string[] args)
    {
        if (args[0] == "reflect") {
            foreach (var t in typeof(FLVER2).Assembly.GetTypes().Where(t => t.FullName!.Contains("HKXPWV")))
                Console.WriteLine(t.FullName + ": " + string.Join(", ", t.GetProperties().Select(p => p.Name + " " + p.PropertyType)));
            return;
        }
        if (args[0] == "pwv") {
            string source = Path.GetFullPath(args[1]);
            Directory.SetCurrentDirectory(Path.Combine(Environment.CurrentDirectory, "tools/smithbox"));
            var b = BND4.Read(source);
            var p = HKXPWV.Read(b.Files.Single(f => f.ID == 500).Bytes.ToArray());
            Console.WriteLine(JsonSerializer.Serialize(p.RagdollBoneEntries, new JsonSerializerOptions { WriteIndented = true, IncludeFields = true }));
            return;
        }
        string root = Environment.CurrentDirectory;
        string output = Path.GetFullPath(args[3]);
        if (!output.StartsWith(Path.Combine(root, "extracted") + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException("Output must stay inside extracted/");
        string input = Path.GetFullPath(args[1]), config = Path.GetFullPath(args[2]), report = Path.GetFullPath(args[4]);
        if (!report.StartsWith(Path.Combine(root, "extracted") + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException("Report must stay inside extracted/");
        Directory.SetCurrentDirectory(Path.Combine(root, "tools/smithbox"));
        var binder = BND4.Read(input);
        if (args[0] == "preserve-deaths") {
            using var cfg = JsonDocument.Parse(File.ReadAllText(config));
            var oldBinder = BND4.Read(cfg.RootElement.GetProperty("base").GetString()!);
            var oldTae = TAE.Read(oldBinder.Files.Single(f => f.ID == 5000000).Bytes.ToArray());
            var taeEntry = binder.Files.Single(f => f.ID == 5000000);
            var tae = TAE.Read(taeEntry.Bytes.ToArray());
            var preserved = new List<long>();
            bool IsFade(TAE.Event e) => e.Type == 193 ||
                (e.Type == 96 && BitConverter.ToInt32(e.GetParameterBytes(false), 0) == 203);
            int nativeMist = 0, opacity = 0;
            foreach (var id in cfg.RootElement.GetProperty("ids").EnumerateArray().Select(x => x.GetInt64())) {
                var original = oldTae.Animations.Single(a => a.ID == id);
                var target = tae.Animations.Single(a => a.ID == id);
                target.Events.RemoveAll(IsFade);
                target.EventGroups.RemoveAll(g => !target.Events.Any(e => e.Group == g));
                foreach (var e in original.Events.Where(IsFade)) {
                    target.Events.Add(e);
                    if (e.Group != null && !target.EventGroups.Contains(e.Group)) target.EventGroups.Add(e.Group);
                    if (e.Type == 193) opacity++; else nativeMist++;
                }
                preserved.Add(id);
            }
            taeEntry.Bytes = tae.Write();
            binder.Write(output);
            var backTae = TAE.Read(BND4.Read(output).Files.Single(f => f.ID == 5000000).Bytes.ToArray());
            foreach (var id in preserved) {
                var a = oldTae.Animations.Single(a => a.ID == id).Events.Where(IsFade).ToList();
                var b = backTae.Animations.Single(a => a.ID == id).Events.Where(IsFade).ToList();
                if (a.Count != b.Count || a.Zip(b).Any(p => p.First.Type != p.Second.Type ||
                    p.First.StartTime != p.Second.StartTime || p.First.EndTime != p.Second.EndTime ||
                    !p.First.GetParameterBytes(false).SequenceEqual(p.Second.GetParameterBytes(false))))
                    throw new InvalidDataException("Death events changed on readback");
            }
            File.WriteAllText(report, JsonSerializer.Serialize(new { preserved_deaths = preserved, nativeMist, opacity }));
            return;
        }
        var entry = binder.Files.Single(f => f.ID == 200);
        var model = FLVER2.Read(entry.Bytes.ToArray());
        var changes = new List<object>();
        if (args[0] == "cloth") {
            var map = JsonSerializer.Deserialize<Dictionary<string, string>>(File.ReadAllText(config))!;
            var indices = map.ToDictionary(p => model.Nodes.FindIndex(n => n.Name == p.Key), p => model.Nodes.FindIndex(n => n.Name == p.Value));
            if (indices.Any(p => p.Key < 0 || p.Value < 0)) throw new InvalidDataException("Missing cloth bone");
            for (int m = 0; m < model.Meshes.Count; m++) {
                var mesh = model.Meshes[m];
                if (mesh.BoneIndices.Count != 0) throw new InvalidDataException("Expected global skin indices");
                int count = 0;
                foreach (var v in mesh.Vertices)
                    for (int k = 0; k < 4; k++)
                        if (v.BoneWeights[k] > 0 && indices.TryGetValue(v.BoneIndices[k], out var to)) {
                            v.BoneIndices[k] = to; count++;
                        }
                if (count > 0) changes.Add(new { mesh = m, material = model.Materials[mesh.MaterialIndex].Name, influences = count });
            }
        } else if (args[0] == "anchor") {
            using var doc = JsonDocument.Parse(File.ReadAllText(config));
            short id = doc.RootElement.GetProperty("id").GetInt16();
            string name = doc.RootElement.GetProperty("parent").GetString()!;
            short node = checked((short)model.Nodes.FindIndex(n => n.Name == name));
            if (node < 0 || model.Nodes[node].ParentIndex >= 0) throw new InvalidDataException("Anchor parent must be a static model root");
            model.Dummies.RemoveAll(d => d.ReferenceID == id);
            model.Dummies.Add(new FLVER.Dummy { ReferenceID = id, ParentBoneIndex = node, AttachBoneIndex = -1,
                Position = Vector3.Zero, Forward = -Vector3.UnitZ, Upward = Vector3.UnitY });
            changes.Add(new { dummy = id, parent = name });
        } else throw new ArgumentException("cloth | anchor | reflect");
        var bytes = model.Write();
        var check = FLVER2.Read(bytes);
        if (check.Meshes.Count != model.Meshes.Count || check.Nodes.Count != model.Nodes.Count ||
            check.Dummies.Count != model.Dummies.Count) throw new InvalidDataException("Structure changed on readback");
        for (int m = 0; m < model.Meshes.Count; m++) {
            var a = model.Meshes[m]; var b = check.Meshes[m];
            if (a.Vertices.Count != b.Vertices.Count) throw new InvalidDataException("Vertex count changed");
            for (int v = 0; v < a.Vertices.Count; v++)
                for (int k = 0; k < 4; k++)
                    if (a.Vertices[v].BoneIndices[k] != b.Vertices[v].BoneIndices[k] || a.Vertices[v].Position != b.Vertices[v].Position)
                        throw new InvalidDataException("Skin or position changed on readback");
        }
        entry.Bytes = bytes;
        binder.Write(output);
        var back = BND4.Read(output);
        foreach (var file in binder.Files.Where(f => f.ID != 200))
            if (!file.Bytes.Span.SequenceEqual(back.Files.Single(f => f.ID == file.ID).Bytes.Span))
                throw new InvalidDataException("Unrelated binder payload changed");
        File.WriteAllText(report, JsonSerializer.Serialize(new { status = "STAGED_GAMEPLAY_PENDING", changes }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Staged {changes.Count} changes: {output}");
    }
}
