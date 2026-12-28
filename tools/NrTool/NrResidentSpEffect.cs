// Keep a native SpEffect active for a whole character: TAE event 66 (SpEffect while active)
// spanning every animation except the listed ones (death etc.). Lab spawns do not apply
// NpcParam resident spEffectID slots, so persistent visuals (weapon flames) ride on TAE.
using System.Text.Json;
using SoulsFormats;

static class NrResidentSpEffect
{
    public static int Run(string anibnd, string template, string config, string animations, string report)
    {
        using var cfg = JsonDocument.Parse(File.ReadAllText(config));
        using var manifest = JsonDocument.Parse(File.ReadAllText(animations));
        var p = cfg.RootElement;
        var effects = p.GetProperty("speffects").EnumerateArray().Select(e => e.GetInt32()).ToList();
        if (effects.Count == 0 || effects.Any(e => e <= 0)) throw new InvalidDataException("Invalid resident SpEffect configuration");
        var excluded = p.GetProperty("exclude_animations").EnumerateArray().Select(a => a.GetInt32()).ToHashSet();
        var durations = manifest.RootElement.GetProperty("animations").EnumerateArray()
            .ToDictionary(a => a.GetProperty("id").GetInt32(), a => a.GetProperty("duration").GetSingle());
        var sample = TaeDump.Load(template).Animations.SelectMany(a => a.Events).First(e => e.Type == 66);
        if (sample.GetParameterBytes(false).Length < 4) throw new InvalidDataException("Unrecognized native SpEffect event layout");
        var tae = TaeDump.Load(anibnd);
        int added = 0;
        foreach (var animation in tae.Animations)
        {
            int id = checked((int)animation.ID);
            if (excluded.Contains(id) || !durations.TryGetValue(id, out float duration) || duration <= 0) continue;
            foreach (int effect in effects)
            {
                if (animation.Events.Any(e => e.Type == 66 && BitConverter.ToInt32(e.GetParameterBytes(false), 0) == effect)) continue;
                byte[] bytes = sample.GetParameterBytes(false).ToArray();
                Array.Clear(bytes);
                BitConverter.GetBytes(effect).CopyTo(bytes, 0);
                var group = new TAE.EventGroup(sample.Group?.GroupType ?? 66);
                animation.Events.Add(new TAE.Event(0, duration, 66, sample.Unk04, bytes, false) { Group = group });
                animation.EventGroups.Add(group);
                added++;
            }
        }
        var binder = BND4.Read(DCX.Decompress(File.ReadAllBytes(anibnd), out DCX.Type type).ToArray());
        byte[] output = tae.Write();
        if (TAE.Read(output).Animations.Sum(a => a.Events.Count(e => e.Type == 66 && effects.Contains(BitConverter.ToInt32(e.GetParameterBytes(false), 0)))) < added)
            throw new InvalidDataException("Resident SpEffect event readback failed");
        binder.Files.First(f => f.ID == 5000000).Bytes = output;
        File.WriteAllBytes(anibnd, DCX.Compress(binder.Write(), type).ToArray());
        File.WriteAllText(report, JsonSerializer.Serialize(new { effects, added, excluded },
            new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Resident SpEffects {string.Join(",", effects)}: {added} events");
        return 0;
    }
}
