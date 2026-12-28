using SoulsFormats;
using System.Numerics;
using System.Buffers.Binary;
using System.Text;

// Add a native supporting surface without changing existing map parts.
static class NrArenaDeck
{
    // Collision tagfiles refer to their map's type compendium. Inline that
    // TYPE section verbatim to preserve NR's relative arrays in the slab.
    static byte[] Independent(BXF4 donor, BinderFile slab) {
        byte[] data=DCX.Decompress(slab.Bytes.ToArray(),out DCX.Type compression).ToArray();
        byte[] types=DCX.Decompress(donor.Files.Single(f=>f.Name.Contains("compendium")).Bytes.ToArray(),out _).ToArray();
        int Find(byte[] b,string tag) => b.AsSpan().IndexOf(Encoding.ASCII.GetBytes(tag))-4;
        int Size(byte[] b,int offset) => BinaryPrimitives.ReadInt32BigEndian(b.AsSpan(offset)) & 0x3fffffff;
        int at=Find(data,"TCRF"), type=Find(types,"TYPE");
        if(at>=8) {
            if(type<8 || Size(data,0)!=data.Length || Find(types,"TCID")<8) throw new InvalidDataException("Tagfile layout");
            var result=data[..at].Concat(types.Skip(type).Take(Size(types,type))).Concat(data.Skip(at+Size(data,at))).ToArray();
            BinaryPrimitives.WriteInt32BigEndian(result,result.Length);
            data=result;
        }
        NrHavok.Serializer().Read(new MemoryStream(data));
        return DCX.Compress(data,compression).ToArray();
    }
    public static int Run(string mod, string original, string stage, IEnumerable<string> maps,
                          Func<string,byte[]?> read)
    {
        const string hub = "m10_00_00_00";
        var source = MSB_NR.Read(Path.Combine(mod,"map/mapstudio",hub+".msb.dcx"));
        var template = source.Parts.Collisions.Single(c => c.Name=="h084200");
        var model = source.Models.Collisions.Single(c => c.Name==template.ModelName);
        var slabs = new Dictionary<string,byte[]>();
        foreach (string map in maps) {
          try {
            if (!System.Text.RegularExpressions.Regex.IsMatch(map, @"^m\d\d_\d\d_\d\d_\d\d$") || map==hub)
                throw new ArgumentException(map);
            string name=map+".msb.dcx";
            string path=Path.Combine(mod,"map/mapstudio",name);
            if (!File.Exists(path)) path=Path.Combine(original,name);
            var world=MSB_NR.Read(path);

            if (world.Parts.Collisions.Any(c=>c.Name==template.Name) || world.Models.Collisions.Any(c=>c.Name==template.ModelName))
                throw new InvalidDataException("Sky deck ID already in use");
            foreach(string lod in new[]{"h","l"}) {
                string stem=lod+map.Substring(1);
                string prefix=$"/map/{map[..3]}/{map}/{stem}.hkx";
                string donor=Path.Combine(mod,"map/m10",hub,lod+"10_00_00_00.hkx");
                var b=BXF4.Read(donor+"bhd",donor+"bdt");
                var slab=b.Files.Single(f=>f.Name.EndsWith("_084200.hkx.dcx"));
                if(!slabs.TryGetValue(lod,out var data)) slabs[lod]=data=Independent(b,slab);
                byte[]? header;
                try { header=read(prefix+"bhd"); }
                catch (FileNotFoundException) when(lod=="l") { continue; }
                string folder=Path.Combine(stage,"map",map[..3],map);
                Directory.CreateDirectory(folder);
                var payload=read(prefix+"bdt") ?? throw new InvalidDataException(prefix);
                b=BXF4.Read(header ?? throw new InvalidDataException(prefix),payload);

                if(b.Files.Any(f=>f.Name.EndsWith("_084200.hkx.dcx"))) throw new InvalidDataException("Deck collision already exists");
                int id=b.Files.Select(f=>f.ID).DefaultIfEmpty(-1).Max()+1;
                b.Files.Add(new BinderFile(slab.Flags,id,map+"\\"+stem+"_084200.hkx.dcx",data));
                var dst=Path.Combine(folder,stem+".hkx");
                b.Write(dst+"bhd",dst+"bdt");
                var check=BXF4.Read(dst+"bhd",dst+"bdt");
                if (check.Files.Count!=b.Files.Count || check.Files.Where((f,i)=>f.ID!=b.Files[i].ID ||
                    f.Name!=b.Files[i].Name || !f.Bytes.Span.SequenceEqual(b.Files[i].Bytes.Span)).Any())
                    throw new InvalidDataException("Deck readback failed");
            }
            var local=world.Parts.Collisions.FirstOrDefault(c=>c.HitFilterID==8) ?? template;
            var part=(MSB_NR.Part.Collision)local.DeepCopy();
            part.Name=part.ModelName=template.Name;
            part.EntityData.EntityID=0;
            // Keep the new surface independent of location-specific toggles.
            Array.Clear(part.EntityData.EntityGroupIDs);
            part.Position=new Vector3(0,509.31f,0);
            world.Models.Collisions.Add((MSB_NR.Model.Collision)model.DeepCopy());
            world.Parts.Collisions.Add(part);
            string dest=Path.Combine(stage,"map/mapstudio",name);
            Directory.CreateDirectory(Path.GetDirectoryName(dest)!);
            world.Write(dest,DCX.Type.DCX_KRAK);
            var verify=MSB_NR.Read(dest);
            if(verify.Parts.Collisions.Single(x=>x.Name==part.Name).Position!=part.Position ||
               verify.Parts.Enemies.Count!=world.Parts.Enemies.Count) throw new InvalidDataException(map);
            Console.WriteLine($"Staged {map}, {world.Parts.Collisions.Count} collision parts");
          } catch(Exception e) {
            Console.WriteLine($"Skipped {map}: {e.Message}");
          }
        }
        return 0;
    }
}
