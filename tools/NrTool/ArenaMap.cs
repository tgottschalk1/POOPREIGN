using SoulsFormats;
using System.Numerics;
using System.Text.Json;
using HKLib.hk2018;

// Stages an isolated sky floor; never writes into the source game.
public static class ArenaMap
{
    // Read-only report used to compare preserved working packages with new ones.
    public static int Report(string msbPath, string archiveDir)
    {
        var map=MSB_NR.Read(msbPath);
        var options=new JsonSerializerOptions{IncludeFields=true,WriteIndented=true};
        foreach(var part in map.Parts.Collisions.Where(p=>p.Name is "h000300" or "h000500" or "h002600" or "h084200")) {
            Console.WriteLine("PART "+part.Name+" "+JsonSerializer.Serialize(part,options));
            Console.WriteLine("MODEL "+JsonSerializer.Serialize(map.Models.Collisions.Single(m=>m.Name==part.ModelName),options));
        }
        var ser=NrHavok.Serializer();
        var b=BXF4.Read(Path.Combine(archiveDir,"h10_00_00_00.hkxbhd"),Path.Combine(archiveDir,"h10_00_00_00.hkxbdt"));
        foreach(var f in b.Files.Where(f=>f.Name.Contains("compendium")))
            ser.LoadCompendium(new MemoryStream(DCX.Decompress(f.Bytes.ToArray(),out _).ToArray()));
        foreach(var f in b.Files.Where(f=>f.Name.EndsWith("_084200.hkx.dcx") || f.Name.EndsWith("_002600.hkx.dcx"))) {
            var raw=DCX.Decompress(f.Bytes.ToArray(),out _).ToArray();
            Console.WriteLine($"PAYLOAD {f.Name} SHA256={Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(raw))}");
            var root=(hkRootLevelContainer)ser.Read(new MemoryStream(raw));
            foreach(var body in root.m_namedVariants.Select(v=>v.m_variant).OfType<hknpPhysicsSceneData>().Single().m_systemDatas.Single().m_bodyCinfos) {
                Console.WriteLine($"SHAPE {f.Name} body={body.m_position} rotation={body.m_orientation}");
                if(body.m_shape is hknpBoxShape shape) {
                    Console.WriteLine($"BOUNDS min=({shape.m_vertices.Min(v=>v.X)},{shape.m_vertices.Min(v=>v.Y)},{shape.m_vertices.Min(v=>v.Z)}) max=({shape.m_vertices.Max(v=>v.X)},{shape.m_vertices.Max(v=>v.Y)},{shape.m_vertices.Max(v=>v.Z)}) OBB={shape.m_obb}");
                    foreach(var p in shape.GetType().GetFields().Where(p=>p.FieldType.IsPrimitive || p.FieldType.IsEnum))Console.WriteLine($"  {p.Name}={p.GetValue(shape)}");
                }
            }
        }
        return 0;
    }
    // Half extent of the sky floor in metres (1.2 km square).
    const float SkyFloorHalf=600;
    static uint CollisionEntity(string id) => 100000000u + uint.Parse(id);

    static List<(string Id, int Effect, bool Invert)> Controls(string configDir)
    {
        var result = new List<(string Id, int Effect, bool Invert)>{("084200", 66990299, true)};
        using var radiance = JsonDocument.Parse(File.ReadAllText(Path.Combine(configDir,"hollow_knight_absolute_radiance.json")));
        foreach (var (platform, index) in radiance.RootElement.GetProperty("platforms").EnumerateArray().Select((p,i)=>(p,i)))
            result.Add(($"084{203 + index:000}", 66990200 + index, false));
        foreach (var path in Directory.GetFiles(configDir, "hollow_knight_*.json")) {
            using var doc = JsonDocument.Parse(File.ReadAllText(path));
            if (!doc.RootElement.TryGetProperty("dynamic_surfaces", out var surfaces)) continue;
            foreach (var surface in surfaces.EnumerateArray())
                result.Add((surface.GetProperty("collision_id").GetString()!, surface.GetProperty("effect").GetInt32(), false));
        }
        if (result.Select(p=>p.Id).Distinct().Count()!=result.Count || result.Select(p=>p.Effect).Distinct().Count()!=result.Count)
            throw new InvalidDataException("Duplicate Hollow Knight terrain control");
        return result;
    }

    public static int Events(string input, string configDir, string output)
    {
        var events = EMEVD.Read(input);
        var constructor = events.Events.Single(e=>e.ID == 0);
        var starts = new List<EMEVD.Instruction>();
        byte[] State(string id, bool enabled) {
            var bytes = new byte[8];
            BitConverter.GetBytes(CollisionEntity(id)).CopyTo(bytes, 0);
            bytes[4] = enabled ? (byte)1 : (byte)0;
            return bytes;
        }
        byte[] Effect(int effect, bool enabled) {
            var bytes = new byte[20];
            BitConverter.GetBytes(10000u).CopyTo(bytes, 4);
            BitConverter.GetBytes(effect).CopyTo(bytes, 8);
            bytes[12] = enabled ? (byte)1 : (byte)0;
            bytes[13] = 1;
            return bytes;
        }
        var controls = Controls(configDir);
        foreach (var (control, index) in controls.Select((c,i)=>(c,i))) {
            uint id = 10009930u + (uint)index;
            if (events.Events.Any(e=>e.ID == id)) throw new InvalidDataException($"Terrain event ID collision {id}; stage from the preserved native map event");
            var ev = new EMEVD.Event(id, EMEVD.Event.RestBehaviorType.Restart);
            ev.Instructions.Add(new EMEVD.Instruction(2003, 6, State(control.Id, control.Invert)));
            ev.Instructions.Add(new EMEVD.Instruction(4, 5, Effect(control.Effect, true)));
            ev.Instructions.Add(new EMEVD.Instruction(2003, 6, State(control.Id, !control.Invert)));
            ev.Instructions.Add(new EMEVD.Instruction(4, 5, Effect(control.Effect, false)));
            ev.Instructions.Add(new EMEVD.Instruction(1000, 4, new byte[]{1,0,0,0}));
            events.Events.Add(ev);
            var call = new byte[12];
            BitConverter.GetBytes(id).CopyTo(call,4);
            starts.Add(new EMEVD.Instruction(2000, 0, call));
        }
        constructor.Instructions.InsertRange(0, starts);
        foreach (var parameter in constructor.Parameters) parameter.InstructionIndex += starts.Count;
        Directory.CreateDirectory(Path.GetDirectoryName(output)!);
        events.Write(output);
        var check = EMEVD.Read(output);
        if (check.Events.Count != events.Events.Count) throw new InvalidDataException("Terrain events did not round-trip");
        var original = EMEVD.Read(input);
        bool SameInstruction(EMEVD.Instruction a, EMEVD.Instruction b) =>
            a.Bank == b.Bank && a.ID == b.ID && a.ArgData.AsSpan().SequenceEqual(b.ArgData);
        foreach (var source in original.Events) {
            var saved = check.Events.Single(e=>e.ID == source.ID);
            int added = source.ID == 0 ? starts.Count : 0;
            if (saved.Instructions.Count != source.Instructions.Count + added || saved.RestBehavior != source.RestBehavior)
                throw new InvalidDataException($"Native event changed while adding terrain controls: {source.ID}");
            for (int i=0; i<source.Instructions.Count; i++)
                if (!SameInstruction(saved.Instructions[i+added], source.Instructions[i]))
                    throw new InvalidDataException($"Native instruction changed: {source.ID}/{i}");
        }
        Console.WriteLine($"Source terrain controls: {controls.Count} native collision events verified");
        return 0;
    }

    static byte[] Bytes<T>(T[] values) where T:unmanaged => System.Runtime.InteropServices.MemoryMarshal.AsBytes(values.AsSpan()).ToArray();
    static void Replace(byte[] data,byte[] before,byte[] after) {
        int at=data.AsSpan().IndexOf(before);
        if(at<0 || data.AsSpan(at+before.Length).IndexOf(before)>=0 || before.Length!=after.Length)
            throw new InvalidDataException("Native collision geometry block is missing or ambiguous");
        after.CopyTo(data,at);
    }
    public static int Run(string dir,string arenaConfigDir)
    {
        const string map = "m10_00_00_00";
        var m = MSB_NR.Read(Path.Combine(dir,map+".msb.dcx"));
        using var arenaConfig=JsonDocument.Parse(File.ReadAllText(Path.Combine(arenaConfigDir,"hollow_knight_pure_vessel.json")));
        var floorY=arenaConfig.RootElement.GetProperty("floor_height").GetSingle();
        // MSB uses authored map coordinates. Live ChrPhysics positions have
        // already received the world's floating-origin translation (usually
        // -64 on Z here), so never bake native_center_x/z into map geometry.
        var mapAnchor=m.Regions.GetEntries().Single(r=>r.Name.Contains("訓練場用ワープポイント")).Position;
        var centerX=mapAnchor.X;
        var centerZ=mapAnchor.Z;
        Console.WriteLine($"Sky map anchor from native Sparring Grounds return region: ({centerX:F2},{floorY:F2},{centerZ:F2})");
        // Flat arenas anchor above wherever the player entered. The floor must
        // therefore cover the whole reachable Sparring Grounds footprint, or an
        // entry far from the warp point stands on nothing and falls out of the
        // sky. Fixed side walls were removed for the same reason: anchored at
        // another X they cut through the middle of the arena. The plane hook
        // and the Tick clamp bound the arena ends instead.
        var boxes=new List<(string Id,Vector3 Half,Vector3 Center,Vector3 Position)>{
            ("084200",new Vector3(SkyFloorHalf,.5f,SkyFloorHalf),new Vector3(0,-.5f,0),new Vector3(centerX,floorY,centerZ))};
        int groundIndex = 0;
        foreach (string key in new[]{"sisters_of_battle", "winged_nosk"}) {
            using var doc = JsonDocument.Parse(File.ReadAllText(Path.Combine(arenaConfigDir, $"hollow_knight_{key}.json")));
            var root = doc.RootElement;
            float scale = root.GetProperty("source_world_scale").GetSingle();
            float originX = centerX + root.GetProperty("platform_offset_x").GetSingle();
            float sourceCenter = root.GetProperty("source_center_x").GetSingle();
            float top = root.GetProperty("floor_height").GetSingle();
            foreach (var span in root.GetProperty("ground_spans").EnumerateArray()) {
                float left = span[0].GetSingle(), right = span[1].GetSingle();
                if (right <= left) throw new InvalidDataException($"Invalid ground span in {key}");
                float x = originX + ((left + right) * .5f - sourceCenter) * scale;
                boxes.Add(($"084{300 + groundIndex++:000}", new Vector3((right - left) * scale * .5f, .25f, 6),
                           new Vector3(0,-.25f,0), new Vector3(x,top,centerZ)));
            }
        }
        foreach (var path in Directory.GetFiles(arenaConfigDir, "hollow_knight_*.json")) {
            using var doc = JsonDocument.Parse(File.ReadAllText(path));
            var root = doc.RootElement;
            if (!root.TryGetProperty("dynamic_surfaces", out var surfaces)) continue;
            float scale = root.GetProperty("source_world_scale").GetSingle();
            float sourceCenter = root.GetProperty("source_center_x").GetSingle();
            float sourceFloor = root.GetProperty("source_floor_y").GetSingle();
            float offset = root.GetProperty("platform_offset_x").GetSingle();
            float roomFloor = root.GetProperty("floor_height").GetSingle();
            foreach (var surface in surfaces.EnumerateArray()) {
                string id = surface.GetProperty("collision_id").GetString()!;
                float width = surface.GetProperty("source_width").GetSingle();
                float x = centerX + offset + (surface.GetProperty("source_center_x").GetSingle() - sourceCenter) * scale;
                float y = roomFloor + (surface.GetProperty("source_top_y").GetSingle() - sourceFloor) * scale;
                boxes.Add((id, new Vector3(width * scale * .5f, .25f, 6), new Vector3(0,-.25f,0), new Vector3(x,y,centerZ)));
            }
            if (root.TryGetProperty("disable_sky_floor", out var disable) && disable.GetBoolean()) {
                float pit = root.GetProperty("pit_floor_height").GetSingle();
                boxes.Add(("084306", new Vector3(30,.5f,6), new Vector3(0,-.5f,0), new Vector3(centerX+offset,pit,centerZ)));
            }
        }
        using(var doc=JsonDocument.Parse(File.ReadAllText(Path.Combine(arenaConfigDir,"hollow_knight_absolute_radiance.json")))) {
            var root=doc.RootElement;var scale=root.GetProperty("source_world_scale").GetSingle();
            var sourceFloor=root.GetProperty("source_floor_y").GetSingle();var sourceCenter=root.GetProperty("source_center_x").GetSingle();
            // The course stands platform_offset_x metres east of the warp point, outside the
            // Sparring Grounds footprint: flat arenas anchor wherever the player entered and
            // must never meet these boxes (they were invisible ceilings there). The DLL enters
            // Radiance at native_center_x, the warp point's frame-A X plus the same offset.
            var offsetX=root.TryGetProperty("platform_offset_x",out var o)?o.GetSingle():0;
            foreach(var (platform,index) in root.GetProperty("platforms").EnumerateArray().Select((p,i)=>(p,i))) {
                var width=platform.GetProperty("source_width").GetSingle();
                var sourceX=platform.GetProperty("source_center_x").GetSingle();
                var sourceTop=platform.GetProperty("source_top_y").GetSingle();
                var top=floorY+(sourceTop-sourceFloor)*scale;
                // Depth +-6 m: the plane clamp keeps the player within 2 m of it.
                boxes.Add(($"084{203+index:000}",new Vector3(MathF.Max(.25f,width*scale*.5f),.25f,6),
                    new Vector3(0,-.25f,0),new Vector3(centerX+offsetX+(sourceX-sourceCenter)*scale,top,centerZ)));
            }
        }
        foreach(var p in m.Parts.Collisions.Take(12)) Console.WriteLine($"Native collision template: {p.Name} model={p.ModelName} at ({p.Position.X:F2},{p.Position.Y:F2},{p.Position.Z:F2})");
        foreach(var part in m.Parts.Collisions.Take(20)) Console.WriteLine($"Native collision part {part.Name} model={part.ModelName} filter={part.HitFilterID}");
        foreach(string lod in new[]{"h","l"}) {
            var ser=NrHavok.Serializer();
            string stem=lod+"10_00_00_00";
            var b = BXF4.Read(Path.Combine(dir,stem+".hkxbhd"),Path.Combine(dir,stem+".hkxbdt"));
            foreach(var f in b.Files.Where(f=>f.Name.Contains("compendium")))
                ser.LoadCompendium(new MemoryStream(DCX.Decompress(f.Bytes.ToArray(),out _).ToArray()));
            var template=b.Files.Single(f=>f.Name.EndsWith("_002600.hkx.dcx"));
            if(lod=="h") foreach(var id in new[]{"000300","000500","002600"}) {
                var f=b.Files.Single(x=>x.Name.EndsWith("_"+id+".hkx.dcx"));
                var sample=(hkRootLevelContainer)ser.Read(new MemoryStream(DCX.Decompress(f.Bytes.ToArray(),out _).ToArray()));
                var sd=sample.m_namedVariants.Select(v=>v.m_variant).OfType<hknpPhysicsSceneData>().Single().m_systemDatas.Single();
                Console.WriteLine($"Native physics {id}: bodies={sd.m_bodyCinfos.Count} "+string.Join(" | ",sd.m_bodyCinfos.Select(x=>$"shape={x.m_shape?.GetType().Name} filter={x.m_collisionFilterInfo} pos={x.m_position}")));
            }
            foreach(var dimensions in boxes) {
            var bytes=DCX.Decompress(template.Bytes.ToArray(),out _).ToArray();
            var root=(hkRootLevelContainer)ser.Read(new MemoryStream(bytes));
            var scene=root.m_namedVariants.Select(v=>v.m_variant).OfType<hknpPhysicsSceneData>().Single();
            var body=scene.m_systemDatas.Single().m_bodyCinfos.Single();
            var box=(hknpBoxShape)body.m_shape!;
            if(dimensions.Id=="084200")Console.WriteLine($"Native Havok body flags={body.m_collisionFilterInfo} pos={body.m_position} rot={body.m_orientation}; box OBB={box.m_obb}; vertices={string.Join(" | ",box.m_vertices)}; planes={string.Join(" | ",box.m_planes)}");
            var templateMin=new Vector3(box.m_vertices.Min(v=>v.X),box.m_vertices.Min(v=>v.Y),box.m_vertices.Min(v=>v.Z));
            var templateMax=new Vector3(box.m_vertices.Max(v=>v.X),box.m_vertices.Max(v=>v.Y),box.m_vertices.Max(v=>v.Z));
            if(box.m_vertices.Count!=8 || box.m_planes.Count!=6 || box.m_obb.M11!=1 || box.m_obb.M22!=1 || box.m_obb.M33!=1)
                throw new InvalidDataException("Native axis-aligned box template changed");
            var oldVertices=Bytes(box.m_vertices.ToArray());
            var oldPlanes=Bytes(box.m_planes.ToArray());
            var oldObb=Bytes(new[]{box.m_obb});
            // Preserve native inline-shape offsets/alignment. HKLib can read the
            // box, but serializing it rebuilds runtime offsets incompatibly with NR.
            // Edit only measured geometry bytes in the native tagfile instead.
            // Keep native topology and vertex IDs (encoded in W).
            // Match the preserved working 2026-10-12 sky slab: local convex
            // vertices with translation supplied once by the MSB part. The
            // engine applies both the part transform and its floating origin.
            var half=dimensions.Half;var center=dimensions.Center;
            for(int i=0;i<8;i++) box.m_vertices[i]=new Vector4(center.X+((i&1)==0?half.X:-half.X),center.Y+((i&2)==0?half.Y:-half.Y),center.Z+((i&4)==0?half.Z:-half.Z),box.m_vertices[i].W);
            box.m_planes.Clear();
            box.m_planes.AddRange(new[]{new Vector4(1,0,0,-center.X-half.X),new Vector4(-1,0,0,center.X-half.X),new Vector4(0,1,0,-center.Y-half.Y),new Vector4(0,-1,0,center.Y-half.Y),new Vector4(0,0,1,-center.Z-half.Z),new Vector4(0,0,-1,center.Z-half.Z)});
            box.m_obb=new Matrix4x4(1,0,0,half.X,0,1,0,half.Y,0,0,1,half.Z,center.X,center.Y,center.Z,box.m_obb.M44);
            Replace(bytes,oldVertices,Bytes(box.m_vertices.ToArray()));
            Replace(bytes,oldPlanes,Bytes(box.m_planes.ToArray()));
            Replace(bytes,oldObb,Bytes(new[]{box.m_obb}));
            // Names have identical byte length; keep all native string offsets.
            Replace(bytes,System.Text.Encoding.ASCII.GetBytes(lod+"002600\0"),System.Text.Encoding.ASCII.GetBytes(lod+dimensions.Id+"\0"));
            var verify=(hkRootLevelContainer)ser.Read(new MemoryStream(bytes));
            var vb=(hknpBoxShape)verify.m_namedVariants.Select(v=>v.m_variant).OfType<hknpPhysicsSceneData>().Single().m_systemDatas.Single().m_bodyCinfos.Single().m_shape!;
            if(vb.m_vertices.Max(v=>v.Y)!=center.Y+half.Y || vb.m_vertices.Min(v=>v.Y)!=center.Y-half.Y)throw new InvalidDataException("Collision readback failed");
            Console.WriteLine($"Sky collision {dimensions.Id}: local centre={center}; MSB position={dimensions.Position}; world top={dimensions.Position.Y+center.Y+half.Y:F2}");
            b.Files.Add(new BinderFile(template.Flags,b.Files.Max(f=>f.ID)+1,map+"\\"+stem+"_"+dimensions.Id+".hkx.dcx",DCX.Compress(bytes,DCX.Type.DCX_KRAK)));
            }
            string outDir=Path.Combine(dir,"package/map/m10",map); Directory.CreateDirectory(outDir);
            b.Write(Path.Combine(outDir,stem+".hkxbhd"),Path.Combine(outDir,stem+".hkxbdt"));
            foreach(var entry in b.Files.Where(f=>f.Name.Contains("0842"))) Console.WriteLine($"Havok member: {entry.Name}");
        }
        // Preserve the exact native activation/filter/group metadata used by
        // the working sky floor. Filter 22 DID support the player in its saved
        // physics trace. MSB collision models do not encode box-vs-mesh type;
        // changing templates to "match" Havok changed unrelated activation data.
        var partTemplate=(MSB_NR.Part.Collision)m.Parts.Collisions.Single(p=>p.Name=="h000300").DeepCopy();
        var modelTemplate=(MSB_NR.Model.Collision)m.Models.Collisions.Single(x=>x.Name==partTemplate.ModelName).DeepCopy();
        var controlled = Controls(arenaConfigDir).Select(c=>c.Id).ToHashSet();
        if (controlled.Except(boxes.Select(b=>b.Id)).Any()) throw new InvalidDataException("Terrain control has no native collision");
        foreach(var box in boxes) {
            var collisionModel=(MSB_NR.Model.Collision)modelTemplate.DeepCopy();collisionModel.Name="h"+box.Id;m.Models.Collisions.Add(collisionModel);
            var collisionPart=(MSB_NR.Part.Collision)partTemplate.DeepCopy();collisionPart.Name="h"+box.Id;collisionPart.ModelName=collisionModel.Name;
            if (controlled.Contains(box.Id)) collisionPart.EntityData.EntityID = CollisionEntity(box.Id);
            collisionPart.Position=box.Position;collisionPart.Rotation=Vector3.Zero;m.Parts.Collisions.Add(collisionPart);
        }
        foreach(var r in m.Regions.GetEntries().Where(r=>r.Name.Contains("\u6226\u95d8\u30a8\u30ea\u30a2")).ToList()) {
            // Preserve the native ground combat volume, unioning only a new sky
            // volume into its existing event reference. No enlarged hub combat.
            var ground=r.DeepCopy(); ground.Name=r.Name+"_arena2d_native"; ground.Common_EntityID=0;
            var sky=r.DeepCopy(); sky.Name=r.Name+"_arena2d_sky"; sky.Common_EntityID=0;
            sky.Position=new Vector3(centerX,floorY+50,centerZ); sky.Rotation=Vector3.Zero;
            sky.Shape=new MSB.Shape.Box{Width=SkyFloorHalf*2,Depth=SkyFloorHalf*2,Height=100};
            m.Regions.Add(ground); m.Regions.Add(sky);
            var union=new MSB.Shape.Composite();
            union.Children[0].RegionName=ground.Name;
            union.Children[1].RegionName=sky.Name;
            r.Shape=union;
            Console.WriteLine($"Added sky combat volume to {r.Name}");
        }
        string msbDir=Path.Combine(dir,"package/map/mapstudio"); Directory.CreateDirectory(msbDir);
        string msbPath=Path.Combine(msbDir,map+".msb.dcx"); m.Write(msbPath,DCX.Type.DCX_KRAK);
        var check=MSB_NR.Read(msbPath);
        foreach(var box in boxes) {
            var part=check.Parts.Collisions.SingleOrDefault(p=>p.Name=="h"+box.Id);
            if(part==null)throw new InvalidDataException($"Sky collision {box.Id} missing after map roundtrip");
            if(Vector3.Distance(part.Position,box.Position)>.001f)throw new InvalidDataException($"Sky collision {box.Id} MSB transform does not match its authored map position");
            if(part.HitFilterID!=partTemplate.HitFilterID)throw new InvalidDataException($"Sky collision {box.Id} changed the working floor's hit filter");
            var model=check.Models.Collisions.Single(x=>x.Name==part.ModelName);
            if(model.SibPath!=modelTemplate.SibPath)throw new InvalidDataException($"Sky collision {box.Id} changed its native model metadata");
            Console.WriteLine($"MSB collision {part.Name} model={part.ModelName} at {part.Position}; local Havok geometry, native filter {part.HitFilterID}");
        }
        Console.WriteLine($"Sky floor, {groundIndex} raised floor spans and {boxes.Count - groundIndex - 1} ascent platforms staged and validated.");
        return 0;
    }
}
