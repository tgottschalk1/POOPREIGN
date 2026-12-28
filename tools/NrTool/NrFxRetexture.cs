using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using SoulsFormats;

// fx-retexture <binder.dcx> <map.json> <out.dcx> <dump dir>: renumbers the packed textures of an imported effect
// binder ({"old id": new id}): TPF entry + texture names, resource lists, and every aligned int32 texture reference
// inside the effects. Before/after FXRs are dumped for the game-aware verifier (sekiro_fx_retexture_check.mjs).
static class NrFxRetexture
{
    public static int Run(string input, string mapPath, string output, string dump)
    {
        var map = JsonSerializer.Deserialize<Dictionary<string, int>>(File.ReadAllText(mapPath))!
            .ToDictionary(kv => int.Parse(kv.Key), kv => kv.Value);
        if (map.Values.Any(v => v <= 0 || v > 99999) || map.Values.Distinct().Count() != map.Count)
            throw new InvalidDataException("Texture ids must be unique 5-digit ids");
        var bnd = BND4.Read(DCX.Decompress(File.ReadAllBytes(input), out DCX.Type compression).ToArray());
        Directory.CreateDirectory(Path.Combine(dump, "before"));
        Directory.CreateDirectory(Path.Combine(dump, "after"));
        string Rename(string name) => Regex.Replace(name, @"\bs(\d{6})_", m =>
            map.TryGetValue(int.Parse(m.Groups[1].Value), out int id) ? $"s{id:D5}_" : throw new InvalidDataException($"Unmapped texture {m.Value}"));
        int textures = 0, lists = 0, references = 0;
        foreach (var file in bnd.Files)
        {
            if (file.Name.EndsWith(".tpf"))
            {
                var tpf = TPF.Read(file.Bytes.ToArray());
                var texture = tpf.Textures.Single();
                byte[] original = texture.Bytes.ToArray();
                texture.Name = Rename(texture.Name);
                file.Name = Path.Combine(Path.GetDirectoryName(file.Name)!, Rename(Path.GetFileName(file.Name)));
                file.Bytes = tpf.Write();
                var check = TPF.Read(file.Bytes.ToArray()).Textures.Single();
                if (!check.Bytes.AsSpan().SequenceEqual(original) || check.Format != texture.Format || !file.Name.EndsWith(check.Name + ".tpf"))
                    throw new InvalidDataException($"Texture rename changed data: {file.Name}");
                ++textures;
            }
            else if (file.Name.EndsWith(".ffxreslist"))
            {
                file.Bytes = Encoding.ASCII.GetBytes(Rename(Encoding.ASCII.GetString(file.Bytes.ToArray())));
                ++lists;
            }
            else if (file.Name.EndsWith(".fxr"))
            {
                byte[] bytes = file.Bytes.ToArray();
                File.WriteAllBytes(Path.Combine(dump, "before", Path.GetFileName(file.Name)), bytes);
                // Fields hold texture ids as int32, properties (e.g. BillboardEx texture) as float32.
                for (int i = 0; i + 4 <= bytes.Length; i += 4)
                {
                    if (map.TryGetValue(BitConverter.ToInt32(bytes, i), out int id)) { BitConverter.GetBytes(id).CopyTo(bytes, i); ++references; continue; }
                    float value = BitConverter.ToSingle(bytes, i);
                    if (value >= 100000 && value == MathF.Floor(value) && map.TryGetValue((int)value, out id) && (float)(int)value == value)
                    { BitConverter.GetBytes((float)id).CopyTo(bytes, i); ++references; }
                }
                File.WriteAllBytes(Path.Combine(dump, "after", Path.GetFileName(file.Name)), bytes);
                file.Bytes = bytes;
            }
        }
        if (bnd.Files.Any(f => Regex.IsMatch(f.Name, @"\bs\d{6}_")))
            throw new InvalidDataException("6-digit texture name left behind");
        File.WriteAllBytes(output, DCX.Compress(bnd.Write(), compression).ToArray());
        Console.WriteLine($"{Path.GetFileName(input)}: {textures} textures, {lists} resource lists, {references} effect references renumbered");
        return 0;
    }
}
