// A new player weapon class out of an existing one (docs/BLOCK_AND_VIKING_WEAPONS.md), the way the base build classes 70 / 71 are made.
//
// tae-section-copy <in.tae> <from> <spec.json> <out.tae>
//   Every animation keeps its events and plays the clip of the old class (ImportsHKX from <from>_xxxxxx).
//   spec {"<anim id>": {"clip": source animation id, "events_from"?: anim id, "warp"?: [[old s, new s], ...], "judge"?: n,
//         "drop"?: [event types], "hide"?: [from s, to s]}, "hide_donor": a00 tae}: another clip, with the events' times moved along the piecewise linear warp.
// graph-section-copy <in graph.hkx> <from> <to> <out graph.hkx>
//   Every selector that lists a clip of the old class also gets one named for the new class.
using System.Reflection;
using System.Text.Json;
using HKLib.hk2018;
using SoulsFormats;

static class NrSectionCopy
{
    public static int Tae(string input, int from, string specPath, string output)
    {
        var tae = TAE.Read(File.ReadAllBytes(input));
        using var doc = JsonDocument.Parse(File.ReadAllText(specPath));
        var spec = doc.RootElement.EnumerateObject().Where(p => p.Name != "hide_donor").ToDictionary(p => long.Parse(p.Name), p => p.Value);
        foreach (var id in spec.Keys) if (tae.Animations.All(a => a.ID != id)) throw new InvalidDataException($"no animation {id}");
        var bytesOf = tae.Animations.ToDictionary(a => a.ID, a => a.Events.Select(e => (e.StartTime, e.EndTime, e.Type, e.Unk04, Data: e.GetParameterBytes(false).ToArray(), Group: e.Group?.GroupType)).ToList());
        int borrowed = 0, own = 0;
        for (int i = 0; i < tae.Animations.Count; i++)
        {
            var a = tae.Animations[i];
            if (spec.TryGetValue(a.ID, out var s))
            {
                var header = new TAE.Animation.AnimMiniHeader.Standard { IsLoopByDefault = false, ImportsHKX = true, AllowDelayLoad = false, ImportHKXSourceAnimID = s.GetProperty("clip").GetInt32() };
                var n = new TAE.Animation(a.ID, header, a.AnimFileName);
                var warp = s.TryGetProperty("warp", out var w) ? w.EnumerateArray().Select(k => (Old: k[0].GetSingle(), New: k[1].GetSingle())).ToList() : null;
                var drop = s.TryGetProperty("drop", out var dr) ? dr.EnumerateArray().Select(x => x.GetInt32()).ToHashSet() : new HashSet<int>();
                float At(float t)
                {
                    if (warp == null) return t;
                    for (int k = 1; k < warp.Count; k++)
                        if (t <= warp[k].Old) return warp[k - 1].New + (t - warp[k - 1].Old) * (warp[k].New - warp[k - 1].New) / (warp[k].Old - warp[k - 1].Old);
                    return warp[^1].New + (t - warp[^1].Old);
                }
                var groups = new Dictionary<long, TAE.EventGroup>();
                foreach (var e in bytesOf[s.TryGetProperty("events_from", out var ef) ? ef.GetInt64() : a.ID])
                {
                    if (drop.Contains(e.Type)) continue;
                    var data = e.Data.ToArray();
                    if (e.Type == 1 && s.TryGetProperty("judge", out var j)) BitConverter.GetBytes(j.GetInt32()).CopyTo(data, 8);
                    float start = At(e.StartTime), end = Math.Max(start + 1 / 30f, At(e.EndTime));
                    var ev = new TAE.Event(start, end, e.Type, e.Unk04, data, false);
                    long gt = e.Group ?? e.Type;
                    if (!groups.TryGetValue(gt, out var g)) groups[gt] = g = new TAE.EventGroup(gt);
                    ev.Group = g; n.Events.Add(ev);
                }
                if (s.TryGetProperty("hide", out var hide))     // the right-hand weapon is not drawn: native event 710 of a00 50000
                {
                    var donor = TAE.Read(File.ReadAllBytes(doc.RootElement.GetProperty("hide_donor").GetString()!)).Animations.First(x => x.ID == 50000).Events.First(x => x.Type == 710);
                    var g = new TAE.EventGroup(710); var ev = new TAE.Event(hide[0].GetSingle(), hide[1].GetSingle(), 710, donor.Unk04, donor.GetParameterBytes(false).ToArray(), false) { Group = g };
                    n.Events.Add(ev); n.EventGroups.Add(g);
                }
                n.EventGroups.AddRange(groups.Values);
                tae.Animations[i] = n; own++;
            }
            else if (a.MiniHeader is TAE.Animation.AnimMiniHeader.Standard h && !h.ImportsHKX)
            {
                h.ImportsHKX = true; h.ImportHKXSourceAnimID = checked(from * 1000000 + (int)a.ID); borrowed++;
            }
        }
        var bytes = tae.Write();
        if (TAE.Read(bytes).Animations.Count != tae.Animations.Count) throw new InvalidDataException("TAE did not round-trip");
        File.WriteAllBytes(output, bytes);
        Console.WriteLine($"tae-section-copy: {tae.Animations.Count} animations, {borrowed} borrow a{from:D3}'s clips, {own} have their own -> {output}");
        return 0;
    }

    public static int Graph(string input, int from, int to, string output)
    {
        if (Path.GetFullPath(input) == Path.GetFullPath(output)) throw new InvalidDataException("graph-section-copy must not overwrite its input");
        var ser = NrHavok.Serializer();
        var root = ser.Read(new MemoryStream(File.ReadAllBytes(input)));
        string a = $"a{from:D3}_", b = $"a{to:D3}_";
        var clone = typeof(object).GetMethod("MemberwiseClone", BindingFlags.Instance | BindingFlags.NonPublic)!;
        int added = 0, before = 0;
        foreach (var c in BehInfo.Walk(root).OfType<CustomManualSelectorGenerator>().ToList())
        {
            before += c.m_generators.Count;
            var clips = c.m_generators.OfType<hkbClipGenerator>().ToList();
            if (clips.Any(g => g.m_animationName?.StartsWith(b) == true)) throw new InvalidDataException($"class {to} is taken: {c.m_name}");
            foreach (var g in clips.Where(g => g.m_animationName?.StartsWith(a) == true).GroupBy(g => g.m_animationName).Select(x => x.First()))
            {
                var n = (hkbClipGenerator)clone.Invoke(g, null)!;
                n.m_animationName = g.m_animationName!.Replace(a, b);
                n.m_name = g.m_name?.Replace(a, b);
                c.m_generators.Add(n); added++;
            }
        }
        using var ms = new MemoryStream();
        ser.Write(root, ms);
        var bytes = ms.ToArray();
        int now = BehInfo.Walk(NrHavok.Serializer().Read(new MemoryStream(bytes))).OfType<CustomManualSelectorGenerator>().Sum(c => c.m_generators.Count);
        if (now != before + added) throw new InvalidDataException($"graph re-read: {now} clips, expected {before + added}");
        File.WriteAllBytes(output, bytes);
        Console.WriteLine($"graph-section-copy: +{added} clip generators a{to:D3} -> {output}");
        return added > 0 ? 0 : 1;
    }
}
