using SoulsFormats;
using System.Text.Json;
using System.Security.Cryptography;

// Offline only:
// dotnet run --project tools/convert/BullMaterial -c Release -- <source chrbnd>
//   <source mtdbnd> <extracted/output> [current native chrbnd]
// With the fourth argument, stage only the two straw cutout materials and write
// a manifest accepted by sekiro_owner_effects.py --install (coordinator only).
static byte[] Raw(string path) {
    var bytes = File.ReadAllBytes(path);
    return DCX.Is(bytes) ? DCX.Decompress(bytes, out _).ToArray() : bytes;
}
static FLVER2 Model(string path) => FLVER2.Read(BND4.Read(Raw(path)).Files.Single(f => f.Name.EndsWith(".flver")).Bytes.ToArray());
if (args.Length is not (3 or 4)) throw new ArgumentException("Expected source chrbnd, mtdbnd, output, optional native chrbnd");
args = args.Select(Path.GetFullPath).ToArray();
var root = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../../../.."));
if (!args[2].StartsWith(Path.Combine(root, "extracted") + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
    throw new ArgumentException("Output must stay inside extracted/");
Directory.SetCurrentDirectory(Path.Combine(root, "tools/smithbox"));
var source = Model(args[0]);
var materials = BND4.Read(Raw(args[1]));
var output = args[2];
Directory.CreateDirectory(output);
var report = source.Materials.Select((m, i) => {
    var mtd = MTD.Read(materials.Files.First(f => Path.GetFileName(f.Name) == Path.GetFileName(m.MTD)).Bytes.ToArray());
    return new { index = i, m.Name, m.MTD, textures = mtd.Textures.Select(t => new { t.Type, t.Path }),
        parameters = mtd.Params.Select(p => new { p.Name, p.Value }),
        meshes = source.Meshes.Where(me => me.MaterialIndex == i).Select(me => new {
            positions = me.Vertices.Select(v => new[] {v.Position.X,v.Position.Y,v.Position.Z}),
            uvs = me.Vertices.Select(v => v.UVs.Select(uv => new[] {uv.X,uv.Y})),
            colors = me.Vertices.Select(v => v.Colors.Select(c => new[] {c.R,c.G,c.B,c.A})),
            indices = me.FaceSets[0].Triangulate(me.Vertices.Count < ushort.MaxValue) }) };
});
File.WriteAllText(Path.Combine(output, "source_materials.json"), JsonSerializer.Serialize(report, new JsonSerializerOptions {WriteIndented = true}));
Console.WriteLine("Source materials exported to " + output);
if (args.Length == 4) {
    // Incremental material repair: preserve the currently installed geometry, physics,
    // dummies and every other binder entry. Never install from this tool.
    var originalBytes = File.ReadAllBytes(args[3]);
    var binder = BND4.Read(Raw(args[3]));
    var entry = binder.Files.Single(f => f.Name.EndsWith(".flver"));
    var native = FLVER2.Read(entry.Bytes.ToArray());
    var baseline = native.Write().ToArray();
    var originalMtd = new Dictionary<int, string>();
    var changes = new List<object>();
    foreach (int index in new[] { 3, 4 }) {
        string expected = index == 3 ? "c1370_torch.mtd" : "c1370_torch_nofire.mtd";
        if (Path.GetFileName(source.Materials[index].MTD) != expected ||
            native.Materials[index].Name != source.Materials[index].Name)
            throw new InvalidDataException("Unexpected Bull material order");
        var mtd = MTD.Read(materials.Files.First(f => Path.GetFileName(f.Name) == expected).Bytes.ToArray());
        if (((int[])mtd.Params.Single(p => p.Name == "g_AlphaRef").Value)[0] != 128)
            throw new InvalidDataException("Expected source cutout threshold 128");
        var mat = native.Materials[index];
        if (mat.Textures.Single(t => t.ParamName.EndsWith("AlbedoMap_0")).Path != "c1370_torch_a.tif")
            throw new InvalidDataException("Expected original straw alpha texture");
        changes.Add(new {index, source_mtd = expected, before = mat.MTD, after = "C[AMSN]_e.mtd"});
        originalMtd[index] = mat.MTD;
        mat.MTD = "C[AMSN]_e.mtd";
    }
    entry.Bytes = native.Write();
    var check = FLVER2.Read(entry.Bytes.ToArray());
    if (check.Nodes.Count != native.Nodes.Count || check.Meshes.Count != native.Meshes.Count ||
        check.Dummies.Count != native.Dummies.Count || new[] {3,4}.Any(i => check.Materials[i].MTD != "C[AMSN]_e.mtd"))
        throw new InvalidDataException("Material readback failed");
    foreach (var (index, mtd) in originalMtd) check.Materials[index].MTD = mtd;
    if (!check.Write().AsSpan().SequenceEqual(baseline))
        throw new InvalidDataException("FLVER changed beyond the two material shader names");
    string staged = Path.Combine(output, "c1370.chrbnd.dcx");
    File.WriteAllBytes(staged, DCX.Compress(binder.Write(), DCX.Type.DCX_KRAK).ToArray());
    var reloaded = BND4.Read(Raw(staged));
    foreach (var other in binder.Files.Where(f => f.ID != entry.ID))
        if (!other.Bytes.Span.SequenceEqual(reloaded.Files.Single(f => f.ID == other.ID).Bytes.Span))
            throw new InvalidDataException("Unrelated binder entry changed");
    string Hash(byte[] b) => Convert.ToHexStringLower(SHA256.HashData(b));
    File.WriteAllText(Path.Combine(output, "manifest.json"), JsonSerializer.Serialize(new {
        comment = "Bull straw/horn alpha cutout only; no install performed. Native alpha threshold 50 approximates source 128.",
        changes, files = new[] {new {source = staged, target = args[3], sha256 = Hash(File.ReadAllBytes(staged)), before = Hash(originalBytes)}}
    }, new JsonSerializerOptions {WriteIndented = true}));
    Console.WriteLine("Staged Bull straw/horn alpha cutout: " + staged);
}
