// pack-anims <template NR div anibnd.dcx> <template NR .blf> <main anibnd.dcx (updated in place)> <hkx dir> <chrId> <out dir>
// Packages converted animations the way Nightreign ships them: <chrId>_div00.anibnd.dcx (same BND4/DCX settings and
// support entries as the template division: div_data.txt, compendium, ver file) holding a0XX_00YYYY.hkx at entry id
// 1000000000 + XX*1000000 + YYYY, and a BLI3 list <chrId>_div00.blf (entry 6300000 of the main anibnd) whose regex
// sends every a0XX_00YYYY request to this division. Our hkx files are self-contained tagfiles (HKLib does not write
// compendium references); the template compendium is kept so the division looks like the game's own.
using System.Text;
using System.Text.RegularExpressions;
using SoulsFormats;

static class NrPack
{
    public static int Run(string templateDiv, string templateBlf, string mainAnibnd, string hkxDir, string chrId, string outDir)
    {
        var tdata = File.ReadAllBytes(templateDiv);
        var div = BND4.Read(DCX.Decompress(tdata, out DCX.Type dcxType).ToArray());
        var hkxTemplate = div.Files.First(f => f.ID >= 1000000000);
        string folder = hkxTemplate.Name[..(hkxTemplate.Name.LastIndexOf('\\') + 1)];
        string srcChr = Regex.Match(folder, @"\\chr\\(c\d{4})\\").Groups[1].Value;
        folder = folder.Replace(srcChr, chrId);
        div.Files.RemoveAll(f => f.ID >= 1000000000);
        foreach (var f in div.Files) f.Name = f.Name.Replace(srcChr, chrId);
        var clips = Directory.GetFiles(hkxDir, "a*.hkx").Select(p => (path: p, m: Regex.Match(Path.GetFileName(p), @"^a(\d{3})_(\d{6})\.hkx$")))
                             .Where(x => x.m.Success).OrderBy(x => x.path).ToList();
        foreach (var (path, m) in clips)
        {
            int id = 1000000000 + int.Parse(m.Groups[1].Value) * 1000000 + int.Parse(m.Groups[2].Value);
            div.Files.Add(new BinderFile(hkxTemplate.Flags, id, folder + Path.GetFileName(path), File.ReadAllBytes(path)));
        }
        div.Files.Sort((a, b) => a.ID.CompareTo(b.ID));
        Directory.CreateDirectory(outDir);
        string divOut = Path.Combine(outDir, $"{chrId}_div00.anibnd.dcx");
        File.WriteAllBytes(divOut, DCX.Compress(div.Write(), dcxType).ToArray());
        Console.WriteLine($"{divOut}: {clips.Count} animations + {div.Files.Count - clips.Count} support entries ({dcxType})");

        // BLI3 list: keep the template's header and the support-file lines, replace the animation regex with one that
        // matches every a0XX_00YYYY path. The file is Shift-JIS (header comments); the regex line is ASCII apart from
        // the yen-sign path separators, which are 0x5C bytes in Shift-JIS.
        var sjis = CodePagesEncodingProvider.Instance.GetEncoding(932)!;
        string blf = sjis.GetString(File.ReadAllBytes(templateBlf));
        var lines = blf.Split("\r\n").ToList();
        int at = lines.FindIndex(l => l.Trim() == "$1000000000");
        if (at < 0 || !lines[at + 1].Contains("_HKX")) throw new InvalidDataException("template blf has no $1000000000 animation rule");
        string sep = "\\";
        lines[at + 1] = $"\t\"{sep}{sep}INTERROOT[{sep}w{sep}d_]*{sep}{sep}chr{sep}{sep}c{sep}d{{4}}{sep}{sep}hkx{sep}{sep}a({sep}d{{3}})_({sep}d{{6}}){sep}.hkx$\",\t16,\t2,\t1,\t_HKX,\t\"($1)($2)\"";
        var blfBytes = sjis.GetBytes(string.Join("\r\n", lines));
        File.WriteAllBytes(Path.Combine(Path.GetDirectoryName(Path.GetFullPath(hkxDir))!, $"{chrId}_div00.blf"), blfBytes);  // work copy (inside the main anibnd for the game)

        var mdata = File.ReadAllBytes(mainAnibnd);
        var main = BND4.Read(DCX.Decompress(mdata, out DCX.Type mainType).ToArray());
        main.Files.RemoveAll(f => f.ID >= 6300000 && f.ID < 6300100);
        var anyBlfFlags = main.Files.First(f => f.ID == 9999999).Flags;
        main.Files.Add(new BinderFile(anyBlfFlags, 6300000, $"W:\\CL\\data\\Model\\chr\\{chrId}\\blf\\{chrId}_div00.blf", blfBytes));
        main.Files.Sort((a, b) => a.ID.CompareTo(b.ID));
        File.WriteAllBytes(mainAnibnd, DCX.Compress(main.Write(), mainType).ToArray());
        Console.WriteLine($"{mainAnibnd}: blf 6300000 {chrId}_div00.blf ({blfBytes.Length} bytes); entries {string.Join(",", main.Files.Select(f => f.ID))}");
        return 0;
    }
}
