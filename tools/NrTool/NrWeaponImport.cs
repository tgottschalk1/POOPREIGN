// ELDEN RING player-weapon import helpers (tools/weapons/import_weapons.py).
//
// clips-selfcontain <anibnd.dcx> <entry-name regex> <out dir>
//   ER's DLC player clips (c0000_dlc01/02) are TCRF tagfiles whose types live in the archive's compendium
//   (entry 7000000). Each matching clip is read with that compendium and written back as a self-contained
//   tagfile, which nr-append-anims can add to any Nightreign division (NR has no c0000_dlc02, and its own
//   c0000_dlc01 is a different archive).
//
// graph-weapon-merge <er graph.hkx> <nr graph.hkx> <section list, e.g. 55,60,861> <out.hkx> <report.json>
//   Every player CMSG lists one clip generator per animation section it can play (a023_030000, a024_030000, ...).
//   For each ER CMSG holding clips of a wanted section, the NR CMSG with the same name / animId / offsetType gets
//   those ER clip generators appended (skipped where NR already has that clip). ER CMSGs with wanted clips and no
//   NR counterpart are only reported: they belong to states Nightreign's graph does not have.
//   The ER graph is read with HKLib's unpatched (ELDEN RING) registry BEFORE NrHavok patches it for NR's
//   CustomManualSelectorGenerator hash; the ER clip objects are then serialised in the NR graph as plain objects.
using System.Collections;
using System.Reflection;
using System.Text.Json;
using System.Text.RegularExpressions;
using HKLib.hk2018;
using HKLib.Serialization.hk2018.Binary;
using SoulsFormats;

static class NrWeaponImport
{
    public static int ClipsSelfContain(string anibnd, string pattern, string outDir)
    {
        var bnd = BND4.Read(DCX.Decompress(File.ReadAllBytes(anibnd), out _).ToArray());
        var compendium = bnd.Files.Single(f => f.Name.EndsWith(".compendium", StringComparison.OrdinalIgnoreCase));
        var rx = new Regex(pattern, RegexOptions.IgnoreCase);
        Directory.CreateDirectory(outDir);
        int n = 0;
        foreach (var f in bnd.Files)
        {
            string name = Path.GetFileName(f.Name.Replace('\\', '/'));
            if (!name.EndsWith(".hkx", StringComparison.OrdinalIgnoreCase) || !rx.IsMatch(name)) continue;
            var reader = new HavokBinarySerializer();
            reader.LoadCompendium(new MemoryStream(compendium.Bytes.ToArray()));
            var root = (hkRootLevelContainer)reader.Read(new MemoryStream(f.Bytes.ToArray()));
            var container = root.m_namedVariants.Select(v => v.m_variant).OfType<hkaAnimationContainer>().Single();
            if (container.m_animations.Count != 1 || container.m_bindings.Count != 1)
                throw new InvalidDataException($"{name}: expected one animation + binding");
            using var ms = new MemoryStream();
            new HavokBinarySerializer().Write(root, ms);
            var bytes = ms.ToArray();
            if (System.Text.Encoding.ASCII.GetString(bytes).Contains("TCRF"))
                throw new InvalidDataException($"{name}: output still references a compendium");
            // Must read back without any compendium.
            var check = (hkRootLevelContainer)new HavokBinarySerializer().Read(new MemoryStream(bytes));
            var a0 = container.m_animations[0];
            var a1 = check.m_namedVariants.Select(v => v.m_variant).OfType<hkaAnimationContainer>().Single().m_animations[0];
            if (a0.m_duration != a1.m_duration || a0.m_numberOfTransformTracks != a1.m_numberOfTransformTracks)
                throw new InvalidDataException($"{name}: round trip changed the animation");
            File.WriteAllBytes(Path.Combine(outDir, name), bytes);
            n++;
        }
        Console.WriteLine($"clips-selfcontain: {n} clips from {Path.GetFileName(anibnd)} -> {outDir}");
        return n > 0 ? 0 : 1;
    }

    static int Section(string? clipName)
    {
        var m = Regex.Match(clipName ?? "", @"^a(\d{3})_\d{6}$");
        return m.Success ? int.Parse(m.Groups[1].Value) : -1;
    }

    static string Key(CustomManualSelectorGenerator c) => $"{c.m_name}|{c.m_animId}|{c.m_offsetType}";

    public static int GraphMerge(string erPath, string nrPath, string sectionList, string outPath, string reportPath)
    {
        if (Path.GetFullPath(nrPath) == Path.GetFullPath(outPath))
            throw new InvalidDataException("graph-weapon-merge must not overwrite its input");
        var wanted = sectionList.Split(',').Select(int.Parse).ToHashSet();
        // 1. ER graph with the stock registry (must happen before NrHavok.Serializer() patches it).
        var erRoot = new HavokBinarySerializer().Read(new MemoryStream(File.ReadAllBytes(erPath)));
        var erCmsgs = BehInfo.Walk(erRoot).OfType<CustomManualSelectorGenerator>().ToList();
        // 2. NR graph with the patched registry.
        var ser = NrHavok.Serializer();
        var nrBytes = File.ReadAllBytes(nrPath);
        var nrRoot = ser.Read(new MemoryStream(nrBytes));
        var nrCmsgs = BehInfo.Walk(nrRoot).OfType<CustomManualSelectorGenerator>().ToList();
        int before = nrCmsgs.Sum(c => c.m_generators.Count);
        var nrByKey = nrCmsgs.GroupBy(Key).ToDictionary(g => g.Key, g => g.ToList());
        var erByKey = erCmsgs.GroupBy(Key).ToDictionary(g => g.Key, g => g.ToList());

        int added = 0, present = 0, withTriggers = 0;
        var merged = new List<object>();
        var missing = new List<object>();
        var perSection = new SortedDictionary<int, int>();
        foreach (var (key, ers) in erByKey)
        {
            var wantedClips = ers.SelectMany(c => c.m_generators.OfType<hkbClipGenerator>())
                .Where(g => wanted.Contains(Section(g.m_animationName))).ToList();
            if (wantedClips.Count == 0) continue;
            if (!nrByKey.TryGetValue(key, out var nrs))
            {
                var e = ers[0];
                missing.Add(new { cmsg = e.m_name, animId = e.m_animId, offset = e.m_offsetType.ToString(),
                    clips = wantedClips.Select(g => g.m_animationName).Distinct().ToList() });
                continue;
            }
            foreach (var nr in nrs)
            {
                var have = nr.m_generators.OfType<hkbClipGenerator>().Select(g => g.m_animationName).ToHashSet();
                var newClips = new List<string>();
                foreach (var g in wantedClips.GroupBy(g => g.m_animationName).Select(x => x.First()))
                {
                    if (have.Contains(g.m_animationName)) { present++; continue; }
                    var trig = typeof(hkbClipGenerator).GetField("m_triggers")?.GetValue(g);
                    if (trig != null) withTriggers++;
                    nr.m_generators.Add(g);
                    have.Add(g.m_animationName);
                    newClips.Add(g.m_animationName!);
                    int s = Section(g.m_animationName);
                    perSection[s] = perSection.GetValueOrDefault(s) + 1;
                    added++;
                }
                if (newClips.Count > 0)
                    merged.Add(new { cmsg = nr.m_name, animId = nr.m_animId, offset = nr.m_offsetType.ToString(), added = newClips });
            }
        }
        using (var ms = new MemoryStream())
        {
            ser.Write(nrRoot, ms);
            var bytes = ms.ToArray();
            var check = BehInfo.Walk(NrHavok.Serializer().Read(new MemoryStream(bytes)));
            int clips = check.OfType<CustomManualSelectorGenerator>().Sum(c => c.m_generators.Count);
            if (clips != before + added) throw new InvalidDataException($"graph re-read: {clips} clips, expected {before + added}");
            File.WriteAllBytes(outPath, bytes);
        }
        File.WriteAllText(reportPath, JsonSerializer.Serialize(new {
            sections = wanted.OrderBy(x => x), added, already_present = present, clips_with_triggers = withTriggers,
            added_per_section = perSection, merged, er_only_cmsgs = missing }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"graph-weapon-merge: +{added} clip generators ({string.Join(", ", perSection.Select(p => $"a{p.Key:D3}:{p.Value}"))}), " +
                          $"{present} already present, {missing.Count} ER-only CMSGs, {withTriggers} with triggers -> {outPath}");
        return 0;
    }

    // parts-matpath <in.partsbnd.dcx> <out.partsbnd.dcx> <regex> <replacement>
    //   Rewrites every FLVER material's MTD path (Regex.Replace). ER DLC weapons name their materials under
    //   Material\mtd_DLC01\Parts_DLC01\matxml\; Nightreign does not resolve those for these parts (the mesh draws
    //   nothing), so the importer moves them to the base-game Material\mtd\Parts\matxml\ form.
    public static int PartsMatPath(string input, string output, string pattern, string replacement)
    {
        var bnd = BND4.Read(DCX.Decompress(File.ReadAllBytes(input), out DCX.Type type).ToArray());
        var rx = new Regex(pattern, RegexOptions.IgnoreCase);
        int changed = 0;
        foreach (var f in bnd.Files.Where(f => f.Name.EndsWith(".flver", StringComparison.OrdinalIgnoreCase)))
        {
            var flver = FLVER2.Read(f.Bytes.ToArray());
            foreach (var m in flver.Materials)
            {
                var updated = rx.Replace(m.MTD, replacement);
                if (updated != m.MTD) { Console.WriteLine($"{Path.GetFileName(f.Name)}: {m.MTD} -> {updated}"); m.MTD = updated; changed++; }
            }
            f.Bytes = flver.Write();
        }
        File.WriteAllBytes(output, DCX.Compress(bnd.Write(), type).ToArray());
        Console.WriteLine($"parts-matpath: {changed} material path(s) -> {output}");
        return 0;
    }

    // parts-nr <ER partsbnd.dcx> <donor NR partsbnd.dcx> <out partsbnd.dcx>
    //   ELDEN RING weapon FLVERs (0x2001A, one interleaved vertex buffer per mesh) draw NOTHING as Nightreign weapon
    //   parts (2026-11-28: ER's own base-game wp_a_0200 is invisible in NR, NR's 0x20021 copy of it renders). NR parts
    //   use one attribute per vertex buffer and no motion-blur face sets. Each FLVER is rebuilt on the donor's header
    //   and single-attribute layouts: Position / Normal / Tangent / BoneIndices (UShort2 rigid, UByte4 + BoneWeights
    //   skinned) / UV Short4. Nodes, dummies, skeleton, GX lists, materials (MTD reduced to its file name as NR stores
    //   it), LOD face sets and bounds are kept. Vertex colours are dropped (NR weapons carry none).
    public static int PartsToNr(string input, string donorPath, string output, bool rigid = false)
    {
        // rigid: every mesh becomes an unskinned part bound to node 0 (MHW weapons built through unity-model come out
        // skinned in the 0x20021 character layout; NR weapon parts are rigid)
        var donorBnd = BND4.Read(DCX.Decompress(File.ReadAllBytes(donorPath), out _).ToArray());
        var donor = FLVER2.Read(donorBnd.Files.First(f => f.Name.EndsWith(".flver", StringComparison.OrdinalIgnoreCase)).Bytes.ToArray());
        int Layout(FLVER.LayoutSemantic s, FLVER.LayoutType t)
        {
            int i = donor.BufferLayouts.FindIndex(l => l.Count == 1 && l[0].Semantic == s && l[0].Type == t);
            if (i < 0) throw new InvalidDataException($"donor lacks a single {s}:{t} layout");
            return i;
        }
        int pos = Layout(FLVER.LayoutSemantic.Position, FLVER.LayoutType.Float3), nrm = Layout(FLVER.LayoutSemantic.Normal, FLVER.LayoutType.UByte4),
            tan = Layout(FLVER.LayoutSemantic.Tangent, FLVER.LayoutType.UByte4), uv = Layout(FLVER.LayoutSemantic.UV, FLVER.LayoutType.Short4),
            bi2 = Layout(FLVER.LayoutSemantic.BoneIndices, FLVER.LayoutType.UShort2), bi4 = Layout(FLVER.LayoutSemantic.BoneIndices, FLVER.LayoutType.UByte4),
            bw = Layout(FLVER.LayoutSemantic.BoneWeights, FLVER.LayoutType.UByte4Norm);
        var bnd = BND4.Read(DCX.Decompress(File.ReadAllBytes(input), out DCX.Type type).ToArray());
        foreach (var f in bnd.Files.Where(f => f.Name.EndsWith(".flver", StringComparison.OrdinalIgnoreCase)))
        {
            var src = FLVER2.Read(f.Bytes.ToArray());
            if (src.Header.Version == donor.Header.Version && !rigid) continue;
            var dst = new FLVER2();
            dst.Header.Version = donor.Header.Version;
            dst.Header.Unicode = donor.Header.Unicode;
            dst.Header.BigEndian = false;
            dst.Header.Unk5D = donor.Header.Unk5D;
            dst.Header.Unk74 = donor.Header.Unk74;
            dst.Header.Unk68 = donor.Header.Unk68;
            dst.Header.BoundingBoxMin = src.Header.BoundingBoxMin;
            dst.Header.BoundingBoxMax = src.Header.BoundingBoxMax;
            dst.BufferLayouts.Clear();
            foreach (var l in donor.BufferLayouts) dst.BufferLayouts.Add(l);
            dst.GXLists.Clear();
            foreach (var gx in src.GXLists) dst.GXLists.Add(gx);
            foreach (var n in src.Nodes) dst.Nodes.Add(n);
            foreach (var d in src.Dummies) dst.Dummies.Add(d);
            dst.Skeletons = src.Skeletons;
            foreach (var m in src.Materials)
            {
                m.MTD = Path.GetFileName(m.MTD.Replace((char)92, '/'));
                dst.Materials.Add(m);
            }
            foreach (var sm in src.Meshes)
            {
                bool skinned = sm.UseBoneWeights && !rigid;
                var mesh = new FLVER2.Mesh { MaterialIndex = sm.MaterialIndex, NodeIndex = rigid ? 0 : sm.NodeIndex,
                                             Dynamic = rigid ? (byte)0 : sm.Dynamic, UseBoneWeights = skinned, BoundingBox = sm.BoundingBox };
                if (!rigid) foreach (var b in sm.BoneIndices) mesh.BoneIndices.Add(b);
                foreach (var l in skinned ? new[] { pos, nrm, tan, bi4, bw, uv } : new[] { pos, nrm, tan, bi2, uv })
                    mesh.VertexBuffers.Add(new FLVER2.VertexBuffer(l));
                foreach (var v in sm.Vertices)
                {
                    var nv = new FLVER.Vertex { Position = v.Position, Normal = v.Normal, NormalW = v.NormalW };
                    nv.Tangents.Add(v.Tangents.Count > 0 ? v.Tangents[0] : new System.Numerics.Vector4(1, 0, 0, 1));
                    var uv0 = v.UVs.Count > 0 ? v.UVs[0] : System.Numerics.Vector3.Zero;
                    nv.UVs.Add(uv0);
                    nv.UVs.Add(v.UVs.Count > 1 ? v.UVs[1] : uv0);
                    for (int k = 0; k < 4; k++) { nv.BoneIndices[k] = v.BoneIndices[k]; nv.BoneWeights[k] = v.BoneWeights[k]; }
                    // NR rigid parts carry the vertex's node (ER keeps it only in NormalW) in the UShort2 bone stream:
                    // NR wp_a_1150 mesh 0 w 4 -> bones [4,4], mesh 1 w 3 -> [3,3]; ER's copy has [0,0,0,0].
                    if (!skinned) { int node = rigid ? 0 : v.NormalW; nv.NormalW = node; nv.BoneIndices[0] = node; nv.BoneIndices[1] = node; nv.BoneIndices[2] = 0; nv.BoneIndices[3] = 0; }
                    mesh.Vertices.Add(nv);
                }
                foreach (var fs in sm.FaceSets.Where(x => (x.Flags & FLVER2.FaceSet.FSFlags.MotionBlur) == 0))
                    mesh.FaceSets.Add(fs);
                dst.Meshes.Add(mesh);
            }
            f.Bytes = dst.Write();
            var check = FLVER2.Read(f.Bytes.ToArray());
            if (check.Meshes.Count != src.Meshes.Count || check.Meshes.Sum(m => m.Vertices.Count) != src.Meshes.Sum(m => m.Vertices.Count))
                throw new InvalidDataException($"{f.Name}: conversion changed the geometry");
            Console.WriteLine($"{Path.GetFileName(f.Name)}: 0x{src.Header.Version:X} -> 0x{check.Header.Version:X}, {check.Meshes.Count} meshes, " +
                              $"{check.Meshes.Sum(m => m.Vertices.Count)} vertices, {check.Materials.Count} materials");
        }
        File.WriteAllBytes(output, DCX.Compress(bnd.Write(), type).ToArray());
        return 0;
    }

    // msg-dump <msgbnd.dcx> <fmg name regex> <id regex> : "fmg<TAB>id<TAB>text" lines
    public static int MsgDump(string path, string fmgPattern, string idPattern)
    {
        var bnd = BND4.Read(DCX.Decompress(File.ReadAllBytes(path), out _).ToArray());
        var fr = new Regex(fmgPattern, RegexOptions.IgnoreCase); var ir = new Regex(idPattern);
        foreach (var f in bnd.Files.Where(f => f.Name.EndsWith(".fmg", StringComparison.OrdinalIgnoreCase)))
        {
            string fmgName = Path.GetFileNameWithoutExtension(f.Name.Replace((char)92, '/'));
            if (!fr.IsMatch(fmgName)) continue;
            foreach (var e in FMG.Read(f.Bytes.ToArray()).Entries.Where(e => ir.IsMatch(e.ID.ToString())))
                Console.WriteLine($"{fmgName}\t{e.ID}\t{(e.Text ?? "").Replace("\r", "").Replace("\n", "\\n")}");
        }
        return 0;
    }

    // msg-set <in msgbnd.dcx> <out msgbnd.dcx> <entries.json {"WeaponName": {"91000000": "text"}, ...}>
    //   Adds or replaces entries; every other entry is kept. Missing FMG = error.
    public static int MsgSet(string input, string output, string jsonPath)
    {
        var raw = DCX.Decompress(File.ReadAllBytes(input), out DCX.Type type).ToArray();
        var bnd = BND4.Read(raw);
        using var doc = JsonDocument.Parse(File.ReadAllText(jsonPath));
        int n = 0;
        foreach (var fmgSpec in doc.RootElement.EnumerateObject())
        {
            var file = bnd.Files.SingleOrDefault(f => Path.GetFileNameWithoutExtension(f.Name.Replace((char)92, '/'))
                                                    .Equals(fmgSpec.Name, StringComparison.OrdinalIgnoreCase))
                       ?? throw new InvalidDataException($"no FMG {fmgSpec.Name} in {input}");
            var fmg = FMG.Read(file.Bytes.ToArray());
            foreach (var e in fmgSpec.Value.EnumerateObject())
            {
                int id = int.Parse(e.Name);
                fmg.Entries.RemoveAll(x => x.ID == id);
                fmg.Entries.Add(new FMG.Entry(fmg, id, e.Value.GetString()!));
                n++;
            }
            fmg.Entries.Sort((a, b) => a.ID.CompareTo(b.ID));
            file.Bytes = fmg.Write();
        }
        File.WriteAllBytes(output, DCX.Compress(bnd.Write(), type).ToArray());
        Console.WriteLine($"msg-set: {n} entries -> {output}");
        return 0;
    }

    // bxf-add <in.bhd> <in.bdt> <out.bhd> <out.bdt> <source.bhd> <source.bdt> <name regex>
    //   Copies the entries of one split binder (e.g. ER menu/hi/00_solo: MENU_Knowledge_<icon>.tpf.dcx) whose file name
    //   matches into another (NR menu/00_solo_h) that lacks them, as new ids after the last one. Existing entries kept.
    public static int BxfAdd(string bhd, string bdt, string outBhd, string outBdt, string srcBhd, string srcBdt, string pattern)
    {
        var dst = BXF4.Read(bhd, bdt);
        var src = BXF4.Read(srcBhd, srcBdt);
        var rx = new Regex(pattern, RegexOptions.IgnoreCase);
        var have = dst.Files.Select(f => Path.GetFileName(f.Name.Replace((char)92, '/')).ToLowerInvariant()).ToHashSet();
        int next = dst.Files.Max(f => f.ID) + 1, n = 0;
        var template = dst.Files[^1];
        string folder = template.Name[..(template.Name.LastIndexOf((char)92) + 1)];
        foreach (var f in src.Files)
        {
            string leaf = Path.GetFileName(f.Name.Replace((char)92, '/'));
            if (!rx.IsMatch(leaf) || have.Contains(leaf.ToLowerInvariant())) continue;
            dst.Files.Add(new BinderFile(template.Flags, next++, folder + leaf, f.Bytes.ToArray()));
            Console.WriteLine($"+ {leaf}");
            n++;
        }
        dst.Write(outBhd, outBdt);
        var check = BXF4.Read(outBhd, outBdt);
        if (check.Files.Count != dst.Files.Count) throw new InvalidDataException("split binder did not round-trip");
        Console.WriteLine($"bxf-add: {n} entries -> {outBhd}");
        return 0;
    }

    // icon-custom <base bhd> <base bdt> <out bhd> <out bdt> <template leaf> <new id> <dds>
    //   An item icon from a picture instead of ELDEN RING's files (MHW Great Sword: MHW's own weapon-class icon): the
    //   template MENU_Knowledge_<id>.tpf.dcx entry of the split menu binder is cloned as MENU_Knowledge_<new id> with
    //   the given BC7 DDS (same size as the template's texture), replacing an earlier copy.
    public static int IconCustom(string bhd, string bdt, string outBhd, string outBdt, string templateLeaf, string newId, string ddsPath)
    {
        var bxf = BXF4.Read(bhd, bdt);
        string Leaf(BinderFile f) => Path.GetFileName(f.Name.Replace((char)92, '/'));
        var tmpl = bxf.Files.Single(f => Leaf(f).Equals(templateLeaf, StringComparison.OrdinalIgnoreCase));
        var tpf = TPF.Read(DCX.Decompress(tmpl.Bytes, out DCX.Type type).ToArray());
        var t = tpf.Textures.Single();
        byte[] dds = File.ReadAllBytes(ddsPath);
        int th = BitConverter.ToInt32(t.Bytes, 12), tw = BitConverter.ToInt32(t.Bytes, 16);
        int h = BitConverter.ToInt32(dds, 12), w = BitConverter.ToInt32(dds, 16);
        Console.WriteLine($"template {t.Name}: format {t.Format} {tw}x{th}; new {w}x{h}");
        if (w != tw || h != th) throw new InvalidDataException("the icon must have the template texture's size");
        bool Dx10(byte[] b) => BitConverter.ToUInt32(b, 84) == 0x30315844;
        if (!Dx10(dds) || !Dx10(t.Bytes)) throw new InvalidDataException("BC7 (DX10 header) icons only");
        Array.Copy(t.Bytes, 128, dds, 128, 4);  // the template's DXGI format (BC7 UNORM / sRGB)
        Console.WriteLine($"DXGI {BitConverter.ToInt32(dds, 128)}");
        string name = $"MENU_Knowledge_{int.Parse(newId):D5}";
        tpf.Textures.Clear();
        tpf.Textures.Add(new TPF.Texture(name, t.Format, t.Flags1, dds, tpf.Platform));
        string leaf = name + ".tpf.dcx";
        bxf.Files.RemoveAll(f => Leaf(f).Equals(leaf, StringComparison.OrdinalIgnoreCase));
        string folder = tmpl.Name[..(tmpl.Name.LastIndexOf((char)92) + 1)];
        bxf.Files.Add(new BinderFile(tmpl.Flags, bxf.Files.Max(f => f.ID) + 1, folder + leaf, DCX.Compress(tpf.Write(), type).ToArray()));
        bxf.Write(outBhd, outBdt);
        Console.WriteLine($"icon-custom: {leaf} -> {outBhd}");
        return 0;
    }

    // tpf-from-dds <dds> <texture name> <out tpf.dcx>: one BC7 texture as a TPF (a source atlas for icon-atlas)
    public static int TpfFromDds(string ddsPath, string name, string outTpf)
    {
        var tpf = new TPF { Platform = TPF.TPFPlatform.PC, Encoding = 1, Flag2 = 3 };
        tpf.Textures.Add(new TPF.Texture(name, 102, 0, File.ReadAllBytes(ddsPath), TPF.TPFPlatform.PC));
        File.WriteAllBytes(outTpf, DCX.Compress(tpf.Write(), DCX.Type.DCX_KRAK).ToArray());
        return 0;
    }

    // icon-atlas <src tpf.dcx> <src texture> <crops.json [{"name":"MENU_ItemIcon_12260","x":..,"y":..,"w":160,"h":160}]>
    //            <dst tpf.dcx> <out tpf.dcx> <new texture name> <out layout>
    //   Menu item icons are sub-rectangles of BC7 atlases (layout XML in 01_common_h.sblytbnd, texture in
    //   01_common_h.tpf). Copies the 4x4-aligned crops of an ER atlas block-for-block (lossless) into a new small BC7
    //   atlas added to Nightreign's TPF, and writes the matching layout (icons stacked vertically, 4 px apart).
    public static int IconAtlas(string srcTpf, string srcName, string cropsPath, string dstTpf, string outTpf, string newName, string layoutOut)
    {
        var src = TPF.Read(DCX.Decompress(File.ReadAllBytes(srcTpf), out _).ToArray());
        var tex = src.Textures.Single(t => t.Name == srcName);
        var (sw, sh, sdata) = Bc7Surface(tex.Bytes);
        using var doc = JsonDocument.Parse(File.ReadAllText(cropsPath));
        var crops = doc.RootElement.EnumerateArray().Select(c => (name: c.GetProperty("name").GetString()!, x: c.GetProperty("x").GetInt32(),
            y: c.GetProperty("y").GetInt32(), w: c.GetProperty("w").GetInt32(), h: c.GetProperty("h").GetInt32())).ToList();
        if (crops.Any(c => c.x % 4 != 0 || c.y % 4 != 0 || c.w % 4 != 0 || c.h % 4 != 0)) throw new InvalidDataException("crops must be 4-aligned");
        int width = 4; while (width < crops.Max(c => c.w)) width *= 2;
        int needed = crops.Sum(c => c.h + 4); int height = 4; while (height < needed) height *= 2;
        var data = new byte[width / 4 * (height / 4) * 16];
        var layout = new System.Text.StringBuilder();
        const string tifDir = @"W:\CL\data\Target\INTERROOT_win64\menu\ScaleForm\Tif\01_Common\High\";
        layout.Append($"<TextureAtlas imagePath=\"{tifDir}{newName}.tif\" width=\"{width}\" height=\"{height}\">\r\n");
        int oy = 0;
        foreach (var c in crops)
        {
            for (int by = 0; by < c.h / 4; by++)
                for (int bx = 0; bx < c.w / 4; bx++)
                    Array.Copy(sdata, (((c.y / 4 + by) * (sw / 4)) + c.x / 4 + bx) * 16, data, (((oy / 4 + by) * (width / 4)) + bx) * 16, 16);
            layout.Append($"\t<SubTexture name=\"{c.name}.png\" x=\"0\" width=\"{c.w}\" y=\"{oy}\" height=\"{c.h}\" originalWidth=\"{c.w}\" originalHeight=\"{c.h}\" half=\"0\"/>\r\n");
            oy += c.h + 4;
        }
        layout.Append("</TextureAtlas>\r\n");
        var dst = TPF.Read(DCX.Decompress(File.ReadAllBytes(dstTpf), out DCX.Type type).ToArray());
        if (dst.Textures.Any(t => t.Name == newName)) dst.Textures.RemoveAll(t => t.Name == newName);
        var template = dst.Textures.First(t => t.Format == tex.Format);
        dst.Textures.Add(new TPF.Texture(newName, tex.Format, template.Flags1, Bc7Dds(width, height, data), dst.Platform));
        File.WriteAllBytes(outTpf, DCX.Compress(dst.Write(), type).ToArray());
        File.WriteAllText(layoutOut, layout.ToString(), new System.Text.UTF8Encoding(false));
        Console.WriteLine($"icon-atlas: {crops.Count} icons -> {newName} {width}x{height}");
        return 0;
    }

    static (int w, int h, byte[] data) Bc7Surface(byte[] dds)
    {
        if (BitConverter.ToUInt32(dds, 0) != 0x20534444) throw new InvalidDataException("not a DDS");
        int h = BitConverter.ToInt32(dds, 12), w = BitConverter.ToInt32(dds, 16);
        bool dx10 = BitConverter.ToUInt32(dds, 84) == 0x30315844;
        int start = 128 + (dx10 ? 20 : 0);
        if (dx10 && BitConverter.ToUInt32(dds, 128) != 98) throw new InvalidDataException("atlas is not BC7");
        return (w, h, dds.Skip(start).Take(w / 4 * (h / 4) * 16).ToArray());
    }

    static byte[] Bc7Dds(int w, int h, byte[] data)
    {
        var o = new byte[148 + data.Length];
        void U(int at, uint v) => BitConverter.GetBytes(v).CopyTo(o, at);
        U(0, 0x20534444); U(4, 124); U(8, 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000); U(12, (uint)h); U(16, (uint)w);
        U(20, (uint)data.Length); U(28, 1); U(76, 32); U(80, 0x4); U(84, 0x30315844); U(108, 0x1000);
        U(128, 98); U(132, 3); U(136, 0); U(140, 1); U(144, 0);
        data.CopyTo(o, 148);
        return o;
    }

    // parts-graft <our partsbnd.dcx> <donor NR partsbnd.dcx> <out partsbnd.dcx> <dummy scale>
    //   Gives an imported weapon FLVER (one node) the donor weapon's nodes and dummies (hit capsule 100 / 110, slash trail
    //   300 / 301, effect points), dummy positions scaled along the blade (MHW Great Sword: MHW's own attack capsule
    //   reaches 2.0 m, NR's greatsword dummy 100 sits at 1.12 m -> 1.78). Node 0 keeps our name.
    public static int PartsGraft(string ours, string donorPath, string output, float scale)
    {
        var bnd = BND4.Read(DCX.Decompress(File.ReadAllBytes(ours), out DCX.Type type).ToArray());
        var donorBnd = BND4.Read(DCX.Decompress(File.ReadAllBytes(donorPath), out _).ToArray());
        var donor = FLVER2.Read(donorBnd.Files.First(f => f.ID == 200).Bytes.ToArray());
        foreach (var f in bnd.Files.Where(f => f.Name.EndsWith(".flver", StringComparison.OrdinalIgnoreCase)))
        {
            var fl = FLVER2.Read(f.Bytes.ToArray());
            string root = fl.Nodes[0].Name;
            fl.Nodes.Clear();
            foreach (var n in donor.Nodes) fl.Nodes.Add(n);
            fl.Nodes[0].Name = root;
            fl.Dummies.Clear();
            // negative scale: the blade runs along +Y (flipped model), so dummy points and their blade-facing forward flip
            foreach (var d in donor.Dummies) { d.Position *= scale; if (scale < 0) d.Forward = -d.Forward; fl.Dummies.Add(d); }
            fl.Skeletons = donor.Skeletons;
            f.Bytes = fl.Write();
            Console.WriteLine($"{Path.GetFileName(f.Name)}: {fl.Nodes.Count} nodes, {fl.Dummies.Count} dummies (x{scale})");
        }
        File.WriteAllBytes(output, DCX.Compress(bnd.Write(), type).ToArray());
        return 0;
    }
}
