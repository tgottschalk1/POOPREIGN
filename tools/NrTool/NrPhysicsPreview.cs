// Noncombat model/animation preview only. Keeps native body shapes and ragdoll
// settings, remaps their animation-side indices by bone name, disables chains.
// Original source physics conversion remains a separate required milestone.
using System.Text.Json;
using HKLib.hk2018;

static class NrPhysicsPreview
{
    static string Name(string name) => name.Replace(" ", "").Replace("_", "").ToLowerInvariant();
    public static int Run(string donorPath, string skeletonPath, string output, string reportPath)
    {
        var ser = NrHavok.Serializer();
        hkRootLevelContainer Read(string path) => (hkRootLevelContainer)ser.Read(new MemoryStream(File.ReadAllBytes(path)));
        var root = Read(donorPath);
        var rd = root.m_namedVariants.Select(v => v.m_variant).OfType<hknpRagdollData>().First();
        var c = root.m_namedVariants.Select(v => v.m_variant).OfType<hkaAnimationContainer>().First();
        var animation = c.m_skeletons.Single(s => !ReferenceEquals(s, rd.m_skeleton));
        var target = Read(skeletonPath).m_namedVariants.Select(v => v.m_variant).OfType<hkaAnimationContainer>().First().m_skeletons[0];
        var names = target.m_bones.Select((b, i) => (name: Name(b.m_name!), i)).GroupBy(b => b.name).ToDictionary(g => g.Key, g => g.First().i);
        var map = animation.m_bones.Select(b => names.TryGetValue(Name(b.m_name!), out int i) ? i : -1).ToArray();
        var report = new List<object>();
        foreach (var mapper in root.m_namedVariants.Select(v => v.m_variant).OfType<hkaSkeletonMapper>()) {
            var md = mapper.m_mapping!;
            bool fromAnimation = ReferenceEquals(md.m_skeletonA, animation);
            if (!fromAnimation && !ReferenceEquals(md.m_skeletonB, animation))
                throw new InvalidDataException("Unexpected donor mapper skeletons");
            int removed = 0;
            var original = md.m_simpleMappings.ToList();
            foreach (var mapping in original) {
                int old = fromAnimation ? mapping.m_boneA : mapping.m_boneB;
                if (old < 0 || old >= map.Length || map[old] < 0) { md.m_simpleMappings.Remove(mapping); removed++; continue; }
                if (fromAnimation) mapping.m_boneA = (short)map[old]; else mapping.m_boneB = (short)map[old];
            }
            if (md.m_simpleMappings.Count == 0 && original.Count > 0) {
                // no humanoid bone names at all (DS3 Carthus Sand Worm): one anchor on the target's first child of the
                // root, so the preview body still follows the character
                int anchor = Enumerable.Range(0, target.m_bones.Count).FirstOrDefault(i => target.m_parentIndices[i] == 0, 0);
                var keep = original[0];
                if (fromAnimation) keep.m_boneA = (short)anchor; else keep.m_boneB = (short)anchor;
                md.m_simpleMappings.Add(keep);
                report.Add(new { fallback_anchor = target.m_bones[anchor].m_name });
            }
            if (md.m_simpleMappings.Count == 0) throw new InvalidDataException("Preview has no mapped body anchors");
            md.m_chainMappings.Clear(); md.m_unmappedBones.Clear();
            int count = fromAnimation ? rd.m_skeleton.m_bones.Count : target.m_bones.Count;
            for (short i = 0; i < count; ++i)
                if (!md.m_simpleMappings.Any(m => m.m_boneB == i)) md.m_unmappedBones.Add(i);
            md.m_partitionMap.Clear(); md.m_simpleMappingPartitionRanges.Clear(); md.m_chainMappingPartitionRanges.Clear();
            report.Add(new { fromAnimation, mapped = md.m_simpleMappings.Count, removed });
        }
        animation.m_name = target.m_name;
        animation.m_bones.Clear(); animation.m_bones.AddRange(target.m_bones);
        animation.m_parentIndices.Clear(); animation.m_parentIndices.AddRange(target.m_parentIndices);
        animation.m_referencePose.Clear(); animation.m_referencePose.AddRange(target.m_referencePose);
        animation.m_referenceFloats.Clear(); animation.m_floatSlots.Clear(); animation.m_localFrames.Clear(); animation.m_partitions.Clear();
        using (var stream = File.Create(output)) ser.Write(root, stream);
        var back = Read(output);
        foreach (var mapper in back.m_namedVariants.Select(v => v.m_variant).OfType<hkaSkeletonMapper>()) {
            var md = mapper.m_mapping!;
            if (md.m_simpleMappings.Any(m => m.m_boneA < 0 || m.m_boneA >= md.m_skeletonA!.m_bones.Count || m.m_boneB < 0 || m.m_boneB >= md.m_skeletonB!.m_bones.Count))
                throw new InvalidDataException("Invalid preview bone mapping after readback");
        }
        File.WriteAllText(reportPath, JsonSerializer.Serialize(new { status = "NONCOMBAT_PREVIEW_ONLY", mappings = report,
            limitation = "Native donor shapes/poses retained; source hurtboxes/physics/cloth/death not certified" }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Preview physics retargeted to {target.m_bones.Count} animation bones; source physics pending");
        return 0;
    }
}
