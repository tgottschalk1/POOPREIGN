// Replace MHW projectile events only. Preserve every other live event, including balloon masks and death mist.
using System.Text.Json;
using SoulsFormats;

try {
if (args.Length != 4) throw new ArgumentException("input.anibnd events.json output.anibnd report.json");
if (Path.GetFullPath(args[0]) == Path.GetFullPath(args[2])) throw new InvalidDataException("Use a separate staged output");
var binder = BND4.Read(DCX.Decompress(File.ReadAllBytes(args[0]), out DCX.Type compression).ToArray());
var file = binder.Files.Single(f => f.ID == 5000000);
var tae = TAE.Read(file.Bytes);
string Event(TAE.Event e) {
    var bytes = e.GetParameterBytes(false);
    // SoulsFormats pads parameterless Blend (16) events to eight zero bytes on write.
    // Both encodings mean the same native blend; every event with actual parameters is compared exactly.
    var payload = e.Type == 16 && bytes.All(b => b == 0) ? "" : Convert.ToHexString(bytes);
    return $"{e.Type}:{e.StartTime:R}:{e.EndTime:R}:{e.Unk04}:{e.Group?.GroupType}:{payload}";
}
string[] NonBullets(TAE t) => t.Animations.SelectMany(a => a.Events.Where(e => e.Type != 2).Select(e => $"{a.ID}:{Event(e)}"))
    .OrderBy(s => s, StringComparer.Ordinal).ToArray();
var before = NonBullets(tae);
var sample = tae.Animations.SelectMany(a => a.Events).FirstOrDefault(e => e.Type == 2);
using var config = JsonDocument.Parse(File.ReadAllText(args[1]));
int shots = 0;
foreach (var anim in tae.Animations) {
    anim.Events.RemoveAll(e => e.Type == 2);
    if (!config.RootElement.GetProperty("animations").TryGetProperty(anim.ID.ToString(), out var j)) continue;
    foreach (var ev in j.GetProperty("events").EnumerateArray().Where(e => e.GetProperty("type").GetInt32() == 2)) {
        if (sample == null) throw new InvalidDataException("No existing native bullet event template");
        var bytes = sample.GetParameterBytes(false).ToArray();
        foreach (var value in ev.GetProperty("set").EnumerateArray())
            BitConverter.GetBytes(value.GetProperty("i32").GetInt32()).CopyTo(bytes, value.GetProperty("offset").GetInt32());
        var group = anim.EventGroups.FirstOrDefault(g => g.GroupType == sample.Group?.GroupType);
        if (group == null) { group = new TAE.EventGroup(sample.Group?.GroupType ?? 2); anim.EventGroups.Add(group); }
        var added = new TAE.Event(ev.GetProperty("start").GetSingle(), ev.GetProperty("end").GetSingle(), 2, sample.Unk04, bytes, false);
        added.Group = group;
        anim.Events.Add(added); ++shots;
    }
}
var data = tae.Write();
var check = TAE.Read(data);
if (!before.SequenceEqual(NonBullets(check))) {
    var after = NonBullets(check);
    File.WriteAllText(args[3] + ".diff.json", JsonSerializer.Serialize(new {
        missing = before.Except(after), added = after.Except(before) }));
    throw new InvalidDataException("A non-projectile event changed; see preservation diff");
}
if (check.Animations.Sum(a => a.Events.Count(e => e.Type == 2)) != shots) throw new InvalidDataException("Projectile count changed on readback");
file.Bytes = data;
var output = DCX.Compress(binder.Write(), compression).ToArray();
var reread = BND4.Read(DCX.Decompress(output).ToArray());
if (reread.Files.Count != binder.Files.Count || !binder.Files.Zip(reread.Files).All(p =>
    p.First.ID == p.Second.ID && p.First.Name == p.Second.Name && p.First.Flags == p.Second.Flags && p.First.Bytes.Span.SequenceEqual(p.Second.Bytes.Span)))
    throw new InvalidDataException("Animation binder readback differs");
File.WriteAllBytes(args[2], output);
File.WriteAllText(args[3], JsonSerializer.Serialize(new { shots, preserved_non_projectile_events = before.Length,
    masks = check.Animations.Sum(a => a.Events.Count(e => e.Type == 233)),
    opacity_events = check.Animations.Sum(a => a.Events.Count(e => e.Type == 193)),
    live_source_sha256 = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(File.ReadAllBytes(args[0]))) },
    new JsonSerializerOptions { WriteIndented = true }));
Console.WriteLine($"{shots} projectile events; all {before.Length} other events preserved");
return 0;
} catch (Exception error) {
    Console.Error.WriteLine(error);
    return 1;
}
