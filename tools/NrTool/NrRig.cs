// nr-rig-retarget <behbnd.dcx (in place)> <donor skeleton.hkx> <target skeleton.hkx> <rig map .json | -> <report .json>
// A donor behbnd (e.g. the Troll's) holds rig-specific bone indices in two files: Characters\cXXXX.hkx (foot / hand IK
// driver legs and hands, bone-index character properties such as RefTwistNeckStart) and Behaviors\cXXXX.hkx (IK
// handles, root fix, twist modifiers). The shared Behaviors\c9997.hkx only binds to those properties. On a different
// skeleton the donor indices point at wrong or non-existent bones (the Troll has 228 bones, Taurus 86) and the graph
// does not run. This step maps every such index donor -> target by bone name (case, spaces and underscores ignored,
// plus an explicit per-boss rig map for renamed bones). Whatever cannot be mapped is removed or disabled and listed in
// the report - never pointed at an arbitrary bone.
using System.Text.Json;
using HKLib.hk2018;
using SoulsFormats;

static class NrRig
{
    // character properties that hold bone indices (by name: their role attribute is ROLE_DEFAULT)
    static readonly string[] BoneProps = { "RefTwistNeckStart", "RefTwistNeckEnd", "RefTwistSpineStart", "RefTwistSpineEnd", "CultRagdollBoneIndex", "RefQuadrupedTwistRoot" };

    public static int Run(string behbnd, string donorSkel, string targetSkel, string rigMap, string reportPath)
    {
        var donor = Bones(donorSkel);
        var target = Bones(targetSkel);
        var explicitMap = new Dictionary<string, string>();
        if (rigMap != "-")
        {
            using var d = JsonDocument.Parse(File.ReadAllText(rigMap));
            foreach (var p in d.RootElement.GetProperty("bones").EnumerateObject()) explicitMap[p.Name] = p.Value.GetString()!;
        }
        static string Norm(string s) => s.Replace(" ", "").Replace("_", "").ToLowerInvariant();
        var targetByNorm = target.Select((n, i) => (n, i)).GroupBy(x => Norm(x.n)).ToDictionary(g => g.Key, g => g.First().i);
        var report = new List<string>();
        int Map(int idx, string what)
        {
            if (idx < 0) return idx;
            if (idx >= donor.Count) { report.Add($"{what}: donor index {idx} out of range"); return int.MinValue; }
            string name = donor[idx];
            string want = explicitMap.TryGetValue(name, out var m) ? m : name;
            if (targetByNorm.TryGetValue(Norm(want), out int t))
            {
                report.Add($"{what}: {idx} '{name}' -> {t} '{target[t]}'" + (want != name ? " (rig map)" : ""));
                return t;
            }
            report.Add($"{what}: {idx} '{name}' -> UNMAPPED");
            return int.MinValue;
        }

        var ser = NrHavok.Serializer();
        var bnd = BND4.Read(DCX.Decompress(File.ReadAllBytes(behbnd), out DCX.Type dcxType).ToArray());

        // ---- Characters\cXXXX.hkx (7000400)
        var charFile = bnd.Files.First(f => f.ID == 7000400);
        var croot = (hkRootLevelContainer)ser.Read(new MemoryStream(charFile.Bytes.ToArray()));
        var cd = (hkbCharacterData)croot.m_namedVariants[0].m_variant!;
        var removedLegs = new List<int>();
        var removedHands = new List<int>();
        foreach (var sheet in cd.m_propertySheets)
        {
            if (sheet is hkbFootIkDriverInfo foot)
                for (int i = foot.m_legs.Count - 1; i >= 0; i--)
                {
                    var l = foot.m_legs[i];
                    int h = Map(l.m_hipIndex, $"footIK leg {i} hip"), k = Map(l.m_kneeIndex, $"footIK leg {i} knee"), a = Map(l.m_ankleIndex, $"footIK leg {i} ankle");
                    int hs = Map(l.m_hipSiblingIndex, $"footIK leg {i} hipSibling"), ks = Map(l.m_kneeSiblingIndex, $"footIK leg {i} kneeSibling");
                    if (new[] { h, k, a, hs, ks }.Contains(int.MinValue)) { foot.m_legs.RemoveAt(i); removedLegs.Add(i); report.Add($"footIK leg {i} REMOVED"); continue; }
                    (l.m_hipIndex, l.m_kneeIndex, l.m_ankleIndex, l.m_hipSiblingIndex, l.m_kneeSiblingIndex) = ((short)h, (short)k, (short)a, (short)hs, (short)ks);
                }
            if (sheet is hkbHandIkDriverInfo hand)
                for (int i = hand.m_hands.Count - 1; i >= 0; i--)
                {
                    var x = hand.m_hands[i];
                    int s = Map(x.m_shoulderIndex, $"handIK hand {i} shoulder"), e = Map(x.m_elbowIndex, $"handIK hand {i} elbow"), w = Map(x.m_wristIndex, $"handIK hand {i} wrist");
                    int ss = Map(x.m_shoulderSiblingIndex, $"handIK hand {i} shoulderSibling"), es = Map(x.m_elbowSiblingIndex, $"handIK hand {i} elbowSibling");
                    if (new[] { s, e, w, ss, es }.Contains(int.MinValue)) { hand.m_hands.RemoveAt(i); removedHands.Add(i); report.Add($"handIK hand {i} REMOVED"); continue; }
                    (x.m_shoulderIndex, x.m_elbowIndex, x.m_wristIndex, x.m_shoulderSiblingIndex, x.m_elbowSiblingIndex) = ((short)s, (short)e, (short)w, (short)ss, (short)es);
                }
            if (sheet is hkbMirroredSkeletonInfo mir && mir.m_bonePairMap.Count > 0)
            {
                report.Add($"mirror bone pair map ({mir.m_bonePairMap.Count}) CLEARED (rig specific)");
                mir.m_bonePairMap.Clear();
            }
        }
        var names = cd.m_stringData!.m_characterPropertyNames;
        var values = cd.m_characterPropertyValues!.m_wordVariableValues;
        bool twistBroken = false;
        foreach (var prop in BoneProps)
        {
            int i = names.IndexOf(prop);
            if (i < 0 || i >= values.Count) continue;
            int v = values[i].m_value;
            int m = Map(v, $"property {prop}");
            if (m == int.MinValue) { values[i].m_value = -1; twistBroken |= prop.StartsWith("RefTwist"); report.Add($"property {prop} set to -1"); }
            else values[i].m_value = m;
        }
        int en = names.IndexOf("RefTwistEnable");
        if (twistBroken && en >= 0) { values[en].m_value = 0; report.Add("property RefTwistEnable set to 0 (twist bones unmapped)"); }
        foreach (var vv in cd.m_characterPropertyValues.m_variantVariableValues.OfType<hkbBoneIndexArray>())
            if (vv.m_boneIndices.Count > 0) { report.Add($"character bone index array ({vv.m_boneIndices.Count}) CLEARED"); vv.m_boneIndices.Clear(); }
        cd.m_numBonesPerLod.Clear();
        charFile.Bytes = Write(ser, croot);

        // ---- Behaviors\cXXXX.hkx (7000500)
        var behFile = bnd.Files.First(f => f.ID == 7000500);
        var broot = (hkRootLevelContainer)ser.Read(new MemoryStream(behFile.Bytes.ToArray()));
        var all = BehInfo.Walk(broot);
        var lists = all.OfType<hkbModifierList>().ToList();
        void RemoveModifier(hkbModifier mod, string why)
        {
            foreach (var l in lists) l.m_modifiers.Remove(mod);
            report.Add($"modifier '{mod.m_name}' ({mod.GetType().Name}) REMOVED: {why}");
        }
        foreach (var o in all)
        {
            switch (o)
            {
                case hkbGetHandleOnBoneModifier g:
                {
                    int m = Map(g.m_animationBoneIndex, $"modifier '{g.m_name}' animationBone");
                    if (m == int.MinValue) RemoveModifier(g, "bone unmapped"); else g.m_animationBoneIndex = (short)m;
                    break;
                }
                case CustomBoneFixModifier c:
                {
                    int m = Map(c.m_targetBoneIndex, $"modifier '{c.m_name}' targetBone");
                    if (m == int.MinValue) RemoveModifier(c, "bone unmapped"); else c.m_targetBoneIndex = (short)m;
                    break;
                }
                case hkbTwistModifier t:
                {
                    int s = Map(t.m_startBoneIndex, $"modifier '{t.m_name}' startBone"), e = Map(t.m_endBoneIndex, $"modifier '{t.m_name}' endBone");
                    if (s == int.MinValue || e == int.MinValue) RemoveModifier(t, "bone unmapped"); else (t.m_startBoneIndex, t.m_endBoneIndex) = ((short)s, (short)e);
                    break;
                }
                case CustomLookAtTwistModifier lt:
                {
                    bool bad = false;
                    foreach (var p in lt.m_twistParam)
                    {
                        int s = Map(p.m_startBoneIndex, $"modifier '{lt.m_name}' twist start"), e = Map(p.m_endBoneIndex, $"modifier '{lt.m_name}' twist end");
                        if (s == int.MinValue || e == int.MinValue) bad = true; else (p.m_startBoneIndex, p.m_endBoneIndex) = ((short)s, (short)e);
                    }
                    if (bad) RemoveModifier(lt, "bone unmapped");
                    break;
                }
            }
        }
        // hand IK controls fed by removed handle modifiers (bindings to targetHandle) have no target any more
        bool handlesRemoved = report.Any(r => r.Contains("(hkbGetHandleOnBoneModifier) REMOVED"));
        foreach (var hc in all.OfType<hkbHandIkControlsModifier>().ToList())
            if (handlesRemoved && hc.m_variableBindingSet != null && hc.m_variableBindingSet.m_bindings.Any(b => b.m_memberPath!.Contains("targetHandle")))
                RemoveModifier(hc, "its target handles came from removed handle modifiers");
        // hand IK controls refer to driver hands by index: drop controls of removed hands, renumber the rest
        foreach (var hc in all.OfType<hkbHandIkControlsModifier>())
        {
            hc.m_hands.RemoveAll(h => removedHands.Contains(h.m_handIndex));
            foreach (var h in hc.m_hands) h.m_handIndex -= removedHands.Count(r => r < h.m_handIndex);
            if (!lists.Any(l => l.m_modifiers.Contains(hc))) continue;
            if (hc.m_hands.Count == 0) RemoveModifier(hc, "all its hands were removed");
            else if (hc.m_variableBindingSet != null) report.Add($"modifier '{hc.m_name}' kept {hc.m_hands.Count} hands - CHECK its bindings");
        }
        foreach (var fc in all.OfType<hkbFootIkControlsModifier>())
            if (fc.m_legs.Count > 0) report.Add($"modifier '{fc.m_name}' has {fc.m_legs.Count} per-leg controls - CHECK against removed legs");
        behFile.Bytes = Write(ser, broot);

        File.WriteAllBytes(behbnd, DCX.Compress(bnd.Write(), dcxType).ToArray());
        File.WriteAllText(reportPath, JsonSerializer.Serialize(report, new JsonSerializerOptions { WriteIndented = true }));
        foreach (var r in report) Console.WriteLine(r);
        Console.WriteLine($"donor {donor.Count} bones, target {target.Count} bones; removed legs [{string.Join(",", removedLegs)}] hands [{string.Join(",", removedHands)}]");
        return 0;
    }

    static byte[] Write(HKLib.Serialization.hk2018.Binary.HavokBinarySerializer ser, IHavokObject o)
    {
        using var ms = new MemoryStream();
        ser.Write(o, ms);
        return ms.ToArray();
    }

    public static List<string> Bones(string skeletonHkx)
    {
        var root = (hkRootLevelContainer)NrHavok.Serializer().Read(new MemoryStream(File.ReadAllBytes(skeletonHkx)));
        var c = (hkaAnimationContainer)root.m_namedVariants.First(v => v.m_variant is hkaAnimationContainer).m_variant!;
        return c.m_skeletons[0].m_bones.Select(b => b.m_name ?? "").ToList();
    }
}
