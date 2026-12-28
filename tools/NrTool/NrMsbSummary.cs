using System.Text.Json;
using SoulsFormats;

// nr-msb-summary <map.msb.dcx> <out.json>: what a Nightreign map holds (enemy placements with NpcParam / think ids,
// player starts, entity-id regions, map piece extent) - used to pick a Boss Lab test arena and its warp target.
static class NrMsbSummary
{
    // entity id of a region, wherever this SoulsFormats version keeps it (EntityID or EntityData.EntityID)
    static long RegionEntity(object r)
    {
        var t = r.GetType();
        if ((t.GetProperty("EntityID") ?? t.GetProperty("Common_EntityID"))?.GetValue(r) is { } direct) return Convert.ToInt64(direct);
        var data = t.GetProperty("EntityData")?.GetValue(r);
        if (data?.GetType().GetProperty("EntityID")?.GetValue(data) is { } nested) return Convert.ToInt64(nested);
        return 0;
    }

    public static int Run(string input, string output)
    {
        var msb = MSB_NR.Read(input);
        var pieces = msb.Parts.MapPieces.Select(p => p.Position).ToList();
        object Extent(List<System.Numerics.Vector3> ps) => ps.Count == 0 ? new { } : new
        {
            min = new[] { ps.Min(p => p.X), ps.Min(p => p.Y), ps.Min(p => p.Z) },
            max = new[] { ps.Max(p => p.X), ps.Max(p => p.Y), ps.Max(p => p.Z) },
        };
        var summary = new
        {
            map = Path.GetFileName(input),
            map_pieces = pieces.Count,
            piece_extent = Extent(pieces),
            enemies = msb.Parts.Enemies.Select(e => new { e.Name, model = e.ModelName, npc = e.NpcParamId, think = e.NpcThinkParamId, entity = e.EntityData.EntityID, pos = new[] { e.Position.X, e.Position.Y, e.Position.Z } }).ToList(),
            players = msb.Parts.Players.Select(p => new { p.Name, entity = p.EntityData.EntityID, pos = new[] { p.Position.X, p.Position.Y, p.Position.Z } }).ToList(),
            regions = msb.Regions.GetEntries().Select(r => new { r.Name, type = r.GetType().Name, entity = RegionEntity(r), pos = new[] { r.Position.X, r.Position.Y, r.Position.Z } })
                .Where(x => x.entity > 0).Take(400).ToList(),
            collisions = msb.Parts.Collisions.Count,
            region_types = msb.Regions.GetEntries().GroupBy(r => r.GetType().Name).ToDictionary(g => g.Key, g => g.Count()),
            region_properties = msb.Regions.GetEntries().FirstOrDefault()?.GetType().GetProperties().Select(p => p.Name + ":" + p.PropertyType.Name).ToArray(),
        };
        File.WriteAllText(output, JsonSerializer.Serialize(summary, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"{summary.map}: {summary.enemies.Count} enemies, {summary.players.Count} player starts, {summary.regions.Count} regions, {pieces.Count} map pieces");
        return 0;
    }
}

// emevd-find <folder> <bank> <id>: every use of one instruction across a folder of EMEVD files (event id, index, args)
static class EmevdFind
{
    public static int Run(string folder, string bank, string id)
    {
        int b = int.Parse(bank), i = int.Parse(id), n = 0;
        foreach (var path in Directory.GetFiles(folder, "*.emevd.dcx").Order())
            foreach (var ev in EMEVD.Read(path).Events)
                for (int k = 0; k < ev.Instructions.Count; ++k)
                    if (ev.Instructions[k].Bank == b && ev.Instructions[k].ID == i && n++ < 40)
                        Console.WriteLine($"{Path.GetFileName(path)} event {ev.ID} [{k}] {Convert.ToHexString(ev.Instructions[k].ArgData)}" +
                                          (ev.Parameters.Any(p => p.InstructionIndex == k) ? " (parameterised)" : ""));
        Console.WriteLine($"{n} use(s)");
        return 0;
    }
}

// emevd-dump <file.emevd.dcx>: every event with its instructions (bank[id] args hex)
static class EmevdDump
{
    public static int Run(string path)
    {
        foreach (var ev in EMEVD.Read(path).Events)
        {
            Console.WriteLine($"event {ev.ID} ({ev.Instructions.Count} instructions, {ev.Parameters.Count} parameters)");
            for (int k = 0; k < ev.Instructions.Count; ++k)
                Console.WriteLine($"  [{k}] {ev.Instructions[k].Bank}[{ev.Instructions[k].ID}] {Convert.ToHexString(ev.Instructions[k].ArgData)}");
        }
        return 0;
    }
}
