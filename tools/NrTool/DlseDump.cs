// DARK SOULS II effect definitions (FFX "DLsE", Game/sfx/sfx9999.ffxbnd.dcx) as XML for tools/ds2/ds2_vfx.py.
//
//   ffx-dlse <ffxbnd[.dcx]> <out dir> <ids: comma list | all>
//
// Writes <out dir>/<id>.xml (SoulsFormats FFXDLSE XmlSerializer layout: Effect -> StateMap -> States -> Actions,
// typed Params, nested Param37 effect calls / Param38 action calls) and <out dir>/entries.json (every binder entry:
// name, size, magic). Read-only on the source.
using System.Text.Json;
using System.Xml.Serialization;
using SoulsFormats;

static class DlseDump
{
    public static int Run(string binder, string outDir, string ids)
    {
        Directory.CreateDirectory(outDir);
        var bytes = File.ReadAllBytes(binder);
        if (DCX.Is(bytes)) bytes = DCX.Decompress(bytes).ToArray();
        string head = System.Text.Encoding.ASCII.GetString(bytes, 0, 4);
        var files = head == "BND4" ? BND4.Read(bytes).Files : BND3.Read(bytes).Files;
        HashSet<int> wanted = ids == "all" ? null : ids.Split(',', StringSplitOptions.RemoveEmptyEntries).Select(int.Parse).ToHashSet();
        var serializer = new XmlSerializer(typeof(FFXDLSE));
        var rows = new List<object>();
        int written = 0, failed = 0;
        foreach (var f in files)
        {
            var data = f.Bytes.ToArray();
            string magic = data.Length >= 4 ? System.Text.Encoding.ASCII.GetString(data, 0, 4) : "";
            string stem = Path.GetFileNameWithoutExtension(f.Name.Replace('\\', '/').Split('/').Last());
            rows.Add(new { name = f.Name, id = f.ID, size = data.Length, magic });
            if (magic != "DLsE") continue;
            int id = int.TryParse(new string(stem.SkipWhile(c => !char.IsDigit(c)).ToArray()), out var n) ? n : -1;
            if (wanted != null && !wanted.Contains(id)) continue;
            try
            {
                var fx = FFXDLSE.Read(data);
                using var w = File.Create(Path.Combine(outDir, $"{id}.xml"));
                serializer.Serialize(w, fx);
                written++;
            }
            catch (Exception e)
            {
                Console.Error.WriteLine($"{f.Name}: {e.GetType().Name}: {e.Message}");
                failed++;
            }
        }
        File.WriteAllText(Path.Combine(outDir, "entries.json"), JsonSerializer.Serialize(rows, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"{written} effect(s) written, {failed} failed, {rows.Count} binder entries -> {outDir}");
        return failed > 0 && written == 0 ? 1 : 0;
    }
}
