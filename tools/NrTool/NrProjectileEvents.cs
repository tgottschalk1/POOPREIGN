// Preserve reviewed source projectile release events with a native NR suffix.
using System.Text.Json;
using SoulsFormats;

static class NrProjectileEvents
{
    // Replace the broken native release only. Keep the charge, staff,
    // projectile timing and unrelated actors in the same binder intact.
    public static int DisableGrub(string input, string output)
    {
        if(File.Exists(output)) throw new IOException("Use a fresh staging path");
        var binder=BND4.Read(DCX.Decompress(File.ReadAllBytes(input),out DCX.Type dcx).ToArray());
        var file=binder.Files.Single(f=>f.ID==5000000);
        var tae=TAE.Read(file.Bytes.ToArray());
        var cast=tae.Animations.Single(a=>a.ID==2003000);
        var e=cast.Events.Single(e=>e.Type==2 && BitConverter.ToInt32(e.GetParameterBytes(false),8)==110);
        var data=e.GetParameterBytes(false).ToArray();
        if(data[13]!=1 || Math.Abs(e.StartTime-2.5f)>.001) throw new InvalidDataException("Unexpected cast event");
        data[13]=0;
        cast.Events[cast.Events.IndexOf(e)]=new TAE.Event(e.StartTime,e.EndTime,2,e.Unk04,data,false){Group=e.Group};
        file.Bytes=tae.Write();
        var check=TAE.Read(file.Bytes.ToArray());
        if(check.Animations.Sum(a=>a.Events.Count)!=tae.Animations.Sum(a=>a.Events.Count) ||
            !check.Animations.Single(a=>a.ID==2003000).Events.Any(v=>v.Type==2 && v.GetParameterBytes(false).SequenceEqual(data)))
            throw new InvalidDataException("Spell readback failed");
        File.WriteAllBytes(output,DCX.Compress(binder.Write(),dcx).ToArray());
        return 0;
    }
    public static int Run(string source, string template, string config, string target, string report)
    {
        using var doc = JsonDocument.Parse(File.ReadAllText(config));
        var cfg = doc.RootElement;
        int nativeAnim = cfg.GetProperty("template_animation").GetInt32();
        int nativeJudge = cfg.GetProperty("template_judge").GetInt32();
        // DS1 payloads share the first 16 bytes with NR. SDT shares 18 (dummy, index, judge, attach, enable, state, offset).
        bool sdt = cfg.TryGetProperty("source_layout", out var layout) && layout.GetString() == "SDT";
        int shared = sdt ? 18 : 16;
        var sample = TaeDump.Load(template).Animations.Single(a => a.ID == nativeAnim).Events
            .Single(e => e.Type == 2 && BitConverter.ToInt32(e.GetParameterBytes(false), 8) == nativeJudge);
        var nativeBytes = sample.GetParameterBytes(false);
        if (nativeBytes.Length < 24 || nativeBytes.Length > 32 || nativeBytes.Skip(24).Any(b => b != 0))
            throw new InvalidDataException("Unrecognized native projectile event payload");
        if (nativeBytes[19] != 0 || BitConverter.ToInt16(nativeBytes, 16) != 0)
            throw new InvalidDataException("Projectile template must use body dummies and zero offset");
        var allowed = cfg.GetProperty("animations").EnumerateObject().ToDictionary(
            p => long.Parse(p.Name), p => p.Value.EnumerateArray().Select(v => v.GetInt32()).ToHashSet());
        // Optional judge -> release dummy override (2026-11-16): DS1 "fixed" dummies (parented to a non-bone å›ºå®šdmy node,
        // Pinwheel's 11/15) lose their orientation in the NR rig, so fireballs left sideways; a bone-following dummy at
        // the same spot / facing (Spine4 220) restores the source forward launch.
        var releaseDummy = cfg.TryGetProperty("release_dummy", out var rd)
            ? rd.EnumerateObject().ToDictionary(p => int.Parse(p.Name), p => p.Value.GetInt32()) : new Dictionary<int, int>();
        bool forceEnable = cfg.TryGetProperty("force_enable", out var fe) && fe.GetBoolean();
        // Opt-in incremental repair: replace only the configured animation/judge pairs,
        // keeping installed death mist and every unrelated event/binder entry intact.
        bool replaceExisting = cfg.TryGetProperty("replace_existing", out var re) && re.GetBoolean();
        int replacedEvents = 0, enabledEvents = 0;
        int attachType = cfg.TryGetProperty("attach_type", out var at) ? at.GetInt32() : -1;
        var src = TaeDump.Load(source);
        var dst = TaeDump.Load(target);
        var expected = new List<(long anim, float start, float end, byte[] bytes)>();
        foreach (var entry in allowed)
        {
            var sourceAnim = src.Animations.Single(a => a.ID == entry.Key);
            var targetAnim = dst.Animations.Single(a => a.ID == entry.Key);
            foreach (int judge in entry.Value)
            {
                var existing = targetAnim.Events.Where(e => e.Type == 2
                    && BitConverter.ToInt32(e.GetParameterBytes(false), 8) == judge).ToList();
                if (existing.Count > 0 && !replaceExisting)
                    throw new InvalidDataException($"Projectile judge {judge} already exists in {entry.Key}");
                foreach (var old in existing) targetAnim.Events.Remove(old);
                targetAnim.EventGroups.RemoveAll(g => !targetAnim.Events.Any(e => e.Group == g));
                replacedEvents += existing.Count;
                var events = sourceAnim.Events.Where(e => e.Type == 2 && BitConverter.ToInt32(e.GetParameterBytes(false), 8) == judge).ToList();
                if (events.Count == 0) throw new InvalidDataException($"Missing source projectile judge {judge} in {entry.Key}");
                foreach (var e in events)
                {
                    var sourceBytes = e.GetParameterBytes(false);
                    if (sourceBytes.Length < shared || sourceBytes.Skip(shared).Any(b => b != 0))
                        throw new InvalidDataException($"Unrecognized {(sdt ? "SDT" : "DS1")} projectile event payload");
                    var bytes = nativeBytes.Take(24).ToArray();
                    Array.Copy(sourceBytes, bytes, shared);
                    if (releaseDummy.TryGetValue(judge, out int dummy))
                        BitConverter.GetBytes(dummy).CopyTo(bytes, 0);
                    // DS1 ships some release events with the enable byte 0 (all of Pinwheel's) and still fires them;
                    // NR skips a disabled event - no bullet at all. Opt-in "force_enable" sets it.
                    if (forceEnable) {
                        if (bytes[13] == 0) enabledEvents++;
                        bytes[13] = 1;
                    }
                    // Attachment type: Pinwheel's source events use 0, which NR does not place on the dummy (the fireball
                    // appeared far off at the horizon); 1 (as Kalameet's working breath events) releases at the dummy.
                    if (attachType >= 0) bytes[12] = (byte)attachType;
                    var group = new TAE.EventGroup(sample.Group?.GroupType ?? 2);
                    targetAnim.Events.Add(new TAE.Event(e.StartTime, e.EndTime, 2, sample.Unk04, bytes, false) { Group = group });
                    targetAnim.EventGroups.Add(group);
                    expected.Add((entry.Key, e.StartTime, e.EndTime, bytes));
                }
            }
        }
        byte[] output = dst.Write();
        var reread = TAE.Read(output);
        foreach (var item in expected)
            if (!reread.Animations.Single(a => a.ID == item.anim).Events.Any(e => e.Type == 2
                && e.StartTime == item.start && e.EndTime == item.end
                && e.GetParameterBytes(false).Take(24).SequenceEqual(item.bytes)))
                throw new InvalidDataException("Projectile event readback mismatch");
        var binder = BND4.Read(DCX.Decompress(File.ReadAllBytes(target), out DCX.Type dcx).ToArray());
        binder.Files.Single(f => f.ID == 5000000).Bytes = output;
        File.WriteAllBytes(target, DCX.Compress(binder.Write(), dcx).ToArray());
        File.WriteAllText(report, JsonSerializer.Serialize(new {
            events = expected.Count, replaced_events = replacedEvents, force_enabled_events = enabledEvents,
            animations = allowed.Keys, status = "RUNTIME_PENDING",
            limitations = "Release timing/payload verified; native projectile visuals, aim and damage need a focused gameplay check."
        }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Preserved {expected.Count} reviewed source projectile release events");
        return 0;
    }
}
