using System.Numerics;
using System.Text.Json;
using HKLib.hk2018;
using HKLib.Serialization.hk2018.Binary;
using SoulsFormats;

// Append only: retain installed hurtbox shapes, body settings and existing maps.
static class PhysicsStage
{
    public static object AppendHelpers(BND4 binder, JsonElement bones)
    {
        var file = binder.Files.Single(f => f.ID == 300);
        var serializer = new HavokBinarySerializer();
        hkRootLevelContainer Read(byte[] data) => (hkRootLevelContainer)serializer.Read(new MemoryStream(data));
        var root = Read(file.Bytes.ToArray());
        var ragdoll = root.m_namedVariants.Select(v => v.m_variant).OfType<hknpRagdollData>().Single();
        var container = root.m_namedVariants.Select(v => v.m_variant).OfType<hkaAnimationContainer>().Single();
        var animation = container.m_skeletons.Single(s => !ReferenceEquals(s, ragdoll.m_skeleton));
        if (animation is null) throw new InvalidDataException("No animation skeleton in physics");
        int before = animation.m_bones.Count, after = bones.GetArrayLength();
        if (before > after) throw new InvalidDataException("Physics skeleton exceeds augmented animation rig");
        for (int i = 0; i < before; i++)
            if (animation.m_bones[i].m_name != bones[i].GetProperty("name").GetString() ||
                animation.m_parentIndices[i] != bones[i].GetProperty("parent").GetInt32())
                throw new InvalidDataException($"Physics animation prefix differs at bone {i}");
        for (int i = before; i < after; i++)
        {
            var bone = bones[i];
            float[] F(string key) => bone.GetProperty(key).EnumerateArray().Select(x => x.GetSingle()).ToArray();
            var t = F("t"); var r = F("r"); var s = F("s");
            animation.m_bones.Add(new hkaBone { m_name = bone.GetProperty("name").GetString(), m_lockTranslation = false });
            animation.m_parentIndices.Add((short)bone.GetProperty("parent").GetInt32());
            animation.m_referencePose.Add(new hkQsTransform {
                m_translation = new Vector4(t[0], t[1], t[2], t[3]),
                m_rotation = new Quaternion(r[0], r[1], r[2], r[3]), m_scale = new Vector4(s[0], s[1], s[2], s[3]) });
        }
        foreach (var mapper in root.m_namedVariants.Select(v => v.m_variant).OfType<hkaSkeletonMapper>())
        {
            var map = mapper.m_mapping!;
            if (ReferenceEquals(map.m_skeletonB, animation))
                for (int i = before; i < after; i++) map.m_unmappedBones.Add((short)i);
        }
        using var output = new MemoryStream();
        serializer.Write(root, output);
        var bytes = output.ToArray();
        var check = Read(bytes);
        var checkedRagdoll = check.m_namedVariants.Select(v => v.m_variant).OfType<hknpRagdollData>().Single();
        var checkedAnimation = check.m_namedVariants.Select(v => v.m_variant).OfType<hkaAnimationContainer>()
            .Single().m_skeletons.Single(s => !ReferenceEquals(s, checkedRagdoll.m_skeleton));
        if (checkedAnimation is null || checkedAnimation.m_bones.Count != after || checkedRagdoll.m_bodyCinfos.Count != ragdoll.m_bodyCinfos.Count ||
            checkedRagdoll.m_constraintCinfos.Count != ragdoll.m_constraintCinfos.Count)
            throw new InvalidDataException("Physics structure lost on readback");
        foreach (var mapper in check.m_namedVariants.Select(v => v.m_variant).OfType<hkaSkeletonMapper>())
        {
            var map = mapper.m_mapping!;
            if (map.m_simpleMappings.Any(m => m.m_boneA < 0 || m.m_boneA >= map.m_skeletonA!.m_bones.Count ||
                                             m.m_boneB < 0 || m.m_boneB >= map.m_skeletonB!.m_bones.Count))
                throw new InvalidDataException("Invalid physics mapper index");
            if (ReferenceEquals(map.m_skeletonB, checkedAnimation) &&
                Enumerable.Range(before, after - before).Any(i => !map.m_unmappedBones.Contains((short)i)))
                throw new InvalidDataException("Helper missing from physics unmapped list");
        }
        file.Bytes = bytes;

        // hkxpwv has one eight-byte entry per animation bone before its body tail.
        var pwv = binder.Files.Single(f => f.ID == 500);
        var original = pwv.Bytes.ToArray();
        int bodies = BitConverter.ToUInt16(original, 6), oldBones = BitConverter.ToUInt16(original, 8);
        int tail = 0x20 + bodies * 4 + oldBones * 8;
        if (BitConverter.ToUInt32(original, 0) != 2 || oldBones != before || original.Length != tail + bodies * 16)
            throw new InvalidDataException("Unexpected installed hkxpwv layout");
        var expanded = new byte[original.Length + (after - before) * 8];
        Array.Copy(original, expanded, tail);
        BitConverter.GetBytes((ushort)after).CopyTo(expanded, 8);
        for (int i = before; i < after; i++) BitConverter.GetBytes(0xFFFFu).CopyTo(expanded, 0x20 + bodies * 4 + i * 8);
        Array.Copy(original, tail, expanded, tail + (after - before) * 8, bodies * 16);
        pwv.Bytes = expanded;
        return new { original_bones = before, animation_bones = after, bodies, joints = ragdoll.m_constraintCinfos.Count,
            status = "original shapes and mappings retained; helpers appended" };
    }
}
