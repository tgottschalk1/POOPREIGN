using SoulsFormats;
using HKLib.hk2018;
using System.Numerics;
using System.Text.Json;

// Preserve every authored attack. Only the source-runtime proxy idle loses
// action 39 (which disabled its actual weapon hurtboxes).
static class HkQueryIdle
{
    public static int Audit(string profiles, string chrDirectory)
    {
        using var doc=JsonDocument.Parse(File.ReadAllText(profiles));
        var seen=new HashSet<string>();
        foreach(var fight in doc.RootElement.EnumerateObject()) foreach(var owner in fight.Value.EnumerateObject()) {
            var p=owner.Value;
            var model=p.GetProperty("model").GetString()!;
            if(!seen.Add(model))continue;
            BND4 Load(string kind)=>BND4.Read(DCX.Decompress(File.ReadAllBytes(Path.Combine(chrDirectory,$"{model}.{kind}.dcx"))));
            var physics=Load("chrbnd").Files.Single(f=>f.ID==300).Bytes.ToArray();
            var root=(hkRootLevelContainer)NrHavok.Serializer().Read(new MemoryStream(physics));
            var rag=root.m_namedVariants.Select(v=>v.m_variant).OfType<hknpRagdollData>().Single();
            var body=rag.m_bodyCinfos.Single();
            var shape=(hknpCapsuleShape)body.m_shape!;
            float radius=shape.m_a.W;
            float width=MathF.Abs(shape.m_b.Z-shape.m_a.Z)+2*radius;
            float height=MathF.Abs(shape.m_b.Y-shape.m_a.Y)+2*radius;
            if(MathF.Abs(width-p.GetProperty("radius").GetSingle()*2)>.0001f ||
               MathF.Abs(height-p.GetProperty("height").GetSingle())>.0001f ||
               new Vector3(body.m_position.X,body.m_position.Y,body.m_position.Z).Length()>.0001f)
                throw new InvalidDataException($"{model}: actual weapon receiver does not match measured geometry");
            foreach(var mapper in root.m_namedVariants.Select(v=>v.m_variant).OfType<hkaSkeletonMapper>()) {
                var map=mapper.m_mapping!.m_simpleMappings.Single();
                if(map.m_boneA!=0 || map.m_boneB!=0)throw new InvalidDataException($"{model}: weapon receiver is not mapped to Master");
            }
            var tae=TAE.Read(Load("anibnd").Files.Single(f=>f.ID==5000000).Bytes);
            var idle=tae.Animations.Single(a=>a.ID==20010);
            var flags=idle.Events.Where(e=>e.Type==0).Select(e=>BitConverter.ToInt32(e.GetParameterBytes(false),0)).ToHashSet();
            if(flags.Contains(39) || !new[]{19,27,50}.All(flags.Contains))throw new InvalidDataException($"{model}: query animation disables damage or enables blocking/gravity");
        }
        Console.WriteLine($"Verified {seen.Count} installed native weapon receivers: real Havok capsule dimensions, Master mapping, hittable idle and no map/body blocking or gravity");
        return 0;
    }
    public static int Run(string path, long animation)
    {
        var raw=DCX.Decompress(File.ReadAllBytes(path),out var compression);
        var binder=BND4.Read(raw);
        var file=binder.Files.Single(f=>f.ID==5000000);
        var tae=TAE.Read(file.Bytes);
        var idle=tae.Animations.Single(a=>a.ID==animation);
        idle.Events.RemoveAll(e=>e.Type==0 && BitConverter.ToInt32(e.GetParameterBytes(false),0)==39);
        if(idle.Events.Any(e=>e.Type==1 || e.Type==2))throw new InvalidDataException("Query idle must not deal damage");
        foreach(int flag in new[]{19,27,50})
            if(!idle.Events.Any(e=>e.Type==0 && BitConverter.ToInt32(e.GetParameterBytes(false),0)==flag))
                throw new InvalidDataException("Query idle lacks map/gravity/body blocking controls");
        file.Bytes=tae.Write();
        File.WriteAllBytes(path,DCX.Compress(binder.Write(),compression));
        var check=TAE.Read(BND4.Read(DCX.Decompress(File.ReadAllBytes(path))).Files.Single(f=>f.ID==5000000).Bytes);
        if(check.Animations.Single(a=>a.ID==animation).Events.Any(e=>e.Type==0 && BitConverter.ToInt32(e.GetParameterBytes(false),0)==39))
            throw new InvalidDataException("Query hurtbox flag readback failed");
        Console.WriteLine($"Hollow Knight query idle {animation}: hittable, no map/body blocking or gravity; {tae.Animations.Count} animations preserved");
        return 0;
    }
}
