// Sky floors for the Hollow Knight arenas inside Nightreign's own map pieces (m48_NN night arenas, m46_NN evergaols).
//
//   hk_tool decks <plan.json>
//     plan: { native_msb, native_dir, hub_dir, out, maps: [{ map, msb, deck: [{id, position:[x,y,z], half:[x,y,z], entity}] }] }
//   hk_tool report <plan.json>    re-reads the written files and prints every deck body as JSON lines
//
// The Havok body is the slab that carried a player in game on 2026-12-17 (m16, NrTool arena-deck): only its measured
// vertices, planes and bounds are changed, and its type section is made self-contained. The map part is the one the game
// itself uses for a night arena with its own collision (m48_20_00_00), with the ordinary floor filter 8.
using System.Buffers.Binary;
using System.Numerics;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;
using HKLib.hk2018;
using SoulsFormats;

static class Program
{
    const string Slab = "084200", NativeMap = "m48_20_00_00";
    const uint FloorFilter = 8;

    static int Main(string[] args)
    {
        if (args.Length != 2) { Console.WriteLine("usage: decks <plan.json> | report <plan.json>"); return 1; }
        using var doc = JsonDocument.Parse(File.ReadAllText(args[1]));
        Directory.SetCurrentDirectory(AppContext.BaseDirectory);   // Oodle is looked up in the current directory; plan paths are absolute
        return args[0] switch { "decks" => Decks(doc.RootElement), "report" => Report(doc.RootElement), _ => 1 };
    }

    static string S(JsonElement e, string name) => e.GetProperty(name).GetString()!;
    static Vector3 V(JsonElement e, string name)
    {
        var v = e.GetProperty(name).EnumerateArray().Select(x => x.GetSingle()).ToArray();
        return new Vector3(v[0], v[1], v[2]);
    }
    static byte[] Raw<T>(T[] values) where T : unmanaged => MemoryMarshal.AsBytes(values.AsSpan()).ToArray();
    static byte[] Plain(BinderFile f) => DCX.Decompress(f.Bytes.ToArray(), out _).ToArray();
    static BXF4 Open(string stem) => BXF4.Read(stem + ".hkxbhd", stem + ".hkxbdt");

    static void Replace(byte[] data, byte[] before, byte[] after)
    {
        int at = data.AsSpan().IndexOf(before);
        if (at < 0 || before.Length != after.Length || data.AsSpan(at + before.Length).IndexOf(before) >= 0)
            throw new InvalidDataException("slab geometry block is missing or ambiguous");
        after.CopyTo(data, at);
    }

    static hknpBoxShape Box(hkRootLevelContainer root) => (hknpBoxShape)root.m_namedVariants.Select(v => v.m_variant)
        .OfType<hknpPhysicsSceneData>().Single().m_systemDatas.Single().m_bodyCinfos.Single().m_shape!;

    // The slab refers to its own map's type compendium; carry the TYPE section inside the file instead.
    static byte[] Independent(byte[] data, byte[] types)
    {
        int Find(byte[] b, string tag) => b.AsSpan().IndexOf(Encoding.ASCII.GetBytes(tag)) - 4;
        int Size(byte[] b, int offset) => BinaryPrimitives.ReadInt32BigEndian(b.AsSpan(offset)) & 0x3fffffff;
        int at = Find(data, "TCRF"), type = Find(types, "TYPE");
        if (at < 8 || type < 8 || Size(data, 0) != data.Length || Find(types, "TCID") < 8) throw new InvalidDataException("tagfile layout");
        var result = data[..at].Concat(types.Skip(type).Take(Size(types, type))).Concat(data.Skip(at + Size(data, at))).ToArray();
        BinaryPrimitives.WriteInt32BigEndian(result, result.Length);
        return result;
    }

    static byte[] Body(string hub, string lod, string id, Vector3 half)
    {
        var binder = Open(Path.Combine(hub, lod + "10_00_00_00"));
        var types = Plain(binder.Files.Single(f => f.Name.Contains("compendium")));
        var data = Plain(binder.Files.Single(f => f.Name.EndsWith("_" + Slab + ".hkx.dcx")));
        var reader = NrHavok.Serializer(); reader.LoadCompendium(new MemoryStream(types));
        var box = Box((hkRootLevelContainer)reader.Read(new MemoryStream(data)));
        if (box.m_vertices.Count != 8 || box.m_planes.Count != 6) throw new InvalidDataException("slab is no box");
        byte[] vertices = Raw(box.m_vertices.ToArray()), planes = Raw(box.m_planes.ToArray()), obb = Raw(new[] { box.m_obb });
        // surface at local y = 0, thickness downwards; vertex ids stay in W
        for (int i = 0; i < 8; i++)
            box.m_vertices[i] = new Vector4((i & 1) == 0 ? half.X : -half.X, (i & 2) == 0 ? 0 : -2 * half.Y, (i & 4) == 0 ? half.Z : -half.Z, box.m_vertices[i].W);
        var np = new[] { new Vector4(1, 0, 0, -half.X), new Vector4(-1, 0, 0, -half.X), new Vector4(0, 1, 0, 0),
                         new Vector4(0, -1, 0, -2 * half.Y), new Vector4(0, 0, 1, -half.Z), new Vector4(0, 0, -1, -half.Z) };
        var no = new Matrix4x4(1, 0, 0, half.X, 0, 1, 0, half.Y, 0, 0, 1, half.Z, 0, -half.Y, 0, box.m_obb.M44);
        Replace(data, vertices, Raw(box.m_vertices.ToArray())); Replace(data, planes, Raw(np)); Replace(data, obb, Raw(new[] { no }));
        Replace(data, Encoding.ASCII.GetBytes(lod + Slab + "\0"), Encoding.ASCII.GetBytes(lod + id + "\0"));
        data = Independent(data, types);
        var check = Box((hkRootLevelContainer)NrHavok.Serializer().Read(new MemoryStream(data)));
        if (check.m_vertices.Max(v => v.Y) != 0 || check.m_vertices.Max(v => v.X) != half.X || check.m_vertices.Min(v => v.Z) != -half.Z)
            throw new InvalidDataException("slab readback");
        return data;
    }

    static int Decks(JsonElement plan)
    {
        string hub = S(plan, "hub_dir"), native = S(plan, "native_dir"), output = S(plan, "out");
        var donor = MSB_NR.Read(S(plan, "native_msb"));
        var part0 = donor.Parts.Collisions.Single(); var model0 = donor.Models.Collisions.Single(m => m.Name == part0.ModelName);
        int maps = 0, bodies = 0;
        foreach (var spec in plan.GetProperty("maps").EnumerateArray())
        {
            string map = S(spec, "map"), stem = map[1..];
            var msb = MSB_NR.Read(S(spec, "msb"));
            if (msb.Parts.Collisions.Count != 0) throw new InvalidDataException(map + " already has a collision");
            foreach (var h in spec.GetProperty("hosts").EnumerateArray())   // the DLL reads the map piece's frame from its host
            {
                var host = msb.Parts.Enemies.Single(p => p.Name == h.GetString());
                host.Position = Vector3.Zero; host.Rotation = Vector3.Zero;
            }
            var deck = spec.GetProperty("deck").EnumerateArray().ToArray();
            foreach (var d in deck)
            {
                string id = S(d, "id");
                if (id.Length != 6) throw new InvalidDataException("deck id " + id);
                var model = (MSB_NR.Model.Collision)model0.DeepCopy(); model.Name = "h" + id;
                model.SibPath = model.SibPath.Replace(NativeMap, map).Replace(model0.Name, model.Name);
                msb.Models.Collisions.Add(model);
                var part = (MSB_NR.Part.Collision)part0.DeepCopy(); part.Name = part.ModelName = model.Name;
                part.SibPath = part.SibPath.Replace(NativeMap, map); part.HitFilterID = (byte)FloorFilter;
                part.Position = V(d, "position"); part.Rotation = Vector3.Zero; part.EntityData.EntityID = d.GetProperty("entity").GetUInt32();
                msb.Parts.Collisions.Add(part); ++bodies;
            }
            string msbOut = Path.Combine(output, "map/mapstudio", map + ".msb.dcx");
            Directory.CreateDirectory(Path.GetDirectoryName(msbOut)!); msb.Write(msbOut);
            string folder = Path.Combine(output, "map", map[..3], map); Directory.CreateDirectory(folder);
            foreach (string lod in new[] { "h", "l" })
            {
                var b = Open(Path.Combine(native, lod + NativeMap[1..]));
                var compendium = b.Files.Single(f => f.Name.Contains("compendium")); var member = b.Files.Single(f => f != compendium);
                compendium.Name = compendium.Name.Replace(NativeMap[1..], stem);
                b.Files.Clear(); b.Files.Add(compendium);
                foreach (var d in deck)
                    b.Files.Add(new BinderFile(member.Flags, b.Files.Count, $"{map}\\{lod}{stem}_{S(d, "id")}.hkx.dcx",
                        DCX.Compress(Body(hub, lod, S(d, "id"), V(d, "half")), DCX.Type.DCX_KRAK)));
                string dst = Path.Combine(folder, lod + stem); b.Write(dst + ".hkxbhd", dst + ".hkxbdt");
            }
            ++maps;
        }
        Console.WriteLine($"sky decks: {maps} maps, {bodies} bodies in two LODs");
        return 0;
    }

    static int Report(JsonElement plan)
    {
        string output = S(plan, "out");
        foreach (var spec in plan.GetProperty("maps").EnumerateArray())
        {
            string map = S(spec, "map"), stem = map[1..];
            var msb = MSB_NR.Read(Path.Combine(output, "map/mapstudio", map + ".msb.dcx"));
            foreach (var part in msb.Parts.Collisions)
            {
                var top = new List<float[]>();
                foreach (string lod in new[] { "h", "l" })
                {
                    var b = Open(Path.Combine(output, "map", map[..3], map, lod + stem));
                    var box = Box((hkRootLevelContainer)NrHavok.Serializer().Read(new MemoryStream(Plain(b.Files.Single(f => f.Name == $"{map}\\{lod}{stem}_{part.ModelName[1..]}.hkx.dcx")))));
                    Vector3 lo = new(box.m_vertices.Min(v => v.X), box.m_vertices.Min(v => v.Y), box.m_vertices.Min(v => v.Z)), hi = new(box.m_vertices.Max(v => v.X), box.m_vertices.Max(v => v.Y), box.m_vertices.Max(v => v.Z));
                    lo += part.Position; hi += part.Position; top.Add([lo.X, lo.Y, lo.Z, hi.X, hi.Y, hi.Z]);
                }
                Console.WriteLine(JsonSerializer.Serialize(new { map, part = part.Name, filter = (int)part.HitFilterID, entity = part.EntityData.EntityID,
                    model = msb.Models.Collisions.Any(m => m.Name == part.ModelName), high = top[0], low = top[1] }));
            }
        }
        return 0;
    }
}
