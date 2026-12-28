// Persistent dummy-attached effects: native TAE event 96 (spawn FFX, follow dummy) spanning
// every animation except excluded ones. Payload layout comes from a real native sample event
// (FFX ID / dummy offsets located by the sample's own values) so only those two fields change.
using System.Text.Json;
using SoulsFormats;

static class NrResidentFfx
{
    public static int Run(string anibnd, string template, string config, string animations, string report)
    {
        using var cfg = JsonDocument.Parse(File.ReadAllText(config));
        using var manifest = JsonDocument.Parse(File.ReadAllText(animations));
        var p = cfg.RootElement;
        int sampleAnim = p.GetProperty("template_animation").GetInt32(), sampleFfx = p.GetProperty("template_ffx").GetInt32(),
            sampleDummy = p.GetProperty("template_dummy").GetInt32();
        var points = p.GetProperty("effects").EnumerateArray().Select(e => (ffx: e.GetProperty("ffx").GetInt32(), dummy: e.GetProperty("dummy").GetInt32())).ToList();
        var excluded = p.GetProperty("exclude_animations").EnumerateArray().Select(a => a.GetInt32()).ToHashSet();
        var durations = manifest.RootElement.GetProperty("animations").EnumerateArray()
            .ToDictionary(a => a.GetProperty("id").GetInt32(), a => a.GetProperty("duration").GetSingle());
        var sample = TaeDump.Load(template).Animations.Single(a => a.ID == sampleAnim).Events
            .First(e => e.Type == 96 && BitConverter.ToInt32(e.GetParameterBytes(false), 0) == sampleFfx);
        var raw = sample.GetParameterBytes(false);
        int dummyOffset = -1;
        for (int i = 4; i + 4 <= raw.Length; i += 4)
            if (BitConverter.ToInt32(raw, i) == sampleDummy) { dummyOffset = i; break; }
        if (dummyOffset < 0) throw new InvalidDataException("Native FFX sample dummy field not found");
        var tae = TaeDump.Load(anibnd);
        int added = 0;
        foreach (var animation in tae.Animations)
        {
            int id = checked((int)animation.ID);
            if (excluded.Contains(id) || !durations.TryGetValue(id, out float duration) || duration <= 0) continue;
            foreach (var (ffx, dummy) in points)
            {
                byte[] bytes = raw.ToArray();
                BitConverter.GetBytes(ffx).CopyTo(bytes, 0);
                BitConverter.GetBytes(dummy).CopyTo(bytes, dummyOffset);
                var group = new TAE.EventGroup(sample.Group?.GroupType ?? 96);
                animation.Events.Add(new TAE.Event(0, duration, 96, sample.Unk04, bytes, false) { Group = group });
                animation.EventGroups.Add(group);
                added++;
            }
        }
        var binder = BND4.Read(DCX.Decompress(File.ReadAllBytes(anibnd), out DCX.Type type).ToArray());
        byte[] output = tae.Write();
        if (TAE.Read(output).Animations.Sum(a => a.Events.Count(e => e.Type == 96)) < added) throw new InvalidDataException("FFX event readback failed");
        binder.Files.First(f => f.ID == 5000000).Bytes = output;
        File.WriteAllBytes(anibnd, DCX.Compress(binder.Write(), type).ToArray());
        File.WriteAllText(report, JsonSerializer.Serialize(new { added, dummyOffset, points = points.Select(x => new { x.ffx, x.dummy }) },
            new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Resident FFX: {added} events (dummy field offset {dummyOffset})");
        return 0;
    }
}
