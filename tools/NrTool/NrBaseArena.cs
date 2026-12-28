// the base build addon encounters: clones a the base build arena / tile map and writes its events.
// Reads maps of the user's own installation, writes only below the given output folder.
using System.Numerics;
using System.Text.Json;
using SoulsFormats;

static class NrBaseArena
{
    // base-arenas <plan.json> <out mod dir>
    // map: { map, msb, emevd, old_prefix, new_prefix, keep:null|[part names], clear_events, actors:[...],
    //        constructor:[ins], constructor_mode: replace|append, events:[{id,rest,instructions}] }
    public static int Run(string planPath, string output)
    {
        using var doc = JsonDocument.Parse(File.ReadAllText(planPath));
        int count = 0;
        foreach (var spec in doc.RootElement.GetProperty("maps").EnumerateArray()) { One(spec, output); ++count; }
        Console.WriteLine($"the base build arenas written: {count}");
        return 0;
    }
    // clones: [{source, part, entity, variation, instance}]: exact copies of assets / characters for another map variation
    static void Clone(MSB_NR map, JsonElement clones, string map_name)
    {
        var names = clones.EnumerateArray().ToDictionary(c => c.GetProperty("source").GetString()! + "|" + c.GetProperty("variation").GetInt32(), c => c.GetProperty("part").GetString()!);
        foreach (var c in clones.EnumerateArray())
        {
            string source = c.GetProperty("source").GetString()!; int variation = c.GetProperty("variation").GetInt32();
            object? made = null;
            var enemy = map.Parts.Enemies.SingleOrDefault(p => p.Name == source);
            var asset = map.Parts.Assets.SingleOrDefault(p => p.Name == source);
            if (enemy != null) { var p = (MSB_NR.Part.Enemy)enemy.DeepCopy(); p.InstanceID = c.GetProperty("instance").GetInt32(); map.Parts.Enemies.Add(p); p.Name = c.GetProperty("part").GetString()!; made = p; }
            else if (asset != null) { var p = (MSB_NR.Part.Asset)asset.DeepCopy(); p.InstanceID = c.GetProperty("instance").GetInt32(); map.Parts.Assets.Add(p); p.Name = c.GetProperty("part").GetString()!; made = p; }
            else throw new InvalidDataException($"{map_name}: no part {source}");
            var prop = made.GetType().GetProperty("EntityData")!; object data = prop.GetValue(made)!;
            data.GetType().GetProperty("EntityID")!.SetValue(data, c.GetProperty("entity").GetUInt32());
            data.GetType().GetProperty("Variation")!.SetValue(data, c.GetProperty("variation").GetSByte());
            if (prop.PropertyType.IsValueType) prop.SetValue(made, data);
            // assets name partner parts (often themselves): point at the copies of the same variation
            foreach (var f in made.GetType().GetProperties().Where(f => f.PropertyType == typeof(string[]) && f.GetIndexParameters().Length == 0))
                if (f.GetValue(made) is string[] list)
                    for (int i = 0; i < list.Length; ++i)
                        if (list[i] != null && names.TryGetValue(list[i] + "|" + variation, out var copy)) list[i] = copy;
        }
        // chests: a copied chest needs its own treasure and its own open action
        int next = map.Events.GetEntries().Select(e => e.EventID).DefaultIfEmpty(0).Max() + 1;
        foreach (var c in clones.EnumerateArray())
        {
            string source = c.GetProperty("source").GetString()!, part = c.GetProperty("part").GetString()!;
            foreach (var e in map.Events.Treasures.Where(e => e.TreasurePartName == source).ToList())
            { var n = (MSB_NR.Event.Treasure)e.DeepCopy(); n.TreasurePartName = part; n.EventID = next; n.Name = $"{e.Name} poop{next++}"; map.Events.Treasures.Add(n); }
            foreach (var e in map.Events.ObjActs.Where(e => e.ObjActPartName == source).ToList())
            { var n = (MSB_NR.Event.ObjAct)e.DeepCopy(); n.ObjActPartName = part; n.EventID = next; n.Name = $"{e.Name} poop{next++}"; map.Events.ObjActs.Add(n); }
        }
    }
    static EMEVD.Instruction Ins(JsonElement i) =>
        new(i.GetProperty("bank").GetInt32(), i.GetProperty("id").GetInt32(), Convert.FromBase64String(i.GetProperty("args").GetString()!));
    static void One(JsonElement spec, string output)
    {
        string name = spec.GetProperty("map").GetString()!;
        uint from = spec.GetProperty("old_prefix").GetUInt32(), to = spec.GetProperty("new_prefix").GetUInt32();
        uint Move(uint id) => from != to && id >= from && id < from + 10000 ? id - from + to : id;
        var map = MSB_NR.Read(spec.GetProperty("msb").GetString()!);
        var templates = map.Parts.Enemies.ToDictionary(p => p.Name, p => (MSB_NR.Part.Enemy)p.DeepCopy());
        if (spec.GetProperty("keep").ValueKind == JsonValueKind.Array)
        {
            var keep = spec.GetProperty("keep").EnumerateArray().Select(x => x.GetString()!).ToHashSet();
            if (keep.Any(k => !templates.ContainsKey(k))) throw new InvalidDataException("Unknown kept part in " + name);
            map.Parts.Enemies.RemoveAll(p => !keep.Contains(p.Name));
            map.Parts.DummyEnemies.Clear();   // switched-off leftovers of the template's own fight
        }
        if (spec.GetProperty("clear_events").GetBoolean())
        {
            map.Events.TeamFights.Clear();
            if (map.Events.GetEntries().Cast<object>().Any()) throw new InvalidDataException("Unhandled map events in template of " + name);
        }
        foreach (var p in map.Parts.GetEntries())
        {
            // every part type carries the same entity struct
            var prop = p.GetType().GetProperty("EntityData");
            if (prop?.GetValue(p) is not object data) continue;
            var id = data.GetType().GetProperty("EntityID")!; id.SetValue(data, Move((uint)id.GetValue(data)!));
            var groups = data.GetType().GetProperty("EntityGroupIDs")!;
            groups.SetValue(data, ((uint[])groups.GetValue(data)!).Select(Move).ToArray());
            if (prop.PropertyType.IsValueType) prop.SetValue(p, data);
        }
        foreach (var r in map.Regions.GetEntries()) r.Common_EntityID = Move(r.Common_EntityID);
        foreach (var a in spec.GetProperty("actors").EnumerateArray())
        {
            var part = (MSB_NR.Part.Enemy)templates[a.GetProperty("template").GetString()!].DeepCopy();
            part.Name = a.GetProperty("part").GetString()!;
            part.ModelName = a.GetProperty("model").GetString()!;
            part.NpcParamId = a.GetProperty("npc").GetInt32();
            part.NpcThinkParamId = a.GetProperty("think").GetInt32();
            part.CharaInitParamId = a.GetProperty("chara_init").GetInt32();
            part.BackupEventAnimID = -1;
            part.EntityData.RandomAppearParamID = a.TryGetProperty("random_appear", out var ra) ? ra.GetInt32() : 0;
            part.EntityData.EntityID = a.GetProperty("entity").GetUInt32();
            part.EntityData.EntityGroupIDs = a.GetProperty("groups").EnumerateArray().Select(x => x.GetUInt32()).ToArray();
            part.EntityData.Variation = a.GetProperty("variation").GetSByte();
            var p = a.GetProperty("position").EnumerateArray().Select(x => x.GetSingle()).ToArray();
            part.Position = new Vector3(p[0], p[1], p[2]);
            part.Scale = Vector3.One;
            part.InstanceID = a.GetProperty("instance").GetInt32();
            map.Parts.Enemies.Add(part);
            if (!map.Models.Enemies.Any(m => m.Name == part.ModelName))
                map.Models.Enemies.Add(new MSB_NR.Model.Enemy { Name = part.ModelName, SibPath = $"N:\\FRPG\\data\\Model\\chr\\{part.ModelName}\\sib\\{part.ModelName}.sib" });
        }
        // random_appear: {part name: RandomAppearParam id}: an original part that now shares its place with one of ours
        if (spec.TryGetProperty("random_appear", out var masks))
            foreach (var m in masks.EnumerateObject()) map.Parts.Enemies.Single(p => p.Name == m.Name).EntityData.RandomAppearParamID = m.Value.GetInt32();
        // own_variation: {part name: variation}: the tile's own boss, until now in every variation
        if (spec.TryGetProperty("own_variation", out var own))
            foreach (var m in own.EnumerateObject()) map.Parts.Enemies.Single(p => p.Name == m.Name).EntityData.Variation = m.Value.GetSByte();
        if (spec.TryGetProperty("clones", out var clones) && clones.GetArrayLength() > 0) Clone(map, clones, name);
        var used = map.Parts.GetEntries().Select(p => p.ModelName).ToHashSet();
        if (spec.GetProperty("keep").ValueKind == JsonValueKind.Array) map.Models.Enemies.RemoveAll(m => !used.Contains(m.Name));
        string mapOut = Path.Combine(output, "map/mapstudio", name + ".msb.dcx");
        Directory.CreateDirectory(Path.GetDirectoryName(mapOut)!);
        map.Write(mapOut);

        var events = EMEVD.Read(spec.GetProperty("emevd").GetString()!);
        bool replace = spec.GetProperty("constructor_mode").GetString() == "replace";
        if (replace) { events.Events.Clear(); events.Events.Add(new EMEVD.Event(0)); }
        var ctor = events.Events.Single(e => e.ID == 0);
        // patch_constructor: {instruction index: args}
        if (spec.TryGetProperty("patch_constructor", out var patch))
            foreach (var i in patch.EnumerateObject())
            {
                var ins = ctor.Instructions[int.Parse(i.Name)]; byte[] args = Convert.FromBase64String(i.Value.GetString()!);
                if (ins.ArgData.Length != args.Length) throw new InvalidDataException("Patched call changes its length in " + name);
                ins.ArgData = args;
            }
        // front: instructions before the map's own first one
        if (spec.TryGetProperty("front", out var front) && front.GetArrayLength() > 0)
        {
            var list = front.EnumerateArray().Select(Ins).ToList();
            ctor.Instructions.InsertRange(0, list);
            foreach (var p in ctor.Parameters) p.InstructionIndex += list.Count;
        }
        foreach (var i in spec.GetProperty("constructor").EnumerateArray()) ctor.Instructions.Add(Ins(i));
        foreach (var e in spec.GetProperty("events").EnumerateArray())
        {
            long id = e.GetProperty("id").GetInt64();
            if (events.Events.Any(x => x.ID == id)) throw new InvalidDataException("Event collision " + id);
            var added = new EMEVD.Event(id);
            if (e.TryGetProperty("rest", out var rest)) added.RestBehavior = (EMEVD.Event.RestBehaviorType)rest.GetInt32();
            foreach (var i in e.GetProperty("instructions").EnumerateArray()) added.Instructions.Add(Ins(i));
            events.Events.Add(added);
        }
        string evOut = Path.Combine(output, "event", name + ".emevd.dcx");
        Directory.CreateDirectory(Path.GetDirectoryName(evOut)!);
        events.Compression = DCX.Type.DCX_KRAK;
        events.Write(evOut);
    }
}
