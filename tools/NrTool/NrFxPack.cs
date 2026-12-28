using System.Text;
using System.Text.Json;
using System.Security.Cryptography;
using SoulsFormats;

// Packs already converted effects with original DDS payloads under collision-safe names.
static class NrFxPack
{
    public static int Run(string template, string config, string output, string report)
    {
        var dst=BND4.Read(DCX.Decompress(File.ReadAllBytes(template),out DCX.Type compression).ToArray());
        var fxFlags=dst.Files.First(f=>f.Name.EndsWith(".fxr")).Flags;
        var texFlags=dst.Files.First(f=>f.Name.EndsWith(".tpf")).Flags;
        var listFlags=dst.Files.First(f=>f.Name.EndsWith(".ffxreslist")).Flags;
        var modelFlags=dst.Files.FirstOrDefault(f=>f.Name.EndsWith(".flver"))?.Flags ?? texFlags;
        using var doc=JsonDocument.Parse(File.ReadAllText(config));
        var occupied=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var occupiedBy=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
        foreach(var file in doc.RootElement.GetProperty("collision_binders").EnumerateArray())
            foreach(var entry in BND4.Read(DCX.Decompress(File.ReadAllBytes(file.GetString()!),out _).ToArray()).Files)
            {
                occupied.Add(Path.GetFileName(entry.Name));
                occupiedBy.TryAdd(Path.GetFileName(entry.Name),file.GetString()!);
            }
        dst.Files.Clear();
        var evidence=new List<object>();
        var textureNames=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        int index=0;
        foreach(var item in doc.RootElement.GetProperty("textures").EnumerateArray())
        {
            string name=item.GetProperty("name").GetString()!;
            if(!System.Text.RegularExpressions.Regex.IsMatch(name,@"^s[0-9]+_(a|n|r|3m)$") || !textureNames.Add(name))
                throw new InvalidDataException("Unsafe or duplicate remapped texture name");
            if(occupied.Contains(name+".tpf"))throw new InvalidDataException($"Texture {name} collides with {occupiedBy[name+".tpf"]}");
            var tpf=TPF.Read(File.ReadAllBytes(item.GetProperty("input").GetString()!));
            if(tpf.Platform!=TPF.TPFPlatform.PC || tpf.Textures.Count!=1)
                throw new InvalidDataException("Only audited single-texture PC TPFs supported");
            var texture=tpf.Textures[0];byte[] original=texture.Bytes.ToArray();
            texture.Name=name;
            byte[] bytes=tpf.Write();var check=TPF.Read(bytes).Textures.Single();
            if(check.Name!=name || !check.Bytes.AsSpan().SequenceEqual(original) || check.Format!=texture.Format)
                throw new InvalidDataException("Original DDS changed during texture naming conversion");
            dst.Files.Add(new BinderFile(texFlags,100000+index++,@"N:\GR\data\INTERROOT_win64\sfx\tex\"+name+".tpf",bytes));
            evidence.Add(new {name,original_dds_sha256=Convert.ToHexString(SHA256.HashData(original)),dds_preserved=true});
        }
        // effect models (FxModel.cs output): sfx\model\sNNNNN.flver, listed by the effects that draw them as sNNNNN.sib
        var modelNames=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        if(doc.RootElement.TryGetProperty("models",out var models))
        {
            index=0;
            foreach(var item in models.EnumerateArray())
            {
                string name=item.GetProperty("name").GetString()!;
                if(!System.Text.RegularExpressions.Regex.IsMatch(name,@"^s[0-9]{5}$") || !modelNames.Add(name))
                    throw new InvalidDataException("Unsafe or duplicate remapped model name");
                if(occupied.Contains(name+".flver"))throw new InvalidDataException($"Model {name} collides with {occupiedBy[name+".flver"]}");
                byte[] bytes=File.ReadAllBytes(item.GetProperty("input").GetString()!);
                var model=FLVER2.Read(bytes);
                bool animated = item.TryGetProperty("animated", out var am) && am.GetBoolean();
                if(model.Header.Version!=0x20021 || (!animated && (model.Nodes.Count!=1 || model.Nodes[0].Name!=name)))
                    throw new InvalidDataException("Model lacks the native effect model layout / identity");
                foreach(var t in model.Materials.SelectMany(m=>m.Textures).Where(t=>t.Path.Length>0))
                    if(!textureNames.Contains(Path.GetFileNameWithoutExtension(t.Path)))throw new InvalidDataException("Model texture not packed: "+t.Path);
                dst.Files.Add(new BinderFile(modelFlags,200000+index++,@"N:\GR\data\INTERROOT_win64\sfx\model\"+name+".flver",bytes));
            }
        }
        var animationNames=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        if(doc.RootElement.TryGetProperty("anibnds",out var animations)) {
            index=0;
            foreach(var item in animations.EnumerateArray()) {
                string name=item.GetProperty("name").GetString()!;
                if(!modelNames.Contains(name) || !animationNames.Add(name) || occupied.Contains(name+".anibnd"))
                    throw new InvalidDataException("Missing model, duplicate or colliding effect animation");
                byte[] bytes=File.ReadAllBytes(item.GetProperty("input").GetString()!);
                var anim=BND4.Read(bytes);
                if(!anim.Files.Any(f=>f.ID==1000000) || !anim.Files.Any(f=>f.ID>=1000000000))
                    throw new InvalidDataException("Effect animation has no native skeleton or clips");
                dst.Files.Add(new BinderFile(modelFlags,300000+index++,@"N:\GR\data\INTERROOT_win64\sfx\model\"+name+".anibnd",bytes));
            }
        }
        index=0;var effectIds=new HashSet<int>();
        foreach(var item in doc.RootElement.GetProperty("effects").EnumerateArray())
        {
            int id=item.GetProperty("id").GetInt32();
            if(id<=0 || id>999999999 || !effectIds.Add(id))throw new InvalidDataException("Invalid or duplicate effect identity");
            byte[] bytes=File.ReadAllBytes(item.GetProperty("input").GetString()!);
            if(Encoding.ASCII.GetString(bytes,0,4)!="FXR\0" || BitConverter.ToInt16(bytes,4)!=1 || BitConverter.ToInt32(bytes,12)!=id)
                throw new InvalidDataException("Effect lacks verified native header/identity");
            string basename=$"f{id:D9}";
            if(occupied.Contains(basename+".fxr"))throw new InvalidDataException($"Effect {basename} collides with {occupiedBy[basename+".fxr"]}");
            dst.Files.Add(new BinderFile(fxFlags,index,@"N:\GR\data\INTERROOT_win64\sfx\effect\"+basename+".fxr",bytes));
            var resources=item.GetProperty("textures").EnumerateArray().Select(t=>t.GetString()!).Distinct().Order().ToArray();
            if(resources.Any(r=>!textureNames.Contains(r)))throw new InvalidDataException("Missing packed texture dependency");
            var usedModels=item.TryGetProperty("models",out var em)?em.EnumerateArray().Select(t=>t.GetString()!).Distinct().Order().ToArray():Array.Empty<string>();
            if(usedModels.Any(r=>!modelNames.Contains(r)))throw new InvalidDataException("Missing packed model dependency");
            var lines=resources.Select(r=>r+".tif").Concat(usedModels.Select(r=>r+".sib"))
                .Concat(usedModels.Where(animationNames.Contains).Select(r=>r+"_skeleton.hkt")).ToArray();
            dst.Files.Add(new BinderFile(listFlags,400000+index++,@"N:\GR\data\INTERROOT_win64\sfx\reslist\"+basename+".ffxreslist",
                Encoding.ASCII.GetBytes(string.Join("\r\n",lines)+(lines.Length>0?"\r\n":""))));
        }
        dst.Files.Sort((a,b)=>a.ID.CompareTo(b.ID));
        byte[] packed=DCX.Compress(dst.Write(),compression).ToArray();
        var readback=BND4.Read(DCX.Decompress(packed,out _).ToArray());
        if(readback.Files.Count!=dst.Files.Count || readback.Files.Where((f,i)=>f.ID!=dst.Files[i].ID || f.Name!=dst.Files[i].Name || !f.Bytes.Span.SequenceEqual(dst.Files[i].Bytes.Span)).Any())
            throw new InvalidDataException("Effect bundle readback failed");
        Directory.CreateDirectory(Path.GetDirectoryName(output)!);File.WriteAllBytes(output,packed);
        File.WriteAllText(report,JsonSerializer.Serialize(new {status="STAGED_NOT_INSTALLED",effects=effectIds,texture_evidence=evidence,
            files=dst.Files.Count,limitations="Native gameplay/appearance and sound references not certified."},new JsonSerializerOptions{WriteIndented=true}));
        Console.WriteLine($"Original-source effect bundle staged: {effectIds.Count} effects, {textureNames.Count} original DDS textures");return 0;
    }
}
