using System.Reflection;
using System.Text.Json;
using HKLib.hk2018;

// Stages native paired-receiver slots without replacing any existing slot.
static class NrReceiverGraph
{
    internal static T Copy<T>(T source) where T : class, new()
    {
        var result = new T();
        foreach (var field in typeof(T).GetFields(BindingFlags.Public | BindingFlags.Instance))
            field.SetValue(result, field.GetValue(source));
        return result;
    }

    static string Signature(CustomManualSelectorGenerator c) => JsonSerializer.Serialize(new {
        c.m_name, c.m_animId, c.m_offsetType, c.m_enableTae, c.m_enableScript,
        c.m_animeEndEventType, basePose = NrHavok.IsBasePoseAnim(c),
        clips = c.m_generators.OfType<hkbClipGenerator>().Select(g => new { g.m_animationName, g.m_mode })
    });

    // families.json: {"families": [{"family": 70980, "dead_start": 2.4666667}, ...]}; default = the Chained Ogre pair.
    internal static List<(int family, float deadStart)> Families(string? path) =>
        path == null ? new() { (70980, 2.4666667f), (70990, 1.9666667f) }
        : JsonDocument.Parse(File.ReadAllText(path)).RootElement.GetProperty("families").EnumerateArray()
            .Select(f => (f.GetProperty("family").GetInt32(), f.GetProperty("dead_start").GetSingle())).ToList();

    public static int Run(string input, string output, string report, string? familiesPath = null)
    {
        var families = Families(familiesPath);
        if (Path.GetFullPath(input) == Path.GetFullPath(output))
            throw new InvalidDataException("Receiver graph staging must not overwrite its input");
        var serializer = NrHavok.Serializer();
        var root = serializer.Read(new MemoryStream(File.ReadAllBytes(input)));
        var objects = BehInfo.Walk(root);
        var before = objects.OfType<CustomManualSelectorGenerator>().ToDictionary(c => c.m_name ?? throw new InvalidDataException("Unnamed player slot"), Signature);
        var added = new List<int>();
        foreach (var (destination, deadStart) in families)
        foreach (var role in new[] { ("Throw70090_CMSG", destination), ("ThrowDeath70090_CMSG", destination + 1),
            ("ThrowDeathIdle70090_CMSG", destination + 2), ("ThrowEscape70090_CMSG", destination + 3),
            ("ThrowDefHold70090_CMSG", destination + 4) })
        {
            if (objects.OfType<CustomManualSelectorGenerator>().Any(c => c.m_animId == role.Item2))
                throw new InvalidDataException($"Native receiver collision {role.Item2}");
            var source = objects.OfType<CustomManualSelectorGenerator>().Single(c => c.m_name == role.Item1);
            var blend = objects.OfType<hkbBlenderGenerator>().Single(b => b.m_children.Any(ch => ReferenceEquals(ch.m_generator, source)));
            var sourceChild = blend.m_children.Single(ch => ReferenceEquals(ch.m_generator, source));
            if (sourceChild.m_weight != 70090 || blend.m_flags != 16)
                throw new InvalidDataException("Unexpected native receiver ID-weighted blend protocol");
            var receiver = Copy(source);
            receiver.m_name = source.m_name.Replace("70090", destination.ToString());
            receiver.m_animId = role.Item2;
            receiver.m_generators = source.m_generators.Select(g => {
                if (g is not hkbClipGenerator clip) throw new InvalidDataException("Unsupported receiver child");
                var copied = Copy(clip);
                // Interruption escape retains native player recovery. Original
                // Sekiro +1 clips are death branches, not escape animations.
                if (role.Item2 == destination + 3) return (hkbGenerator?)copied;
                int clipId = role.Item2 == destination + 4 ? destination : role.Item2;
                copied.m_animationName = $"a000_{clipId:D6}";
                if (copied.m_name != null && clip.m_animationName != null)
                    copied.m_name = copied.m_name.Replace(clip.m_animationName, copied.m_animationName);
                if (role.Item2 == destination + 2 || role.Item2 == destination + 4)
                {
                    copied.m_playbackSpeed = 0;
                    copied.m_startTime = role.Item2 == destination + 2 ? deadStart : 0;
                }
                return (hkbGenerator?)copied;
            }).ToList();
            NrHavok.SetBasePoseAnim(receiver, NrHavok.IsBasePoseAnim(source));
            var child = Copy(sourceChild);
            child.m_weight = destination;
            child.m_generator = receiver;
            blend.m_children.Add(child);
            added.Add(role.Item2);
        }
        using var stream = new MemoryStream();
        serializer.Write(root, stream);
        var verified = BehInfo.Walk(serializer.Read(new MemoryStream(stream.ToArray())))
            .OfType<CustomManualSelectorGenerator>().ToDictionary(c => c.m_name ?? throw new InvalidDataException("Unnamed player slot"), Signature);
        foreach (var pair in before)
            if (!verified.TryGetValue(pair.Key, out var value) || value != pair.Value)
                throw new InvalidDataException($"Existing player slot changed: {pair.Key}");
        if (verified.Count != before.Count + added.Count) throw new InvalidDataException("Receiver count mismatch");
        File.WriteAllBytes(output, stream.ToArray());
        File.WriteAllText(report, JsonSerializer.Serialize(new { status = "STAGED_NOT_INSTALLED", added,
            preserved_existing_slots = before.Count, remaining = "source grab integration and gameplay; interruption escape uses native recovery" }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Staged {added.Count} receiver slots; preserved {before.Count} existing slots");
        return 0;
    }
}
