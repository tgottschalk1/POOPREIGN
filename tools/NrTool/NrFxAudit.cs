using System.Text.Json;
using SoulsFormats;

// Read-only semantic compatibility check; matching revision alone does not certify runtime effects.
static class NrFxAudit
{
    public static int Run(string input, string output)
    {
        var fx = FXR3.Read(File.ReadAllBytes(input));
        var options = new JsonSerializerOptions { IncludeFields = true };
        string before = JsonSerializer.Serialize(fx, options);
        var written = fx.Write();
        var check = FXR3.Read(written);
        if (JsonSerializer.Serialize(check, options) != before)
            throw new InvalidDataException("FXR semantic roundtrip changed source data");
        Directory.CreateDirectory(Path.GetDirectoryName(output)!);
        File.WriteAllText(output, JsonSerializer.Serialize(new {
            source = input, version = fx.Version.ToString(), id = fx.Id,
            references = fx.ReferenceList.Order().ToArray(), external_values = fx.ExternalValueList.Order().ToArray(),
            semantic_roundtrip = true, definition = fx,
            limitations = "Parser/readback only; action semantics, dependencies, shaders and runtime attachment require separate checks."
        }, new JsonSerializerOptions { WriteIndented = true, IncludeFields = true }));
        Console.WriteLine($"FXR {fx.Id}: {fx.Version}, semantic readback passed");
        return 0;
    }
}
