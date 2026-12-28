// nr-graph-remap <behbnd.dcx (in place)> <graph_map.json> <boss clip dir (a0XX_00YYYY.hkx)> <report.json>
// Re-points the shared enemy graph (Behaviors\c9997.hkx, entry 7000501) at the boss's own animations:
//   1. roles: every CustomManualSelectorGenerator whose animId is an NR role id in graph_map.json gets the boss id as
//      animId and all its clip generators renamed to the boss clip (a000_<boss id>);
//   2. event slots: boss clips that no role uses go into the generic Event2xxxx CMSGs (forced / scripted
//      animations), so every converted clip can be played by id (Boss Lab animation test mode);
//   3. collisions: CMSGs left unmapped whose clip name is one of the boss's clips (same number, different meaning,
//      e.g. NR 7000 "falling" vs DS1 7000) are disabled by renaming the clip to a999_* (never exists).
// Clips that are referenced but missing stay missing (the game plays nothing for them, as for any absent clip) and
// are listed in the report.
using System.Text.Json;
using System.Text.RegularExpressions;
using HKLib.hk2018;
using SoulsFormats;

static class NrGraph
{
    public static int Run(string behbnd, string mapPath, string clipDir, string reportPath)
    {
        using var mapDoc = JsonDocument.Parse(File.ReadAllText(mapPath));
        var roles = mapDoc.RootElement.GetProperty("roles").EnumerateObject()
                          .ToDictionary(p => int.Parse(p.Name), p => (to: p.Value.GetProperty("to").GetInt32(), role: p.Value.GetProperty("role").GetString()!));
        string slotPrefix = mapDoc.RootElement.TryGetProperty("event_slot_prefix", out var sp) ? sp.GetString()! : "Event2";
        // NR ids the engine accepts as forced animation requests (CSChrEventModule): verified in game 2026-10-04 -
        // attack (30xx) and event (20xxx) ids play, locomotion / turn / damage / death role ids do not
        var ranges = mapDoc.RootElement.TryGetProperty("requestable_ranges", out var rr)
            ? rr.EnumerateArray().Select(a => (lo: a[0].GetInt32(), hi: a[1].GetInt32())).ToList()
            : new List<(int lo, int hi)> { (3000, 3999), (20000, 29999) };
        bool Requestable(int nrId) => ranges.Any(r => nrId >= r.lo && nrId <= r.hi);
        var request = new SortedDictionary<int, int>();   // boss animation id -> NR id to request
        var clips = Directory.GetFiles(clipDir, "a*.hkx").Select(f => Regex.Match(Path.GetFileName(f), @"^a(\d{3})_(\d{6})\.hkx$"))
                             .Where(m => m.Success).Select(m => int.Parse(m.Groups[1].Value) * 1000000 + int.Parse(m.Groups[2].Value)).ToHashSet();
        static string Clip(int id) => $"a{id / 1000000:000}_{id % 1000000:000000}";
        var report = new List<string>();

        var ser = NrHavok.Serializer();
        var bnd = BND4.Read(DCX.Decompress(File.ReadAllBytes(behbnd), out DCX.Type dcxType).ToArray());
        var file = bnd.Files.First(f => f.ID == 7000501);
        var root = ser.Read(new MemoryStream(file.Bytes.ToArray()));
        var cmsgs = BehInfo.Walk(root).OfType<CustomManualSelectorGenerator>().ToList();

        var speeds = mapDoc.RootElement.TryGetProperty("playback_speeds", out var speedConfig)
            ? speedConfig.EnumerateObject().ToDictionary(p => int.Parse(p.Name), p => p.Value.GetSingle())
            : new Dictionary<int, float>();
        if (speeds.Any(p => !clips.Contains(p.Key) || !float.IsFinite(p.Value) || p.Value <= 0 || p.Value > 4))
            throw new InvalidDataException("Invalid imported clip playback speed");
        void Point(CustomManualSelectorGenerator c, int to, string why, int? stateId = null)
        {
            int from = c.m_animId;
            c.m_animId = stateId ?? to;
            foreach (var g in c.m_generators.OfType<hkbClipGenerator>())
            {
                string old = g.m_animationName ?? "";
                g.m_animationName = Clip(to);
                if (speeds.TryGetValue(to, out float speed)) g.m_playbackSpeed = speed;
                if (g.m_name != null && old.Length > 0) g.m_name = g.m_name.Replace(old, Clip(to));
            }
            report.Add($"{why}: CMSG '{c.m_name}' {from} -> {to}{(clips.Contains(to) ? "" : " (CLIP MISSING)")}");
        }

        // 1. roles
        var used = new HashSet<int>();
        var nativeOnly = new HashSet<int>();
        var mapped = new HashSet<CustomManualSelectorGenerator>(ReferenceEqualityComparer.Instance);
        foreach (var c in cmsgs.Where(c => roles.ContainsKey(c.m_animId)).ToList())
        {
            var (to, role) = roles[c.m_animId];
            if (Requestable(c.m_animId) && !request.ContainsKey(to)) request[to] = c.m_animId;
            var roleDefinition = mapDoc.RootElement.GetProperty("roles").GetProperty(c.m_animId.ToString());
            if (roleDefinition.TryGetProperty("native_only", out var nativeOwned) && nativeOwned.GetBoolean())
                nativeOnly.Add(to);
            int? stateId = roleDefinition.TryGetProperty("state_id", out var nativeState) ? nativeState.GetInt32() : null;
            if (stateId is < 0) throw new InvalidDataException("Native state ID must be nonnegative");
            Point(c, to, $"role {role}", stateId);
            if (roleDefinition.TryGetProperty("pose_at", out var poseAt))
            {
                float frame = poseAt.GetSingle();
                if (!float.IsFinite(frame) || frame < 0) throw new InvalidDataException("Invalid frozen-pose time");
                foreach (var generator in c.m_generators.OfType<hkbClipGenerator>())
                { generator.m_startTime = frame; generator.m_playbackSpeed = 0; }
            }
            used.Add(to);
            mapped.Add(c);
        }
        foreach (var (from, (to, role)) in roles)
            if (!used.Contains(to) && !cmsgs.Any(c => mapped.Contains(c) && c.m_animId == to))
                report.Add($"role {from} ({role}) -> {to}: no CMSG with animId {from} in this graph - {to} goes to an event slot");

        // 2. event slots for boss clips that no requestable role reaches (role-only clips get a second CMSG here so the
        //    Boss Lab can play every clip by id)
        var slots = cmsgs.Where(c => !mapped.Contains(c) && Requestable(c.m_animId) && (c.m_name ?? "").StartsWith(slotPrefix) && c.m_generators.Count > 0)
                         .OrderBy(c => c.m_animId)
                         // Larger imports need more than the donor's 40 event slots. Unused
                         // attack selectors accept the same forced-animation requests.
                         .Concat(cmsgs.Where(c => !mapped.Contains(c) && Requestable(c.m_animId) && c.m_generators.Count > 0)
                                      .OrderBy(c => c.m_animId))
                         .GroupBy(c => c.m_animId).Select(group => group.First()).ToList();
        // Slots that the donor also uses for riding selectors (RideOn / RideOff*: 20000-20004 in c4350) go last: a
        // clip requested there can leave the character in the riding branch, where later requests are ignored
        // (RoR2 Mithrix froze on his idle in slot 20000 - Boss Lab trace 2026-10-11).
        var rideShared = cmsgs.Where(c => !(c.m_name ?? "").StartsWith(slotPrefix) && (c.m_name ?? "").StartsWith("Ride"))
                              .Select(c => c.m_animId).ToHashSet();
        slots = slots.OrderBy(c => rideShared.Contains(c.m_animId) ? 1 : 0).ToList();
        // request_priority is an ordered list: earlier clips get slots first (controller locomotion before attacks).
        var priority = new Dictionary<int, int>();
        if (mapDoc.RootElement.TryGetProperty("request_priority", out var rp))
            foreach (var id in rp.EnumerateArray().Select(x => x.GetInt32())) priority.TryAdd(id, priority.Count);
        var leftover = clips.Where(id => !request.ContainsKey(id) && !nativeOnly.Contains(id))
                            .OrderBy(id => priority.TryGetValue(id, out int rank) ? rank : int.MaxValue).ThenBy(id => id).ToList();
        int si = 0;
        foreach (var id in leftover)
        {
            if (si >= slots.Count) { report.Add($"NO EVENT SLOT LEFT for clip {id} - not playable by id"); continue; }
            var s = slots[si++];
            int requestId = s.m_animId;
            request[id] = requestId;
            // Redirect all donor variants of this request, including riding variants.
            foreach (var variant in cmsgs.Where(c => !mapped.Contains(c) && c.m_animId == requestId).ToList()) {
                Point(variant, id, used.Contains(id) ? "request slot (also has a role)" : "request slot");
                mapped.Add(variant);
            }
            used.Add(id);
        }
        report.Add($"event slots used {si} of {slots.Count}");

        // 3. collisions: unmapped CMSGs whose clips are boss clips with another meaning
        foreach (var c in cmsgs.Where(c => !mapped.Contains(c)))
            foreach (var g in c.m_generators.OfType<hkbClipGenerator>())
            {
                var m = Regex.Match(g.m_animationName ?? "", @"^a(\d{3})_(\d{6})$");
                if (!m.Success) continue;
                int id = int.Parse(m.Groups[1].Value) * 1000000 + int.Parse(m.Groups[2].Value);
                if (!clips.Contains(id)) continue;
                string dis = $"a999_{m.Groups[2].Value}";
                report.Add($"collision: CMSG '{c.m_name}' (NR role {c.m_animId}, unmapped) used boss clip {g.m_animationName} -> disabled as {dis}");
                if (g.m_name != null) g.m_name = g.m_name.Replace(g.m_animationName!, dis);
                g.m_animationName = dis;
            }

        // summary of what still points at clips the boss does not have (NR roles without a boss animation)
        var missing = cmsgs.Where(c => !mapped.Contains(c)).Select(c => c.m_animId).Distinct().OrderBy(x => x).ToList();
        report.Add($"unmapped NR roles (no boss animation, play nothing): {string.Join(",", missing)}");

        using (var ms = new MemoryStream()) { ser.Write(root, ms); file.Bytes = ms.ToArray(); }
        // verify by re-reading
        var check = BehInfo.Walk(ser.Read(new MemoryStream(file.Bytes.ToArray()))).OfType<CustomManualSelectorGenerator>().ToList();
        int bad = check.Count(c => c.m_generators.OfType<hkbClipGenerator>().Any(g => Regex.IsMatch(g.m_animationName ?? "", @"^a000_") && roles.ContainsKey(c.m_animId) && !used.Contains(c.m_animId)));
        report.Add($"re-read: {check.Count} CMSGs (was {cmsgs.Count})");
        File.WriteAllBytes(behbnd, DCX.Compress(bnd.Write(), dcxType).ToArray());
        File.WriteAllText(Path.Combine(Path.GetDirectoryName(Path.GetFullPath(reportPath))!, "anim_requests.json"),
                          JsonSerializer.Serialize(request.ToDictionary(kv => kv.Key.ToString(), kv => kv.Value), new JsonSerializerOptions { WriteIndented = true }));
        report.Add($"requestable by id: {request.Count} of {clips.Count} clips");
        File.WriteAllText(reportPath, JsonSerializer.Serialize(report, new JsonSerializerOptions { WriteIndented = true }));
        foreach (var r in report.Where(r => !r.StartsWith("role attack") && !r.StartsWith("role ")).Concat(report.Where(r => r.StartsWith("role ")).GroupBy(r => r.Split(':')[0]).Select(g => $"{g.Key}: {g.Count()} CMSGs")))
            Console.WriteLine(r);
        return check.Count == cmsgs.Count ? 0 : 1;
    }
}
