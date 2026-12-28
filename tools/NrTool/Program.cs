// NrTool: read-only access to ELDEN RING NIGHTREIGN's archives through Smithbox 2.2.6's libraries (Andre.IO VFS,
// SoulsFormats). Never writes into the game folder.
//
//   NrTool list <regex>                     files in the archives whose path matches (e.g. "/chr/c4600")
//   NrTool extract <vfs path> <out dir>     raw file + decompressed copy (DCX) + binder entries unpacked
//   NrTool inspect <file>                   format / version report of a (DCX) file or binder
using System.Text;
using System.Text.RegularExpressions;
using Andre.Core;
using Andre.IO.VFS;
using SoulsFormats;

public static class Program
{
    static readonly string GameDir = Environment.GetEnvironmentVariable("NR_GAME_DIR")
        ?? @"C:\Program Files (x86)\Steam\steamapps\common\ELDEN RING NIGHTREIGN\Game";
    static readonly string SmithboxDir = Path.GetFullPath(Environment.GetEnvironmentVariable("NR_SMITHBOX_DIR")
        ?? Path.Combine(AppContext.BaseDirectory, @"..\..\..\smithbox"));

    static int Main(string[] args)
    {
        if (args.Length < 1) { Console.WriteLine("usage: list <regex> | extract <path> <out> | inspect <file>"); return 1; }
        // Smithbox resolves its UXM dictionaries relative to the current directory: make user paths absolute first.
        int[] localPathArgs = args[0] switch { "extract" => [2], "inspect" => [1], "clone-chr" => [3], "clone-beh" => [3], "flver-info" => [1], "flver-vertex" => [1], "ds1-model" => [1, 2, 3, 4, 6], "tpf-info" => [1], "binder-replace" => Enumerable.Range(1, args.Length - 1).Where(i => i == 1 || i % 2 == 1).ToArray(), "binder-remove" => [1], "flver-dummies" => [1, 2], "binder-get" => [1, 3], "hk-roundtrip" => [1, 2], "binder-set" => [1, 4], "tpf-dump" => [1, 2], "nr-skeleton" => [1, 2, 4], "tae-probe" => [1], "nr-tae" => [1, 2, 3, 5, 6], "tae-blade-vfx" => [1, 2, 3, 4, 5], "tae-speffect" => [1, 2, 3, 4, 5], "tae-ffx" => [1, 2, 3, 4, 5], "tae-native-states" => [1, 2, 3, 4], "fx-subset" => [1, 2, 3, 4, 5], "tae-dump" => args.Length > 4 ? [1, 4] : [1], "beh-info" => [1], "hk-dump" => [1], "anim-info" => args.Length > 2 ? [1, 2] : [1], "nr-anims" => [1, 3], "pack-anims" => [1, 2, 3, 4, 6], "nr-ragdoll" => [1, 2, 3, 4], "param-check" => [1], "param-build" => [1, 2], "nr-graph-remap" => [1, 2, 3, 4], "nr-rig-retarget" => args[4] == "-" ? [1, 2, 3, 5] : [1, 2, 3, 4, 5], _ => [] };
        if (args[0] == "tae-projectiles") localPathArgs = [1, 2, 3, 4, 5];
        if (args[0] == "flver-launch-dummy") localPathArgs = [1, 2, 3];
        if (args[0] == "hk-query-idle") localPathArgs = [1];
        if (args[0] == "clips-selfcontain") localPathArgs = [1, 3];
        if (args[0] == "parts-matpath") localPathArgs = [1, 2];
        if (args[0] == "parts-nr") localPathArgs = [1, 2, 3];
        if (args[0] == "parts-graft") localPathArgs = [1, 2, 3];
        if (args[0] == "parts-shimmer") localPathArgs = [1, 2];
        if (args[0] == "graph-sm-dump") localPathArgs = [1];
        if (args[0] == "graph-cmsg-info") localPathArgs = [1];
        if (args[0] == "graph-cmsg-animid") localPathArgs = [1, 4];
        if (args[0] == "graph-event-rename") localPathArgs = [1, 4];
        if (args[0] == "graph-event-alias") localPathArgs = [1, 4];
        if (args[0] == "graph-event-names") localPathArgs = [1];
        if (args[0] == "graph-set-clip") localPathArgs = [1, 4];
        if (args[0] == "graph-event-add") localPathArgs = [1, 3, 4];
        if (args[0] == "arena-deck") localPathArgs = [1, 2, 3];
        if (args[0] is "tae-ogre-catch" or "tae-grub-cast") localPathArgs = [1, 2];
        if (args[0] == "tae-event-bytes") localPathArgs = [1];
        if (args[0] == "tae-add-anims") localPathArgs = [1, 2, 3];
        if (args[0] == "icon-atlas") localPathArgs = [1, 3, 4, 5, 7];
        if (args[0] == "icon-custom") localPathArgs = [1, 2, 3, 4, 7];
        if (args[0] == "tpf-from-dds") localPathArgs = [1, 3];
        if (args[0] == "bxf-add") localPathArgs = [1, 2, 3, 4, 5, 6];
        if (args[0] == "msg-dump") localPathArgs = [1];
        if (args[0] == "msg-set") localPathArgs = [1, 2, 3];
        if (args[0] == "graph-weapon-merge") localPathArgs = [1, 2, 4, 5];
        if (args[0] == "hk-query-audit") localPathArgs = [1,2];
        if (args[0] == "relocate-owned-chr") localPathArgs = [1,4];
        if (args[0] == "sekiro-extract") localPathArgs = [2];
        if (args[0] == "sekiro-msb-enemies") localPathArgs = [1];
        if (args[0] == "flver-skinned") localPathArgs = [1, 2];
        if (args[0] == "flver-meshes") localPathArgs = [1];
        if (args[0] == "flver-bind") localPathArgs = [1, 2];
        if (args[0] == "mtd-textures") localPathArgs = [1];
        if (args[0] == "sekiro-model") localPathArgs = new[] { 1, 3, 4, 5 }.Concat(Enumerable.Range(7, Math.Max(0, args.Length - 7))).ToArray();
        if (args[0] == "nr-physics-preview") localPathArgs = [1, 2, 3, 4];
        if (args[0] == "source-param-export") localPathArgs = [1, 5];
        if (args[0] == "param-append") localPathArgs = [1, 2, 3, 4];
        if (args[0] == "regulation-replace-params") localPathArgs = [1, 2, 3];
        if (args[0] == "source-param-find") localPathArgs = [1, 6];
        if (args[0] == "skeleton-export") localPathArgs = [1, 2];
        if (args[0] == "nr-receiver-graph") localPathArgs = [1, 2, 3, 4];
        if (args[0] == "nr-append-anims") localPathArgs = [1, 2, 3, 4];
        if (args[0] == "nr-receiver-tae") localPathArgs = [1, 2, 3, 4, 5];
        if (args[0] == "nr-owner-grab-graph") localPathArgs = [1, 2];
        if (args[0] == "fxr-audit") localPathArgs = [1, 2];
        if (args[0] == "fx-pack") localPathArgs = [1, 2, 3, 4];
        if (args[0] == "fx-pack-dds") localPathArgs = Enumerable.Range(1, args.Length - 1).ToArray();
        if (args[0] == "fx-retexture") localPathArgs = [1, 2, 3, 4];
        if (args[0] == "unity-model") localPathArgs = [1, 2, 3, 4];
        if (args[0] == "tae-json") localPathArgs = Enumerable.Range(1, args.Length - 1).Where(i => i != 3).ToArray();
        if (args[0] == "fx-events") localPathArgs = [1, 2, 3, 4, 5];
        if (args[0] == "tae-strip-ffx") localPathArgs = [1, 2, 3];
        if (args[0] == "nr-critical-receiver") localPathArgs = [1, 2, 3, 4, 5];
        if (args[0] == "nr-metadata-cloth") localPathArgs = [1, 2, 3];
        if (args[0] == "clm-info") localPathArgs = [1];
        if (args[0] == "param-json") localPathArgs = [2];
        if (args[0] is "poop-native-inspect" or "poop-native-inventory") localPathArgs = [1, 2];
        if (args[0] == "poop-native-package") localPathArgs = [1, 2, 3];
        if (args[0] == "poop-source-map") localPathArgs = [2,3];
        if (args[0] == "arena-map") localPathArgs = [1, 2];
        if (args[0] == "arena-map-report") localPathArgs = [1, 2];
        if (args[0] == "arena-material") localPathArgs = [1, 2];
        if (args[0] == "arena-rigid") localPathArgs = [1];
        if (args[0] == "arena-rigid-report") localPathArgs = [1];
        if (args[0] == "nr-cloth-model") localPathArgs = [1, 2, 3, 4];
        if (args[0] == "game-list") localPathArgs = [2];
        if (args[0] == "game-extract") localPathArgs = [2, 4];
        if (args[0] == "bb-tpf") localPathArgs = Enumerable.Range(1, args.Length - 1).ToArray();
        if (args[0] == "bb-tpf-synth") localPathArgs = [1, 2];
        if (args[0] == "bb-identify") localPathArgs = [2, 4];
        if (args[0] == "ds3-gameparam") localPathArgs = [1, 2];
        if (args[0] == "ds2-regulation") localPathArgs = [1, 2];
        if (args[0] == "ds2-param-json") localPathArgs = [1, 2];
        if (args[0] == "tae-synth") localPathArgs = [1, 2, 3];
        if (args[0] == "ds3-msb-sounds") localPathArgs = [1, 2];
        if (args[0] == "ds2-msb-sounds") localPathArgs = [1, 2];
        if (args[0] == "flver-skin-check") localPathArgs = [1, 2, 3];
        if (args[0] == "flver-mesh-dump") localPathArgs = [1, 2];
        if (args[0] == "fx-model-textures") localPathArgs = [1, 2];
        if (args[0] == "nr-msb-summary") localPathArgs = [1, 2];
        if (args[0] == "emevd-find") localPathArgs = [1];
        if (args[0] == "nr-lab-warp") localPathArgs = [1, 2, 3];
        if (args[0] == "emevd-dump") localPathArgs = [1];
        if (args[0] == "nr-lab-quiet") localPathArgs = [1, 2, 5];
        if (args[0] == "fx-model") localPathArgs = [1, 2, 3, 5, 6];
        if (args[0] == "ffx-dlse") localPathArgs = [1, 2];
        if (args[0] == "arena-events") localPathArgs = [1, 2, 3];
        if (args[0] == "bb-model") {
            localPathArgs = args[3] == "-" ? [1, 4, 5, 7, 8] : [1, 3, 4, 5, 7, 8];
            args[2] = string.Join(";", args[2].Split(';', StringSplitOptions.RemoveEmptyEntries).Select(Path.GetFullPath));
        }
        foreach (int i in localPathArgs)
            if (i < args.Length) args[i] = Path.GetFullPath(args[i]);
        Directory.SetCurrentDirectory(SmithboxDir);
        switch (args[0])
        {
            case "arena-map": return ArenaMap.Run(args[1], args[2]);
            case "arena-events": return ArenaMap.Events(args[1], args[2], args[3]);
            case "arena-map-report": return ArenaMap.Report(args[1], args[2]);
            case "arena-rigid": return ArenaScenery.Run(args[1]);
            case "arena-material": {
                using var vfs=Vfs();
                return ArenaMaterial.Run(Undcx(vfs.ReadFileOrThrow("/material/allmaterial.matbinbnd.dcx").ToArray(),out _),args[1],args[2]);
            }
            case "arena-rigid-report": return ArenaScenery.Report(args[1]);
            case "nr-critical-receiver": return NrCriticalReceiver.Run(args[1], args[2], args[3], args[4], args[5]);
            case "nr-metadata-cloth": return NrMetadataCloth.Run(args[1], args[2], args[3]);
            case "nr-cloth-model": return NrClothModel.Run(args[1], args[2], args[3], args[4]);
            case "clm-info":
                Console.WriteLine(System.Text.Json.JsonSerializer.Serialize(CLM2.Read(args[1]),
                    new System.Text.Json.JsonSerializerOptions { IncludeFields = true, WriteIndented = true }));
                return 0;
            case "sfx-texture-ids":  // sfx-texture-ids <out.json>: numeric ids of every effect texture in the native sfx binders
            {
                using var vfs = Vfs();
                var ids = new SortedSet<int>();
                int binders = 0;
                foreach (var (name, _) in vfs.FileHeaders)
                {
                    if (name == null || !name.StartsWith("/sfx/", StringComparison.OrdinalIgnoreCase) || !name.EndsWith(".ffxbnd.dcx")) continue;
                    var bnd = BND4.Read(DCX.Decompress(vfs.ReadFileOrThrow(name).ToArray(), out _).ToArray());
                    ++binders;
                    foreach (var f in bnd.Files)
                    {
                        var m = Regex.Match(Path.GetFileName(f.Name ?? ""), @"^s(\d+)", RegexOptions.IgnoreCase);
                        if (m.Success) ids.Add(int.Parse(m.Groups[1].Value));
                    }
                }
                File.WriteAllText(args[1], System.Text.Json.JsonSerializer.Serialize(new { binders, ids }));
                Console.WriteLine($"{binders} sfx binders, {ids.Count} texture ids, min {ids.Min} max {ids.Max}");
                return 0;
            }
            case "list": return List(args[1]);
            case "extract": return Extract(args[1], args[2]);
            case "sekiro-list": return List(args[1], Game.SDT, SekiroDir());
            case "sekiro-msb-enemies": return SekiroMsb.Run(SekiroDir(), args[1]);
            case "spline-probe": return SplineProbe.Run(args[1]);
            case "graph-caps": { using var vfs = Vfs(); return GraphCaps.Run(vfs, args[1], args.Length > 3 ? int.Parse(args[2]) : -1, args.Length > 3 ? int.Parse(args[3]) : -1); }
            case "mtd-textures":  // mtd-textures <mtdbnd> <name regex>: texture slots of matching MTDs
            {
                var raw = File.ReadAllBytes(args[1]);
                var bnd = BND4.Read(DCX.Is(raw) ? DCX.Decompress(raw, out _).ToArray() : raw);
                var re = new Regex(args[2], RegexOptions.IgnoreCase);
                foreach (var f in bnd.Files.Where(f => re.IsMatch(Path.GetFileName(f.Name))).GroupBy(f => Path.GetFileName(f.Name)).Select(g => g.First()))
                {
                    var mtd = MTD.Read(f.Bytes.ToArray());
                    Console.WriteLine($"{Path.GetFileName(f.Name)} shader {mtd.ShaderPath}");
                    foreach (var t in mtd.Textures) Console.WriteLine($"   {t.Type} = {t.Path}");
                }
                return 0;
            }
            case "flver-bind":  // flver-bind <flver or chrbnd> <out.json>: every node's local bind transform (t, quaternion r, s)
            {
                var flver = LoadFlver(args[1]);
                var nodes = new Dictionary<string, object>();
                foreach (var n in flver.Nodes)
                {
                    System.Numerics.Matrix4x4.Decompose(n.ComputeLocalTransform(), out var sc, out var q, out var t);
                    nodes.TryAdd(n.Name, new { t = new[] { t.X, t.Y, t.Z }, r = new[] { q.X, q.Y, q.Z, q.W }, s = new[] { sc.X, sc.Y, sc.Z }, parent = n.ParentIndex >= 0 ? flver.Nodes[n.ParentIndex].Name : "" });
                }
                File.WriteAllText(args[2], System.Text.Json.JsonSerializer.Serialize(nodes));
                Console.WriteLine($"{nodes.Count} node bind transforms");
                return 0;
            }
            case "flver-meshes":  // flver-meshes <flver or chrbnd>: material, mesh node, and the nodes its vertices are skinned to
            {
                var flver = LoadFlver(args[1]);
                for (int m = 0; m < flver.Meshes.Count; m++)
                {
                    var mesh = flver.Meshes[m];
                    var used = new SortedDictionary<string, int>(StringComparer.Ordinal);
                    foreach (var v in mesh.Vertices)
                        for (int k = 0; k < 4; k++)
                        {
                            if (k > 0 && v.BoneWeights[k] == 0) continue;
                            int local = v.BoneIndices[k];
                            int global = mesh.BoneIndices.Count > 0 && local < mesh.BoneIndices.Count ? mesh.BoneIndices[local] : local;
                            string n = global >= 0 && global < flver.Nodes.Count ? flver.Nodes[global].Name : $"#{global}";
                            used[n] = used.GetValueOrDefault(n) + 1;
                        }
                    var mat = flver.Materials[mesh.MaterialIndex];
                    Console.WriteLine($"mesh {m}: mat '{mat.Name}' {Path.GetFileName(mat.MTD)} node '{flver.Nodes[mesh.NodeIndex].Name}' dyn={mesh.Dynamic} verts {mesh.Vertices.Count} bones {string.Join(",", used.OrderByDescending(x => x.Value).Take(6).Select(x => x.Key + ":" + x.Value))}");
                }
                return 0;
            }
            case "flver-mesh-dump": return MeshDump.Run(args[1], args[2]);
            case "flver-launch-dummy": return NrLaunchDummy.Run(args[1], args[2], args[3]);
            case "fx-model-textures": return FxModel.Textures(args[1], args[2]);
            case "nr-msb-summary": return NrMsbSummary.Run(args[1], args[2]);
            case "emevd-find": return EmevdFind.Run(args[1], args[2], args[3]);
            case "nr-lab-warp": return NrLabWarp.Run(args[1], args[2], args[3]);
            case "emevd-dump": return EmevdDump.Run(args[1]);
            case "nr-lab-quiet": return NrLabQuiet.Run(args[1], args[2], args[3], args[4], args[5]);
            case "ffx-dlse": return DlseDump.Run(args[1], args[2], args[3]);
            case "fx-model": return FxModel.Run(args[1], args[2], args[3], args[4], args[5], args[6], args.Length > 7 ? args[7] : null);
            case "tae-draw-masks": return NrDrawMasks.Run(args[1], args[2], args[3], args[4]);
            case "tae-import-aliases": return NrDrawMasks.Aliases(args[1], args[2], args[3]);
            case "flver-skin-check": return SkinCheck.Run(args[1], args[2], args[3], args.Length > 4 ? float.Parse(args[4], System.Globalization.CultureInfo.InvariantCulture) : 0.35f);
            case "flver-skinned":  // flver-skinned <flver or chrbnd> <out.json>: node names any vertex is skinned to (palettes resolved)
            {
                var flver = LoadFlver(args[1]);
                var used = new SortedSet<string>(StringComparer.Ordinal);
                var weight = new SortedDictionary<string, double>(StringComparer.Ordinal);
                foreach (var mesh in flver.Meshes)
                {
                    used.Add(flver.Nodes[mesh.NodeIndex].Name);
                    foreach (var v in mesh.Vertices)
                        for (int k = 0; k < 4; k++)
                        {
                            if (k > 0 && v.BoneWeights[k] == 0) continue;
                            int local = v.BoneIndices[k];
                            int global = mesh.BoneIndices.Count > 0 && local < mesh.BoneIndices.Count ? mesh.BoneIndices[local] : local;
                            if (global < 0 || global >= flver.Nodes.Count) continue;
                            string node = flver.Nodes[global].Name;
                            used.Add(node);
                            weight[node] = weight.GetValueOrDefault(node) + (v.BoneWeights[k] == 0 && k == 0 ? 1 : v.BoneWeights[k]);
                        }
                }
                foreach (var mesh in flver.Meshes) weight.TryAdd(flver.Nodes[mesh.NodeIndex].Name, 0);
                File.WriteAllText(args[2], System.Text.Json.JsonSerializer.Serialize(weight));
                Console.WriteLine($"{used.Count} skinned nodes of {flver.Nodes.Count}");
                return 0;
            }
            case "sekiro-extract": return Extract(args[1], args[2], Game.SDT, SekiroDir());
            case "game-list": return BbTools.GameList(args[1], args[2], args[3]);
            case "game-extract": return BbTools.GameExtract(args[1], args[2], args[3], args[4]);
            case "bb-tpf": return BbTools.Tpf(args[1], args[2..]);
            case "bb-tpf-synth": return BbTools.TpfSynth(args[1], args[2]);
            case "bb-identify": return BbIdentify.Run(args[1], args[2], args[3], args[4]);
            case "ds3-gameparam": return BbIdentify.Ds3GameParam(args[1], args[2]);
            case "ds2-regulation": return BbIdentify.Ds2Regulation(args[1], args[2]);
            case "ds2-param-json": return Ds2Params.Run(args[1], args[2]);
            case "tae-synth": return TaeSynth.Run(args[1], args[2], args[3]);
            case "ds3-msb-sounds": return BbIdentify.Ds3MsbSounds(args[1], args[2]);
            case "ds2-msb-sounds": return BbIdentify.Ds2MsbSounds(args[1], args[2]);
            case "bb-model": return BbTools.Model(args[1], args[2], args[3], args[4], args[5], args[6], args[7], args.Length > 8 ? args[8] : null);
            case "sekiro-model": return SekiroModel.Run(args[1], string.Join(";", args[2].Split(';').Select(Path.GetFullPath)), args[3], args[4], args[5], args[6], args[7], args.Skip(8));
            case "nr-physics-preview": return NrPhysicsPreview.Run(args[1], args[2], args[3], args[4]);
            case "hk-query-idle": return HkQueryIdle.Run(args[1], long.Parse(args[2]));
            case "hk-query-audit": return HkQueryIdle.Audit(args[1], args[2]);
            case "source-param-export": return SourceParams.Export(args[1], args[2], args[3], args[4], args[5]);
            case "param-append": return NrParams.Build(args[1], args[3], args[2], args[4]);
            case "regulation-replace-params": return NrRegulationMerge.Run(args[1], args[2], args[3]);
            case "source-param-find": return SourceParams.Export(args[1], args[2], args[3], ".", args[6], args[4], args[5]);
            case "skeleton-export": return NrSkeleton.Export(args[1], args[2]);
            case "inspect": Inspect(File.ReadAllBytes(args[1]), Path.GetFileName(args[1]), ""); return 0;
            case "fxr-audit": return NrFxAudit.Run(args[1], args[2]);
            case "fx-pack": return NrFxPack.Run(args[1],args[2],args[3],args[4]);
            case "fx-pack-dds": return NrFxPackDds.Run(args[1], args[2], args[3], args[4], args[5..]);
            case "fx-retexture": return NrFxRetexture.Run(args[1],args[2],args[3],args[4]);
            case "unity-model": return UnityModel.Run(args[1], args[2], args[3], args[4], args[5]);
            case "tae-death-mist": return NrDeathMist.Tae(args[1], args[2], args[3], args[4]);
            case "flver-death-dummies": return NrDeathMist.Dummies(args[1], int.Parse(args[2]), args[3]);
            case "tae-json": return NrTaeJson.Run(args[1], args[2], args[3], args[4], args[5], args[6..]);
            case "fx-events": return NrFxEvents.Run(args[1],args[2],args[3],args[4],args[5]);
            case "tae-strip-ffx": return NrTaeStripFfx.Run(args[1], args[2], args[3]);
            case "clone-chr": return CloneChr(args[1], args[2], args[3]);
            case "relocate-owned-chr": return RelocateOwnedChr.Run(args[1],args[2],args[3],args[4]);
            case "clone-beh": return CloneChr(args[1], args[2], args[3], ".behbnd.dcx");
            case "api":
                foreach (var tn in args.Skip(1))
                {
                    var t = new[] { typeof(FLVER2).Assembly, typeof(HKLib.hk2018.hkaSkeleton).Assembly, typeof(HKLib.Serialization.hk2018.Binary.HavokBinarySerializer).Assembly, typeof(HKLib.Serialization.hk2018.HavokSerializer).GetProperty("TypeRegistry")!.PropertyType.Assembly }.Select(a => a.GetType(tn)).FirstOrDefault(x => x != null);
                    Console.WriteLine($"== {tn}" + (t == null ? " NOT FOUND" : ""));
                    if (t == null) continue;
                    foreach (var m in t.GetFields()) Console.WriteLine($"  F {m.FieldType} {m.Name}");
                    foreach (var m in t.GetProperties()) Console.WriteLine($"  P {m.PropertyType.Name} {m.Name}");
                    foreach (var m in t.GetMethods().Where(x => x.DeclaringType == t)) Console.WriteLine($"  M {m}");
                    foreach (var i in t.GetInterfaces()) Console.WriteLine($"  I {i}");
                    foreach (var c in t.GetConstructors()) Console.WriteLine($"  C ({string.Join(", ", c.GetParameters().Select(p => $"{p.ParameterType.Name} {p.Name}"))})");
                    foreach (var m in t.GetMethods(System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance).Where(x => x.DeclaringType == t)) Console.WriteLine($"  m {m.Name}");
                }
                return 0;
            case "matbin":  // matbin <name substring>... : shader + samplers of materials in allmaterial.matbinbnd
            {               // (env NR_MATBIN_ARCHIVE = another allmaterial archive, e.g. the installed mod/material one)
                using var vfs = Vfs();
                var archive = Environment.GetEnvironmentVariable("NR_MATBIN_ARCHIVE");
                var raw = Undcx(archive != null ? File.ReadAllBytes(archive) : vfs.ReadFileOrThrow("/material/allmaterial.matbinbnd.dcx").ToArray(), out _);
                var bnd = BND4.Read(raw);
                foreach (var f in bnd.Files.Where(f => args.Skip(1).Any(a => f.Name.Contains(a, StringComparison.OrdinalIgnoreCase))).Take(40))
                {
                    var m = MATBIN.Read(f.Bytes.ToArray());
                    Console.WriteLine($"== {f.Name} | shader {m.ShaderPath} | source {m.SourcePath}");
                    foreach (var smp in m.Samplers) Console.WriteLine($"   sampler {smp.Type} = {smp.Path} | {string.Join(" ", smp.GetType().GetProperties().Where(pp => pp.Name != "Type" && pp.Name != "Path").Select(pp => $"{pp.Name}={pp.GetValue(smp)}"))}");
                    foreach (var prm in m.Params) Console.WriteLine($"   param {prm.Name} = {(prm.Value is System.Collections.IEnumerable en && prm.Value is not string ? string.Join(",", en.Cast<object>()) : prm.Value)}");
                }
                return 0;
            }
            case "matbin-remap":  // matbin-remap <plan.json>: materials onto vanilla template materials (MatbinRemap.cs)
            {
                using var vfs = Vfs();
                return MatbinRemap.Run(vfs.ReadFileOrThrow("/material/allmaterial.matbinbnd.dcx").ToArray(), args[1]);
            }
            case "matbin-list":  // matbin-list <regex on name> [regex on shader]: names + shaders (first 60)
            {
                using var vfs = Vfs();
                var bnd = BND4.Read(Undcx(vfs.ReadFileOrThrow("/material/allmaterial.matbinbnd.dcx").ToArray(), out _));
                var re = new Regex(args[1], RegexOptions.IgnoreCase);
                var shaderRe = args.Length > 2 ? new Regex(args[2], RegexOptions.IgnoreCase) : null;
                int n = 0;
                foreach (var f in bnd.Files.Where(f => re.IsMatch(Path.GetFileName(f.Name))))
                {
                    var m = MATBIN.Read(f.Bytes.ToArray());
                    if (shaderRe != null && !shaderRe.IsMatch(m.ShaderPath)) continue;
                    if (++n <= 60) Console.WriteLine($"{Path.GetFileName(f.Name),-50} {m.ShaderPath,-28} samplers {m.Samplers.Count}: {string.Join(", ", m.Samplers.Select(x => x.Type.Split("__snp_").Last() + "=" + x.Path))}");
                }
                Console.WriteLine($"{n} match(es) of {bnd.Files.Count}");
                return 0;
            }
            case "nr-graph-remap": return NrGraph.Run(args[1], args[2], args[3], args[4]);
            case "nr-rig-retarget": return NrRig.Run(args[1], args[2], args[3], args[4], args[5]);
            // param-dump <param> <id> [field regex] [regulation]: the optional 4th argument reads a regulation file
            // other than the installed game's (used to verify a candidate frozen base before accepting it).
            case "param-dump": return NrParams.Dump(args[1], int.Parse(args[2]), args.Length > 3 && args[3] != "-" ? args[3] : null,
                                                    args.Length > 4 ? args[4] : null);
            case "param-find": return NrParams.Find(args[1], args[2], args[3]);
            case "param-json": return NrParams.Json(args[1], args[2]);  // param-json <param> <out.json>
            case "poop-native-inspect": return PoopreignNative.Inspect(args[1],args[2]);
            case "poop-source-map": return PoopreignNative.SourceMap(args[1],args[2],args[3]);
            case "poop-native-inventory": return PoopreignNative.Inventory(args[1],args[2]);
            case "poop-native-package": return PoopreignNative.Package(args[1],args[2],args[3]);
            case "daybreak-arenas": return NrDaybreakArena.Run(args[1],args[2]);
            case "tae-native-states": return NrNativeStates.Run(args[1], args[2], args[3], args[4]);
            case "tae-blade-vfx": return NrBladeVfx.Run(args[1], args[2], args[3], args[4], args[5]);
            case "tae-ffx": return NrResidentFfx.Run(args[1], args[2], args[3], args[4], args[5]);
            case "tae-speffect": return NrResidentSpEffect.Run(args[1], args[2], args[3], args[4], args[5]);
            case "tae-projectiles": return NrProjectileEvents.Run(args[1], args[2], args[3], args[4], args[5]);
            case "fx-subset": return NrFxSubset.Run(args[1], args[2], args[3], args[4], args[5]);
            case "param-check": return NrParams.Check(args[1]);
            case "param-build": return NrParams.Build(args[1], args[2]);
            case "nr-ragdoll": return NrRagdoll.Run(args[1], args[2], args[3], args[4]);
            case "pack-anims": return NrPack.Run(args[1], args[2], args[3], args[4], args[5], args[6]);
            case "nr-anims": return NrAnims.Run(args[1], args[2], args[3]);
            case "anim-info": return AnimInfo.Run(args[1], args.Length > 2 ? args[2] : null);
            case "hk-dump": return HkDump.Run(args[1], args.Length > 2 ? args[2] : null);
            case "navmesh-json": return NavMeshJson.Run(args[1], args[2]);  // navmesh-json <dir of n*.hkx> <out.json>
            case "beh-info": return BehInfo.Run(args[1], args.Length > 2 ? args[2] : null);
            case "nr-receiver-graph": return NrReceiverGraph.Run(args[1], args[2], args[3], args.Length > 4 ? args[4] : null);
            case "msg-dump": return NrWeaponImport.MsgDump(args[1], args[2], args[3]);
            case "msg-set": return NrWeaponImport.MsgSet(args[1], args[2], args[3]);
            case "bxf-add": return NrWeaponImport.BxfAdd(args[1], args[2], args[3], args[4], args[5], args[6], args[7]);
            case "icon-atlas": return NrWeaponImport.IconAtlas(args[1], args[2], args[3], args[4], args[5], args[6], args[7]);
            case "icon-custom": return NrWeaponImport.IconCustom(args[1], args[2], args[3], args[4], args[5], args[6], args[7]);
            case "tpf-from-dds": return NrWeaponImport.TpfFromDds(args[1], args[2], args[3]);
            case "arena-deck":
                using (var archive = Vfs()) return NrArenaDeck.Run(args[1], args[2], args[3], args.Skip(4),
                    path => archive.ReadFileOrThrow(path).ToArray());
            case "tae-grub-cast": return NrProjectileEvents.DisableGrub(args[1], args[2]);
            case "tae-ogre-catch": return NrOgreCatch.Run(args[1], args[2]);
            case "tae-event-bytes": return NrTaeAdd.Bytes(args[1], int.Parse(args[2]), int.Parse(args[3]));
            case "tae-add-anims": return NrTaeAdd.Add(args[1], args[2], args[3]);
            case "graph-event-add": return NrGraphEventAdd.Run(args[1], args[2], args[3], args[4]);
            case "graph-set-clip": return NrGraphSetClip.Run(args[1], args[2], args[3], args[4]);
            case "graph-event-names": return NrGraphEventNames.Run(args[1]);
            case "graph-event-alias": return NrGraphEventAlias.Run(args[1], args[2], int.Parse(args[3]), args[4]);
            case "graph-event-rename": return NrGraphEventRename.Run(args[1], args[2], args[3], args[4]);
            case "graph-cmsg-animid": return NrGraphCmsgAnimId.Run(args[1], args[2], int.Parse(args[3]), args[4]);
            case "graph-cmsg-info": return NrGraphCmsgInfo.Run(args[1], args[2]);
            case "tae-section-copy": return NrSectionCopy.Tae(args[1], int.Parse(args[2]), args[3], args[4]);
            case "graph-section-copy": return NrSectionCopy.Graph(args[1], int.Parse(args[2]), int.Parse(args[3]), args[4]);
            case "parts-skin": return NrPartsMesh.Skin(args[1], args[2], args[3], args[4]);
            case "parts-shimmer": return NrPartsShimmer.Run(args[1], args[2]);
            case "graph-sm-dump": return NrGraphEvents.Dump(args[1], args[2], args.Length > 3 ? args[3] : null);
            case "parts-graft": return NrWeaponImport.PartsGraft(args[1], args[2], args[3], float.Parse(args[4], System.Globalization.CultureInfo.InvariantCulture));
            case "parts-nr": return NrWeaponImport.PartsToNr(args[1], args[2], args[3], args.Length > 4 && args[4] == "rigid");
            case "parts-matpath": return NrWeaponImport.PartsMatPath(args[1], args[2], args[3], args[4]);
            case "clips-selfcontain": return NrWeaponImport.ClipsSelfContain(args[1], args[2], args[3]);
            case "graph-weapon-merge": return NrWeaponImport.GraphMerge(args[1], args[2], args[3], args[4], args[5]);
            case "nr-append-anims": return NrAppendAnims.Run(args[1], args[2], args[3], args[4]);
            case "nr-receiver-tae": return NrReceiverTae.Run(args[1], args[2], args[3], args[4], args.Length > 5 ? args[5] : null);
            case "nr-owner-grab-graph": return NrOwnerGrabGraph.Run(args[1], args[2]);
            case "nr-tae": return NrTae.Run(args[1], args[2], args[3], args[4], args[5], args[6]);
            case "tae-probe": return TaeProbe.Run(args[1]);
            case "tae-dump": return TaeDump.Run(args[1], args[2], args.Length > 4 && args[3] == "--json" ? args[4] : null,
                args.Length > 6 && args[5] == "--ids" ? args[6] : null);
            case "nr-skeleton": return NrSkeleton.Run(args[1], args[2], args[3], args[4]);
            case "ds1-model": return Ds1Model.Run(args[1], args[2], args[3], args[4], args[5], args.Length > 6 ? args[6] : null);
            case "tpf-info":  // tpf-info <texbnd or chrbnd>: TPF format byte vs the DDS header's real format
            {
                var raw = Undcx(File.ReadAllBytes(args[1]), out _);
                var files = new List<byte[]>();
                string mg = Encoding.ASCII.GetString(raw, 0, 4);
                if (mg == "TPF\0") files.Add(raw); else foreach (var f in BND4.Read(raw).Files.Where(f => f.Name.EndsWith(".tpf"))) files.Add(f.Bytes.ToArray());
                foreach (var tb in files)
                {
                    var tpf = TPF.Read(tb);
                    Console.WriteLine($"TPF platform {tpf.Platform} encoding {tpf.Encoding} flag2 {tpf.Flag2}");
                    foreach (var t in tpf.Textures)
                    {
                        var b = t.Bytes;
                        string four = Encoding.ASCII.GetString(b, 84, 4);
                        string dx = four == "DX10" ? " dxgi " + BitConverter.ToInt32(b, 128) : "";
                        Console.WriteLine($"  {t.Name,-28} format {t.Format,3} type {t.Type} mips {t.Mipmaps} flags1 {t.Flags1} | DDS {BitConverter.ToInt32(b, 16)}x{BitConverter.ToInt32(b, 12)} fourcc {four}{dx}");
                    }
                }
                return 0;
            }
            case "binder-replace":  // binder-replace <bnd.dcx> <entry id> <file> [<entry id> <file> ...] (in place, keeps compression)
            {
                var data = File.ReadAllBytes(args[1]);
                var raw = DCX.Decompress(data, out DCX.Type type).ToArray();
                var bnd = BND4.Read(raw);
                for (int i = 2; i + 1 < args.Length; i += 2)
                {
                    int id = int.Parse(args[i]);
                    var e = bnd.Files.First(f => f.ID == id);
                    e.Bytes = File.ReadAllBytes(args[i + 1]);
                    Console.WriteLine($"entry {id} {e.Name} <- {args[i + 1]} ({e.Bytes.Length} bytes)");
                }
                File.WriteAllBytes(args[1], DCX.Compress(bnd.Write(), type).ToArray());
                return 0;
            }
            case "flver-dummies":  // flver-dummies <chrbnd.dcx> <map.json>: {"copies": {"<new id>": <existing id>}, "along": {"<new id>": [<existing id>, <metres>]}} (in place, idempotent)
            {
                var raw = DCX.Decompress(File.ReadAllBytes(args[1]), out DCX.Type type).ToArray();
                var bnd = BND4.Read(raw);
                var entry = bnd.Files.Single(f => f.Name.EndsWith(".flver", StringComparison.OrdinalIgnoreCase));
                var flver = FLVER2.Read(entry.Bytes.ToArray());
                using var doc = System.Text.Json.JsonDocument.Parse(File.ReadAllText(args[2]));
                var copies = doc.RootElement.TryGetProperty("copies", out var cp) ? cp.EnumerateObject().ToList() : [];
                var along = doc.RootElement.TryGetProperty("along", out var al) ? al.EnumerateObject().ToList() : [];
                foreach (var copy in copies.Concat(along))
                {
                    bool offset = copy.Value.ValueKind == System.Text.Json.JsonValueKind.Array;
                    short target = short.Parse(copy.Name), source = offset ? copy.Value[0].GetInt16() : copy.Value.GetInt16();
                    var original = flver.Dummies.Where(d => d.ReferenceID == source).ToList();
                    if (original.Count != 1) throw new InvalidDataException($"Dummy {source}: expected exactly one, found {original.Count}");
                    flver.Dummies.RemoveAll(d => d.ReferenceID == target);
                    var o = original[0];
                    // Copy every public member so the new dummy matches the source exactly except its ID.
                    var clone = new FLVER.Dummy();
                    foreach (var prop in typeof(FLVER.Dummy).GetProperties().Where(x => x.CanRead && x.CanWrite))
                        prop.SetValue(clone, prop.GetValue(o));
                    foreach (var field in typeof(FLVER.Dummy).GetFields().Where(x => !x.IsInitOnly))
                        field.SetValue(clone, field.GetValue(o));
                    clone.ReferenceID = target;
                    // DS2 capsule hitboxes run 'length' metres along the source dummy's forward axis (EnemyDamageParam
                    // hitModelType 1): the far end becomes its own dummy (Nightreign capsules join two dummies).
                    if (offset) clone.Position = o.Position + System.Numerics.Vector3.Normalize(o.Forward) * copy.Value[1].GetSingle();
                    flver.Dummies.Add(clone);
                    Console.WriteLine($"dummy {target} <- {source} (attach {o.AttachBoneIndex})");
                }
                // "import": {"from": "<other chrbnd.dcx>", "ids": [..]}: dummies the other game's body has and this one lacks
                // (ELDEN RING's DLC weapon points 4xx on c0000); attach / parent bones must have the same names
                if (doc.RootElement.TryGetProperty("import", out var imp))
                {
                    var other = BND4.Read(DCX.Decompress(File.ReadAllBytes(imp.GetProperty("from").GetString()!), out _).ToArray());
                    var src = FLVER2.Read(other.Files.Single(f => f.Name.EndsWith(".flver", StringComparison.OrdinalIgnoreCase)).Bytes.ToArray());
                    string Bone(FLVER2 f, int i) => i >= 0 && i < f.Nodes.Count ? f.Nodes[i].Name : "-";
                    foreach (var idEl in imp.GetProperty("ids").EnumerateArray())
                    {
                        short id = idEl.GetInt16();
                        if (flver.Dummies.Any(d => d.ReferenceID == id)) { Console.WriteLine($"dummy {id}: already present"); continue; }
                        // the two bodies order their nodes differently: map attach / parent nodes by (unique) name
                        // (a node missing from this body, e.g. an ELDEN RING-only dummy root: the dummy is skipped)
                        short Map(short i)
                        {
                            if (i < 0) return i;
                            var hits = Enumerable.Range(0, flver.Nodes.Count).Where(k => flver.Nodes[k].Name == Bone(src, i)).ToList();
                            return hits.Count == 1 && src.Nodes.Count(n => n.Name == Bone(src, i)) == 1 ? (short)hits[0] : short.MinValue;
                        }
                        foreach (var d in src.Dummies.Where(d => d.ReferenceID == id))
                        {
                            string attach = Bone(src, d.AttachBoneIndex);
                            short a = Map(d.AttachBoneIndex), p = Map(d.ParentBoneIndex);
                            if (a == short.MinValue || p == short.MinValue) { Console.WriteLine($"dummy {id}: SKIPPED (node missing in this body)"); continue; }
                            d.AttachBoneIndex = a;
                            d.ParentBoneIndex = p;
                            flver.Dummies.Add(d);
                            Console.WriteLine($"dummy {id} imported (attach {attach} -> node {d.AttachBoneIndex})");
                        }
                    }
                }
                entry.Bytes = flver.Write();
                var check = FLVER2.Read(entry.Bytes.ToArray());
                foreach (var copy in copies.Concat(along))
                    if (check.Dummies.Count(d => d.ReferenceID == short.Parse(copy.Name)) != 1) throw new InvalidDataException("Dummy readback mismatch");
                File.WriteAllBytes(args[1], DCX.Compress(bnd.Write(), type).ToArray());
                return 0;
            }
            case "tpf-dump":  // tpf-dump <texbnd.dcx> <out dir>: every DDS of the TPF inside
            {
                var raw = DCX.Decompress(File.ReadAllBytes(args[1]), out _).ToArray();
                Directory.CreateDirectory(args[2]);
                foreach (var f in BND4.Read(raw).Files.Where(f => f.Name.EndsWith(".tpf")))
                    foreach (var t in TPF.Read(f.Bytes.ToArray()).Textures)
                        File.WriteAllBytes(Path.Combine(args[2], t.Name + ".dds"), t.Bytes.ToArray());
                return 0;
            }
            case "binder-set":  // binder-set <bnd.dcx> <entry id> <entry file name> <file>: add or replace (name in the folder of the other entries)
            {
                var data = File.ReadAllBytes(args[1]);
                bool compressed = DCX.Is(data);
                DCX.Type type = DCX.Type.None;
                var bnd = BND4.Read(compressed ? DCX.Decompress(data, out type).ToArray() : data);
                int id = int.Parse(args[2]);
                var e = bnd.Files.FirstOrDefault(f => f.ID == id);
                if (e == null)
                {
                    var any = bnd.Files[0];
                    e = new BinderFile(any.Flags, id, any.Name[..(any.Name.LastIndexOf((char)92) + 1)] + args[3], Array.Empty<byte>());
                    bnd.Files.Add(e);
                    bnd.Files.Sort((a, b) => a.ID.CompareTo(b.ID));
                }
                int slash = Math.Max(e.Name.LastIndexOf('\\'), e.Name.LastIndexOf('/'));
                e.Name = e.Name[..(slash + 1)] + args[3];
                e.Bytes = File.ReadAllBytes(args[4]);
                Console.WriteLine($"entry {id} {e.Name} <- {args[4]} ({e.Bytes.Length} bytes)");
                File.WriteAllBytes(args[1], compressed ? DCX.Compress(bnd.Write(), type).ToArray() : bnd.Write());
                return 0;
            }
            case "hk-roundtrip":  // hk-roundtrip <in.hkx> <out.hkx>: read + write with HKLib (NR registry patch), no changes
            {
                var ser = NrHavok.Serializer();
                var o = ser.Read(new MemoryStream(File.ReadAllBytes(args[1])));
                using (var fs = File.Create(args[2])) ser.Write(o, fs);
                Console.WriteLine($"{args[1]} -> {args[2]} ({new FileInfo(args[2]).Length} bytes)");
                return 0;
            }
            case "binder-get":  // binder-get <bnd.dcx> <entry id> <out file>
            {
                var bnd = BND4.Read(DCX.Decompress(File.ReadAllBytes(args[1]), out _).ToArray());
                File.WriteAllBytes(args[3], bnd.Files.First(f => f.ID == int.Parse(args[2])).Bytes.ToArray());
                return 0;
            }
            case "binder-remove":  // binder-remove <bnd.dcx> <entry id>...
            {
                var input = File.ReadAllBytes(args[1]);
                bool compressed = DCX.Is(input);
                DCX.Type type = DCX.Type.None;
                var raw = compressed ? DCX.Decompress(input, out type).ToArray() : input;
                var bnd = BND4.Read(raw);
                foreach (var a in args.Skip(2)) Console.WriteLine($"removed {bnd.Files.RemoveAll(f => f.ID == int.Parse(a))} x entry {a}");
                File.WriteAllBytes(args[1], compressed ? DCX.Compress(bnd.Write(), type).ToArray() : bnd.Write());
                return 0;
            }
            case "flver-info": FlverInfo.Print(LoadFlver(args[1]), Path.GetFileName(args[1])); return 0;
            case "flver-vertex":
            {
                var fl = LoadFlver(args[1]);
                var mesh = fl.Meshes[int.Parse(args[2])];
                var v = mesh.Vertices[0];
                Console.WriteLine($"pos {v.Position} normal {v.Normal} w {v.NormalW} tangents [{string.Join(" ", v.Tangents)}] bitangent {v.Bitangent} uvs [{string.Join(" ", v.UVs)}] colors {v.Colors.Count} bones [{v.BoneIndices[0]},{v.BoneIndices[1]},{v.BoneIndices[2]},{v.BoneIndices[3]}] weights [{v.BoneWeights[0]},{v.BoneWeights[1]},{v.BoneWeights[2]},{v.BoneWeights[3]}]");
                Console.WriteLine($"mesh dynamic {mesh.Dynamic} useBoneWeights {mesh.UseBoneWeights} bbox {mesh.BoundingBox?.Min} {mesh.BoundingBox?.Max} facesets: " + string.Join(" | ", mesh.FaceSets.Select(f => $"{f.Flags} strip {f.TriangleStrip} cull {f.CullBackfaces} n {f.Indices.Count}")));
                for (int mi = 0; mi < Math.Min(9, fl.Meshes.Count); mi++)
                {
                    var mm = fl.Meshes[mi];
                    var mn = new System.Numerics.Vector3(float.MaxValue); var mx = new System.Numerics.Vector3(float.MinValue);
                    foreach (var vv in mm.Vertices) { mn = System.Numerics.Vector3.Min(mn, vv.Position); mx = System.Numerics.Vector3.Max(mx, vv.Position); }
                    Console.WriteLine($"  mesh {mi}: bbox Min {mm.BoundingBox?.Min} Max {mm.BoundingBox?.Max} Unk {mm.BoundingBox?.Unk} | vertices {mn} .. {mx}");
                    var uvs = mm.Vertices.Where(vv => vv.UVs.Count > 0).Select(vv => vv.UVs[0]).ToList();
                    if (uvs.Count > 0) Console.WriteLine($"     uv0 x {uvs.Min(u => u.X):0.###}..{uvs.Max(u => u.X):0.###} y {uvs.Min(u => u.Y):0.###}..{uvs.Max(u => u.Y):0.###}  (uv sets {mm.Vertices[0].UVs.Count})");
                }
                Console.WriteLine($"  header bbox {fl.Header.BoundingBoxMin} .. {fl.Header.BoundingBoxMax}; node bbox {fl.Nodes[mesh.NodeIndex].BoundingBoxMin} .. {fl.Nodes[mesh.NodeIndex].BoundingBoxMax}");
                var n = fl.Nodes[mesh.NodeIndex];
                Console.WriteLine($"node {n.Name} flags {n.Flags} parent {n.ParentIndex} T {n.Translation} R {n.Rotation} S {n.Scale}");
                Console.WriteLine($"node0 {fl.Nodes[0].Name} flags {fl.Nodes[0].Flags}; dummies[0] parent {fl.Dummies[0].ParentBoneIndex} attach {fl.Dummies[0].AttachBoneIndex} ref {fl.Dummies[0].ReferenceID} follow {fl.Dummies[0].FollowAttachBone}");
                Console.WriteLine($"header unk4A {fl.Header.Unk4A} unk4B {fl.Header.Unk4B} unk4C {fl.Header.Unk4C} unk5C {fl.Header.Unk5C} unk5D {fl.Header.Unk5D} unk68 {fl.Header.Unk68} special {fl.Header.SpecialModifier} unk74 {fl.Header.Unk74}");
                return 0;
            }
        }
        return 1;
    }

    // Copy every /chr/<src>* file to <outRoot>/chr/<dst>*: binder entry names and the text/Havok strings that name the
    // character (division lists, behaviour project) are renamed src -> dst. Same length ids, so no offsets move.
    // Used to prove that Nightreign loads a brand-new character id from a me3 package (Milestone 3, step 2).
    static int CloneChr(string src, string dst, string outRoot, string? onlySuffix = null)
    {
        if (src.Length != dst.Length) { Console.WriteLine("ids must have the same length"); return 1; }
        using var vfs = Vfs();
        var files = vfs.FileHeaders.Select(h => h.Item1).Where(n => n != null && n.StartsWith($"/chr/{src}") && (onlySuffix == null || n == $"/chr/{src}{onlySuffix}")).ToList();
        if (files.Count == 0) throw new FileNotFoundException($"No donor binders found for {src} {onlySuffix}");
        Directory.CreateDirectory(Path.Combine(outRoot, "chr"));
        foreach (var path in files)
        {
            var data = vfs.ReadFileOrThrow(path).ToArray();
            var raw = DCX.Decompress(data, out DCX.Type type).ToArray();
            var bnd = BND4.Read(raw);
            int renamedBytes = 0;
            foreach (var f in bnd.Files)
            {
                f.Name = f.Name.Replace(src, dst);
                var ext = Path.GetExtension(f.Name).ToLowerInvariant();
                bool rename = ext == ".blf" || ext == ".txt" || (path.EndsWith(".behbnd.dcx") && ext == ".hkx");
                if (rename)
                {
                    var b = f.Bytes.ToArray();
                    renamedBytes += ReplaceAscii(b, src, dst);
                    f.Bytes = b;
                }
            }
            var outBytes = DCX.Compress(bnd.Write(), type).ToArray();
            var outPath = Path.Combine(outRoot, "chr", Path.GetFileName(path).Replace(src, dst));
            File.WriteAllBytes(outPath, outBytes);
            Console.WriteLine($"{path} -> {outPath} ({bnd.Files.Count} entries, {renamedBytes} id strings renamed, {type})");
        }
        return 0;
    }

    // FLVER from a loose .flver or the first .flver entry of a (DCX) chrbnd
    public static FLVER2 LoadFlver(string path)
    {
        var raw = Undcx(File.ReadAllBytes(path), out _);
        string magic = Encoding.ASCII.GetString(raw, 0, 4);
        if (magic == "FLVE") return FLVER2.Read(raw);
        IBinder bnd = magic == "BND4" ? BND4.Read(raw) : BND3.Read(raw);
        return FLVER2.Read(bnd.Files.First(f => f.Name.EndsWith(".flver", StringComparison.OrdinalIgnoreCase)).Bytes.ToArray());
    }

    static int ReplaceAscii(byte[] b, string from, string to)
    {
        var f = Encoding.ASCII.GetBytes(from);
        var t = Encoding.ASCII.GetBytes(to);
        int n = 0;
        for (int i = 0; i + f.Length <= b.Length; i++)
            if (b.AsSpan(i, f.Length).SequenceEqual(f)) { t.CopyTo(b, i); ++n; i += f.Length - 1; }
        return n;
    }

    static ArchiveBinderVirtualFileSystem Vfs() => ArchiveBinderVirtualFileSystem.FromGameFolder(GameDir, Game.NR);

    static string SekiroDir() => Environment.GetEnvironmentVariable("SEKIRO_GAME_DIR")
        ?? @"C:\Program Files (x86)\Steam\steamapps\common\Sekiro";

    static int List(string pattern, Game game = Game.NR, string? sourceDir = null)
    {
        using var vfs = sourceDir == null ? Vfs() : ArchiveBinderVirtualFileSystem.FromGameFolder(sourceDir, game);
        var re = new Regex(pattern, RegexOptions.IgnoreCase);
        int n = 0;
        foreach (var (name, header) in vfs.FileHeaders)
            if (name != null && re.IsMatch(name)) { Console.WriteLine($"{name}  {header.PaddedFileSize}"); ++n; }
        Console.WriteLine($"{n} file(s)");
        return 0;
    }

    static int Extract(string path, string outDir, Game game = Game.NR, string? sourceDir = null)
    {
        using var vfs = sourceDir == null ? Vfs() : ArchiveBinderVirtualFileSystem.FromGameFolder(sourceDir, game);
        var data = vfs.ReadFileOrThrow(path).ToArray();
        Directory.CreateDirectory(outDir);
        var name = Path.GetFileName(path);
        File.WriteAllBytes(Path.Combine(outDir, name), data);
        Console.WriteLine($"{path}: {data.Length} bytes");
        Inspect(data, name, outDir);
        return 0;
    }

    static byte[] Undcx(byte[] data, out string kind)
    {
        kind = "raw";
        if (DCX.Is(data))
        {
            var d = DCX.Decompress(data, out DCX.Type t);
            kind = "DCX " + t;
            return d.ToArray();
        }
        return data;
    }

    static string Sniff(byte[] b)
    {
        string magic = Encoding.ASCII.GetString(b, 0, Math.Min(4, b.Length));
        if (magic == "FLVE")
        {
            try { var f = FLVER2.Read(b); return $"FLVER2 version 0x{f.Header.Version:X} | {f.Nodes.Count} bones, {f.Meshes.Count} meshes, {f.Materials.Count} materials, {f.Dummies.Count} dummies, {f.BufferLayouts.Count} layouts"; }
            catch (Exception e) { return "FLVER (unreadable: " + e.Message + ")"; }
        }
        if (magic == "TAE ") return $"TAE version 0x{BitConverter.ToInt32(b, 0x08):X} (raw)";
        if (magic == "TPF\0") { var t = TPF.Read(b); return $"TPF {t.Textures.Count} textures: " + string.Join(", ", t.Textures.Take(6).Select(x => $"{x.Name} fmt {x.Format}")); }
        if (magic == "BND4") return "BND4";
        if (magic == "MATB" || magic == "MAT\0") return "MATBIN";
        int sdk = IndexOf(b, Encoding.ASCII.GetBytes("SDKV"));
        if (sdk >= 0 && sdk + 12 <= b.Length) return "HKX tagfile SDKV " + Encoding.ASCII.GetString(b, sdk + 4, 8);
        int hk = IndexOf(b, Encoding.ASCII.GetBytes("hk_20"));
        if (hk >= 0) return "HKX packfile " + Encoding.ASCII.GetString(b, hk, 16).Split('\0')[0];
        return "magic " + BitConverter.ToString(b, 0, Math.Min(8, b.Length));
    }

    static void Inspect(byte[] data, string name, string outDir)
    {
        var raw = Undcx(data, out string kind);
        string magic = Encoding.ASCII.GetString(raw, 0, 4);
        Console.WriteLine($"== {name}: {kind}, {raw.Length} bytes, {(magic == "BND4" || magic == "BND3" ? magic : Sniff(raw))}");
        if (magic != "BND4" && magic != "BND3") return;
        IBinder bnd = magic == "BND4" ? BND4.Read(raw) : BND3.Read(raw);
        Console.WriteLine($"   {magic} format {bnd.Format} files {bnd.Files.Count}");
        string dir = outDir == "" ? "" : Path.Combine(outDir, name + ".unpacked");
        if (dir != "") Directory.CreateDirectory(dir);
        var duplicateLeaves = bnd.Files.GroupBy(f => Path.GetFileName(f.Name.Replace('\\', '/')), StringComparer.OrdinalIgnoreCase)
            .Where(g => g.Count() > 1).Select(g => g.Key).ToHashSet(StringComparer.OrdinalIgnoreCase);
        foreach (var f in bnd.Files)
        {
            var bytes = f.Bytes.ToArray();
            var inner = Undcx(bytes, out string ik);
            Console.WriteLine($"   {f.ID,9}  {f.Flags}  {bytes.Length,9}  {f.Name}  -> {(ik != "raw" ? ik + ", " : "")}{Sniff(inner)}");
            if (dir != "")
            {
                var leaf = Path.GetFileName(f.Name.Replace('\\', '/'));
                if (duplicateLeaves.Contains(leaf)) leaf = $"{f.ID}_{leaf}";
                File.WriteAllBytes(Path.Combine(dir, leaf), bytes);
            }
        }
    }

    static int IndexOf(byte[] hay, byte[] needle)
    {
        for (int i = 0; i + needle.Length <= Math.Min(hay.Length, 0x400); i++)
            if (hay.AsSpan(i, needle.Length).SequenceEqual(needle)) return i;
        return -1;
    }
}
