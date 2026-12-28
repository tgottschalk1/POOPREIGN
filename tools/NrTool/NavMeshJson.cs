// navmesh-json <dir with n*.hkx> <out.json> : every hkaiNavMesh of a map's nvmhktbnd (Havok 2018 tagfiles) as
// vertices (map space), faces (vertex index loops, counter-clockwise from above) and per-edge opposite faces
// (-1 = border; links between pieces are matched by position in tools/minecraft/mc_navmesh.py).
using System.Collections;
using System.Numerics;
using System.Reflection;
using System.Text.Json;

static class NavMeshJson
{
    static object? Field(object o, string name) =>
        o.GetType().GetField(name, BindingFlags.Public | BindingFlags.Instance)?.GetValue(o);

    static long Int(object o, string name) => Convert.ToInt64(Field(o, name) ?? throw new InvalidDataException($"{o.GetType().Name}.{name}"));

    public static int Run(string dir, string outPath)
    {
        var pieces = new List<object>();
        foreach (var path in Directory.GetFiles(dir, "n*.hkx").OrderBy(p => p))
        {
            var root = NrHavok.Serializer().Read(new MemoryStream(File.ReadAllBytes(path)));
            var mesh = BehInfo.Walk(root).FirstOrDefault(o => o.GetType().Name == "hkaiNavMesh");
            if (mesh == null) continue;
            var verts = ((IEnumerable)Field(mesh, "m_vertices")!).Cast<Vector4>().Select(v => new[] { v.X, v.Y, v.Z }).ToList();
            var edges = ((IEnumerable)Field(mesh, "m_edges")!).Cast<object>().ToList();
            var faces = new List<int[]>();
            var opposite = new List<long[]>();
            foreach (var f in ((IEnumerable)Field(mesh, "m_faces")!).Cast<object>())
            {
                long start = Int(f, "m_startEdgeIndex"), count = Int(f, "m_numEdges");
                var loop = new int[count];
                var opp = new long[count];
                for (long k = 0; k < count; ++k)
                {
                    var e = edges[(int)(start + k)];
                    loop[k] = (int)Int(e, "m_a");
                    long o = Int(e, "m_oppositeFace");
                    opp[k] = o == 0xFFFFFFFFL || o < 0 ? -1 : o & 0x3FFFFF;  // the face index bits (section in the high bits)
                }
                faces.Add(loop);
                opposite.Add(opp);
            }
            pieces.Add(new { file = Path.GetFileName(path), vertices = verts, faces, opposite });
            Console.WriteLine($"{Path.GetFileName(path)}: {verts.Count} vertices, {faces.Count} faces");
        }
        File.WriteAllText(outPath, JsonSerializer.Serialize(new { pieces }));
        Console.WriteLine($"wrote {outPath}: {pieces.Count} navmeshes");
        return 0;
    }
}
