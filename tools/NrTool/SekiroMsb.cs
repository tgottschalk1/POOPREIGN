// sekiro-msb-enemies <out.json>: every enemy placement in the installed Sekiro maps (read-only), so roster
// variants are chosen from actual encounters (model, NPC/think params, entity id, position) instead of guesses.
using System.Text.Json;
using Andre.Core;
using Andre.IO.VFS;
using SoulsFormats;

static class SekiroMsb
{
    public static int Run(string sekiroDir, string output)
    {
        using var vfs = ArchiveBinderVirtualFileSystem.FromGameFolder(sekiroDir, Game.SDT);
        var rows = new List<object>();
        foreach (var (name, _) in vfs.FileHeaders)
        {
            if (name == null || !name.StartsWith("/map/mapstudio/") || !name.EndsWith(".msb.dcx")) continue;
            var msb = MSBS.Read(vfs.ReadFileOrThrow(name).ToArray());
            foreach (var e in msb.Parts.Enemies)
                rows.Add(new { map = Path.GetFileName(name).Split('.')[0], e.Name, e.ModelName, e.NPCParamID, e.ThinkParamID,
                               e.EntityID, position = new[] { e.Position.X, e.Position.Y, e.Position.Z } });
        }
        File.WriteAllText(output, JsonSerializer.Serialize(rows, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"{rows.Count} enemy placements -> {output}");
        return 0;
    }
}
