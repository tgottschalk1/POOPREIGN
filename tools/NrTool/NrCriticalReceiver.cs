// Append receiver support without regenerating working attacks, grabs, audio or FX.
using System.Text.Json;
using HKLib.hk2018;
using SoulsFormats;

static class NrCriticalReceiver
{
    public static int Run(string behavior, string animations, string nativeTemplate, string config, string report)
    {
        using var doc = JsonDocument.Parse(File.ReadAllText(config));
        var ser = NrHavok.Serializer();
        var bnd = BND4.Read(DCX.Decompress(File.ReadAllBytes(behavior), out DCX.Type compression).ToArray());
        var entry = bnd.Files.Single(f => f.ID == 7000501);
        var root = ser.Read(new MemoryStream(entry.Bytes.ToArray()));
        var nodes = BehInfo.Walk(root).OfType<CustomManualSelectorGenerator>().ToList();
        var tae = TaeDump.Load(animations);
        var baseline = TAE.Read(tae.Write());
        var native = TaeDump.Load(nativeTemplate);
        var changes = new List<object>();
        var changedClips = new HashSet<int>();
        bool repair = doc.RootElement.TryGetProperty("repair_observed_aliases", out var repairFlag) && repairFlag.GetBoolean();
        foreach (var state in doc.RootElement.GetProperty("states").EnumerateArray())
        {
            int from = state.GetProperty("from").GetInt32();
            int id = state.GetProperty("state").GetInt32();
            int clip = state.GetProperty("clip").GetInt32();
            int protocol = state.GetProperty("protocol").GetInt32();
            float speed = state.GetProperty("speed").GetSingle();
            if (!float.IsFinite(speed) || speed <= 0 || speed > 4 || (!repair && tae.Animations.Any(a => a.ID == id)))
                throw new InvalidDataException("Invalid or already installed receiver state");
            var target = tae.Animations.Single(a => a.ID == clip);
            if (!changedClips.Add(clip)) throw new InvalidDataException("Duplicate source receiver adaptation");
            var donor = native.Animations.Single(a => a.ID == protocol);
            var matches = nodes.Where(c => c.m_animId == from).ToList();
            if (matches.Count == 0) throw new InvalidDataException($"Missing native receiver {from}");
            foreach (var node in matches)
            {
                node.m_animId = id;
                foreach (var generator in node.m_generators.OfType<hkbClipGenerator>())
                {
                    generator.m_animationName = $"a{clip / 1000000:000}_{clip % 1000000:000000}";
                    generator.m_playbackSpeed = speed;
                }
            }
            // Receiver protocol timings are on the retimed native clock. Source
            // visual/audio events retain their relative timing after adaptation.
            if (!repair) foreach (var e in target.Events) { e.StartTime /= speed; e.EndTime /= speed; }
            target.Events.RemoveAll(e => e.Type == 0 || e.Type == 67);
            target.EventGroups.RemoveAll(g => !target.Events.Any(e => e.Group == g));
            foreach (var e in donor.Events.Where(e => e.Type == 0 || e.Type == 67))
            {
                var group = new TAE.EventGroup(e.Group?.GroupType ?? e.Type);
                target.Events.Add(new TAE.Event(e.StartTime, e.EndTime, e.Type, e.Unk04,
                    e.GetParameterBytes(false).ToArray(), false) { Group = group });
                target.EventGroups.Add(group);
            }
            if (repair) {
                var old = tae.Animations.SingleOrDefault(a => a.ID == id);
                if (old != null) tae.Animations.Remove(old);
                changedClips.Add(id);
            }
            tae.Animations.Add(new TAE.Animation(id, new TAE.Animation.AnimMiniHeader.ImportOtherAnim {
                ImportFromAnimID = clip, Unknown = 0 }, $"a{clip / 1000000:000}_{clip % 1000000:000000}.hkt"));
            changes.Add(new { from, id, clip, protocol, speed, selectors = matches.Count });
        }
        using (var ms = new MemoryStream()) { ser.Write(root, ms); entry.Bytes = ms.ToArray(); }
        var check = BehInfo.Walk(ser.Read(new MemoryStream(entry.Bytes.ToArray()))).OfType<CustomManualSelectorGenerator>().ToList();
        if (check.Count != nodes.Count) throw new InvalidDataException("Receiver graph structure changed");
        tae.Animations.Sort((a, b) => a.ID.CompareTo(b.ID));
        var bytes = tae.Write();
        var verified = TAE.Read(bytes);
        if (verified.Animations.Count != tae.Animations.Count) throw new InvalidDataException("Receiver TAE readback failed");
        foreach (var original in baseline.Animations.Where(a => !changedClips.Contains((int)a.ID)))
        {
            var actual = verified.Animations.Single(a => a.ID == original.ID);
            static IEnumerable<TAE.Event> Ordered(TAE.Animation a) => a.Events.OrderBy(e => e.Type).ThenBy(e => e.StartTime).ThenBy(e => e.EndTime);
            if (actual.Events.Count != original.Events.Count) throw new InvalidDataException($"Unrelated events changed: {original.ID}");
            foreach (var pair in Ordered(original).Zip(Ordered(actual)))
            {
                var a = pair.First; var b = pair.Second;
                var ap = a.GetParameterBytes(false); var bp = b.GetParameterBytes(false);
                int common = Math.Min(ap.Length, bp.Length);
                if (a.Type != b.Type || a.Unk04 != b.Unk04 || a.StartTime != b.StartTime || a.EndTime != b.EndTime ||
                    !ap.AsSpan(0, common).SequenceEqual(bp.AsSpan(0, common)) || Math.Abs(ap.Length - bp.Length) >= 16 ||
                    ap.Skip(common).Any(v => v != 0) || bp.Skip(common).Any(v => v != 0))
                    throw new InvalidDataException($"Unrelated combat/grab/audio/FX event changed: {original.ID}");
            }
        }
        var ani = BND4.Read(DCX.Decompress(File.ReadAllBytes(animations), out DCX.Type aniCompression).ToArray());
        ani.Files.Single(f => f.ID == 5000000).Bytes = bytes;
        File.WriteAllBytes(behavior, DCX.Compress(bnd.Write(), compression).ToArray());
        File.WriteAllBytes(animations, DCX.Compress(ani.Write(), aniCompression).ToArray());
        File.WriteAllText(report, JsonSerializer.Serialize(new { status = "STAGED_PENDING_GAMEPLAY", changes },
            new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Adapted {changes.Count} native receiver states with original source poses");
        return 0;
    }
}
