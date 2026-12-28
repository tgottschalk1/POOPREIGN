// nr-ragdoll <template NR ragdoll .hkx (chrbnd 300)> <ragdoll .json from ds1_ragdoll_export.py> <boss skeleton.hkx> <out .hkx>
// Nightreign ragdoll (= the character's hurtboxes while alive, physics bodies on death) for an imported character:
// the template (a Nightreign character's own ragdoll file) provides the format - hknpRagdollData + hknpPhysicsSceneData
// + two hkaSkeletonMappers + skeletons - and per body part the physics settings (collision filter = hittable layer,
// material, motion properties, drag, joint limits). The geometry comes from the source game: ragdoll skeleton, one
// capsule per ragdoll bone at its reference pose, skeleton mappings. Joints: one ragdoll constraint per parent/child
// pair (template limits, pivot at the child's joint).
using System.Numerics;
using System.Text.Json;
using System.Text.RegularExpressions;
using HKLib.hk2018;

static class NrRagdoll
{
    static string Key(string n)
    {
        // "Ragdoll_L Thigh01" / "Ragdoll_L_Thigh001" -> "lthigh1"
        var m = Regex.Match(n.Replace("Ragdoll_", "", StringComparison.OrdinalIgnoreCase), @"^(.*?)(\d*)$");
        return m.Groups[1].Value.Replace(" ", "").Replace("_", "").ToLowerInvariant() + (m.Groups[2].Value.Length > 0 ? int.Parse(m.Groups[2].Value).ToString() : "");
    }

    static Vector3 V3(JsonElement e) { var f = e.EnumerateArray().Select(x => (float)x.GetDouble()).ToArray(); return new Vector3(f[0], f[1], f[2]); }
    static Quaternion Q(JsonElement e) { var f = e.EnumerateArray().Select(x => (float)x.GetDouble()).ToArray(); return new Quaternion(f[0], f[1], f[2], f[3]); }
    static hkQsTransform QS(JsonElement e) => new()
    {
        m_translation = new Vector4(V3(e.GetProperty("t")), 0), m_rotation = Q(e.GetProperty("r")),
        m_scale = new Vector4(e.GetProperty("s").EnumerateArray().Select(x => (float)x.GetDouble()).Take(3).Concat(new[] { 0f }).Select((v, i) => i < 3 ? v : 0).ToArray()[0],
                              (float)e.GetProperty("s")[1].GetDouble(), (float)e.GetProperty("s")[2].GetDouble(), 0),
    };

    public static int Run(string templatePath, string jsonPath, string skeletonPath, string outPath)
    {
        var templateBodyIndex = new List<int>();  // per new body: index of the template body whose settings it took
        var ser = NrHavok.Serializer();
        var templateBytes = File.ReadAllBytes(templatePath);
        hkRootLevelContainer Load() => (hkRootLevelContainer)ser.Read(new MemoryStream(templateBytes));
        static T V<T>(hkRootLevelContainer r) where T : class => r.m_namedVariants.Select(v => v.m_variant).OfType<T>().First();

        var root = Load();
        var rd = V<hknpRagdollData>(root);
        var container = V<hkaAnimationContainer>(root);
        var animSkel = container.m_skeletons.First(s => !ReferenceEquals(s, rd.m_skeleton));
        var ragSkel = rd.m_skeleton;
        using var doc = JsonDocument.Parse(File.ReadAllText(jsonPath));
        var j = doc.RootElement;

        // animation skeleton = the boss skeleton (same bone order as the source game, which the mappings index)
        var bossRoot = (hkRootLevelContainer)ser.Read(new MemoryStream(File.ReadAllBytes(skeletonPath)));
        var boss = V<hkaAnimationContainer>(bossRoot).m_skeletons[0];
        animSkel.m_bones.Clear(); animSkel.m_bones.AddRange(boss.m_bones);
        animSkel.m_parentIndices.Clear(); animSkel.m_parentIndices.AddRange(boss.m_parentIndices);
        animSkel.m_referencePose.Clear(); animSkel.m_referencePose.AddRange(boss.m_referencePose);
        animSkel.m_referenceFloats.Clear(); animSkel.m_floatSlots.Clear(); animSkel.m_localFrames.Clear(); animSkel.m_partitions.Clear();

        // ragdoll skeleton from the source
        var rs = j.GetProperty("ragdoll_skeleton");
        ragSkel.m_name = rs.GetProperty("name").GetString();
        ragSkel.m_bones.Clear(); ragSkel.m_parentIndices.Clear(); ragSkel.m_referencePose.Clear();
        ragSkel.m_referenceFloats.Clear(); ragSkel.m_floatSlots.Clear(); ragSkel.m_localFrames.Clear(); ragSkel.m_partitions.Clear();
        foreach (var b in rs.GetProperty("bones").EnumerateArray())
        {
            ragSkel.m_bones.Add(new hkaBone { m_name = b.GetProperty("name").GetString(), m_lockTranslation = false });
            ragSkel.m_parentIndices.Add((short)b.GetProperty("parent").GetInt32());
            ragSkel.m_referencePose.Add(QS(b));
        }

        // bodies: template settings of the matching body part + source capsule / pose
        var templateNames = rd.m_bodyCinfos.Select(b => b.m_name ?? "").ToList();
        string fallback = templateNames.First(n => Key(n).StartsWith("pelvis"));
        var bodies = new List<hknpPhysicsSystemData.bodyCinfoWithAttachment>();
        var materials = new List<hknpMaterial>();
        var motions = new List<hknpMotionProperties>();
        var world = new List<Matrix4x4>();
        int bi = 0;
        foreach (var src in j.GetProperty("bodies").EnumerateArray())
        {
            string name = src.GetProperty("name").GetString()!;
            string tname = templateNames.FirstOrDefault(n => Key(n) == Key(name)) ?? fallback;
            Console.WriteLine($"body {bi,2} {name,-22} <- template settings of {tname}{(tname == fallback && Key(tname) != Key(name) ? " (no same part; fallback)" : "")}");
            var copy = V<hknpRagdollData>(Load());   // independent objects per body
            int ti = copy.m_bodyCinfos.FindIndex(b => b.m_name == tname);
            templateBodyIndex.Add(ti);
            var body = copy.m_bodyCinfos[ti];
            materials.Add(copy.m_materials[body.m_materialId]);
            motions.Add(copy.m_motionProperties[body.m_motionPropertiesId]);
            var shape = (hknpCapsuleShape)body.m_shape!;
            if (Environment.GetEnvironmentVariable("NR_RAGDOLL_KEEP_SHAPES") != "1") Capsule(shape, V3(src.GetProperty("a")), V3(src.GetProperty("b")), (float)src.GetProperty("radius").GetDouble());
            body.m_name = name;
            body.m_materialId = (ushort)bi;
            body.m_motionPropertiesId = (ushort)bi;
            var p = V3(src.GetProperty("position")); var q = Q(src.GetProperty("orientation"));
            body.m_position = new Vector4(p, 1);
            body.m_orientation = q;
            float mass = (float)src.GetProperty("mass").GetDouble();
            if (mass > 0) body.m_mass = mass;
            bodies.Add(body);
            world.Add(Matrix4x4.CreateFromQuaternion(q) * Matrix4x4.CreateTranslation(p));
            bi++;
        }
        rd.m_bodyCinfos.Clear(); rd.m_bodyCinfos.AddRange(bodies);
        rd.m_materials.Clear(); rd.m_materials.AddRange(materials);
        rd.m_motionProperties.Clear(); rd.m_motionProperties.AddRange(motions);
        rd.m_boneToBodyMap.Clear(); rd.m_boneToBodyMap.AddRange(Enumerable.Range(0, bodies.Count));
        rd.m_bodyTags.Clear();

        // joints: template ragdoll constraint per parent/child, pivot at the child's origin
        int ci = rd.m_constraintCinfos.FindIndex(c => c.m_constraintData is hkpRagdollConstraintData);
        var constraints = new List<hknpConstraintCinfo>();
        for (int child = 0; child < ragSkel.m_bones.Count; child++)
        {
            int parent = ragSkel.m_parentIndices[child];
            if (parent < 0) continue;
            var c = V<hknpRagdollData>(Load()).m_constraintCinfos[ci];
            c.m_bodyA = new hknpBodyId { m_serialAndIndex = (uint)parent };
            c.m_bodyB = new hknpBodyId { m_serialAndIndex = (uint)child };
            c.m_name = $"{ragSkel.m_bones[parent].m_name}-{ragSkel.m_bones[child].m_name}";
            var t = ((hkpRagdollConstraintData)c.m_constraintData!).m_atoms!.m_transforms!;
            Matrix4x4.Invert(world[parent], out var invA);
            t.m_transformA = world[child] * invA;   // child frame expressed in the parent body
            t.m_transformB = Matrix4x4.Identity;
            constraints.Add(c);
        }
        rd.m_constraintCinfos.Clear(); rd.m_constraintCinfos.AddRange(constraints);

        // skeleton mappers (indices are the source game's = the converted skeleton's)
        foreach (var mapper in root.m_namedVariants.Select(v => v.m_variant).OfType<hkaSkeletonMapper>())
        {
            var md = mapper.m_mapping!;
            bool animToRag = ReferenceEquals(md.m_skeletonA, animSkel);
            var src = j.GetProperty("mappers").EnumerateArray().First(m => (m.GetProperty("skeletonB").GetString() == rs.GetProperty("name").GetString()) == animToRag);
            md.m_simpleMappings.Clear();
            foreach (var s in src.GetProperty("simple").EnumerateArray())
                md.m_simpleMappings.Add(new hkaSkeletonMapperData.SimpleMapping { m_boneA = (short)s.GetProperty("a").GetInt32(), m_boneB = (short)s.GetProperty("b").GetInt32(), m_aFromBTransform = QS(s) });
            md.m_chainMappings.Clear();
            // Nightreign's ragdoll mappers use simple mappings only (the source's chain mappings crash it): bones a chain
            // would drive on the animation side are left unmapped (they keep their animated local pose).
            var chainBonesB = new List<short>();
            if (Environment.GetEnvironmentVariable("NR_RAGDOLL_CHAINS") == "1")
            foreach (var s in src.GetProperty("chain").EnumerateArray())
                md.m_chainMappings.Add(new hkaSkeletonMapperData.ChainMapping
                {
                    m_startBoneA = (short)s.GetProperty("startA").GetInt32(), m_endBoneA = (short)s.GetProperty("endA").GetInt32(),
                    m_startBoneB = (short)s.GetProperty("startB").GetInt32(), m_endBoneB = (short)s.GetProperty("endB").GetInt32(),
                    m_startAFromBTransform = QS(s.GetProperty("startAFromB")), m_endAFromBTransform = QS(s.GetProperty("endAFromB")),
                });
            md.m_unmappedBones.Clear(); md.m_unmappedBones.AddRange(src.GetProperty("unmapped").EnumerateArray().Select(x => (short)x.GetInt32()));
            if (md.m_chainMappings.Count == 0 && !animToRag)
                foreach (var c in src.GetProperty("chain").EnumerateArray())
                    for (int bb = c.GetProperty("startB").GetInt32(); bb <= c.GetProperty("endB").GetInt32(); bb++)
                        if (!md.m_unmappedBones.Contains((short)bb) && !md.m_simpleMappings.Any(m => m.m_boneB == bb)) md.m_unmappedBones.Add((short)bb);
            md.m_unmappedBones.Sort();
            md.m_partitionMap.Clear(); md.m_simpleMappingPartitionRanges.Clear(); md.m_chainMappingPartitionRanges.Clear();
            md.m_extractedMotionMapping = QS(src.GetProperty("extracted"));
            Console.WriteLine($"mapper {(animToRag ? "animation -> ragdoll" : "ragdoll -> animation")}: {md.m_simpleMappings.Count} simple, {md.m_chainMappings.Count} chain, {md.m_unmappedBones.Count} unmapped");
        }

        using (var fs = File.Create(outPath)) ser.Write(root, fs);
        WritePwv(Path.ChangeExtension(templatePath, ".hkxpwv"), Path.ChangeExtension(outPath, ".hkxpwv"), templateBodyIndex, animSkel.m_bones.Count);
        var check = V<hknpRagdollData>((hkRootLevelContainer)ser.Read(new MemoryStream(File.ReadAllBytes(outPath))));
        Console.WriteLine($"wrote {outPath}: {check.m_bodyCinfos.Count} bodies, {check.m_constraintCinfos.Count} joints, ragdoll skeleton {check.m_skeleton!.m_bones.Count} bones, animation skeleton {animSkel.m_bones.Count} bones");
        return check.m_bodyCinfos.Count == bodies.Count ? 0 : 1;
    }

    // .hkxpwv (chrbnd 500): per-body ragdoll data next to the ragdoll. Nightreign layout (read from the donor's file):
    // 0x20 header {u32 version 2, u16 0, u16 bodies, u16 bones, u16 bodies, zeros}, bodies x u32 0x0000FFFF,
    // bones x 8 bytes {0x0000FFFF, 0}, bodies x 16 bytes (per-body codes - copied from the matching donor body).
    static void WritePwv(string template, string outPath, List<int> fromBody, int bones)
    {
        var t = File.ReadAllBytes(template);
        int tb = BitConverter.ToUInt16(t, 6), tbones = BitConverter.ToUInt16(t, 8);
        int tailAt = 0x20 + tb * 4 + tbones * 8;
        if (BitConverter.ToUInt32(t, 0) != 2 || t.Length != tailAt + tb * 16) throw new InvalidDataException("unexpected hkxpwv layout in the template");
        int n = fromBody.Count;
        var o = new byte[0x20 + n * 4 + bones * 8 + n * 16];
        Array.Copy(t, o, 0x20);
        BitConverter.GetBytes((ushort)n).CopyTo(o, 6);
        BitConverter.GetBytes((ushort)bones).CopyTo(o, 8);
        BitConverter.GetBytes((ushort)n).CopyTo(o, 10);
        for (int i = 0; i < n; i++) BitConverter.GetBytes(0xFFFFu).CopyTo(o, 0x20 + i * 4);
        for (int i = 0; i < bones; i++) BitConverter.GetBytes(0xFFFFu).CopyTo(o, 0x20 + n * 4 + i * 8);
        for (int i = 0; i < n; i++) Array.Copy(t, tailAt + fromBody[i] * 16, o, 0x20 + n * 4 + bones * 8 + i * 16, 16);
        File.WriteAllBytes(outPath, o);
        Console.WriteLine($"wrote {outPath}: {n} bodies, {bones} bones ({o.Length} bytes)");
    }

    // hknp capsule = segment a-b with radius r plus a thin box hull around it (8 corners, 6 planes), padded by 1% of r -
    // the construction found in Nightreign's own files (same corner order, so the template's faces/indices apply).
    static void Capsule(hknpCapsuleShape s, Vector3 a, Vector3 b, float r)
    {
        float eps = r * 0.01f;
        var d = b - a;
        var u = d.Length() > 1e-6f ? Vector3.Normalize(d) : Vector3.UnitY;
        var v = Math.Abs(Vector3.Dot(u, Vector3.UnitY)) < 0.99f ? Vector3.Normalize(Vector3.UnitY - u * Vector3.Dot(u, Vector3.UnitY))
                                                                : Vector3.Normalize(Vector3.UnitX - u * Vector3.Dot(u, Vector3.UnitX));
        var w = Vector3.Cross(u, v);
        var ae = a - u * eps; var be = b + u * eps;
        Vector3[] corners = { be + w * eps - v * eps, ae + w * eps - v * eps, be - w * eps - v * eps, ae - w * eps - v * eps,
                              be + w * eps + v * eps, ae + w * eps + v * eps, be - w * eps + v * eps, ae - w * eps + v * eps };
        s.m_vertices.Clear();
        for (int i = 0; i < 8; i++)
            s.m_vertices.Add(new Vector4(corners[i], BitConverter.Int32BitsToSingle(BitConverter.SingleToInt32Bits(0.5f) + i)));
        s.m_planes.Clear();
        s.m_planes.Add(new Vector4(u, -Vector3.Dot(u, b) - eps));
        s.m_planes.Add(new Vector4(-u, Vector3.Dot(u, a) - eps));
        s.m_planes.Add(new Vector4(w, -Vector3.Dot(w, a) - eps));
        s.m_planes.Add(new Vector4(-w, Vector3.Dot(w, a) - eps));
        s.m_planes.Add(new Vector4(-v, Vector3.Dot(v, a) - eps));
        s.m_planes.Add(new Vector4(v, -Vector3.Dot(v, a) - eps));
        s.m_a = new Vector4(a, r);
        s.m_b = new Vector4(b, 0);
        s.m_convexRadius = r - eps;
        s.m_maxAllowedPenetration = r * 0.331f;
    }
}
