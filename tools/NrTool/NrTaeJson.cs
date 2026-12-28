// tae-json <template .tae> <events.json> <chrId> <main anibnd.dcx (entry 5000000 replaced)> <report.json> [extra template .tae...]
// Builds a character TAE for imports without a FromSoftware source TAE (Risk of Rain 2). events.json:
//   {"animations": {"<id>": {"events": [{"type": 1, "start": 0.8, "end": 0.9,
//                                        "set": [{"offset": 8, "i32": 100}], "sample": {"anim": 3024, "judge": 301}}]}}}
// Every event starts from a real native event of the same type (most common payload in the templates, or the
// explicit native sample), then only the listed fields are written. Nothing else is invented.
using System.Text.Json;
using SoulsFormats;

static class NrTaeJson
{
    public static int Run(string templateTae, string eventsPath, string chrId, string mainAnibnd, string reportPath, string[] extraTemplates)
    {
        var tae = TaeDump.Load(templateTae);
        var all = new List<TAE>(new[] { tae }.Concat(extraTemplates.Select(TaeDump.Load)));
        var pool = all.SelectMany(t => t.Animations.Select(a => (t, a))).SelectMany(x => x.a.Events.Select(e => (x.a, e))).ToList();
        (byte[] bytes, long group, int unk04) Shape(int type, JsonElement ev)
        {
            IEnumerable<(TAE.Animation a, TAE.Event e)> candidates = pool.Where(p => p.e.Type == type);
            if (ev.TryGetProperty("sample", out var sample))
            {
                int anim = sample.GetProperty("anim").GetInt32();
                candidates = candidates.Where(p => p.a.ID == anim);
                if (sample.TryGetProperty("judge", out var judge))
                    candidates = candidates.Where(p => BitConverter.ToInt32(p.e.GetParameterBytes(false), 8) == judge.GetInt32());
            }
            var list = candidates.ToList();
            if (list.Count == 0) throw new InvalidDataException($"No native template event of type {type} (sample {ev})");
            var common = list.GroupBy(p => Convert.ToHexString(p.e.GetParameterBytes(false))).OrderByDescending(g => g.Count()).First().First().e;
            long group = list.Where(p => p.e.Group != null).GroupBy(p => p.e.Group.GroupType).OrderByDescending(g => g.Count()).Select(g => g.Key).DefaultIfEmpty(type).First();
            return (common.GetParameterBytes(false).ToArray(), group, common.Unk04);
        }

        using var doc = JsonDocument.Parse(File.ReadAllText(eventsPath));
        string templateChr = tae.SibName.Replace(".sib", "");
        tae.ID = 200000 + int.Parse(chrId[1..]);
        tae.SibName = $"{chrId}.sib";
        tae.Animations.Clear();
        var counts = new Dictionary<int, int>();
        foreach (var entry in doc.RootElement.GetProperty("animations").EnumerateObject())
        {
            int id = int.Parse(entry.Name);
            var header = new TAE.Animation.AnimMiniHeader.Standard { IsLoopByDefault = false, ImportsHKX = false, AllowDelayLoad = false, ImportHKXSourceAnimID = -1 };
            var anim = new TAE.Animation(id, header, $"a{id / 1000000:000}_{id % 1000000:000000}.hkt");
            var groups = new Dictionary<long, TAE.EventGroup>();
            if (entry.Value.TryGetProperty("events", out var events))
                foreach (var ev in events.EnumerateArray())
                {
                    int type = ev.GetProperty("type").GetInt32();
                    var (bytes, groupType, unk04) = Shape(type, ev);
                    if (ev.TryGetProperty("set", out var sets))
                        foreach (var s in sets.EnumerateArray())
                        {
                            int o = s.GetProperty("offset").GetInt32();
                            if (s.TryGetProperty("i32", out var i)) { if (o + 4 > bytes.Length) throw new InvalidDataException($"type {type} offset {o}"); BitConverter.GetBytes(i.GetInt32()).CopyTo(bytes, o); }
                            else if (s.TryGetProperty("f32", out var f)) { if (o + 4 > bytes.Length) throw new InvalidDataException($"type {type} offset {o}"); BitConverter.GetBytes(f.GetSingle()).CopyTo(bytes, o); }
                            else if (s.TryGetProperty("i16", out var h)) { if (o + 2 > bytes.Length) throw new InvalidDataException($"type {type} offset {o}"); BitConverter.GetBytes((short)h.GetInt32()).CopyTo(bytes, o); }
                            else if (s.TryGetProperty("u8", out var b)) { if (o + 1 > bytes.Length) throw new InvalidDataException($"type {type} offset {o}"); bytes[o] = (byte)b.GetInt32(); }
                        }
                    var e = new TAE.Event(ev.GetProperty("start").GetSingle(), ev.GetProperty("end").GetSingle(), type, unk04, bytes, false);
                    if (!groups.TryGetValue(groupType, out var g)) groups[groupType] = g = new TAE.EventGroup(groupType);
                    e.Group = g;
                    anim.Events.Add(e);
                    counts[type] = counts.GetValueOrDefault(type) + 1;
                }
            anim.EventGroups.AddRange(groups.Values);
            tae.Animations.Add(anim);
        }
        tae.Animations.Sort((a, b) => a.ID.CompareTo(b.ID));
        var output = tae.Write();
        var check = TAE.Read(output);
        if (check.Animations.Count != tae.Animations.Count || check.Animations.Sum(a => a.Events.Count) != counts.Values.Sum())
            throw new InvalidDataException("TAE readback mismatch");
        var bnd = BND4.Read(DCX.Decompress(File.ReadAllBytes(mainAnibnd), out DCX.Type dcxType).ToArray());
        var file = bnd.Files.First(f => f.ID == 5000000);
        file.Name = file.Name.Replace(templateChr, chrId);
        file.Bytes = output;
        File.WriteAllBytes(mainAnibnd, DCX.Compress(bnd.Write(), dcxType).ToArray());
        File.WriteAllText(reportPath, JsonSerializer.Serialize(new { animations = check.Animations.Count, events = counts }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"TAE {tae.ID}: {check.Animations.Count} animations, events {string.Join(", ", counts.Select(kv => $"{kv.Key}x{kv.Value}"))}");
        return 0;
    }
}
