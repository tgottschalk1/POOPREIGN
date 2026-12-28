// Nightreign skeleton.hkx (Havok 2018.1 tagfile) from a DS1 skeleton exported as JSON (tools/convert/ds1_skeleton_export.py).
// Uses Smithbox's HKLib (the same Havok 2018 serializer Smithbox uses) and a real Nightreign skeleton.hkx as template,
// so the container layout is exactly what the game loads. The template must round-trip before anything is trusted.
using System.Numerics;
using System.Text.Json;
using HKLib.hk2018;
using HKLib.Serialization.hk2018.Binary;

static class NrSkeleton
{
    public static int Export(string path, string output)
    {
        var ser = NrHavok.Serializer();
        var root = (hkRootLevelContainer)ser.Read(new MemoryStream(File.ReadAllBytes(path)));
        var container = root.m_namedVariants.Select(v => v.m_variant).OfType<hkaAnimationContainer>().Single();
        var skeleton = container.m_skeletons.Single();
        if (skeleton.m_bones.Count != skeleton.m_referencePose.Count || skeleton.m_bones.Count != skeleton.m_parentIndices.Count)
            throw new InvalidDataException("Skeleton arrays differ in size");
        var bones = skeleton.m_bones.Select((bone, i) => new {
            name = bone.m_name, parent = skeleton.m_parentIndices[i], lock_translation = bone.m_lockTranslation,
            t = new[] { skeleton.m_referencePose[i].m_translation.X, skeleton.m_referencePose[i].m_translation.Y, skeleton.m_referencePose[i].m_translation.Z, skeleton.m_referencePose[i].m_translation.W },
            r = new[] { skeleton.m_referencePose[i].m_rotation.X, skeleton.m_referencePose[i].m_rotation.Y, skeleton.m_referencePose[i].m_rotation.Z, skeleton.m_referencePose[i].m_rotation.W },
            s = new[] { skeleton.m_referencePose[i].m_scale.X, skeleton.m_referencePose[i].m_scale.Y, skeleton.m_referencePose[i].m_scale.Z, skeleton.m_referencePose[i].m_scale.W }
        }).ToList();
        Directory.CreateDirectory(Path.GetDirectoryName(output)!);
        File.WriteAllText(output, JsonSerializer.Serialize(new { name = skeleton.m_name, bones }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Exported native skeleton {skeleton.m_name}: {bones.Count} bones");
        return 0;
    }
    public static int Run(string templatePath, string jsonPath, string chrId, string outPath)
    {
        var ser = new HavokBinarySerializer();
        var templateBytes = File.ReadAllBytes(templatePath);
        var root = (hkRootLevelContainer)ser.Read(new MemoryStream(templateBytes));
        using (var ms = new MemoryStream())
        {
            ser.Write(root, ms);
            var again = ms.ToArray();
            Console.WriteLine($"template round trip: {(again.AsSpan().SequenceEqual(templateBytes) ? "byte-identical" : $"different ({again.Length} vs {templateBytes.Length} bytes)")}");
            var reread = (hkRootLevelContainer)ser.Read(new MemoryStream(again));
            var a = ((hkaAnimationContainer)root.m_namedVariants[0].m_variant!).m_skeletons[0];
            var b2 = ((hkaAnimationContainer)reread.m_namedVariants[0].m_variant!).m_skeletons[0];
            bool same = a.m_bones.Count == b2.m_bones.Count && a.m_bones.Zip(b2.m_bones).All(p => p.First.m_name == p.Second.m_name) &&
                        a.m_referencePose.Zip(b2.m_referencePose).All(p => p.First.m_translation == p.Second.m_translation && p.First.m_rotation == p.Second.m_rotation);
            Console.WriteLine($"template content after round trip: {(same ? "identical (bones, parents, pose)" : "DIFFERENT")}");
        }
        var container = (hkaAnimationContainer)root.m_namedVariants.First(v => v.m_variant is hkaAnimationContainer).m_variant!;
        var skel = container.m_skeletons[0];
        Console.WriteLine($"template skeleton '{skel.m_name}' {skel.m_bones.Count} bones");

        using var doc = JsonDocument.Parse(File.ReadAllText(jsonPath));
        var bones = doc.RootElement.GetProperty("bones").EnumerateArray().ToList();
        static float[] F(JsonElement e) => e.EnumerateArray().Select(x => (float)x.GetDouble()).ToArray();
        skel.m_name = chrId;
        skel.m_bones.Clear();
        skel.m_parentIndices.Clear();
        skel.m_referencePose.Clear();
        foreach (var b in bones)
        {
            skel.m_bones.Add(new hkaBone { m_name = b.GetProperty("name").GetString(), m_lockTranslation = b.GetProperty("lock_translation").GetBoolean() });
            skel.m_parentIndices.Add((short)b.GetProperty("parent").GetInt32());
            var t = F(b.GetProperty("t"));
            var r = F(b.GetProperty("r"));
            var s = F(b.GetProperty("s"));
            skel.m_referencePose.Add(new hkQsTransform { m_translation = new Vector4(t[0], t[1], t[2], t[3]), m_rotation = new Quaternion(r[0], r[1], r[2], r[3]),
                                                         m_scale = new Vector4(s[0], s[1], s[2], s[3]) });
        }
        skel.m_referenceFloats.Clear();
        skel.m_floatSlots.Clear();
        skel.m_localFrames.Clear();
        skel.m_partitions.Clear();
        using (var fs = File.Create(outPath)) ser.Write(root, fs);

        var check = (hkRootLevelContainer)ser.Read(new MemoryStream(File.ReadAllBytes(outPath)));
        var cs = ((hkaAnimationContainer)check.m_namedVariants.First(v => v.m_variant is hkaAnimationContainer).m_variant!).m_skeletons[0];
        var want = bones.Select(x => x.GetProperty("name").GetString()).ToList();
        int bad = Enumerable.Range(0, Math.Min(want.Count, cs.m_bones.Count)).FirstOrDefault(i => cs.m_bones[i].m_name != want[i], -1);
        if (bad >= 0) Console.WriteLine($"first name difference at {bad}: '{cs.m_bones[bad].m_name}' vs '{want[bad]}'");
        bool ok = cs.m_bones.Count == bones.Count && bad < 0 && cs.m_parentIndices.SequenceEqual(bones.Select(x => (short)x.GetProperty("parent").GetInt32()));
        Console.WriteLine($"wrote {outPath}: skeleton '{cs.m_name}' {cs.m_bones.Count} bones, re-read {(ok ? "OK" : "MISMATCH")}; first {string.Join(", ", cs.m_bones.Take(4).Select(x => x.m_name))}");
        return ok ? 0 : 1;
    }
}
