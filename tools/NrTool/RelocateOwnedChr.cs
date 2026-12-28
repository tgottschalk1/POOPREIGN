using System.Text;
using System.Text.Json;
using SoulsFormats;

// Relocate a locally owned import, including texture identifiers. No source
// archive extraction and no installation: callers supply an isolated output.
static class RelocateOwnedChr
{
    static void Replace(byte[] bytes, byte[] before, byte[] after)
    {
        for (int n=0;n<=bytes.Length-before.Length;++n)
            if (bytes.AsSpan(n,before.Length).SequenceEqual(before)) {
                after.CopyTo(bytes,n);n+=before.Length-1;
            }
    }
    public static int Run(string folder,string src,string dst,string output)
    {
        if(src.Length!=5 || dst.Length!=5 || src==dst)throw new InvalidDataException("Distinct same-width character IDs required");
        Directory.CreateDirectory(output);
        var files=Directory.GetFiles(folder,src+"*.dcx").Order().ToList();
        if(files.Count==0)throw new FileNotFoundException("No owned character binders");
        var report=new List<object>();
        foreach(var path in files) {
            var raw=DCX.Decompress(File.ReadAllBytes(path),out var compression);
            var binder=BND4.Read(raw);
            foreach(var entry in binder.Files) {
                entry.Name=entry.Name.Replace(src,dst,StringComparison.Ordinal);
                var bytes=entry.Bytes.ToArray();
                if(entry.Name.EndsWith(".flver",StringComparison.OrdinalIgnoreCase)) {
                    var model=FLVER2.Read(bytes);
                    foreach(var node in model.Nodes)node.Name=node.Name.Replace(src,dst,StringComparison.Ordinal);
                    foreach(var material in model.Materials)
                        foreach(var texture in material.Textures)texture.Path=texture.Path.Replace(src,dst,StringComparison.Ordinal);
                    entry.Bytes=model.Write();
                } else if(entry.Name.EndsWith(".tpf",StringComparison.OrdinalIgnoreCase)) {
                    var tpf=TPF.Read(bytes);
                    foreach(var texture in tpf.Textures)texture.Name=texture.Name.Replace(src,dst,StringComparison.Ordinal);
                    entry.Bytes=tpf.Write();
                } else {
                    // Fixed-width identifiers only; Havok/TAE offsets remain
                    // unchanged, just as in the existing clone-chr command.
                    Replace(bytes,Encoding.ASCII.GetBytes(src),Encoding.ASCII.GetBytes(dst));
                    Replace(bytes,Encoding.Unicode.GetBytes(src),Encoding.Unicode.GetBytes(dst));
                    entry.Bytes=bytes;
                }
            }
            var target=Path.Combine(output,Path.GetFileName(path).Replace(src,dst,StringComparison.Ordinal));
            File.WriteAllBytes(target,DCX.Compress(binder.Write(),compression));
            var check=BND4.Read(DCX.Decompress(File.ReadAllBytes(target),out _));
            if(check.Files.Count!=binder.Files.Count || check.Files.Any(e=>e.Name.Contains(src)))throw new InvalidDataException("Relocation binder roundtrip failed");
            report.Add(new {source=path,target,entries=check.Files.Count});
        }
        File.WriteAllText(Path.Combine(output,"relocation.json"),JsonSerializer.Serialize(new {src,dst,files=report},new JsonSerializerOptions{WriteIndented=true}));
        Console.WriteLine($"Relocated {files.Count} owned character binders {src} -> {dst}; binder roundtrips passed");
        return 0;
    }
}
