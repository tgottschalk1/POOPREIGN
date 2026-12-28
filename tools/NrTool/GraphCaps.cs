// graph-caps <regex>: for each native /chr/*.behbnd.dcx matching, report grab-owner (Throw 4100/4110) and critical
// receiver (11000 backstab, 11010 riposte, 11050 stance) capability and the forced-slot count. Read-only scan.
using System.Text.RegularExpressions;
using Andre.IO.VFS;
using HKLib.hk2018;
using SoulsFormats;

static class GraphCaps
{
    public static int Run(ArchiveBinderVirtualFileSystem vfs, string pattern, int listFrom = -1, int listTo = -1)
    {
        var re = new Regex(pattern);
        var serializer = NrHavok.Serializer();
        var names = new List<string>();
        foreach (var (name, _) in vfs.FileHeaders)
            if (name != null && name.EndsWith(".behbnd.dcx") && re.IsMatch(name)) names.Add(name);
        foreach (var name in names.OrderBy(n => n))
        {
            try
            {
                var bnd = BND4.Read(DCX.Decompress(vfs.ReadFileOrThrow(name).ToArray(), out _).ToArray());
                var file = bnd.Files.FirstOrDefault(f => f.ID == 7000501);
                if (file == null) { Console.WriteLine($"{Path.GetFileName(name)} no 7000501"); continue; }
                var cmsgs = BehInfo.Walk(serializer.Read(new MemoryStream(file.Bytes.ToArray())))
                    .OfType<CustomManualSelectorGenerator>().ToList();
                bool Has(int id, string? prefix = null) =>
                    cmsgs.Any(c => c.m_animId == id && (prefix == null || (c.m_name ?? "").StartsWith(prefix)));
                int slots = cmsgs.Count(c => (c.m_name ?? "").StartsWith("Event2") || (c.m_animId >= 3000 && c.m_animId <= 3999));
                foreach (var c in cmsgs.Where(c => c.m_animId >= listFrom && c.m_animId <= listTo).OrderBy(c => c.m_animId))
                    Console.WriteLine($"   {c.m_animId} {c.m_name} enableTae={c.m_enableTae} clips={string.Join(",", c.m_generators.OfType<hkbClipGenerator>().Select(g => g.m_animationName))}");
                Console.WriteLine($"{Path.GetFileName(name)} throw4100={Has(4100, "Throw")} throw4110={Has(4110, "Throw")} " +
                                  $"bs11000={Has(11000)} rip11010={Has(11010)} stance11050={Has(11050)} slots={slots}");
            }
            catch (Exception e) { Console.WriteLine($"{Path.GetFileName(name)}: {e.GetType().Name} {e.Message}"); }
        }
        return 0;
    }
}
