using System.Text.Json;
using SoulsFormats;

// Append reviewed native receiver protocol to player a00 TAE, retaining source
// clip durations. This stages a prototype; alignment and release require play.
static class NrReceiverTae
{
    static string Signature(TAE.Animation a) => JsonSerializer.Serialize(new {
        a.ID, a.AnimFileName, header = a.MiniHeader.Type,
        events = a.Events.Select(e => new { e.Type, e.StartTime, e.EndTime, e.Unk04,
            bytes = Convert.ToHexString(e.GetParameterBytes(false).Reverse().SkipWhile(b => b == 0).Reverse().ToArray()) })
            .OrderBy(e => e.StartTime).ThenBy(e => e.Type).ThenBy(e => e.bytes)
    });

    public static int Run(string input, string exportDir, string output, string report, string? familiesPath = null)
    {
        var families = NrReceiverGraph.Families(familiesPath).Select(f => f.family).ToList();
        if (Path.GetFullPath(input) == Path.GetFullPath(output)) throw new InvalidDataException("TAE staging must preserve input");
        var tae = TAE.Read(File.ReadAllBytes(input));
        // Canonical baseline accounts for SoulsFormats event ordering/alignment.
        var before = TAE.Read(tae.Write()).Animations.ToDictionary(a => a.ID, Signature);
        var added = new List<int>();
        foreach (int destination in families.SelectMany(f => Enumerable.Range(f, 5)))
        {
            if (tae.Animations.Any(a => a.ID == destination)) throw new InvalidDataException($"Native TAE collision {destination}");
            int role = destination % 10;
            float duration = role is 3 or 4 ? (role == 3 ? 2.0666666f : 4.6666667f) :
                JsonDocument.Parse(File.ReadAllText(Path.Combine(exportDir, $"{destination}.json"))).RootElement.GetProperty("duration").GetSingle();
            bool release = role == 3;
            var donor = tae.Animations.Single(a => a.ID == 70090 + role);
            var header = new TAE.Animation.AnimMiniHeader.Standard {
                IsLoopByDefault = false, ImportsHKX = false, AllowDelayLoad = false, ImportHKXSourceAnimID = -1
            };
            var animation = new TAE.Animation(destination, header, $"a000_{destination:D6}.hkt");
            var groups = new Dictionary<long, TAE.EventGroup>();
            // Reviewed state protocol only: omit donor damage, sound, camera,
            // effects and unknown native events instead of borrowing bear attacks.
            foreach (var e in donor.Events.Where(e => e.Type == 0 || e.Type == 16 || e.Type == 320))
            {
                float scale = role is 2 or 4 ? 1 : duration / (release ? 2.0666666f : role == 1 ? 1.1666667f : 7.5333333f);
                float start = Math.Min(e.StartTime * scale, duration);
                float end = e.EndTime >= 99 ? 100 : Math.Min(e.EndTime * scale, duration + .1f);
                var copy = new TAE.Event(start, end, e.Type, e.Unk04, e.GetParameterBytes(false), false);
                long groupType = e.Group?.GroupType ?? e.Type;
                if (!groups.TryGetValue(groupType, out var group)) groups[groupType] = group = new TAE.EventGroup(groupType);
                copy.Group = group;
                animation.Events.Add(copy);
            }
            animation.EventGroups.AddRange(groups.Values);
            tae.Animations.Add(animation);
            added.Add(destination);
        }
        tae.Animations.Sort((a, b) => a.ID.CompareTo(b.ID));
        var bytes = tae.Write();
        var after = TAE.Read(bytes).Animations.ToDictionary(a => a.ID, Signature);
        foreach (var old in before)
            if (!after.TryGetValue(old.Key, out var actual) || actual != old.Value)
                throw new InvalidDataException($"Existing native player TAE changed: {old.Key}");
        File.WriteAllBytes(output, bytes);
        File.WriteAllText(report, JsonSerializer.Serialize(new { status = "STAGED_PROTOCOL_PROTOTYPE_NOT_INSTALLED", added,
            preserved_animations = before.Count, remaining = "source release/death timing and player control require paired gameplay" }, new JsonSerializerOptions {WriteIndented = true}));
        Console.WriteLine($"Staged {added.Count} receiver TAE records; preserved {before.Count}");
        return 0;
    }
}
