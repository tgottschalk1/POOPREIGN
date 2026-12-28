using System.Text.Json;
using SoulsFormats;

// tae-synth <template DS3 anibnd.dcx or .tae> <events.json> <out.tae>
// Writes a TAE in the template's format (DARK SOULS III) from JSON [{id, events: [{type, start, end, params: {field: value}}]}]
// so non-DS3 sources (DARK SOULS II: tools/ds2/ds2_params.py) can go through nr-tae with the DS3 event map. Each event
// starts from the parameter bytes of a real template event of the same type; the named fields of Smithbox's DS3 event
// template (Assets/TAE/TAE.Template.DS3.xml, packed in order) are patched. Event types the template does not contain are
// counted and skipped, never invented.
static class TaeSynth
{
    static int Size(string type) => type switch {
        "s8" or "u8" or "b" => 1, "s16" or "u16" => 2, "s32" or "u32" or "f32" => 4, "s64" or "u64" or "f64" => 8,
        _ => throw new InvalidDataException($"unknown TAE field type {type}") };

    public static int Run(string templatePath, string eventsPath, string output)
    {
        var template = TaeDump.Load(templatePath);
        var defs = TaeDump.ReadTemplate(Path.Combine(Directory.GetCurrentDirectory(), "Assets", "TAE", "TAE.Template.DS3.xml"));
        var samples = template.Animations.SelectMany(a => a.Events).GroupBy(e => e.Type).ToDictionary(g => g.Key, g => g.First());
        using var doc = JsonDocument.Parse(File.ReadAllText(eventsPath));
        var skipped = new Dictionary<int, int>();
        int written = 0;
        var tae = template;
        tae.Animations = new List<TAE.Animation>();
        foreach (var a in doc.RootElement.EnumerateArray())
        {
            long id = a.GetProperty("id").GetInt64();
            var anim = new TAE.Animation(id, new TAE.Animation.AnimMiniHeader.Standard { IsLoopByDefault = false, ImportsHKX = false,
                AllowDelayLoad = false, ImportHKXSourceAnimID = -1 }, $"a{id / 1000000:000}_{id % 1000000:000000}.hkt");
            foreach (var e in a.GetProperty("events").EnumerateArray())
            {
                int type = e.GetProperty("type").GetInt32();
                if (!samples.TryGetValue(type, out var sample) || !defs.TryGetValue(type, out var def)) {
                    skipped[type] = skipped.GetValueOrDefault(type) + 1;
                    continue;
                }
                var bytes = sample.GetParameterBytes(false).ToArray();
                int offset = 0;
                foreach (var f in def.Fields) {
                    int size = Size(f.Type);
                    if (e.TryGetProperty("params", out var ps) && ps.TryGetProperty(f.Name, out var v)) {
                        string text = v.ValueKind == JsonValueKind.String ? v.GetString()!.Split('(')[0].Trim() : v.GetRawText();
                        byte[] value = f.Type switch {
                            "f32" => BitConverter.GetBytes(float.Parse(text, System.Globalization.CultureInfo.InvariantCulture)),
                            "s32" or "u32" => BitConverter.GetBytes(int.Parse(text)),
                            "s16" or "u16" => BitConverter.GetBytes(short.Parse(text)),
                            "s8" or "u8" => [(byte)sbyte.Parse(text)],
                            "b" => [(byte)(text is "1" or "true" or "True" ? 1 : 0)],
                            _ => throw new InvalidDataException($"field {f.Name}: unsupported type {f.Type}") };
                        if (offset + size > bytes.Length) throw new InvalidDataException($"event {type} field {f.Name} beyond {bytes.Length} bytes");
                        Array.Copy(value, 0, bytes, offset, size);
                    }
                    offset += size;
                }
                var ev = new TAE.Event(e.GetProperty("start").GetSingle(), e.GetProperty("end").GetSingle(), type, sample.Unk04, bytes, false);
                anim.Events.Add(ev);
                ++written;
            }
            tae.Animations.Add(anim);
        }
        tae.Animations.Sort((x, y) => x.ID.CompareTo(y.ID));
        File.WriteAllBytes(output, tae.Write());
        var check = TAE.Read(output);
        if (check.Animations.Count != tae.Animations.Count || check.Animations.Sum(x => x.Events.Count) != written)
            throw new InvalidDataException("synthesised TAE readback mismatch");
        Console.WriteLine($"{tae.Animations.Count} animations, {written} events -> {output}; skipped types: " +
                          string.Join(", ", skipped.OrderBy(k => k.Key).Select(k => $"{k.Key} x{k.Value}")));
        return 0;
    }
}
