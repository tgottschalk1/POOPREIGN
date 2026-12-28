using System.Numerics;
using System.Text.Json;
using SoulsFormats;

// Nightreign's death mist for imported characters (owner 2026-11-20: "every enemy ... the nightreign mist when
// something dies to hide the despawn of their model"). Vanilla death clips (Troll c4600 a000_010000) carry it as TAE
// events: Spawn One Shot FFX 203 (common effect, resident) on dummy 960 - eighteen dummies spread over the body's bones -
// then Set Opacity Keyframe (193) 1 -> 0 and a held 0. Imports had neither the events nor any 960 dummy, so their bodies
// froze in the last death pose until unloaded.
static class NrDeathMist
{
    // tae-death-mist <anibnd> <template anibnd> <config.json> <report.json>
    // config: {"entries": {"<anim id>": {"mist": s, "fade": [start, end]}}}; an entry that already fades to 0 is skipped.
    public static int Tae(string anibnd, string template, string config, string report)
    {
        var src = TaeDump.Load(template).Animations.Single(a => a.ID == 10000);
        var mistSample = src.Events.First(e => e.Type == 96);
        var fadeSample = src.Events.First(e => e.Type == 193);
        using var doc = JsonDocument.Parse(File.ReadAllText(config));
        var binder = BND4.Read(DCX.Decompress(File.ReadAllBytes(anibnd), out DCX.Type compression).ToArray());
        var taeFile = binder.Files.Single(f => f.ID == 5000000);
        var tae = TAE.Read(taeFile.Bytes);
        var done = new List<int>();
        var skipped = new List<int>();
        var fixedEnds = new List<int>();
        foreach (var item in doc.RootElement.GetProperty("entries").EnumerateObject()) {
            int id = int.Parse(item.Name);
            var anim = tae.Animations.SingleOrDefault(a => a.ID == id);
            if (anim == null) { skipped.Add(id); continue; }
            float mist = item.Value.GetProperty("mist").GetSingle();
            var fade = item.Value.GetProperty("fade");
            float f0 = fade[0].GetSingle(), f1 = fade[1].GetSingle();
            // The mist event must END inside the clip: the TAE timeline stops at the clip's end, and an event whose end
            // is never reached never terminates its effect (owner 2026-11-30: "the dust ... persists forever"; the
            // first version ended it 5.1 s after its start, past short death clips). Vanilla ends it at the clip end.
            var ours = mistSample.GetParameterBytes(false);
            int clamped = 0;
            foreach (var e in anim.Events.Where(e => e.Type == 96 && BitConverter.ToInt32(e.GetParameterBytes(false), 0) == 203 && e.EndTime > f1)) {
                e.EndTime = f1; clamped++;
            }
            // a clip too short for a mist: without room for its end it would never stop, so it goes
            clamped += anim.Events.RemoveAll(e => e.Type == 96 && e.EndTime <= e.StartTime + 0.03f && BitConverter.ToInt32(e.GetParameterBytes(false), 0) == 203);
            if (clamped > 0) fixedEnds.Add(id);
            bool fades = anim.Events.Any(e => e.Type == 193 && BitConverter.ToSingle(e.GetParameterBytes(false), 4) == 0f);
            if (fades) { skipped.Add(id); continue; }
            if (f1 > mist + 0.03f) Add(anim, mistSample, mist, Math.Min(mist + 5.1f, f1), ours);
            Add(anim, fadeSample, f0, f1, Opacity(fadeSample, 1, 0));
            Add(anim, fadeSample, f1, 100f, Opacity(fadeSample, 0, 0));
            done.Add(id);
        }
        var output = tae.Write();
        if (done.Count == 0 && fixedEnds.Count == 0) { File.WriteAllText(report, JsonSerializer.Serialize(new { patched = done, skipped, fixed_ends = fixedEnds })); return 0; }
        if (TAE.Read(output).Animations.Sum(a => a.Events.Count(e => e.Type == 193)) < done.Count * 2)
            throw new InvalidDataException("death mist readback failed");
        taeFile.Bytes = output;
        File.WriteAllBytes(anibnd, DCX.Compress(binder.Write(), compression).ToArray());
        File.WriteAllText(report, JsonSerializer.Serialize(new { patched = done, skipped, fixed_ends = fixedEnds }));
        return 0;
    }

    static byte[] Opacity(TAE.Event sample, float from, float to)
    {
        var b = sample.GetParameterBytes(false).ToArray();
        BitConverter.GetBytes(from).CopyTo(b, 0);
        BitConverter.GetBytes(to).CopyTo(b, 4);
        return b;
    }

    static void Add(TAE.Animation anim, TAE.Event sample, float start, float end, byte[] param)
    {
        var group = new TAE.EventGroup(sample.Group?.GroupType ?? sample.Type);
        anim.Events.Add(new TAE.Event(start, end, sample.Type, sample.Unk04, param, false) { Group = group });
        anim.EventGroups.Add(group);
    }

    // flver-death-dummies <chrbnd> <count> <report.json>: dummy 960 (the death mist emitter) on up to <count> bones
    // spread over the skinned body - the bones that carry the most vertex weight, at least a tenth of the body size
    // apart - at each bone's origin, following it. Skipped when the model already has 960.
    public static int Dummies(string chrbnd, int count, string report)
    {
        var binder = BND4.Read(DCX.Decompress(File.ReadAllBytes(chrbnd), out DCX.Type compression).ToArray());
        // the body: the flver with the most vertices (some binders carry an empty or accessory flver first)
        var file = binder.Files.Where(f => f.Name.EndsWith(".flver", StringComparison.OrdinalIgnoreCase))
            .OrderByDescending(f => FLVER2.Read(f.Bytes).Meshes.Sum(m => m.Vertices.Count)).First();
        var flver = FLVER2.Read(file.Bytes);
        if (flver.Meshes.Sum(m => m.Vertices.Count) == 0) {
            File.WriteAllText(report, JsonSerializer.Serialize(new { added = 0, reason = "no vertices" }));
            return 0;
        }
        if (flver.Dummies.Any(d => d.ReferenceID == 960)) {
            File.WriteAllText(report, JsonSerializer.Serialize(new { added = 0, reason = "has 960" }));
            return 0;
        }
        // world-space bind position of every node
        var world = new Matrix4x4?[flver.Nodes.Count];
        Matrix4x4 World(int i, int depth = 0) {
            if (world[i] is { } m) return m;
            var n = flver.Nodes[i];
            var local = Matrix4x4.CreateScale(n.Scale) * Matrix4x4.CreateRotationX(n.Rotation.X) * Matrix4x4.CreateRotationZ(n.Rotation.Z) *
                        Matrix4x4.CreateRotationY(n.Rotation.Y) * Matrix4x4.CreateTranslation(n.Translation);
            var w = n.ParentIndex >= 0 && n.ParentIndex < flver.Nodes.Count && depth < 256 ? local * World(n.ParentIndex, depth + 1) : local;
            world[i] = w;
            return w;
        }
        // vertex weight per node (bone indices are palette indices into mesh.BoneIndices when present)
        var weight = new double[flver.Nodes.Count];
        Vector3 lo = new(float.MaxValue), hi = new(float.MinValue);
        foreach (var mesh in flver.Meshes)
            foreach (var v in mesh.Vertices) {
                lo = Vector3.Min(lo, v.Position); hi = Vector3.Max(hi, v.Position);
                for (int k = 0; k < 4; k++) {
                    float w = v.BoneWeights[k];
                    if (w <= 0) continue;
                    int bi = v.BoneIndices[k];
                    int node = mesh.BoneIndices != null && mesh.BoneIndices.Count > 0 && bi < mesh.BoneIndices.Count ? mesh.BoneIndices[bi] : bi;
                    if (node >= 0 && node < weight.Length) weight[node] += w;
                }
            }
        float size = Vector3.Distance(lo, hi);
        var chosen = new List<int>();
        foreach (int i in Enumerable.Range(0, weight.Length).Where(i => weight[i] > 0).OrderByDescending(i => weight[i])) {
            var p = World(i).Translation;
            if (chosen.Any(c => Vector3.Distance(World(c).Translation, p) < size * 0.1f)) continue;
            chosen.Add(i);
            if (chosen.Count >= count) break;
        }
        foreach (int i in chosen)
            flver.Dummies.Add(new FLVER.Dummy {
                // the import convention (UnityModel): parent 0, model-space bind position, following the attach bone
                ReferenceID = 960, ParentBoneIndex = 0, AttachBoneIndex = (short)i, FollowAttachBone = true, UseUpwardVector = true,
                Position = World(i).Translation, Forward = new Vector3(0, 0, -1), Upward = new Vector3(0, 1, 0),
            });
        file.Bytes = flver.Write();
        File.WriteAllBytes(chrbnd, DCX.Compress(binder.Write(), compression).ToArray());
        File.WriteAllText(report, JsonSerializer.Serialize(new { added = chosen.Count, size }));
        return 0;
    }
}
