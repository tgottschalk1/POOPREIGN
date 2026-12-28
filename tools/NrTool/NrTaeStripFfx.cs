using System.Text.Json;
using SoulsFormats;

// tae-strip-ffx <anibnd.dcx> <config.json> <report.json>
// Removes spawn-FFX events (type 96) whose FFX ID is listed, or lies in one of the listed ranges, from an anibnd's TAE
// (binder file 5000000), in place. Every other event is kept byte for byte (checked after writing). Used to make an
// effect install repeatable (strip the previous run's converted ids first) and to drop reviewed stand-in effects.
//   config.json: {"ids": [412000, 4500], "ranges": [[850000000, 850999999]], "types": [96, 118]}
// "types" (default [96]) are the event types whose first payload int is an FFX ID (96 spawn, 118 blade).
static class NrTaeStripFfx
{
    public static int Run(string anibnd, string config, string report)
    {
        using var doc = JsonDocument.Parse(File.ReadAllText(config));
        var ids = doc.RootElement.TryGetProperty("ids", out var i) ? i.EnumerateArray().Select(x => x.GetInt32()).ToHashSet() : new HashSet<int>();
        var ranges = doc.RootElement.TryGetProperty("ranges", out var r)
            ? r.EnumerateArray().Select(x => (lo: x[0].GetInt32(), hi: x[1].GetInt32())).ToList() : new List<(int lo, int hi)>();
        var types = doc.RootElement.TryGetProperty("types", out var ty) ? ty.EnumerateArray().Select(x => x.GetInt32()).ToHashSet() : new HashSet<int> { 96 };
        bool Hit(TAE.Event e)
        {
            if (!types.Contains(e.Type)) return false;
            var raw = e.GetParameterBytes(false);
            if (raw.Length < 4) return false;
            int id = BitConverter.ToInt32(raw, 0);
            return ids.Contains(id) || ranges.Any(g => id >= g.lo && id <= g.hi);
        }
        var binder = BND4.Read(DCX.Decompress(File.ReadAllBytes(anibnd), out DCX.Type compression).ToArray());
        var file = binder.Files.First(f => f.ID == 5000000);
        var tae = TAE.Read(file.Bytes.ToArray());
        int removed = 0, kept = 0;
        var removedIds = new SortedDictionary<int, int>();
        foreach (var a in tae.Animations)
        {
            var drop = a.Events.Where(Hit).ToList();
            foreach (var e in drop)
            {
                int id = BitConverter.ToInt32(e.GetParameterBytes(false), 0);
                removedIds[id] = removedIds.GetValueOrDefault(id) + 1;
                a.Events.Remove(e);
                if (e.Group != null && !a.Events.Any(x => x.Group == e.Group)) a.EventGroups.Remove(e.Group);
            }
            removed += drop.Count;
            kept += a.Events.Count;
        }
        var bytes = tae.Write();
        var check = TAE.Read(bytes);
        if (check.Animations.Sum(a => a.Events.Count) != kept || check.Animations.Any(a => a.Events.Any(Hit)))
            throw new InvalidDataException("TAE readback after stripping does not match");
        file.Bytes = bytes;
        File.WriteAllBytes(anibnd, DCX.Compress(binder.Write(), compression).ToArray());
        File.WriteAllText(report, JsonSerializer.Serialize(new { removed, kept, removed_ids = removedIds.ToDictionary(k => k.Key.ToString(), k => k.Value) },
            new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"tae-strip-ffx: removed {removed} event(s), kept {kept}");
        return 0;
    }
}
