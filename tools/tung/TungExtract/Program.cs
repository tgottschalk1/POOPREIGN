// TUNG asset access: CUE4Parse over the owner's install (read only), Oodle from Nightreign's own oo2core_9, property
// mappings from the reference lab (extracted/tung/TUNG.usmap, tools/tung/tung_lab.py mappings).
//   raw  <outdir> <regex>...   save the package bytes of every matching file (zen packages, ubulk)
//   json <outdir> <regex>...   every export of each matching package as JSON (Kismet bytecode included)
//   mesh / anim / tex <out> <package>   LOD0 mesh, per-frame local bone poses, decoded mip 0 (UE space, cm)
using System.Text.RegularExpressions;
using CUE4Parse.Compression;
using CUE4Parse.FileProvider;
using CUE4Parse.MappingsProvider;
using CUE4Parse.MappingsProvider.Usmap;
using CUE4Parse.UE4.Assets.Exports.Animation;
using CUE4Parse.UE4.Assets.Exports.Engine;
using CUE4Parse.UE4.Assets.Exports.StaticMesh;
using CUE4Parse.UE4.Assets.Exports.Texture;
using CUE4Parse.UE4.Objects.Core.Math;
using CUE4Parse.UE4.Objects.Meshes;
using CUE4Parse.UE4.Versions;
using CUE4Parse_Conversion.Animations;
using CUE4Parse_Conversion.Dto;
using CUE4Parse_Conversion.Meshes;
using CUE4Parse_Conversion.Options;
using CUE4Parse_Conversion.Textures;
using Newtonsoft.Json;

var root = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../../.."));
var paks = @"C:\Program Files (x86)\Steam\steamapps\common\TUNG\TUNG\Content\Paks";
OodleHelper.Initialize(@"C:\Program Files (x86)\Steam\steamapps\common\ELDEN RING NIGHTREIGN\Game\oo2core_9_win64.dll");
var provider = new DefaultFileProvider(paks, SearchOption.TopDirectoryOnly, new VersionContainer(EGame.GAME_UE5_8));
var usmap = Path.Combine(root, "extracted/tung/TUNG.usmap");
if (File.Exists(usmap)) provider.MappingsContainer = new FileUsmapTypeMappingsProvider(usmap);
provider.ReadScriptData = true;
provider.Initialize();
provider.Mount();

IEnumerable<string> Matching(IEnumerable<string> patterns) {
  var res = patterns.Select(a => new Regex(a, RegexOptions.IgnoreCase)).ToList();
  return provider.Files.Keys.Where(p => res.Any(r => r.IsMatch(p))).OrderBy(p => p);
}

string Resolve(string path) => provider.Files.Keys.FirstOrDefault(k => string.Equals(k, path, StringComparison.OrdinalIgnoreCase))
  ?? throw new FileNotFoundException(path);

try {
switch (args[0]) {
case "raw": {
  int n = 0;
  foreach (var path in Matching(args.Skip(2))) {
    var target = Path.Combine(args[1], path.Replace('/', Path.DirectorySeparatorChar));
    Directory.CreateDirectory(Path.GetDirectoryName(target)!);
    File.WriteAllBytes(target, provider.Files[path].Read());
    n++;
  }
  Console.WriteLine($"saved {n}");
  break;
}
case "json": {
  int n = 0, failed = 0;
  foreach (var path in Matching(args.Skip(2)).Where(p => p.EndsWith(".uasset") || p.EndsWith(".umap"))) {
    var target = Path.Combine(args[1], Path.ChangeExtension(path, ".json").Replace('/', Path.DirectorySeparatorChar));
    Directory.CreateDirectory(Path.GetDirectoryName(target)!);
    try {
      var exports = provider.LoadPackage(path).GetExports();
      File.WriteAllText(target, JsonConvert.SerializeObject(exports, Formatting.Indented));
      n++;
    } catch (Exception ex) {
      Console.WriteLine($"FAIL {path}: {ex.GetType().Name}: {ex.Message.Split('\n')[0]}");
      failed++;
    }
  }
  Console.WriteLine($"json {n}, failed {failed}");
  break;
}
case "mesh": {  // mesh <out.json> <package path>: LOD0 of a skeletal or static mesh, UE space (cm, Z up), split by section
  var obj = provider.LoadPackage(Resolve(args[2])).GetExports().First(e => e is USkinnedAsset || e is UStaticMesh);
  var o = new Dictionary<string, object>();
  if (obj is USkinnedAsset skinned) {
    if (!MeshConverter.TryConvert(skinned, out SkeletalMeshDto sk, EMeshQuality.Highest)) throw new Exception("convert failed");
    o["bones"] = sk.Bones.Select(b => Bone(b.Name, b.ParentIndex, b.Transform)).ToList();
    o["materials"] = sk.Materials.Select(m => new { slot = m.SlotName, material = m.Material.ResolvedObject?.GetPathName() }).ToList();
    var lod = sk.LODs[0];
    o["sections"] = lod.Sections.Select(s => Section(s, lod.Indices, i => lod.Vertices[i].Position, i => lod.Vertices[i].Normal,
      i => lod.Vertices[i].Tangent, i => lod.Vertices[i].Uv, i => lod.Vertices[i].Influences)).ToList();
  } else {
    if (!MeshConverter.TryConvert((UStaticMesh)obj, out StaticMeshDto st, EMeshQuality.Highest, ENaniteMeshFormat.NaniteLast, null)) throw new Exception("convert failed");
    o["materials"] = st.Materials.Select(m => new { slot = m.SlotName, material = m.Material.ResolvedObject?.GetPathName() }).ToList();
    var lod = st.LODs[0];
    o["sections"] = lod.Sections.Select(s => Section(s, lod.Indices, i => lod.Vertices[i].Position, i => lod.Vertices[i].Normal,
      i => lod.Vertices[i].Tangent, i => lod.Vertices[i].Uv, null)).ToList();
  }
  File.WriteAllText(args[1], JsonConvert.SerializeObject(o));
  Console.WriteLine($"mesh {args[2]} -> {args[1]}");
  break;
}
case "anim": {  // anim <out.json> <package path>: every frame's local bone transforms on the sequence's skeleton
  var seq = provider.LoadPackage(Resolve(args[2])).GetExports().OfType<UAnimSequence>().First();
  var skel = seq.Skeleton.Load<USkeleton>()!;
  var set = AnimConverter.ConvertAnims(skel, seq);
  var cs = set.Sequences[0];
  var refSkel = skel.ReferenceSkeleton;
  var frames = new List<List<double[]>>();
  for (int f = 0; f < cs.NumFrames; f++) {
    var row = new List<double[]>();
    for (int b = 0; b < cs.Tracks.Count; b++) {
      var bind = refSkel.FinalRefBonePose[b];
      FQuat q = bind.Rotation; FVector p = bind.Translation, s = bind.Scale3D;
      if (cs.Tracks[b].HasKeys()) cs.Tracks[b].GetBoneTransform(f, cs.NumFrames, ref q, ref p, ref s);
      row.Add(new double[] { p.X, p.Y, p.Z, q.X, q.Y, q.Z, q.W, s.X, s.Y, s.Z });
    }
    frames.Add(row);
  }
  File.WriteAllText(args[1], JsonConvert.SerializeObject(new {
    name = cs.Name, fps = cs.FramesPerSecond, frames = cs.NumFrames, skeleton = skel.GetPathName(),
    bones = refSkel.FinalRefBoneInfo.Select((b, i) => Bone(b.Name.Text, b.ParentIndex, refSkel.FinalRefBonePose[i])).ToList(),
    poses = frames }));
  Console.WriteLine($"anim {cs.Name}: {cs.NumFrames} frames @ {cs.FramesPerSecond} -> {args[1]}");
  break;
}
case "tex": {  // tex <out.rgba> <package path>: mip 0 decoded to 8-bit RGBA + <out>.json (width, height, source format)
  var t = provider.LoadPackage(Resolve(args[2])).GetExports().OfType<UTexture2D>().First();
  var c = TextureDecoder.Decode(t, ETexturePlatform.DesktopMobile) ?? throw new Exception("decode failed");
  File.WriteAllBytes(args[1], c.Data);
  File.WriteAllText(args[1] + ".json", JsonConvert.SerializeObject(new { width = c.Width, height = c.Height, format = c.PixelFormat.ToString(),
    srgb = t.SRGB, compression = t.CompressionSettings.ToString() }));
  Console.WriteLine($"tex {t.Name} {c.Width}x{c.Height} {c.PixelFormat}");
  break;
}
}

} catch (Exception ex) {
  Console.WriteLine($"FAIL {args[0]} {(args.Length > 2 ? args[2] : "")}: {ex.GetType().Name}: {ex.Message}");
  Environment.Exit(1);
}

static object Bone(string name, int parent, FTransform t) => new {
  name, parent, t = new[] { t.Translation.X, t.Translation.Y, t.Translation.Z },
  q = new[] { t.Rotation.X, t.Rotation.Y, t.Rotation.Z, t.Rotation.W }, s = new[] { t.Scale3D.X, t.Scale3D.Y, t.Scale3D.Z } };

static object Section(MeshSectionDto s, uint[] indices, Func<int, FVector> pos, Func<int, FVector4> nrm, Func<int, FVector4> tan,
                      Func<int, FMeshUVFloat> uv, Func<int, MeshBoneInfluenceDto[]>? infl) {
  var used = new SortedSet<int>();
  for (int i = s.FirstIndex; i < s.FirstIndex + s.NumFaces * 3; i++) used.Add((int)indices[i]);
  var list = used.ToList();
  var remap = new Dictionary<int, int>();
  for (int i = 0; i < list.Count; i++) remap[list[i]] = i;
  return new {
    material = s.MaterialIndex,
    positions = list.Select(v => new[] { pos(v).X, pos(v).Y, pos(v).Z }),
    normals = list.Select(v => new[] { nrm(v).X, nrm(v).Y, nrm(v).Z }),
    tangents = list.Select(v => new[] { tan(v).X, tan(v).Y, tan(v).Z, nrm(v).W }),
    uvs = list.Select(v => new[] { uv(v).U, uv(v).V }),
    influences = infl == null ? null : list.Select(v => infl(v).Select(w => new object[] { w.Bone, w.Weight })),
    triangles = Enumerable.Range(0, s.NumFaces).Select(f => new[] {
      remap[(int)indices[s.FirstIndex + 3 * f]], remap[(int)indices[s.FirstIndex + 3 * f + 1]], remap[(int)indices[s.FirstIndex + 3 * f + 2]] })
  };
}
