// tae-probe <tae or anibnd>: event-group structure, mini headers and per-type parameter sizes of a TAE
using SoulsFormats;
static class TaeProbe
{
    public static int Run(string path)
    {
        var tae = TaeDump.Load(path);
        Console.WriteLine($"format {tae.Format} id {tae.ID} bank {tae.EventBank} flags {Convert.ToHexString(tae.Flags ?? [])} skel '{tae.SkeletonName}' sib '{tae.SibName}' anims {tae.Animations.Count}");
        foreach (var a in tae.Animations.Take(3).Concat(tae.Animations.Where(x => x.MiniHeader is TAE.Animation.AnimMiniHeader.ImportOtherAnim).Take(2)))
        {
            Console.WriteLine($"anim {a.ID} file '{a.AnimFileName}' header {a.MiniHeader?.GetType().Name} groups {a.EventGroups.Count} events {a.Events.Count}");
            if (a.MiniHeader is TAE.Animation.AnimMiniHeader.ImportOtherAnim io) Console.WriteLine($"   import from {io.ImportFromAnimID} unknown {io.Unknown}");
            if (a.MiniHeader is TAE.Animation.AnimMiniHeader.Standard st) Console.WriteLine($"   loop {st.IsLoopByDefault} importsHKX {st.ImportsHKX} delay {st.AllowDelayLoad} src {st.ImportHKXSourceAnimID}");
            foreach (var g in a.EventGroups.Take(6)) Console.WriteLine($"   group type {g.GroupType} data {System.Text.Json.JsonSerializer.Serialize(g.GroupData, new System.Text.Json.JsonSerializerOptions { IncludeFields = true })}");
            foreach (var e in a.Events.Take(6)) Console.WriteLine($"   event type {e.Type} unk04 {e.Unk04} group {(e.Group == null ? "null" : e.Group.GroupType.ToString())} params {e.GetParameterBytes(false).Length}b");
        }
        foreach (var g in tae.Animations.SelectMany(a => a.Events).GroupBy(e => e.Type).OrderBy(g => g.Key))
            Console.WriteLine($"type {g.Key,4}: {g.Count(),5} events, param sizes {string.Join("/", g.Select(e => e.GetParameterBytes(false).Length).Distinct())}, unk04 {string.Join("/", g.Select(e => e.Unk04).Distinct().Take(3))}, groups-same-type {g.All(e => e.Group != null && e.Group.GroupType == e.Type)}");
        return 0;
    }
}
