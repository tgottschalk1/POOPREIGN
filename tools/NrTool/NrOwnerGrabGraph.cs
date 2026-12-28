using System.Text.Json;
using HKLib.hk2018;
using SoulsFormats;

// A donor must actually implement attacker, kill, release and hold states.
// Extend its existing ID-weighted selector family for a second original grab.
static class NrOwnerGrabGraph
{
    public static int Run(string binderPath, string reportPath)
    {
        var binder = BND4.Read(DCX.Decompress(File.ReadAllBytes(binderPath), out DCX.Type compression).ToArray());
        var file = binder.Files.Single(f => f.ID == 7000501);
        var serializer = NrHavok.Serializer();
        var root = serializer.Read(new MemoryStream(file.Bytes.ToArray()));
        var objects = BehInfo.Walk(root);
        var slots = objects.OfType<CustomManualSelectorGenerator>().ToList();
        var added = new List<int>();
        for (int offset = 0; offset < 4; offset++)
        {
            int sourceId = 4100 + offset, destinationId = 4110 + offset;
            var matches = slots.Where(c => c.m_animId == sourceId && (c.m_name ?? "").StartsWith("Throw")).ToList();
            if (matches.Count != 1) throw new InvalidDataException($"Donor lacks a unique native grab attacker role {sourceId}");
            if (slots.Any(c => c.m_animId == destinationId)) throw new InvalidDataException($"Owner grab role collision {destinationId}");
            var source = matches.Single();
            var parent = objects.OfType<hkbBlenderGenerator>().Single(b => b.m_children.Any(c => ReferenceEquals(c.m_generator, source)));
            var original = parent.m_children.Single(c => ReferenceEquals(c.m_generator, source));
            if (parent.m_flags != 16 || original.m_weight != 4100) throw new InvalidDataException("Unexpected native owner family selector");
            var copy = NrReceiverGraph.Copy(source);
            copy.m_name = source.m_name!.Replace(sourceId.ToString(), destinationId.ToString());
            copy.m_animId = destinationId;
            copy.m_generators = source.m_generators.Select(g => {
                if (g is not hkbClipGenerator clip) throw new InvalidDataException("Unsupported owner child");
                var result = NrReceiverGraph.Copy(clip);
                result.m_animationName = $"a000_{destinationId:D6}";
                if (result.m_name != null && clip.m_animationName != null)
                    result.m_name = result.m_name.Replace(clip.m_animationName, result.m_animationName);
                return (hkbGenerator?)result;
            }).ToList();
            NrHavok.SetBasePoseAnim(copy, NrHavok.IsBasePoseAnim(source));
            var child = NrReceiverGraph.Copy(original);
            child.m_weight = 4110;
            child.m_generator = copy;
            parent.m_children.Add(child);
            added.Add(destinationId);
        }
        using var stream = new MemoryStream();
        serializer.Write(root, stream);
        var readback = BehInfo.Walk(serializer.Read(new MemoryStream(stream.ToArray()))).OfType<CustomManualSelectorGenerator>().ToList();
        if (readback.Count != slots.Count + 4 || added.Any(id => readback.Count(c => c.m_animId == id) != 1))
            throw new InvalidDataException("Native owner role extension failed readback");
        file.Bytes = stream.ToArray();
        File.WriteAllBytes(binderPath, DCX.Compress(binder.Write(), compression).ToArray());
        File.WriteAllText(reportPath, JsonSerializer.Serialize(new { status = "STAGED_NATIVE_ATTACKER_FAMILIES", added,
            original_slots = slots.Count }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine("Verified native grab owner capability and extended second family");
        return 0;
    }
}
