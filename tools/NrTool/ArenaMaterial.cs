using SoulsFormats;
using System.Text.Json;

// Dedicated arena materials: preserve every native material and its shader,
// but give scenery its own bounded emission instead of character glow defaults.
static class ArenaMaterial
{
    public static string Name(string model) => $"C[HK_{model}]";

    public static int Run(byte[] nativeBinder,string output,string configDir)
    {
        var binder=BND4.Read(nativeBinder);
        var originals=binder.Files.Select(f=>(f.ID,f.Name,Bytes:f.Bytes.ToArray())).ToArray();
        const string templateName="C[AMSN]_Glow[Int].matbin";
        var source=binder.Files.Single(f=>Path.GetFileName(f.Name)==templateName);
        var shader=MATBIN.Read(source.Bytes.ToArray()).ShaderPath;
        var expected=new Dictionary<string,float>();
        foreach(var path in Directory.GetFiles(configDir,"hollow_knight_*.json").Order()) {
            using var doc=JsonDocument.Parse(File.ReadAllText(path));
            var root=doc.RootElement;var model=root.GetProperty("scenery_model").GetString()!;
            var gain=root.TryGetProperty("scenery_emissive_intensity",out var e)?e.GetSingle():.3f;
            if(!System.Text.RegularExpressions.Regex.IsMatch(model,@"^c[0-9]{4}$") || !float.IsFinite(gain) || gain<0 || gain>1)
                throw new InvalidDataException("Invalid arena material configuration");
            var mat=MATBIN.Read(source.Bytes.ToArray());
            mat.SourcePath=Name(model)+".matxml";
            // Common g_GlowScale did not change the live render. Set the
            // graph's own HDR emission color instead of relying on that override.
            mat.Params.Single(p=>p.Name=="g_GlowScale").Value=new float[]{1,1,1,1};
            mat.Params.Single(p=>p.Name=="C_AMSN__Glow_Int__snp_0_color_1").Value=new float[]{gain,gain,gain,1,1};
            mat.Params.Single(p=>p.Name=="g_GX_bDisableShadowCasting").Value=true;
            mat.Params.Single(p=>p.Name=="GXFT_ValidWet").Value=false;
            mat.Params.Single(p=>p.Name=="GXFT_ClothMatching").Value=false;
            var name=source.Name[..^templateName.Length]+Name(model)+".matbin";
            binder.Files.Add(new BinderFile(source.Flags,binder.Files.Max(f=>f.ID)+1,name,mat.Write()));
            expected[Name(model)]=gain;
        }
        Directory.CreateDirectory(Path.GetDirectoryName(output)!);
        binder.Write(output,DCX.Type.DCX_KRAK);
        var check=BND4.Read(output);
        foreach(var original in originals) {
            var file=check.Files.Single(f=>f.ID==original.ID);
            if(file.Name!=original.Name || !file.Bytes.Span.SequenceEqual(original.Bytes))
                throw new InvalidDataException("Arena material package changed a native material");
        }
        foreach(var (name,gain) in expected) {
            var mat=MATBIN.Read(check.Files.Single(f=>Path.GetFileName(f.Name)==name+".matbin").Bytes.ToArray());
            var value=(float[])mat.Params.Single(p=>p.Name=="C_AMSN__Glow_Int__snp_0_color_1").Value;
            if(mat.ShaderPath!=shader || value.Length!=5 || value[0]!=gain || value[1]!=gain || value[2]!=gain || value[3]!=1 || value[4]!=1)
                throw new InvalidDataException("Arena material emission readback failed");
            Console.WriteLine($"{name}: native shader {shader}, emission {gain}");
        }
        Console.WriteLine($"Preserved {originals.Length} native materials; added {expected.Count} arena-only materials.");
        return 0;
    }
}
