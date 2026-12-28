// flver-skin-check <flver or chrbnd> <skeleton.json> <out.json> [max metres]
// Offline pose check of a converted model: every skinned vertex posed at the animation skeleton's reference pose with
// the model's own bind (skinning = sum w * inverse(node world bind) * skeleton reference world). A consistent model
// barely moves (the reference pose is the rest pose); a broken bind / bone mapping moves vertices by metres, which is
// what Nightreign shows as spikes. Reports per mesh and the worst bones; exits 1 when the worst vertex moves more than
// the limit (default 0.35 m), so builds stop before anything is installed.
using System.Numerics;
using System.Text.Json;
using SoulsFormats;

static class SkinCheck
{
    public static int Run(string model, string skeletonJson, string output, float limit)
    {
        var flver = Program.LoadFlver(model);
        using var doc = JsonDocument.Parse(File.ReadAllText(skeletonJson));
        var bones = doc.RootElement.GetProperty("bones").EnumerateArray().ToList();
        var skeletonWorld = new Dictionary<string, Matrix4x4>();
        var worlds = new Matrix4x4[bones.Count];
        for (int b = 0; b < bones.Count; ++b) {
            float[] V(string key) => bones[b].GetProperty(key).EnumerateArray().Select(x => x.GetSingle()).ToArray();
            var t = V("t"); var r = V("r"); var s = V("s");
            var local = Matrix4x4.CreateScale(s[0], s[1], s[2]) * Matrix4x4.CreateFromQuaternion(new Quaternion(r[0], r[1], r[2], r[3])) *
                        Matrix4x4.CreateTranslation(t[0], t[1], t[2]);
            int p = bones[b].GetProperty("parent").GetInt32();
            worlds[b] = p >= 0 ? local * worlds[p] : local;
            skeletonWorld.TryAdd(bones[b].GetProperty("name").GetString()!, worlds[b]);
        }
        var bind = new Matrix4x4[flver.Nodes.Count];
        var done = new bool[flver.Nodes.Count];
        Matrix4x4 Bind(int i) {
            if (done[i]) return bind[i];
            var local = flver.Nodes[i].ComputeLocalTransform();
            bind[i] = flver.Nodes[i].ParentIndex >= 0 ? local * Bind(flver.Nodes[i].ParentIndex) : local;
            done[i] = true;
            return bind[i];
        }
        // Skinning matrix per node: inverse(bind) * posed world; nodes the skeleton does not animate keep their bind.
        var skin = new Matrix4x4[flver.Nodes.Count];
        for (int i = 0; i < flver.Nodes.Count; ++i) {
            Matrix4x4.Invert(Bind(i), out var inverse);
            skin[i] = skeletonWorld.TryGetValue(flver.Nodes[i].Name, out var posed) ? inverse * posed : Matrix4x4.Identity;
        }
        var meshes = new List<object>();
        var boneWorst = new Dictionary<string, float>();
        float worst = 0;
        for (int m = 0; m < flver.Meshes.Count; ++m) {
            var mesh = flver.Meshes[m];
            var moved = new List<float>();
            foreach (var v in mesh.Vertices) {
                var pos = new Vector3(v.Position.X, v.Position.Y, v.Position.Z);
                Vector3 result = Vector3.Zero; float total = 0; int main = -1; float mainWeight = -1;
                for (int k = 0; k < 4; ++k) {
                    float w = v.BoneWeights[k];
                    if (k == 0 && w == 0) w = 1;  // rigid (unweighted) vertex: bound to its first index
                    if (w <= 0) continue;
                    int local = v.BoneIndices[k];
                    int node = mesh.BoneIndices.Count > 0 && local < mesh.BoneIndices.Count ? mesh.BoneIndices[local] : local;
                    if (node < 0 || node >= flver.Nodes.Count) continue;
                    result += Vector3.Transform(pos, skin[node]) * w; total += w;
                    if (w > mainWeight) { mainWeight = w; main = node; }
                }
                if (total <= 0) continue;
                float d = (result / total - pos).Length();
                moved.Add(d);
                if (main >= 0) {
                    var name = flver.Nodes[main].Name;
                    boneWorst[name] = Math.Max(boneWorst.GetValueOrDefault(name), d);
                }
            }
            moved.Sort();
            float max = moved.Count > 0 ? moved[^1] : 0, median = moved.Count > 0 ? moved[moved.Count / 2] : 0;
            worst = Math.Max(worst, max);
            meshes.Add(new { mesh = m, material = flver.Materials[mesh.MaterialIndex].Name, vertices = moved.Count, median_m = median, max_m = max });
        }
        var bad = boneWorst.Where(kv => kv.Value > limit).OrderByDescending(kv => kv.Value).Take(20).ToDictionary(kv => kv.Key, kv => kv.Value);
        File.WriteAllText(output, JsonSerializer.Serialize(new { limit_m = limit, worst_m = worst, meshes, bones_over_limit = bad },
            new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"skin check: worst vertex moves {worst:0.###} m at the reference pose (limit {limit} m); " +
                          $"{bad.Count} bone(s) over the limit{(bad.Count > 0 ? ": " + string.Join(", ", bad.Keys.Take(6)) : "")}");
        return worst > limit ? 1 : 0;
    }
}
