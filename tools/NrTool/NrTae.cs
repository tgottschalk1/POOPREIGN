// nr-tae <DS1 / Bloodborne anibnd.dcx> <NR template .tae> <event map .json> <chrId> <main anibnd.dcx (entry 5000000 replaced)> <report.json>
// Builds the boss's Nightreign TAE from its DS1 TAE: same animation ids (imports kept as imports), DS1 events
// converted through tools/convert/tae_event_map_ds1_nr.json. Everything Nightreign-specific comes from a real NR TAE
// (the template): format/bank/flags, and per event type the parameter length, the appended parameter bytes and the
// event group type (most common values in the template). Unconverted events are counted per reason in the report.
using System.Text.Json;
using SoulsFormats;

static class NrTae
{
    public static int Run(string ds1Anibnd, string templateTae, string mapPath, string chrId, string mainAnibnd, string reportPath)
    {
        var src = TaeDump.Load(ds1Anibnd);
        var tae = TaeDump.Load(templateTae);
        using var mapDoc = JsonDocument.Parse(File.ReadAllText(mapPath));
        var map = mapDoc.RootElement.GetProperty("events");

        // NR shape per event type, learned from the template
        var shape = tae.Animations.SelectMany(a => a.Events).GroupBy(e => e.Type).ToDictionary(g => g.Key, g =>
        {
            var sizes = g.GroupBy(e => e.GetParameterBytes(false).Length).OrderByDescending(x => x.Count()).First();
            var tail = sizes.Select(e => Convert.ToHexString(e.GetParameterBytes(false))).ToList();
            return (len: sizes.Key, samples: sizes.Select(e => e.GetParameterBytes(false)).ToList(),
                    group: g.Where(e => e.Group != null).GroupBy(e => e.Group.GroupType).OrderByDescending(x => x.Count()).Select(x => x.Key).DefaultIfEmpty(g.Key).First(),
                    unk04: g.GroupBy(e => e.Unk04).OrderByDescending(x => x.Count()).First().Key);
        });
        // Explicit supplemental native templates supply event structures absent
        // from the locomotion donor, without changing any existing event shape.
        foreach (var mapping in map.EnumerateObject())
        {
            if (!mapping.Value.TryGetProperty("native_template", out var path)) continue;
            int type = mapping.Value.GetProperty("to").GetInt32();
            if (shape.ContainsKey(type)) continue;
            var events = TaeDump.Load(path.GetString()!).Animations.SelectMany(a => a.Events).Where(e => e.Type == type).ToList();
            if (events.Count == 0) throw new InvalidDataException($"Supplemental native template lacks event {type}");
            var sizes = events.GroupBy(e => e.GetParameterBytes(false).Length).OrderByDescending(g => g.Count()).First();
            shape[type] = (len: sizes.Key, samples: sizes.Select(e => e.GetParameterBytes(false)).ToList(),
                group: events.Where(e => e.Group != null).GroupBy(e => e.Group.GroupType).OrderByDescending(g => g.Count()).Select(g => g.Key).DefaultIfEmpty(type).First(),
                unk04: events.GroupBy(e => e.Unk04).OrderByDescending(g => g.Count()).First().Key);
        }

        var stats = new Dictionary<string, int>();
        void Count(string k) => stats[k] = stats.GetValueOrDefault(k) + 1;
        string templateChr = tae.SibName.Replace(".sib", "");
        tae.ID = 200000 + int.Parse(chrId[1..]);
        tae.SibName = $"{chrId}.sib";
        tae.Animations.Clear();
        foreach (var sa in src.Animations)
        {
            int id = (int)sa.ID;
            string file = $"a{id / 1000000:000}_{id % 1000000:000000}.hkt";
            TAE.Animation.AnimMiniHeader header = sa.MiniHeader switch
            {
                TAE.Animation.AnimMiniHeader.ImportOtherAnim io => new TAE.Animation.AnimMiniHeader.ImportOtherAnim { ImportFromAnimID = io.ImportFromAnimID, Unknown = 0 },
                _ => new TAE.Animation.AnimMiniHeader.Standard { IsLoopByDefault = false, ImportsHKX = false, AllowDelayLoad = false, ImportHKXSourceAnimID = -1 },
            };
            if (sa.MiniHeader is TAE.Animation.AnimMiniHeader.ImportOtherAnim imp)
                file = $"a{imp.ImportFromAnimID / 1000000:000}_{imp.ImportFromAnimID % 1000000:000000}.hkt";
            var na = new TAE.Animation(id, header, file);
            var groups = new Dictionary<long, TAE.EventGroup>();
            foreach (var e in sa.Events)
            {
                if (!map.TryGetProperty(e.Type.ToString(), out var m)) { Count($"unmapped type {e.Type}"); continue; }
                if (m.TryGetProperty("todo", out var todo)) { Count($"todo {todo.GetString()}: type {e.Type} ({m.GetProperty("meaning").GetString()})"); continue; }
                int to = m.GetProperty("to").GetInt32();
                var p = e.GetParameterBytes(false);
                if (to == 0)
                {
                    int jt = BitConverter.ToInt32(p, 0);
                    if (!m.GetProperty("jump_table_ids").TryGetProperty(jt.ToString(), out _)) { Count($"dropped jump table id {jt} (meaning not cross-checked)"); continue; }
                }
                if (!shape.TryGetValue(to, out var sh)) { Count($"no NR template shape for type {to}"); continue; }
                // DS1 fields first, NR's appended fields from the template's most common value
                var outp = new byte[sh.len];
                // jump tables: take the tail from NR events with the same jump table id when there are any
                var pool = to == 0 && sh.samples.Any(s => BitConverter.ToInt32(s, 0) == BitConverter.ToInt32(p, 0))
                    ? sh.samples.Where(s => BitConverter.ToInt32(s, 0) == BitConverter.ToInt32(p, 0)).ToList() : sh.samples;
                var common = pool.GroupBy(s => Convert.ToHexString(s)).OrderByDescending(x => x.Count()).First().First();
                Array.Copy(common, outp, sh.len);
                // Maps generated for other sources (tools/bloodborne/bb_tae_map.py) state the real source field bytes per type.
                int ds1Len = m.TryGetProperty("copy_bytes", out var copyBytes) ? Math.Min(copyBytes.GetInt32(), p.Length) : Ds1FieldBytes(e.Type, p.Length);
                if (m.TryGetProperty("copy_ranges", out var ranges))
                {
                    foreach (var range in ranges.EnumerateArray())
                    {
                        int offset = range[0].GetInt32(), length = range[1].GetInt32();
                        if (offset < 0 || length <= 0 || offset + length > p.Length || offset + length > outp.Length)
                            throw new InvalidDataException($"Invalid reviewed event {e.Type} copy range");
                        Array.Copy(p, offset, outp, offset, length);
                    }
                }
                else Array.Copy(p, outp, Math.Min(ds1Len, sh.len));
                var ne = new TAE.Event(e.StartTime, e.EndTime, to, sh.unk04, outp, false);
                if (!groups.TryGetValue(sh.group, out var g)) groups[sh.group] = g = new TAE.EventGroup(sh.group);
                ne.Group = g;
                na.Events.Add(ne);
                Count($"converted type {e.Type} -> {to}");
            }
            na.EventGroups.AddRange(groups.Values);
            tae.Animations.Add(na);
        }

        if (mapDoc.RootElement.TryGetProperty("aliases", out var aliases))
        foreach (var alias in aliases.EnumerateObject())
        {
            int id = int.Parse(alias.Name), source = alias.Value.GetInt32();
            if (tae.Animations.Any(a => a.ID == id) || !tae.Animations.Any(a => a.ID == source))
                throw new InvalidDataException($"Invalid native state alias {id} -> {source}");
            tae.Animations.Add(new TAE.Animation(id, new TAE.Animation.AnimMiniHeader.ImportOtherAnim {
                ImportFromAnimID = source, Unknown = 0
            }, $"a{source / 1000000:000}_{source % 1000000:000000}.hkt"));
        }
        tae.Animations.Sort((a, b) => a.ID.CompareTo(b.ID));
        var bytes = tae.Write();
        var check = TAE.Read(bytes);
        var bnd = BND4.Read(DCX.Decompress(File.ReadAllBytes(mainAnibnd), out DCX.Type dcxType).ToArray());
        var entry = bnd.Files.First(f => f.ID == 5000000);
        entry.Name = entry.Name.Replace(templateChr, chrId);
        entry.Bytes = bytes;
        File.WriteAllBytes(mainAnibnd, DCX.Compress(bnd.Write(), dcxType).ToArray());
        var report = new { animations = check.Animations.Count, events = check.Animations.Sum(a => a.Events.Count), source_events = src.Animations.Sum(a => a.Events.Count), counts = stats.OrderBy(k => k.Key).ToDictionary() };
        File.WriteAllText(reportPath, JsonSerializer.Serialize(report, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"TAE {tae.ID} '{tae.SibName}': {report.animations} animations, {report.events} events kept of {report.source_events}");
        foreach (var kv in report.counts) Console.WriteLine($"  {kv.Value,4}  {kv.Key}");
        return 0;
    }

    // bytes of real DS1 fields per event type (DS1 TAE stores some events padded to 16 bytes, e.g. Blend has none)
    static int Ds1FieldBytes(int type, int stored) => type switch
    {
        0 => 12,   // s32 id, f32 arg A, s32 arg B (DS1 has no C/D/state info)
        1 => 12,   // s32 attack type, s32 attack index, s32 behavior judge id (NR adds direction type, source, state info)
        16 => 0,   // blend: no parameters
        193 => 8,  // f32 start, f32 end
        224 => 4,  // f32 turn speed
        _ => stored,
    };
}
