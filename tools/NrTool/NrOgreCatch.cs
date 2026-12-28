using SoulsFormats;

// Stage a separate binder. The leap's ordinary hit knocks the target out of
// the catch immediately before judge 581. Use one continuous catch instead.
static class NrOgreCatch
{
    public static int Run(string input, string output)
    {
        if (File.Exists(output)) throw new IOException("Choose a new staging path");
        var binder = BND4.Read(DCX.Decompress(File.ReadAllBytes(input), out DCX.Type compression).ToArray());
        var file = binder.Files.Single(f => f.ID == 5000000);
        var tae = TAE.Read(file.Bytes.ToArray());
        var leap = tae.Animations.Single(a => a.ID == 100003013);
        var attacks = leap.Events.Where(e => e.Type == 1).OrderBy(e => e.StartTime).ToArray();
        bool HasJudge(TAE.Event e, int id) {
            var bytes = e.GetParameterBytes(false);
            return bytes.Length >= 8 && (BitConverter.ToInt32(bytes, 4) == id ||
                (bytes.Length >= 12 && BitConverter.ToInt32(bytes, 8) == id));
        }
        if (attacks.Length != 2 || !HasJudge(attacks[0],912) || !HasJudge(attacks[1],581) ||
            Math.Abs(attacks[0].StartTime - .9f) > .002f ||
            Math.Abs(attacks[0].EndTime - attacks[1].StartTime) > .002f ||
            Math.Abs(attacks[1].EndTime - 1.367f) > .002f)
            throw new InvalidDataException("Ogre leap layout differs: " +
                string.Join(", ", attacks.Select(e => Convert.ToHexString(e.GetParameterBytes(false)))));
        var bump = attacks[0];
        leap.Events.Remove(bump);
        if (bump.Group != null && !leap.Events.Any(e => e.Group == bump.Group)) leap.EventGroups.Remove(bump.Group);
        attacks[1].StartTime = bump.StartTime;
        string[] Events(TAE t) => t.Animations.SelectMany(a => a.Events.Select(e =>
            $"{a.ID}/{e.Type}/{e.StartTime:R}/{e.EndTime:R}/{Convert.ToHexString(e.GetParameterBytes(false))}")).Order().ToArray();
        var expected = Events(tae);
        file.Bytes = tae.Write();
        var bytes = DCX.Compress(binder.Write(), compression).ToArray();
        var after = BND4.Read(DCX.Decompress(bytes).ToArray());
        var actual = Events(TAE.Read(after.Files.Single(f => f.ID == 5000000).Bytes.ToArray()));
        // Removing one event can change alignment padding on the blend record.
        const string blend = "100003013/16/0/0.4/0000000000000000";
        actual = actual.Select(x => x == blend + "0000000000000000" ? blend : x).Order().ToArray();
        if (!expected.SequenceEqual(actual))
            throw new InvalidDataException("Ogre event readback mismatch " + string.Join(" ",expected.Except(actual).Take(2))+" / "+string.Join(" ",actual.Except(expected).Take(2)));
        File.WriteAllBytes(output, bytes);
        Console.WriteLine($"Verified {expected.Length} events. Leap catch 0.900-1.367s.");
        return 0;
    }
}
