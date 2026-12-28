using SoulsFormats;

// regulation-replace-params <base regulation> <folder of NAME.param> <output>: raw table replacement for the the base build
// addon (tools/streams/regulation.py builds the tables). Every table that is not in the folder keeps its bytes.
static class NrRegulationMerge
{
    public static int Run(string input, string folder, string output)
    {
        var binder = SFUtil.DecryptNightreignRegulation(input);
        int replaced = 0;
        foreach (var path in Directory.GetFiles(folder, "*.param").Order())
        {
            var name = Path.GetFileName(path);
            var file = binder.Files.Single(f => Path.GetFileName(f.Name.Replace('\\', '/')).Equals(name, StringComparison.OrdinalIgnoreCase));
            file.Bytes = File.ReadAllBytes(path);
            ++replaced;
        }
        SFUtil.EncryptNightreignRegulation(output, binder, DCX.Type.DCX_KRAK);
        Console.WriteLine($"regulation: {replaced} of {binder.Files.Count} tables replaced -> {output}");
        return 0;
    }
}
