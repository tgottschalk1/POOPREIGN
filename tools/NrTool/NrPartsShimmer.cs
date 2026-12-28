using SoulsFormats;

/// parts-shimmer <in.partsbnd.dcx> <out.partsbnd.dcx>
/// A weapon converted with a glow texture (C[AMSN]_Glow[Int]) gets the native weapon material whose glow moves: two layers of a mask
/// scroll over it (WP_A_6000's, shader C[AMSN]_Glow[MaskScroll]). Colour, metal, normal and glow stay the part's own textures; the mask is the material's.
internal static class NrPartsShimmer
{
    const string Material = "P[WP_A_6000]_body.matxml", Prefix = "C_AMSN__Glow_MaskScroll__snp_Texture2D_";
    static readonly (string Slot, string? From)[] Slots = [("3_Mask1Map", null), ("2_AlbedoMap_0", "AlbedoMap"), ("0_MetallicMap_0", "MetallicMap"), ("7_NormalMap_4", "NormalMap"), ("1_EmissiveMap", "EmissiveMap")];

    public static int Run(string input, string output)
    {
        var bnd = BND4.Read(DCX.Decompress(File.ReadAllBytes(input), out DCX.Type type).ToArray());
        var file = bnd.Files.First(f => f.ID == 200); var fl = FLVER2.Read(file.Bytes.ToArray()); int done = 0;
        foreach (var m in fl.Materials)
        {
            string Path(string kind) => m.Textures.First(t => t.ParamName.Contains(kind)).Path;
            if (!m.Textures.Any(t => t.ParamName.Contains("EmissiveMap") && t.Path != "")) continue;
            var now = Slots.Select(s => new FLVER2.Texture { ParamName = Prefix + s.Slot, Path = s.From == null ? "" : Path(s.From) }).ToList();
            m.Textures.Clear(); m.Textures.AddRange(now); m.MTD = Material; done++;
        }
        if (done == 0) throw new InvalidDataException("no material with a glow texture");
        file.Bytes = fl.Write(); File.WriteAllBytes(output, DCX.Compress(bnd.Write(), type).ToArray());
        Console.WriteLine($"parts-shimmer: {done} material(s) -> {output}");
        return 0;
    }
}
