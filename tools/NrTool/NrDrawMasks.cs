using System.Text.Json;
using SoulsFormats;

// Apply reviewed native draw-mask events to imported clips. Used for DS2's
// actual body/weapon part swap; scaling skinned bones to zero stretches seams.
static class NrDrawMasks
{
    public static int Aliases(string anibnd, string config, string report)
    {
        using var doc = JsonDocument.Parse(File.ReadAllText(config));
        var tae = TaeDump.Load(anibnd);
        int added = 0;
        foreach (var alias in doc.RootElement.EnumerateObject()) {
            int id = int.Parse(alias.Name), source = alias.Value.GetInt32();
            if (tae.Animations.Any(a => a.ID == id)) continue;
            if (!tae.Animations.Any(a => a.ID == source)) throw new InvalidDataException($"Alias source {source} absent");
            tae.Animations.Add(new TAE.Animation(id, new TAE.Animation.AnimMiniHeader.ImportOtherAnim { ImportFromAnimID = source, Unknown = 0 },
                $"a{source / 1000000:000}_{source % 1000000:000000}.hkt")); ++added;
        }
        tae.Animations.Sort((a,b) => a.ID.CompareTo(b.ID));
        var binder = BND4.Read(DCX.Decompress(File.ReadAllBytes(anibnd), out DCX.Type compression).ToArray());
        var output = tae.Write();
        if (TAE.Read(output).Animations.Count != tae.Animations.Count) throw new InvalidDataException("Alias readback differs");
        binder.Files.Single(f => f.ID == 5000000).Bytes = output;
        File.WriteAllBytes(anibnd, DCX.Compress(binder.Write(), compression).ToArray());
        File.WriteAllText(report, JsonSerializer.Serialize(new { added }));
        return 0;
    }
    public static int Run(string anibnd, string template, string config, string report)
    {
        var sample = TaeDump.Load(template).Animations.SelectMany(a => a.Events).First(e => e.Type == 233);
        var shape = sample.GetParameterBytes(false);
        if (shape.Length < 32) throw new InvalidDataException("Native draw-mask event has fewer than 32 mask bytes");
        using var doc = JsonDocument.Parse(File.ReadAllText(config));
        var tae = TaeDump.Load(anibnd);
        int added = 0;
        foreach (var item in doc.RootElement.GetProperty("animations").EnumerateObject()) {
            var anim = tae.Animations.Single(a => a.ID == int.Parse(item.Name));
            foreach (var window in item.Value.EnumerateArray()) {
                var bytes = shape.ToArray();
                // 2 means leave this mask unchanged (native Change Draw Mask).
                for (int i = 0; i < 32; ++i) bytes[i] = 2;
                foreach (var mask in window.GetProperty("masks").EnumerateObject()) {
                    int index = int.Parse(mask.Name), value = mask.Value.GetInt32();
                    if (index < 0 || index > 31 || value < 0 || value > 2) throw new InvalidDataException("Invalid draw mask");
                    bytes[index] = (byte)value;
                }
                var group = new TAE.EventGroup(sample.Group?.GroupType ?? 233);
                anim.Events.Add(new TAE.Event(window.GetProperty("start").GetSingle(), window.GetProperty("end").GetSingle(), 233,
                    sample.Unk04, bytes, false) { Group = group });
                anim.EventGroups.Add(group); ++added;
            }
        }
        var binder = BND4.Read(DCX.Decompress(File.ReadAllBytes(anibnd), out DCX.Type compression).ToArray());
        var bytesOut = tae.Write();
        if (TAE.Read(bytesOut).Animations.Sum(a => a.Events.Count(e => e.Type == 233)) < added) throw new InvalidDataException("Draw-mask event readback failed");
        binder.Files.Single(f => f.ID == 5000000).Bytes = bytesOut;
        File.WriteAllBytes(anibnd, DCX.Compress(binder.Write(), compression).ToArray());
        File.WriteAllText(report, JsonSerializer.Serialize(new { added }));
        return 0;
    }
}
