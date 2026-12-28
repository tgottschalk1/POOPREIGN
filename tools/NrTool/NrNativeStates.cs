// Preserve the native state protocol while using a converted character's poses.
using System.Text.Json;
using SoulsFormats;

static class NrNativeStates
{
    public static int Run(string anibnd, string template, string config, string report)
    {
        var tae = TaeDump.Load(anibnd);
        var native = TaeDump.Load(template);
        using var document = JsonDocument.Parse(File.ReadAllText(config));
        var changes = new List<object>();
        var seen = new HashSet<int>();
        foreach (var state in document.RootElement.GetProperty("states").EnumerateArray())
        {
            int id = state.GetProperty("animation").GetInt32();
            int donor = state.GetProperty("native_animation").GetInt32();
            float scale = state.GetProperty("time_scale").GetSingle();
            var types = state.GetProperty("event_types").EnumerateArray().Select(x => x.GetInt32()).ToHashSet();
            if (!seen.Add(id) || !float.IsFinite(scale) || scale <= 0 || scale > 4 ||
                types.Count == 0 || types.Any(x => x != 0 && x != 67))
                throw new InvalidDataException("Invalid native state protocol configuration");
            var target = tae.Animations.Single(a => a.ID == id);
            var source = native.Animations.Single(a => a.ID == donor);
            var events = source.Events.Where(e => types.Contains(e.Type)).ToList();
            if (events.Count == 0) throw new InvalidDataException($"Native state {donor} has no reviewed protocol events");
            target.Events.RemoveAll(e => types.Contains(e.Type));
            target.EventGroups.RemoveAll(g => !target.Events.Any(e => e.Group == g));
            foreach (var e in events)
            {
                var group = new TAE.EventGroup(e.Group?.GroupType ?? e.Type);
                // Open-ended events (end >= 99, "until the clip ends") stay open-ended when retimed.
                var clone = new TAE.Event(e.StartTime * scale, e.EndTime >= 99 ? e.EndTime : e.EndTime * scale, e.Type,
                    e.Unk04, e.GetParameterBytes(false).ToArray(), false) { Group = group };
                target.Events.Add(clone); target.EventGroups.Add(group);
            }
            changes.Add(new { animation = id, native_animation = donor, time_scale = scale, events = events.Count });
        }
        byte[] bytes = tae.Write();
        var check = TAE.Read(bytes);
        foreach (int id in seen)
        {
            var expected = tae.Animations.Single(a => a.ID == id);
            var actual = check.Animations.Single(a => a.ID == id);
            // TAE serialization sorts events by start time. Compare multisets,
            // preserving duplicate counts without depending on insertion order.
            static IEnumerable<string> Signatures(TAE.Animation animation) => animation.Events.Where(e => e.Type == 0 || e.Type == 67).Select(e =>
            {
                // Compare complete payloads; SoulsFormats may append alignment zeros when reading the last block, so
                // trailing zero bytes are ignored (donor payload sizes differ between receiver families).
                var parameters = e.GetParameterBytes(false);
                int length = parameters.Length;
                while (length > 0 && parameters[length - 1] == 0) length--;
                return $"{e.Type}:{BitConverter.SingleToInt32Bits(e.StartTime)}:{BitConverter.SingleToInt32Bits(e.EndTime)}:" +
                       Convert.ToHexString(parameters.AsSpan(0, length));
            }).OrderBy(x => x, StringComparer.Ordinal);
            if (expected.Events.Count != actual.Events.Count || !Signatures(expected).SequenceEqual(Signatures(actual)))
                throw new InvalidDataException($"Native state {id} event readback differs: " +
                    $"expected {string.Join(';', Signatures(expected).Except(Signatures(actual)))}; " +
                    $"actual {string.Join(';', Signatures(actual).Except(Signatures(expected)))}");
        }
        var binder = BND4.Read(DCX.Decompress(File.ReadAllBytes(anibnd), out DCX.Type compression).ToArray());
        binder.Files.Single(f => f.ID == 5000000).Bytes = bytes;
        File.WriteAllBytes(anibnd, DCX.Compress(binder.Write(), compression).ToArray());
        File.WriteAllText(report, JsonSerializer.Serialize(new { changes,
            limitations = "Native protocol events copied byte-for-byte; paired damage, alignment and recovery require gameplay verification." },
            new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Native state protocol: {seen.Count} receiver/stagger animations verified");
        return 0;
    }
}
