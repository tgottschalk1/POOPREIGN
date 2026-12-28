using System.Numerics; using CUE4Parse.FileProvider; using CUE4Parse.UE4.Assets.Exports.Animation; using CUE4Parse.UE4.Assets.Exports.Material; using CUE4Parse.UE4.Assets.Exports.SkeletalMesh;
using CUE4Parse.UE4.Assets.Exports.Texture; using CUE4Parse.UE4.Objects.Core.Math; using CUE4Parse_Conversion.Animations; using CUE4Parse_Conversion.Dto; using CUE4Parse_Conversion.Options; using CUE4Parse_Conversion.Textures; using Newtonsoft.Json;
/// Reads one character out of the owner's install: raw/<key>/mesh.json + mesh.bin, tex/*.png, anim/*.bin + anims.json. Units stay Unreal's (cm, Z up, left handed).
static class CharExport {
  static void W(BinaryWriter w, params float[] v){ foreach(var x in v) w.Write(x); }
  public static void Mesh(DefaultFileProvider p, string path, string dir, string stem){
    Directory.CreateDirectory(Path.Combine(dir,"tex"));
    if(path.Split('/').Last().StartsWith("SM_")){   // a static weapon: one rigid bone at its origin
      var sm=p.LoadPackageObject<CUE4Parse.UE4.Assets.Exports.StaticMesh.UStaticMesh>(path); var sd=new StaticMeshDto(sm,new ExportOptions()); var sl=sd.LODs.FirstOrDefault(l=>!l.IsNanite)??sd.LODs[0];
      using(var w=new BinaryWriter(File.Create(Path.Combine(dir,stem+".bin")))){
        foreach(var v in sl.Vertices) W(w,(float)v.Position.X,(float)v.Position.Y,(float)v.Position.Z,(float)v.Normal.X,(float)v.Normal.Y,(float)v.Normal.Z,(float)v.Tangent.X,(float)v.Tangent.Y,(float)v.Tangent.Z,(float)v.Normal.W,v.Uv.U,v.Uv.V,0,0,0,0,1,0,0,0);
        foreach(var i in sl.Indices) w.Write(i); }
      Finish(dir,stem,path,sl.Vertices.Length,sl.Indices.Length,sd.Materials,sl.Sections,new object[]{new{name="static",parent=-1,t=new[]{0f,0f,0f},r=new[]{0f,0f,0f,1f},s=new[]{1f,1f,1f}}}); return; }
    var m=p.LoadPackageObject<USkeletalMesh>(path); var d=new SkeletalMeshDto(m,new ExportOptions()); var lod=d.LODs[0];
    using(var w=new BinaryWriter(File.Create(Path.Combine(dir,stem+".bin")))){
      foreach(var v in lod.Vertices){ W(w,(float)v.Position.X,(float)v.Position.Y,(float)v.Position.Z,(float)v.Normal.X,(float)v.Normal.Y,(float)v.Normal.Z,(float)v.Tangent.X,(float)v.Tangent.Y,(float)v.Tangent.Z,(float)v.Normal.W,v.Uv.U,v.Uv.V);
        var inf=v.Influences.OrderByDescending(i=>i.Weight).Take(4).ToArray(); for(int i=0;i<4;i++) w.Write(i<inf.Length?(float)inf[i].Bone:0f); for(int i=0;i<4;i++) w.Write(i<inf.Length?inf[i].Weight:0f); }
      foreach(var i in lod.Indices) w.Write(i); }
    Finish(dir,stem,path,lod.Vertices.Length,lod.Indices.Length,d.Materials,lod.Sections,d.Bones.Select(b=>new{name=b.Name,parent=b.ParentIndex,t=new[]{b.Transform.Translation.X,b.Transform.Translation.Y,b.Transform.Translation.Z},r=new[]{b.Transform.Rotation.X,b.Transform.Rotation.Y,b.Transform.Rotation.Z,b.Transform.Rotation.W},s=new[]{b.Transform.Scale3D.X,b.Transform.Scale3D.Y,b.Transform.Scale3D.Z}}).ToArray()); }
  static void Finish(string dir,string stem,string path,int nv,int ni,IEnumerable<MeshMaterialDto> materials,IEnumerable<MeshSectionDto> sections,object[] bones){
    var mats=new List<object>();
    foreach(var mm in materials){ var tex=new Dictionary<string,string>(); object? sc=null,col=null; string? mn=null; string? blend=null; bool two=false;
      try{ if(mm.Material!=null && mm.Material.TryLoad(out var o) && o is UMaterialInterface mi){ mn=mi.Name; var pr=new CMaterialParams2(); mi.GetParams(pr,(EMaterialDepth)1); blend=pr.BlendMode.ToString(); two=pr.Properties.ContainsKey("TwoSided"); sc=pr.Scalars; col=pr.Colors.ToDictionary(k=>k.Key,k=>new[]{k.Value.R,k.Value.G,k.Value.B,k.Value.A});
        var refs=new List<CUE4Parse.UE4.Objects.UObject.FPackageIndex>(); mi.AppendReferencedTextures(refs!,false);
        foreach(var rt in refs) if(rt!=null) pr.Textures.TryAdd("ref:"+rt.Name,rt);
        foreach(var (k,t) in pr.Textures) if(t.TryLoad(out var to) && to is UTexture2D t2){ tex[k]=t2.Name; var o2=Path.Combine(dir,"tex",t2.Name+".png"); if(!File.Exists(o2)){ var c=t2.Decode(2048,new ExportOptions()); if(c!=null) File.WriteAllBytes(o2,c.Encode(new ExportOptions(),out _)); } } } }catch(Exception e){ Console.WriteLine($"  material {mm.SlotName}: {e.GetType().Name} {e.Message}"); }
      mats.Add(new{slot=mm.SlotName,name=mn,blend,two,textures=tex,scalars=sc,colors=col}); }
    File.WriteAllText(Path.Combine(dir,stem+".json"),JsonConvert.SerializeObject(new{path,vertices=nv,indices=ni,materials=mats,
      sections=sections.Select(s=>new{s.MaterialIndex,s.FirstIndex,s.NumFaces,s.IsDisabled}),
      bones=bones},Formatting.Indented));
    Console.WriteLine($"{stem}: {nv} verts, {ni/3} tris, {bones.Length} bones, {mats.Count} materials"); }
  public static void Anims(DefaultFileProvider p, IEnumerable<string> paths, string dir){
    Directory.CreateDirectory(Path.Combine(dir,"anim")); var meta=new Dictionary<string,object>(); int bad=0;
    foreach(var path in paths){ try{
      if(p.LoadPackage(path).GetExports().OfType<UAnimSequence>().FirstOrDefault() is not {} a || !a.Skeleton.TryLoad(out USkeleton sk)) continue;
      var s=sk.ConvertAnims(a).Sequences[0]; int nb=s.Tracks.Count; var rp=sk.ReferenceSkeleton;
      using var w=new BinaryWriter(File.Create(Path.Combine(dir,"anim",a.Name+".bin")));
      for(int f=0;f<s.NumFrames;f++) for(int b=0;b<nb;b++){ var t0=rp.FinalRefBonePose[b]; var q=t0.Rotation; var t=t0.Translation; var c=t0.Scale3D; if(s.Tracks[b].HasKeys()) s.Tracks[b].GetBoneTransform(f,s.NumFrames,ref q,ref t,ref c); W(w,(float)t.X,(float)t.Y,(float)t.Z,(float)q.X,(float)q.Y,(float)q.Z,(float)q.W,(float)c.X,(float)c.Y,(float)c.Z); }
      meta[a.Name]=new{path,frames=s.NumFrames,fps=(s.NumFrames-1)/Math.Max(a.SequenceLength,1e-6f),length=a.SequenceLength,additive=s.IsAdditive,rootMotion=a.GetOrDefault("bEnableRootMotion",false),bones=rp.FinalRefBoneInfo.Select(b=>b.Name.Text).ToArray()};
    }catch(Exception e){ if(bad++<4) Console.WriteLine($"  {path}: {e.GetType().Name} {e.Message}"); } }
    File.WriteAllText(Path.Combine(dir,"anims.json"),JsonConvert.SerializeObject(meta)); Console.WriteLine($"anims ok {meta.Count} bad {bad}"); }
}
