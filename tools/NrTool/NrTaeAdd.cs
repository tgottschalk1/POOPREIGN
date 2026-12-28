// tae-event-bytes <tae> <anim id> <event type>: each such event's time range and raw parameter bytes (to find a field).
// tae-add-anims <in.tae> <spec.json> <out.tae>: appends animations (MHW hunter clips etc.) to a player TAE:
//   {"anims": [{"id": 701152, "file": "a000_701152.hkt", "events": [{"type": 1, "start": 0.6, "end": 0.77,
//     "donor_tae": "<path>", "donor_anim": 30000, "donor_type": 1, "patch_i32": {"8": 100}}]}]}
//   Each event copies the parameter bytes of the donor animation's first event of that type and patches 32-bit ints
//   at byte offsets. Existing animations are never changed (ids already present are skipped),
//   unless the entry says "extend": true, which adds its events to that animation.
using System.Text.Json;
using SoulsFormats;

static class NrTaeAdd
{
    public static int Bytes(string path, int animId, int type)
    {
        var tae = TAE.Read(File.ReadAllBytes(path));
        foreach (var a in tae.Animations.Where(a => a.ID == animId))
            foreach (var e in a.Events.Where(e => e.Type == type))
                Console.WriteLine($"{a.ID} type {e.Type} {e.StartTime:0.000}-{e.EndTime:0.000} unk04 {e.Unk04} group {e.Group?.GroupType} " +
                                  Convert.ToHexString(e.GetParameterBytes(false)));
        return 0;
    }

    public static int Add(string input, string specPath, string output)
    {
        var tae = TAE.Read(File.ReadAllBytes(input));
        using var doc = JsonDocument.Parse(File.ReadAllText(specPath));
        var donors = new Dictionary<string, TAE>();
        int added = 0;
        foreach (var a in doc.RootElement.GetProperty("anims").EnumerateArray())
        {
            int id = a.GetProperty("id").GetInt32();
            // "extend": true - only add the listed events to an animation that is already there
            var old = a.TryGetProperty("extend", out var ext) && ext.GetBoolean() ? tae.Animations.Single(x => x.ID == id) : null;
            if (old == null && tae.Animations.Any(x => x.ID == id)) continue;
            var header = new TAE.Animation.AnimMiniHeader.Standard { IsLoopByDefault = a.TryGetProperty("loop", out var lp) && lp.GetBoolean(),
                                                                     ImportsHKX = false, AllowDelayLoad = false, ImportHKXSourceAnimID = -1 };
            var anim = old ?? new TAE.Animation(id, header, a.GetProperty("file").GetString()!);
            var groups = anim.EventGroups.GroupBy(g => g.GroupType).ToDictionary(g => g.Key, g => g.First());
            var had = groups.Values.ToHashSet();
            // "copy_events_from": {"tae": path, "anim": id} - all events of a donor animation (state / cancel protocol)
            if (a.TryGetProperty("copy_events_from", out var cf))
            {
                string dp0 = cf.GetProperty("tae").GetString()!;
                if (!donors.TryGetValue(dp0, out var d0)) donors[dp0] = d0 = TAE.Read(File.ReadAllBytes(dp0));
                foreach (var src in d0.Animations.Single(x => x.ID == cf.GetProperty("anim").GetInt32()).Events)
                {
                    var ev = new TAE.Event(src.StartTime, src.EndTime, src.Type, src.Unk04, src.GetParameterBytes(false).ToArray(), false);
                    long gt = src.Group?.GroupType ?? src.Type;
                    if (!groups.TryGetValue(gt, out var g)) groups[gt] = g = new TAE.EventGroup(gt);
                    ev.Group = g;
                    anim.Events.Add(ev);
                }
            }
            if (a.TryGetProperty("events", out var evs))
                foreach (var e in evs.EnumerateArray())
                {
                    string dp = e.GetProperty("donor_tae").GetString()!;
                    if (!donors.TryGetValue(dp, out var donor)) donors[dp] = donor = TAE.Read(File.ReadAllBytes(dp));
                    int dtype = e.GetProperty("donor_type").GetInt32();
                    var src = donor.Animations.Single(x => x.ID == e.GetProperty("donor_anim").GetInt32()).Events.Where(x => x.Type == dtype).ElementAt(e.TryGetProperty("donor_nth", out var nth) ? nth.GetInt32() : 0);
                    var bytes = src.GetParameterBytes(false).ToArray();
                    if (e.TryGetProperty("patch_i32", out var patch))
                        foreach (var p in patch.EnumerateObject())
                            BitConverter.GetBytes(p.Value.GetInt32()).CopyTo(bytes, int.Parse(p.Name));
                    var ev = new TAE.Event(e.GetProperty("start").GetSingle(), e.GetProperty("end").GetSingle(), src.Type, src.Unk04, bytes, false);
                    long gt = src.Group?.GroupType ?? src.Type;
                    if (!groups.TryGetValue(gt, out var g)) groups[gt] = g = new TAE.EventGroup(gt);
                    ev.Group = g;
                    anim.Events.Add(ev);
                }
            anim.EventGroups.AddRange(groups.Values.Where(g => !had.Contains(g)));
            if (old == null) tae.Animations.Add(anim);
            added++;
        }
        tae.Animations.Sort((x, y) => x.ID.CompareTo(y.ID));
        var outBytes = tae.Write();
        if (TAE.Read(outBytes).Animations.Count != tae.Animations.Count) throw new InvalidDataException("TAE did not round-trip");
        File.WriteAllBytes(output, outBytes);
        Console.WriteLine($"tae-add-anims: +{added} animations -> {output}");
        return 0;
    }
}
