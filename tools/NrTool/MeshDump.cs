// flver-mesh-dump <flver or chrbnd> <out.json>: what tools/ds3/render_pose.py needs to pose and draw a model offline:
// vertex positions, triangles (all meshes, LOD 0 face set), global bone indices / weights (palettes resolved, rigid
// vertices bound to their first index), node names and each node's world bind matrix (row-vector System.Numerics).
using System.Numerics;
using System.Text.Json;
using SoulsFormats;

static class MeshDump
{
    public static int Run(string model, string output)
    {
        var flver = Program.LoadFlver(model);
        var world = new Matrix4x4[flver.Nodes.Count];
        var done = new bool[flver.Nodes.Count];
        Matrix4x4 W(int i) {
            if (done[i]) return world[i];
            var local = flver.Nodes[i].ComputeLocalTransform();
            world[i] = flver.Nodes[i].ParentIndex >= 0 ? local * W(flver.Nodes[i].ParentIndex) : local;
            done[i] = true;
            return world[i];
        }
        var positions = new List<float[]>(); var bones = new List<int[]>(); var weights = new List<float[]>(); var faces = new List<int[]>();
        var faceMesh = new List<int>(); var materials = flver.Meshes.Select(m => flver.Materials[m.MaterialIndex].Name).ToList();
        int meshIndex = -1;
        foreach (var mesh in flver.Meshes) {
            ++meshIndex;
            int start = positions.Count;
            foreach (var v in mesh.Vertices) {
                positions.Add(new[] { v.Position.X, v.Position.Y, v.Position.Z });
                var b = new int[4]; var w = new float[4];
                for (int k = 0; k < 4; ++k) {
                    int local = v.BoneIndices[k];
                    int node = mesh.BoneIndices.Count > 0 && local < mesh.BoneIndices.Count ? mesh.BoneIndices[local] : local;
                    b[k] = Math.Clamp(node, 0, flver.Nodes.Count - 1);
                    w[k] = v.BoneWeights[k];
                }
                if (w.Sum() <= 0) w[0] = 1;
                float total = w.Sum();
                for (int k = 0; k < 4; ++k) w[k] /= total;
                bones.Add(b); weights.Add(w);
            }
            var set = mesh.FaceSets.FirstOrDefault();
            if (set == null) continue;
            var tri = set.Triangulate(mesh.Vertices.Count < ushort.MaxValue);
            for (int i = 0; i + 2 < tri.Count; i += 3)
            { faces.Add(new[] { start + tri[i], start + tri[i + 1], start + tri[i + 2] }); faceMesh.Add(meshIndex); }
        }
        var bind = Enumerable.Range(0, flver.Nodes.Count).Select(i => { var m = W(i); return new[] {
            m.M11, m.M12, m.M13, m.M14, m.M21, m.M22, m.M23, m.M24, m.M31, m.M32, m.M33, m.M34, m.M41, m.M42, m.M43, m.M44 }; }).ToList();
        File.WriteAllText(output, JsonSerializer.Serialize(new { nodes = flver.Nodes.Select(n => n.Name).ToList(), bind, positions, bones, weights, faces, face_mesh = faceMesh, materials,
            dummies = flver.Dummies.Select(d => new { id = (int)d.ReferenceID, parent = (int)d.ParentBoneIndex, attach = (int)d.AttachBoneIndex,
                                                      position = new[] { d.Position.X, d.Position.Y, d.Position.Z },
                                                      forward = new[] { d.Forward.X, d.Forward.Y, d.Forward.Z },
                                                      upward = new[] { d.Upward.X, d.Upward.Y, d.Upward.Z } }).ToList() }));
        Console.WriteLine($"{positions.Count} vertices, {faces.Count} triangles, {flver.Nodes.Count} nodes");
        return 0;
    }
}
