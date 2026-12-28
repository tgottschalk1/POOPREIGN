// tae-dump <anibnd(.dcx) or .tae> <template game: DS1|NR|ER...> [--json out.json]
// Every animation of a TAE with its mini header (loop / imports) and its events, named and decoded with Smithbox's
// event templates (Assets/TAE/TAE.Template.<game>.xml). SoulsFormats' own Template reader expects a different XML
// layout (banks), so the Smithbox files are parsed here.
using System.Text;
using System.Text.Json;
using System.Xml.Linq;
using SoulsFormats;

static class TaeDump
{
    public record Field(string Type, string Name, Dictionary<long, string> Enum);
    public record EventDef(int Id, string Name, List<Field> Fields);

    public static int Run(string path, string game, string? jsonOut, string? animationPattern = null)
    {
        var tae = Load(path);
        var defs = ReadTemplate(Path.Combine(Directory.GetCurrentDirectory(), "Assets", "TAE", $"TAE.Template.{game}.xml"));
        Console.WriteLine($"TAE format {tae.Format} id {tae.ID} skeleton '{tae.SkeletonName}' sib '{tae.SibName}' bank {tae.EventBank} animations {tae.Animations.Count}");
        var rows = new List<object>();
        var filter = animationPattern == null ? null : new System.Text.RegularExpressions.Regex(animationPattern);
        foreach (var a in tae.Animations)
        {
            if (filter != null && !filter.IsMatch(a.ID.ToString())) continue;
            string mh = a.MiniHeader switch
            {
                TAE.Animation.AnimMiniHeader.Standard s => $"standard loop {s.IsLoopByDefault} importsHKX {s.ImportsHKX} from {s.ImportHKXSourceAnimID}",
                TAE.Animation.AnimMiniHeader.ImportOtherAnim o => $"import-other from {o.ImportFromAnimID}",
                _ => a.MiniHeader?.Type.ToString() ?? "-"
            };
            Console.WriteLine($"anim {a.ID,9} file '{a.AnimFileName}' {mh} events {a.Events.Count}");
            var evs = new List<object>();
            foreach (var e in a.Events.OrderBy(e => e.StartTime).ThenBy(e => e.Type))
            {
                defs.TryGetValue(e.Type, out var def);
                var bytes = e.GetParameterBytes(false);
                var ps = def != null ? Decode(def, bytes) : new Dictionary<string, object>();
                string pstr = def != null ? string.Join(" ", ps.Select(kv => $"{kv.Key}={kv.Value}"))
                                          : "raw " + Convert.ToHexString(bytes);
                Console.WriteLine($"     {e.StartTime,6:0.000}-{e.EndTime,6:0.000}  {e.Type,4} {def?.Name ?? "?",-30} {pstr}");
                evs.Add(new { start = e.StartTime, end = e.EndTime, type = e.Type, name = def?.Name,
                              @params = ps.ToDictionary(kv => kv.Key, kv => kv.Value.ToString()),
                              raw = def == null ? Convert.ToHexString(bytes) : null });
            }
            rows.Add(new { id = a.ID, file = a.AnimFileName, header = mh, events = evs });
        }
        if (jsonOut != null) File.WriteAllText(jsonOut, JsonSerializer.Serialize(rows, new JsonSerializerOptions { WriteIndented = true }));
        return 0;
    }

    public static Dictionary<int, EventDef> ReadTemplate(string file)
    {
        var defs = new Dictionary<int, EventDef>();
        foreach (var ev in XDocument.Load(file).Root!.Elements("event"))
        {
            int id = int.Parse(ev.Attribute("id")!.Value);
            var fields = ev.Elements().Select((f, i) => new Field(f.Name.LocalName, f.Attribute("name")?.Value ?? $"f{i}",
                f.Elements("entry").GroupBy(x => long.Parse(x.Attribute("value")!.Value))
                 .ToDictionary(g => g.Key, g => g.First().Attribute("name")!.Value))).ToList();
            defs[id] = new EventDef(id, ev.Attribute("name")?.Value ?? $"Event {id}", fields);
        }
        return defs;
    }

    static readonly Dictionary<string, int> Sizes = new() { ["b"] = 1, ["s8"] = 1, ["u8"] = 1, ["s16"] = 2, ["u16"] = 2,
        ["s32"] = 4, ["u32"] = 4, ["f32"] = 4, ["s64"] = 8, ["u64"] = 8, ["f64"] = 8 };

    public static Dictionary<string, object> Decode(EventDef def, byte[] b)
    {
        var r = new Dictionary<string, object>();
        int o = 0;
        foreach (var f in def.Fields)
        {
            int sz = Sizes.GetValueOrDefault(f.Type, 0);
            if (sz == 0 || o + sz > b.Length) { r[f.Name] = $"<{f.Type}?>"; break; }
            object v = f.Type switch
            {
                "b" => b[o] != 0, "s8" => (sbyte)b[o], "u8" => b[o],
                "s16" => BitConverter.ToInt16(b, o), "u16" => BitConverter.ToUInt16(b, o),
                "s32" => BitConverter.ToInt32(b, o), "u32" => BitConverter.ToUInt32(b, o),
                "f32" => BitConverter.ToSingle(b, o), "s64" => BitConverter.ToInt64(b, o),
                "u64" => BitConverter.ToUInt64(b, o), _ => BitConverter.ToDouble(b, o)
            };
            o += sz;
            string key = r.ContainsKey(f.Name) ? $"{f.Name}@{o}" : f.Name;
            r[key] = v is not bool && v is not float && v is not double && f.Enum.TryGetValue(Convert.ToInt64(v), out var en) ? $"{v}({en})" : v;
        }
        return r;
    }

    public static TAE Load(string path)
    {
        var file = File.ReadAllBytes(path);
        var raw = DCX.Is(file) ? DCX.Decompress(file, out _).ToArray() : file;
        string magic = Encoding.ASCII.GetString(raw, 0, 4);
        if (magic == "TAE ") return TAE.Read(raw);
        IBinder bnd = magic == "BND4" ? BND4.Read(raw) : BND3.Read(raw);
        return TAE.Read(bnd.Files.First(f => f.Name.EndsWith(".tae", StringComparison.OrdinalIgnoreCase)).Bytes.ToArray());
    }
}
