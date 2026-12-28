// Inject a native blade VFX event, attached to body or weapon dummy polygons.
// The real native template supplies event group/flags; generated assets stay local.
using System.Text.Json;
using SoulsFormats;

static class NrBladeVfx
{
    public static int Run(string anibnd, string template, string config, string animations, string report)
    {
        using var cfg = JsonDocument.Parse(File.ReadAllText(config));
        using var manifest = JsonDocument.Parse(File.ReadAllText(animations));
        var p = cfg.RootElement;
        int effect = p.GetProperty("effect_id").GetInt32();
        short source = p.GetProperty("dummy_source").GetInt16();
        short bottom = p.GetProperty("base_dummy").GetInt16();
        short top = p.GetProperty("tip_dummy").GetInt16();
        short slot = p.GetProperty("slot").GetInt16();
        if (effect <= 0 || source < 0 || source > 2 || bottom < 0 || top < 0 || slot < 0)
            throw new InvalidDataException("Invalid native blade effect configuration");
        var excluded = p.GetProperty("exclude_animations").EnumerateArray().Select(a => a.GetInt32()).ToHashSet();
        var durations = manifest.RootElement.GetProperty("animations").EnumerateArray()
            .ToDictionary(a => a.GetProperty("id").GetInt32(), a => a.GetProperty("duration").GetSingle());
        var sample = TaeDump.Load(template).Animations.SelectMany(a => a.Events).First(e => e.Type == 118);
        if (sample.GetParameterBytes(false).Length != 16)
            throw new InvalidDataException("Unrecognized native blade event layout");
        var tae = TaeDump.Load(anibnd);
        var modified = new List<long>();
        foreach (var animation in tae.Animations)
        {
            int id = checked((int)animation.ID);
            if (excluded.Contains(id) || !durations.TryGetValue(id, out float duration) || duration <= 0) continue;
            if (animation.Events.Any(e => e.Type == 118 && BitConverter.ToInt16(e.GetParameterBytes(false), 10) == slot))
                throw new InvalidDataException($"Blade VFX slot {slot} already occupied in animation {id}");
            byte[] bytes = sample.GetParameterBytes(false).ToArray();
            BitConverter.GetBytes(effect).CopyTo(bytes, 0);
            BitConverter.GetBytes(source).CopyTo(bytes, 4);
            BitConverter.GetBytes(bottom).CopyTo(bytes, 6);
            BitConverter.GetBytes(top).CopyTo(bytes, 8);
            BitConverter.GetBytes(slot).CopyTo(bytes, 10);
            var group = new TAE.EventGroup(sample.Group?.GroupType ?? 118);
            var added = new TAE.Event(0, duration, 118, sample.Unk04, bytes, false) { Group = group };
            animation.Events.Add(added); animation.EventGroups.Add(group);
            modified.Add(animation.ID);
        }
        var binder = BND4.Read(DCX.Decompress(File.ReadAllBytes(anibnd), out DCX.Type type).ToArray());
        byte[] output = tae.Write();
        var reread = TAE.Read(output);
        if (reread.Animations.Sum(a => a.Events.Count(e => e.Type == 118)) < modified.Count)
            throw new InvalidDataException("Blade event readback failed");
        binder.Files.First(f => f.ID == 5000000).Bytes = output;
        File.WriteAllBytes(anibnd, DCX.Compress(binder.Write(), type).ToArray());
        File.WriteAllText(report, JsonSerializer.Serialize(new { effect, source, bottom, top, slot, modified, excluded,
            limitations = "Native blade event injection only; attachment and death/despawn/reset lifecycle need in-game verification." },
            new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Native blade effect {effect}: {modified.Count} animations, slot {slot}, dummy {bottom}->{top}");
        return 0;
    }
}
