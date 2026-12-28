using System.Text.Json;
using SoulsFormats;

if (args.Length == 5 && args[0] == "--verify")
{
    PackageAudit.Run(args[1], args[2], args[3], args[4]);
    return;
}

// Staging only: the caller copies a live binder into extracted/ first.
if (args.Length != 3) throw new ArgumentException("ModelStage <staged chrbnd> <augmented skeleton.json> <report.json>");
string target = Path.GetFullPath(args[0]);
if (!target.Contains(Path.DirectorySeparatorChar + "extracted" + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
    throw new InvalidOperationException("ModelStage only writes under extracted/");
var binder = BND4.Read(DCX.Decompress(File.ReadAllBytes(target), out DCX.Type compression).ToArray());
var retained = binder.Files.Where(f => f.ID != 200 && f.ID != 300 && f.ID != 500)
    .ToDictionary(f => f.ID, f => f.Bytes.ToArray());
var file = binder.Files.Single(f => f.ID == 200);
var original = FLVER2.Read(file.Bytes.ToArray());
var model = FLVER2.Read(file.Bytes.ToArray());
var result = ModelRig.Apply(model, args[1], null);
if (result.Wide) throw new InvalidDataException("DS2 model exceeds the native 8-bit bone index budget");
using var skeleton = JsonDocument.Parse(File.ReadAllText(args[1]));
int count = skeleton.RootElement.GetProperty("bones").GetArrayLength();
var uncovered = model.Meshes.SelectMany(m => m.Vertices).SelectMany(v => Enumerable.Range(0, 4)
    .Where(k => v.BoneWeights[k] > 0 && v.BoneIndices[k] >= count).Select(k => model.Nodes[v.BoneIndices[k]].Name)).Distinct().ToArray();
if (uncovered.Length > 0) throw new InvalidDataException("Weighted nodes outside animation rig: " + string.Join(", ", uncovered));
var bytes = model.Write();
ModelRig.CheckReadback(original, model, FLVER2.Read(bytes), result.Synthetic.Count);
file.Bytes = bytes;
var physics = PhysicsStage.AppendHelpers(binder, skeleton.RootElement.GetProperty("bones"));
var output = DCX.Compress(binder.Write(), compression).ToArray();
var checkBinder = BND4.Read(DCX.Decompress(output).ToArray());
if (checkBinder.Files.Count != binder.Files.Count || retained.Any(kv =>
    !checkBinder.Files.Single(f => f.ID == kv.Key).Bytes.Span.SequenceEqual(kv.Value)))
    throw new InvalidDataException("Character binder lost unchanged payloads");
File.WriteAllBytes(target, output);
File.WriteAllText(args[2], JsonSerializer.Serialize(new { status = "STAGED_PENDING_GAMEPLAY", animation_bones = count,
    uncovered, result.Wide, vertices = model.Meshes.Sum(m => m.Vertices.Count), dummies = model.Dummies.Count, physics,
    unchanged_payload_ids = retained.Keys },
    new JsonSerializerOptions { WriteIndented = true }));
Console.WriteLine($"DS2 staged model: {count} animation bones; all weighted nodes covered; {model.Dummies.Count} dummies retained");
