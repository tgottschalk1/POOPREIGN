// dump <tae> <out.json>                      every animation's events: index, type, times, parameter bytes
// section <base.tae> <spec.json> <out.tae>   a section that holds only the animations of the spec (the rest falls back to the weapon class):
//   {"donors": {"name": tae}, "anims": {"<id>": {"clip": n, "loop": b, "events": [[donor, anim, index, start, end, {"offset": int}], ...]}}}
// graph <in.hkx> <spec.json> <out.hkx>       {"copies": [{"from": 23, "to": 940, "anims": [ids]}]}: selectors that list a023_x also get a940_x
using System.Reflection;
using System.Text.Json;
using HKLib.hk2018;
using SoulsFormats;

JsonDocument Doc(string p) => JsonDocument.Parse(File.ReadAllText(p));
switch (args[0])
{
    case "dump":
    {
        var d = TAE.Read(File.ReadAllBytes(args[1]));
        File.WriteAllText(args[2], JsonSerializer.Serialize(d.Animations.ToDictionary(a => a.ID.ToString(), a => new
        {
            loop = a.MiniHeader is TAE.Animation.AnimMiniHeader.Standard h && h.IsLoopByDefault,
            clip = a.MiniHeader is TAE.Animation.AnimMiniHeader.Standard k && k.ImportsHKX ? k.ImportHKXSourceAnimID : -1,
            events = a.Events.Select(e => new object[] { e.Type, e.StartTime, e.EndTime, Convert.ToHexString(e.GetParameterBytes(false)) })
        })));
        return 0;
    }
    case "section":
    {
        var tae = TAE.Read(File.ReadAllBytes(args[1])); using var doc = Doc(args[2]);
        var donors = doc.RootElement.GetProperty("donors").EnumerateObject().ToDictionary(p => p.Name, p => TAE.Read(File.ReadAllBytes(p.Value.GetString()!)).Animations.ToDictionary(a => a.ID));
        var names = tae.Animations.ToDictionary(a => a.ID, a => a.AnimFileName); tae.Animations.Clear();
        foreach (var p in doc.RootElement.GetProperty("anims").EnumerateObject().OrderBy(p => long.Parse(p.Name)))
        {
            long id = long.Parse(p.Name);
            var a = new TAE.Animation(id, new TAE.Animation.AnimMiniHeader.Standard { IsLoopByDefault = p.Value.GetProperty("loop").GetBoolean(), ImportsHKX = true, AllowDelayLoad = false, ImportHKXSourceAnimID = p.Value.GetProperty("clip").GetInt32() }, names[id]);
            var groups = new Dictionary<long, TAE.EventGroup>();
            foreach (var e in p.Value.GetProperty("events").EnumerateArray())
            {
                var s = donors[e[0].GetString()!][e[1].GetInt64()].Events[e[2].GetInt32()]; var data = s.GetParameterBytes(false).ToArray();
                foreach (var x in e[5].EnumerateObject()) BitConverter.GetBytes(x.Value.GetInt32()).CopyTo(data, int.Parse(x.Name));
                long gt = s.Group?.GroupType ?? s.Type; if (!groups.TryGetValue(gt, out var g)) groups[gt] = g = new TAE.EventGroup(gt);
                a.Events.Add(new TAE.Event(e[3].GetSingle(), e[4].GetSingle(), s.Type, s.Unk04, data, false) { Group = g });
            }
            a.EventGroups.AddRange(groups.Values); tae.Animations.Add(a);
        }
        var bytes = tae.Write(); if (TAE.Read(bytes).Animations.Count != tae.Animations.Count) throw new InvalidDataException("TAE did not round-trip");
        File.WriteAllBytes(args[3], bytes); Console.WriteLine($"section: {tae.Animations.Count} animations -> {args[3]}"); return 0;
    }
    case "graph":
    {
        var ser = NrHavok.Serializer(); var root = ser.Read(new MemoryStream(File.ReadAllBytes(args[1]))); using var doc = Doc(args[2]);
        var clone = typeof(object).GetMethod("MemberwiseClone", BindingFlags.Instance | BindingFlags.NonPublic)!;
        var all = BehInfo.Walk(root).OfType<CustomManualSelectorGenerator>().ToList(); int added = 0, before = all.Sum(c => c.m_generators.Count);
        foreach (var k in doc.RootElement.GetProperty("copies").EnumerateArray())
        {
            string to = $"a{k.GetProperty("to").GetInt32():D3}_", from = $"a{k.GetProperty("from").GetInt32():D3}_"; var found = new HashSet<string>();
            var want = k.GetProperty("anims").EnumerateArray().Select(x => $"{from}{x.GetInt32():D6}").ToHashSet();
            foreach (var c in all)
            {
                var clips = c.m_generators.OfType<hkbClipGenerator>().ToList();
                if (clips.Any(g => g.m_animationName?.StartsWith(to) == true)) throw new InvalidDataException($"{to} is taken: {c.m_name}");
                foreach (var g in clips.Where(g => g.m_animationName != null && want.Contains(g.m_animationName)).GroupBy(g => g.m_animationName).Select(x => x.First()))
                {
                    var n = (hkbClipGenerator)clone.Invoke(g, null)!; found.Add(g.m_animationName!); n.m_animationName = g.m_animationName!.Replace(from, to); n.m_name = g.m_name?.Replace(from, to); c.m_generators.Add(n); added++;
                }
            }
            if (found.Count != want.Count) throw new InvalidDataException("not in the graph: " + string.Join(" ", want.Except(found)));
        }
        using var ms = new MemoryStream(); ser.Write(root, ms); var bytes = ms.ToArray();
        int now = BehInfo.Walk(NrHavok.Serializer().Read(new MemoryStream(bytes))).OfType<CustomManualSelectorGenerator>().Sum(c => c.m_generators.Count);
        if (now != before + added) throw new InvalidDataException($"graph re-read: {now} clips, expected {before + added}");
        File.WriteAllBytes(args[3], bytes); Console.WriteLine($"graph: +{added} clip generators -> {args[3]}"); return 0;
    }
    case "clips":     // <graph.hkx> <prefix> ...: how many generators play a clip with that prefix
    {
        var names = BehInfo.Walk(NrHavok.Serializer().Read(new MemoryStream(File.ReadAllBytes(args[1])))).OfType<hkbClipGenerator>().Select(g => g.m_animationName ?? "").ToList();
        foreach (var p in args[2..]) Console.WriteLine($"{p} {names.Count(n => n.StartsWith(p))}"); return 0;
    }
}
throw new ArgumentException(args[0]);
