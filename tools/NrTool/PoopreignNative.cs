// Static source-data inspection/patching for expedition ownership. Never launches
// the game or writes its installation. Assets remain in ignored extracted/.
using System.Text.Json;
using System.Numerics;
using System.Security.Cryptography;
using SoulsFormats;

static class PoopreignNative
{
    static readonly JsonSerializerOptions Options = new() { IncludeFields = true, WriteIndented = true };
    public static int Inspect(string input, string output)
    {
        object data = input.Contains(".emevd") ? EMEVD.Read(input) : MSB_NR.Read(input);
        File.WriteAllText(output, JsonSerializer.Serialize(data,data.GetType(),Options));
        Console.WriteLine($"Native {data.GetType().Name} -> {output}");
        return 0;
    }
    public static int SourceMap(string game, string input, string output)
    {
        object data;
        if(game=="ds1") {
            var map=MSB1.Read(input);
            data=new { Enemies=map.Parts.Enemies, Events=map.Events.GetEntries().Cast<object>().ToArray(), Regions=map.Regions.GetEntries().Cast<object>().ToArray() };
        } else if(game=="sekiro") {
            var map=MSBS.Read(input);
            data=new { Enemies=map.Parts.Enemies, Events=map.Events.GetEntries().Cast<object>().ToArray(), Regions=map.Regions.GetEntries().Cast<object>().ToArray() };
        } else throw new ArgumentException("Expected ds1 or sekiro source map");
        File.WriteAllText(output,JsonSerializer.Serialize(data,Options));
        return 0;
    }
    public static int Inventory(string input, string output)
    {
        Directory.CreateDirectory(output);
        int maps = 0, events = 0;
        foreach (var file in Directory.EnumerateFiles(input, "*.dcx", SearchOption.AllDirectories))
        {
            var name = Path.GetFileName(file).Replace(".dcx", ".json");
            if (file.EndsWith(".emevd.dcx"))
            {
                File.WriteAllText(Path.Combine(output, name), JsonSerializer.Serialize(EMEVD.Read(file), Options));
                ++events;
            }
            else if (file.EndsWith(".msb.dcx"))
            {
                var map = MSB_NR.Read(file);
                // Keep the actual placement metadata; omit massive asset/render data.
                File.WriteAllText(Path.Combine(output, name), JsonSerializer.Serialize(new {
                    Enemies = map.Parts.Enemies, Regions = map.Regions.GetEntries(),
                    Events = map.Events
                }, Options));
                ++maps;
            }
        }
        Console.WriteLine($"Native inventory: {maps} maps, {events} event scripts -> {output}");
        return 0;
    }
    // The plan contains new event bytecode and replacements of named original
    // parts. No live-process access, no source-installation writes.
    public static int Package(string planPath, string source, string output)
    {
        using var doc = JsonDocument.Parse(File.ReadAllText(planPath));
        Directory.CreateDirectory(output);
        foreach (var spec in doc.RootElement.GetProperty("maps").EnumerateArray())
        {
            string name = spec.GetProperty("map").GetString()!;
            string path = Path.Combine(source,"map/mapstudio",name+".msb.dcx");
            if (Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(path))).ToLowerInvariant() != spec.GetProperty("source_sha256").GetString())
                throw new InvalidDataException("Native map changed: "+name);
            var map = MSB_NR.Read(path);
            if(spec.TryGetProperty("selection_regions",out var selectionRegions))
                foreach(var r in selectionRegions.EnumerateArray()) {
                    uint id=r.GetProperty("entity").GetUInt32();
                    var p=r.GetProperty("position").EnumerateArray().Select(v=>v.GetSingle()).ToArray();
                    map.Regions.Add(new MSB_NR.Region.Other {
                        Name="poop_day_selection_"+id,Common_EntityID=id,
                        RegionID=map.Regions.GetEntries().Select(x=>x.RegionID).DefaultIfEmpty().Max()+1,
                        Position=new Vector3(p[0],p[1],p[2]),
                        Shape=new MSB.Shape.Sphere { Radius=r.GetProperty("radius").GetSingle() }
                    });
                }
            var templates = map.Parts.Enemies.ToDictionary(p=>p.Name);
            var removed = spec.GetProperty("remove").EnumerateArray().Select(p=>p.GetString()!).ToHashSet();
            var preserveLinks = spec.GetProperty("actors").EnumerateArray()
                .Where(a=>a.TryGetProperty("preserve_native_links",out var keep) && keep.GetBoolean())
                .Select(a=>a.GetProperty("template").GetString()!).ToHashSet();
            if (removed.Any(n=>!templates.ContainsKey(n))) throw new InvalidDataException("Unknown native part in "+name);
            map.Parts.Enemies.RemoveAll(p=>removed.Contains(p.Name));
            var remap=new Dictionary<string,string>();
            foreach (var a in spec.GetProperty("actors").EnumerateArray())
            {
                var part = (MSB_NR.Part.Enemy)templates[a.GetProperty("template").GetString()!].DeepCopy();
                part.Name = a.GetProperty("part").GetString()!;
                part.ModelName = a.GetProperty("model").GetString()!;
                part.NpcParamId = a.GetProperty("npc").GetInt32();
                part.NpcThinkParamId = a.GetProperty("think").GetInt32();
                part.CharaInitParamId = a.GetProperty("chara_init").GetInt32();
                part.BackupEventAnimID = -1;
                part.EntityData.RandomAppearParamID = 0;
                part.EntityData.EntityID = a.GetProperty("entity").GetUInt32();
                part.EntityData.EntityGroupIDs = a.GetProperty("groups").EnumerateArray().Select(x=>x.GetUInt32()).ToArray();
                part.EntityData.Variation = a.GetProperty("variation").GetSByte();
                // Preserve the authored collision, patrol, platoon and spawn
                // position. Only explicit phase placement may reuse an anchor.
                var p = a.GetProperty("position").EnumerateArray().Select(x=>x.GetSingle()).ToArray();
                part.Position = new Vector3(p[0],p[1],p[2]);
                part.Scale = Vector3.One; // import bundles already carry source scale
                part.InstanceID = a.GetProperty("instance").GetInt32();
                map.Parts.Enemies.Add(part);
                remap.TryAdd(a.GetProperty("template").GetString()!,part.Name);
                if (!map.Models.Enemies.Any(m=>m.Name==part.ModelName))
                    map.Models.Enemies.Add(new MSB_NR.Model.Enemy { Name=part.ModelName, SibPath=$"N:\\FRPG\\data\\Model\\chr\\{part.ModelName}\\sib\\{part.ModelName}.sib" });
            }
            // Original generator spawn parts must not survive as an alternate
            // creation path. Imported summons are owned by their source AI.
            map.Events.Generators.RemoveAll(g=>g.SpawnPartNames.Any(n=>n!=null && removed.Contains(n) && !preserveLinks.Contains(n)));
            map.Events.PlatoonInfos.RemoveAll(g=>g.GroupPartsNames.Any(n=>n!=null && removed.Contains(n) && !preserveLinks.Contains(n)));
            // Imported skeletons do not implement the removed actors' mounted
            // contracts. Retargeting a Riding to an arbitrary replacement can
            // make CSChrRideModule dereference a missing model during streaming.
            map.Events.Ridings.RemoveAll(g=>(g.RiderPartName!=null && removed.Contains(g.RiderPartName)) ||
                                            (g.MountPartName!=null && removed.Contains(g.MountPartName)));
            foreach(var old in removed.Where(n=>!remap.ContainsKey(n))) {
                var at=templates[old].Position;
                var nearest=map.Parts.Enemies.Where(p=>p.Name.StartsWith("poop_"))
                    .OrderBy(p=>Vector3.DistanceSquared(p.Position,at)).FirstOrDefault();
                if(nearest!=null)remap[old]=nearest.Name;
            }
            // Preserve treasure/asset references without retaining source NPCs.
            // Name strings in object metadata are never rewritten.
            foreach(var obj in map.Events.GetEntries().Cast<object>().Concat(map.Parts.GetEntries()))
                foreach(var prop in obj.GetType().GetProperties().Where(p=>p.CanRead && p.CanWrite && p.Name!="Name")) {
                    if(prop.PropertyType==typeof(string) && prop.GetValue(obj) is string text && remap.TryGetValue(text,out var replacement))prop.SetValue(obj,replacement);
                    else if(prop.PropertyType==typeof(string[]) && prop.GetValue(obj) is string[] list)
                        for(int k=0;k<list.Length;++k)if(list[k]!=null && remap.TryGetValue(list[k],out var r))list[k]=r;
                }
            string mapOut=Path.Combine(output,"map/mapstudio",name+".msb.dcx");
            Directory.CreateDirectory(Path.GetDirectoryName(mapOut)!);
            map.Write(mapOut);
            var checkedMap=MSB_NR.Read(mapOut);
            if(spec.TryGetProperty("selection_regions",out var checkedRegions))
                foreach(var r in checkedRegions.EnumerateArray()) {
                    uint id=r.GetProperty("entity").GetUInt32();
                    var region=checkedMap.Regions.GetEntries().Single(x=>x.Common_EntityID==id);
                    if(region.Shape is not MSB.Shape.Sphere sphere || sphere.Radius!=r.GetProperty("radius").GetSingle())
                        throw new InvalidDataException("Native day selection region round-trip mismatch: "+name);
                }
            if(checkedMap.Parts.Enemies.Any(p=>removed.Contains(p.Name)))
                throw new InvalidDataException("Removed native actor survived round trip: "+name);
            if(checkedMap.Events.Ridings.Any(g=>(g.RiderPartName?.StartsWith("poop_")??false) || (g.MountPartName?.StartsWith("poop_")??false)))
                throw new InvalidDataException("Imported actor inherited an unsupported mount relationship: "+name);
            foreach(var a in spec.GetProperty("actors").EnumerateArray()) {
                var part=checkedMap.Parts.Enemies.Single(p=>p.Name==a.GetProperty("part").GetString());
                if(part.NpcParamId!=a.GetProperty("npc").GetInt32() || part.ModelName!=a.GetProperty("model").GetString() ||
                   part.EntityData.EntityID!=a.GetProperty("entity").GetUInt32())
                    throw new InvalidDataException("Native actor round-trip mismatch: "+part.Name);
            }
            var evPath=Path.Combine(source,"event",name+".emevd.dcx");
            var events=EMEVD.Read(File.Exists(evPath)?evPath:Path.Combine(source,"event/m60_00_00_99.emevd.dcx"));
            var ctor=events.Events.FirstOrDefault(e=>e.ID==0);
            if (ctor==null) { ctor=new EMEVD.Event(0); events.Events.Add(ctor); }
            if (spec.GetProperty("replace_constructor").GetBoolean()) { ctor.Instructions.Clear(); ctor.Parameters.Clear(); }
            else foreach (var index in spec.GetProperty("suppress_calls").EnumerateArray().Select(x=>x.GetInt32()))
            {
                // Keep instruction indices and existing relative jumps intact.
                ctor.Instructions[index]=new EMEVD.Instruction(1000,3,new byte[4]);
                ctor.Parameters.RemoveAll(p=>p.InstructionIndex==index);
            }
            if(spec.TryGetProperty("replace_calls",out var calls))
                foreach(var call in calls.EnumerateArray()) {
                    int index=call.GetProperty("index").GetInt32();
                    ctor.Instructions[index]=new EMEVD.Instruction(2000,0,new object[]{0,call.GetProperty("event").GetUInt32(),0u});
                    ctor.Parameters.RemoveAll(p=>p.InstructionIndex==index);
                }
            if(spec.TryGetProperty("patch_instructions",out var patches))
                foreach(var patch in patches.EnumerateArray()) {
                    var ev=events.Events.Single(e=>e.ID==patch.GetProperty("event").GetInt64());
                    int index=patch.GetProperty("index").GetInt32();
                    var inst=patch.GetProperty("instruction");
                    ev.Instructions[index]=new EMEVD.Instruction(inst.GetProperty("bank").GetInt32(),inst.GetProperty("id").GetInt32(),Convert.FromBase64String(inst.GetProperty("args").GetString()!));
                }
            var initializers=new List<EMEVD.Instruction>();
            foreach (var e in spec.GetProperty("events").EnumerateArray())
            {
                long id=e.GetProperty("id").GetInt64();
                if (events.Events.Any(x=>x.ID==id)) throw new InvalidDataException("Native event collision "+id);
                var added=new EMEVD.Event(id);
                if(e.TryGetProperty("rest_behavior",out var rest))added.RestBehavior=(EMEVD.Event.RestBehaviorType)rest.GetInt32();
                foreach (var i in e.GetProperty("instructions").EnumerateArray())
                    added.Instructions.Add(new EMEVD.Instruction(i.GetProperty("bank").GetInt32(),i.GetProperty("id").GetInt32(),Convert.FromBase64String(i.GetProperty("args").GetString()!)));
                events.Events.Add(added);
                if(!e.TryGetProperty("inline_call",out var inline) || !inline.GetBoolean())
                    initializers.Add(new EMEVD.Instruction(2000,0,new object[]{0,(uint)id,0u}));
            }
            // Some reused templates have a constructor consisting solely of
            // EndEvent(). Appending after it creates inert replacements. Start
            // our events before native control flow; relative jumps inside the
            // original body remain unchanged, parameters shift by this prefix.
            ctor.Instructions.InsertRange(0,initializers);
            foreach(var parameter in ctor.Parameters)parameter.InstructionIndex+=initializers.Count;
            string evOut=Path.Combine(output,"event",name+".emevd.dcx");
            Directory.CreateDirectory(Path.GetDirectoryName(evOut)!);
            events.Compression=DCX.Type.DCX_KRAK;
            events.Write(evOut);
            var checkedEvents=EMEVD.Read(evOut);
            var checkedCtor=checkedEvents.Events.Single(e=>e.ID==0);
            for(int i=0;i<initializers.Count;++i)
                if(checkedCtor.Instructions[i].Bank!=2000 || checkedCtor.Instructions[i].ID!=0 ||
                   !checkedCtor.Instructions[i].ArgData.SequenceEqual(initializers[i].ArgData))
                    throw new InvalidDataException("Native initializers must precede original constructor control flow: "+name);
            if(!checkedCtor.Parameters.Select(p=>p.InstructionIndex).SequenceEqual(ctor.Parameters.Select(p=>p.InstructionIndex)))
                throw new InvalidDataException("Native constructor parameter relocation mismatch: "+name);
            foreach(var e in spec.GetProperty("events").EnumerateArray()) {
                var roundtrip=checkedEvents.Events.Single(v=>v.ID==e.GetProperty("id").GetInt64());
                var expected=e.GetProperty("instructions").EnumerateArray().ToArray();
                if(roundtrip.Instructions.Count!=expected.Length)throw new InvalidDataException("Native instruction count mismatch");
                for(int i=0;i<expected.Length;++i)
                    if(roundtrip.Instructions[i].Bank!=expected[i].GetProperty("bank").GetInt32() ||
                       roundtrip.Instructions[i].ID!=expected[i].GetProperty("id").GetInt32() ||
                       !roundtrip.Instructions[i].ArgData.SequenceEqual(Convert.FromBase64String(expected[i].GetProperty("args").GetString()!)))
                        throw new InvalidDataException("Native bytecode round-trip mismatch");
            }
        }
        // English native HUD labels. Preserve every existing item/message row.
        string msgPath=Path.Combine(source,"msg/engus/item_dlc01.msgbnd.dcx");
        var bnd=BND4.Read(msgPath);
        var file=bnd.Files.Single(f=>f.Name.EndsWith("\\NpcName.fmg",StringComparison.OrdinalIgnoreCase));
        var fmg=FMG.Read(file.Bytes.ToArray());
        foreach(var n in doc.RootElement.GetProperty("names").EnumerateObject()) {
            int id=int.Parse(n.Name);
            if(fmg.Entries.Any(e=>e.ID==id))throw new InvalidDataException("Native name collision "+id);
            fmg.Entries.Add(new FMG.Entry(fmg,id,n.Value.GetString()!));
        }
        fmg.Entries.Sort((a,b)=>a.ID.CompareTo(b.ID)); file.Bytes=fmg.Write();
        string msgOut=Path.Combine(output,"msg/engus/item_dlc01.msgbnd.dcx");
        Directory.CreateDirectory(Path.GetDirectoryName(msgOut)!);bnd.Write(msgOut,DCX.Type.DCX_KRAK);
        Console.WriteLine($"Native package staged: {doc.RootElement.GetProperty("maps").GetArrayLength()} maps/events; native NPC names. No game launched.");
        return 0;
    }
}
