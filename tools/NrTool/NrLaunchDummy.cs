// Append a private projectile release point without changing the source muzzle,
// skin, skeleton, materials, other dummies, or other binder resources.
using System.Numerics;
using System.Text.Json;
using SoulsFormats;

static class NrLaunchDummy
{
    public static int Run(string input, string config, string output)
    {
        if (Path.GetFullPath(input) == Path.GetFullPath(output))
            throw new InvalidDataException("Use a separate staged output");
        var binder = BND4.Read(DCX.Decompress(File.ReadAllBytes(input), out DCX.Type compression).ToArray());
        var file = binder.Files.Single(f => f.Name.EndsWith(".flver", StringComparison.OrdinalIgnoreCase));
        var model = FLVER2.Read(file.Bytes.ToArray());
        byte[] before = model.Write();
        using var doc = JsonDocument.Parse(File.ReadAllText(config));
        var j = doc.RootElement;
        short id = j.GetProperty("id").GetInt16();
        if (model.Dummies.Any(d => d.ReferenceID == id)) throw new InvalidDataException($"Dummy {id} already exists");
        var original = model.Dummies.Single(d => d.ReferenceID == j.GetProperty("source_dummy").GetInt16());
        var point = new FLVER.Dummy();
        foreach (var p in typeof(FLVER.Dummy).GetProperties().Where(p => p.CanRead && p.CanWrite))
            p.SetValue(point, p.GetValue(original));
        foreach (var f in typeof(FLVER.Dummy).GetFields().Where(f => !f.IsInitOnly))
            f.SetValue(point, f.GetValue(original));
        Vector3 V(string key) {
            var a = j.GetProperty(key).EnumerateArray().Select(v => v.GetSingle()).ToArray();
            if (a.Length != 3 || a.Any(v => !float.IsFinite(v))) throw new InvalidDataException(key);
            return new Vector3(a[0], a[1], a[2]);
        }
        point.ReferenceID = id;
        point.ParentBoneIndex = j.GetProperty("parent").GetInt16();
        point.AttachBoneIndex = j.GetProperty("attach").GetInt16();
        if (point.ParentBoneIndex < 0 || point.ParentBoneIndex >= model.Nodes.Count ||
            point.AttachBoneIndex < 0 || point.AttachBoneIndex >= model.Nodes.Count)
            throw new InvalidDataException("Invalid launch bone");
        point.Position = V("position"); point.Forward = V("forward"); point.Upward = V("upward");
        if (MathF.Abs(point.Forward.Length() - 1) > .001f || MathF.Abs(point.Upward.Length() - 1) > .001f ||
            MathF.Abs(Vector3.Dot(point.Forward, point.Upward)) > .001f)
            throw new InvalidDataException("Launch basis must be orthonormal");
        point.FollowAttachBone = true; point.UseUpwardVector = true;
        model.Dummies.Add(point);
        var bytes = model.Write();
        var check = FLVER2.Read(bytes);
        var added = check.Dummies.Single(d => d.ReferenceID == id);
        if (Vector3.Distance(added.Position, point.Position) > 1e-6f || added.Forward != point.Forward ||
            added.Upward != point.Upward || added.AttachBoneIndex != point.AttachBoneIndex ||
            added.ParentBoneIndex != point.ParentBoneIndex || !added.FollowAttachBone || !added.UseUpwardVector)
            throw new InvalidDataException("Launch dummy did not round trip");
        check.Dummies.Remove(added);
        if (!before.AsSpan().SequenceEqual(check.Write()))
            throw new InvalidDataException("Existing model content changed");
        file.Bytes = bytes;
        var result = DCX.Compress(binder.Write(), compression).ToArray();
        var reread = BND4.Read(DCX.Decompress(result).ToArray());
        if (reread.Files.Count != binder.Files.Count || !binder.Files.Zip(reread.Files).All(pair =>
            pair.First.ID == pair.Second.ID && pair.First.Name == pair.Second.Name &&
            pair.First.Flags == pair.Second.Flags && pair.First.Bytes.Span.SequenceEqual(pair.Second.Bytes.Span)))
            throw new InvalidDataException("Binder resources did not round trip");
        File.WriteAllBytes(output, result);
        Console.WriteLine($"Appended launch dummy {id}; existing model and binder resources preserved");
        return 0;
    }
}
