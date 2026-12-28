// Transfer the rigid MOD3 vertices onto a one-node native S[A] layout.
using System.Numerics;
using System.Text.Json;
using SoulsFormats;

try {
    var (work, template, native, existing, output) = (args[0], args[1], args[2], args[3], args[4]);
    Directory.SetCurrentDirectory(work);
    if (Path.GetFullPath(existing) == Path.GetFullPath(output)) throw new InvalidDataException("stage separately");
    using var source = JsonDocument.Parse(File.ReadAllText("mesh.json"));
    var data = source.RootElement;
    var name = data.GetProperty("name").GetString()!;
    var model = FLVER2.Read(template);
    var mesh = model.Meshes.Single();
    var sample = mesh.Vertices[0];
    model.Nodes.Single().Name = name;
    var tex = model.Materials.Single().Textures.Single(t => t.ParamName.Contains("AlbedoMap"));
    tex.Path = name + "_a.tif";
    mesh.Vertices.Clear();
    var lo = new Vector3(float.MaxValue);
    var hi = new Vector3(float.MinValue);
    foreach (var row in data.GetProperty("vertices").EnumerateArray()) {
        var v = row.Deserialize<float[]>()!;
        var vertex = new FLVER.Vertex {
            Position = new(v[0],v[1],v[2]), Normal = Vector3.Normalize(new(v[3],v[4],v[5])), NormalW = sample.NormalW
        };
        vertex.Tangents.Add(new(v[6],v[7],v[8],v[9]));
        foreach (var _ in sample.Colors) vertex.Colors.Add(new FLVER.VertexColor(1f,1f,1f,1f));
        foreach (var _ in sample.UVs) vertex.UVs.Add(new(v[10],v[11],0));
        for (int i = 0; i < 4; ++i) {
            vertex.BoneWeights[i] = sample.BoneWeights[i];
            vertex.BoneIndices[i] = sample.BoneIndices[i];
        }
        mesh.Vertices.Add(vertex);
        lo = Vector3.Min(lo,vertex.Position);
        hi = Vector3.Max(hi,vertex.Position);
    }
    model.Header.BoundingBoxMin = model.Nodes[0].BoundingBoxMin = lo;
    model.Header.BoundingBoxMax = model.Nodes[0].BoundingBoxMax = hi;
    mesh.BoundingBox = new FLVER2.Mesh.BoundingBoxes { Min=(hi-lo)*.5f, Max=Vector3.Zero, Unk=(hi+lo)*.5f };
    var indices = data.GetProperty("indices").Deserialize<List<int>>()!;
    mesh.FaceSets.Clear();
    mesh.FaceSets.Add(new FLVER2.FaceSet(0,false,true,0,indices));
    File.WriteAllBytes("scale.flver", model.Write());
    var check = FLVER2.Read("scale.flver").Meshes.Single();
    if (check.Vertices.Count != 91 || !check.FaceSets.Single().Indices.SequenceEqual(indices) || indices.Count != 456)
        throw new InvalidDataException("scale geometry mismatch");
    var tpf = new TPF { Platform=TPF.TPFPlatform.PC, Encoding=1, Flag2=3 };
    tpf.Textures.Add(new TPF.Texture(name+"_a",102,0,File.ReadAllBytes("scale.dds"),TPF.TPFPlatform.PC));
    File.WriteAllBytes("scale.tpf",tpf.Write());
    NrFxPack.Run(native,"pack.json",Path.Combine(work,"new.dcx"),"report.json");
    var old = BND4.Read(DCX.Decompress(File.ReadAllBytes(existing),out DCX.Type compression).ToArray());
    var extra = BND4.Read(DCX.Decompress(File.ReadAllBytes("new.dcx"),out _).ToArray());
    foreach (var f in extra.Files) {
        if (old.Files.Any(x=>x.Name == f.Name)) throw new InvalidDataException("duplicate resource "+f.Name);
        while (old.Files.Any(x=>x.ID == f.ID)) f.ID++;
        old.Files.Add(f);
    }
    old.Files.Sort((a,b)=>a.ID.CompareTo(b.ID));
    var packed = DCX.Compress(old.Write(),compression).ToArray();
    var result = BND4.Read(DCX.Decompress(packed,out _).ToArray());
    foreach (var f in old.Files)
        if (!f.Bytes.Span.SequenceEqual(result.Files.Single(x=>x.ID == f.ID && x.Name == f.Name).Bytes.Span))
            throw new InvalidDataException(f.Name);
    File.WriteAllBytes(output,packed);
    Console.WriteLine($"Verified {result.Files.Count} entries, {lo} to {hi}");
} catch (Exception e) { Console.Error.WriteLine(e); return 1; }
return 0;
