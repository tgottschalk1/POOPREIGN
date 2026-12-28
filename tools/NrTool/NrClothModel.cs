using System.Text.Json;
using SoulsFormats;

static class NrClothModel
{
    public static int Run(string currentPath, string sourcePath, string output, string report)
    {
        var model = FLVER2.Read(currentPath);
        var source = FLVER2.Read(sourcePath);
        if (model.Meshes.Count != source.Meshes.Count) throw new InvalidDataException("Cloth mesh order differs");
        int Layout(FLVER.LayoutSemantic semantic, int index) => model.BufferLayouts.FindIndex(l =>
            l.Count == 1 && l[0].Semantic == semantic && l[0].Index == index);
        int bitangent = Layout(FLVER.LayoutSemantic.Bitangent, 0), secondary = Layout(FLVER.LayoutSemantic.Position, 1);
        if (bitangent < 0 || secondary < 0) throw new InvalidDataException("Native cloth stream layouts absent");
        var changes = new List<object>();
        for (int i = 0; i < model.Meshes.Count; i++)
        {
            var original = source.Meshes[i];
            if (!source.Materials[original.MaterialIndex].MTD.Contains("Cloth", StringComparison.OrdinalIgnoreCase)) continue;
            var mesh = model.Meshes[i];
            if (mesh.Vertices.Count != original.Vertices.Count) throw new InvalidDataException("Cloth vertex order differs");
            var material = model.Materials[mesh.MaterialIndex];
            if (material.MTD is not ("C[AMSN].mtd" or "C[AMSN]_e.mtd")) throw new InvalidDataException("Unexpected cloth material adaptation");
            material.MTD = material.MTD.Replace(".mtd", "_Cloth.mtd");
            // Same stream order as native c3010 hair cloth. Position1 is the
            // undeformed fallback; SoulsFormats writes the authored bind position.
            mesh.VertexBuffers.Insert(3, new FLVER2.VertexBuffer(bitangent));
            mesh.VertexBuffers.Add(new FLVER2.VertexBuffer(secondary));
            for (int v = 0; v < mesh.Vertices.Count; v++) mesh.Vertices[v].Bitangent = original.Vertices[v].Bitangent;
            changes.Add(new { mesh = i, shader = material.MTD, vertices = mesh.Vertices.Count });
        }
        var bytes = model.Write();
        var check = FLVER2.Read(bytes);
        if (check.Meshes.Count != model.Meshes.Count || check.Nodes.Count != model.Nodes.Count || check.Dummies.Count != model.Dummies.Count)
            throw new InvalidDataException("Cloth model readback structure differs");
        for (int i = 0; i < model.Meshes.Count; i++)
            if (check.Meshes[i].Vertices.Count != model.Meshes[i].Vertices.Count ||
                !check.Meshes[i].Vertices.Select(v => v.Position).SequenceEqual(model.Meshes[i].Vertices.Select(v => v.Position)))
                throw new InvalidDataException("Cloth model readback geometry differs");
        File.WriteAllBytes(output, bytes);
        File.WriteAllText(report, JsonSerializer.Serialize(new { status = "STAGED_PENDING_GAMEPLAY", changes }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Adapted native cloth shaders/streams on {changes.Count} original meshes");
        return 0;
    }
}
