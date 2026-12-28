// Shared by every FromSoftware-source model converter whose FLVER node order differs from its animation skeleton
// (Sekiro, Bloodborne): animation bones first in their original HKX order, the skeleton's hierarchy for bind poses,
// the optional bone budget, and the native 16-bit bone-index stream for rigs over 256 nodes.
using System.Text.Json;
using SoulsFormats;

static class ModelRig
{
    public record Result(List<string> Synthetic, int Folded, bool Wide, int AnimationBones);

    public static Result Apply(FLVER2 converted, string skeletonJson, string? reassignPath)
    {
        using var skeleton = JsonDocument.Parse(File.ReadAllText(skeletonJson));
        var bones = skeleton.RootElement.GetProperty("bones").EnumerateArray().ToList();
        var boneNames = bones.Select(b => b.GetProperty("name").GetString()!).ToList();
        // Some skeletons carry animation-only bones the FLVER lacks (Blazing Bull 'TwistRoot'). No vertex is skinned
        // to them, so append unskinned nodes at the skeleton's local translation, linked under their skeleton parent.
        var synthetic = new List<string>();
        foreach (var (bone, b) in boneNames.Select((n, i) => (n, i)))
        {
            if (converted.Nodes.Any(n => n.Name == bone)) continue;
            var t = bones[b].GetProperty("t").EnumerateArray().Select(x => x.GetSingle()).ToArray();
            var node = new FLVER.Node { Name = bone, Translation = new System.Numerics.Vector3(t[0], t[1], t[2]),
                Scale = System.Numerics.Vector3.One, ParentIndex = -1, FirstChildIndex = -1, NextSiblingIndex = -1, PreviousSiblingIndex = -1 };
            int parentBone = bones[b].GetProperty("parent").GetInt32();
            int index = converted.Nodes.Count;
            converted.Nodes.Add(node);
            if (parentBone >= 0) {
                int parent = converted.Nodes.FindIndex(n => n.Name == boneNames[parentBone]);
                if (parent < 0) throw new InvalidDataException($"Synthetic bone {bone}: parent {boneNames[parentBone]} missing");
                node.ParentIndex = (short)parent;
                var p = converted.Nodes[parent];
                node.NextSiblingIndex = p.FirstChildIndex;
                if (p.FirstChildIndex >= 0) converted.Nodes[p.FirstChildIndex].PreviousSiblingIndex = (short)index;
                p.FirstChildIndex = (short)index;
            }
            synthetic.Add(bone);
        }
        // Bone budget (sekiro_extract.apply_bone_budget): fold least-influential skinned leaves into kept ancestors.
        int folded = 0;
        if (!string.IsNullOrEmpty(reassignPath) && File.Exists(reassignPath)) {
            var reassign = JsonSerializer.Deserialize<Dictionary<string, string>>(File.ReadAllText(reassignPath))!;
            var target = reassign.ToDictionary(kv => converted.Nodes.FindIndex(n => n.Name == kv.Key), kv => converted.Nodes.FindIndex(n => n.Name == kv.Value));
            if (target.Any(kv => kv.Key < 0 || kv.Value < 0)) throw new InvalidDataException("Bone budget names missing from the model");
            foreach (var mesh in converted.Meshes)
                foreach (var v in mesh.Vertices) {
                    for (int k = 0; k < 4; ++k)
                        if (target.TryGetValue(v.BoneIndices[k], out int to)) { v.BoneIndices[k] = to; ++folded; }
                    for (int k = 1; k < 4; ++k)  // merge duplicate influences created by folding
                        for (int m = 0; m < k; ++m)
                            if (v.BoneIndices[k] == v.BoneIndices[m] && v.BoneWeights[k] != 0) {
                                v.BoneWeights[m] += v.BoneWeights[k]; v.BoneWeights[k] = 0; v.BoneIndices[k] = 0; break;
                            }
                }
        }
        var originalNodes = converted.Nodes.ToList();
        var order = new List<int>();
        foreach (var (name, b) in boneNames.Select((n, i) => (n, i))) {
            var candidates = originalNodes.Select((n, i) => (n, i)).Where(x => x.n.Name == name && !order.Contains(x.i)).ToList();
            // Duplicate node names (DS3 Gundyr has two 'L_Hand_Target'): the node under the skeleton's parent bone, then
            // the one with the skeleton's local translation. Still ambiguous -> refuse.
            if (candidates.Count > 1) {
                int parentBone = bones[b].GetProperty("parent").GetInt32();
                string? parentName = parentBone >= 0 ? boneNames[parentBone] : null;
                var byParent = candidates.Where(x => (x.n.ParentIndex >= 0 ? originalNodes[x.n.ParentIndex].Name : null) == parentName).ToList();
                if (byParent.Count >= 1) candidates = byParent;
                if (candidates.Count > 1) {
                    // Unskinned helper duplicates (IK targets): the node nearest the skeleton's bind translation is
                    // animated; the other stays as an extra, unanimated node. Logged, never silent.
                    var t = bones[b].GetProperty("t").EnumerateArray().Select(x => x.GetSingle()).ToArray();
                    float Distance((FLVER.Node n, int i) x) => Math.Abs(x.n.Translation.X - t[0]) + Math.Abs(x.n.Translation.Y - t[1]) + Math.Abs(x.n.Translation.Z - t[2]);
                    candidates = candidates.OrderBy(Distance).ToList();
                    Console.Error.WriteLine($"ModelRig: duplicate node name '{name}' ({candidates.Count}x): animating node {candidates[0].i} (bind distance {Distance(candidates[0]):0.###})");
                }
            }
            if (candidates.Count < 1)
                throw new InvalidDataException($"Animation bone '{name}' has no model match");
            order.Add(candidates[0].i);
        }
        order.AddRange(Enumerable.Range(0, originalNodes.Count).Where(i => !order.Contains(i)));
        if (order.Distinct().Count() != originalNodes.Count) throw new InvalidDataException("Duplicate animation bones");
        var indices = order.Select((old, index) => (old, index)).ToDictionary(x => x.old, x => x.index);
        short Node(int index) => index < 0 ? (short)-1 : checked((short)indices[index]);
        // World bind of every original node through its ORIGINAL FLVER parents (row vectors: world = local * parent).
        var originalParents = originalNodes.Select(n => (int)n.ParentIndex).ToList();
        var flverWorld = new System.Numerics.Matrix4x4[originalNodes.Count];
        var worldDone = new bool[originalNodes.Count];
        System.Numerics.Matrix4x4 FlverWorld(int i) {
            if (worldDone[i]) return flverWorld[i];
            var local = originalNodes[i].ComputeLocalTransform();
            flverWorld[i] = originalParents[i] >= 0 ? local * FlverWorld(originalParents[i]) : local;
            worldDone[i] = true;
            return flverWorld[i];
        }
        for (int i = 0; i < originalNodes.Count; ++i) FlverWorld(i);
        converted.Nodes.Clear();
        foreach (int index in order) {
            var node = originalNodes[index];
            node.ParentIndex = Node(node.ParentIndex); node.FirstChildIndex = Node(node.FirstChildIndex);
            node.NextSiblingIndex = Node(node.NextSiblingIndex); node.PreviousSiblingIndex = Node(node.PreviousSiblingIndex);
            converted.Nodes.Add(node);
        }
        // Bind poses must use the animation skeleton's hierarchy: several Sekiro FLVER nodes are root-level
        // (skirt/twist/IK-target/armor bones) while the HKX parents them, with identical local transforms, which
        // offsets their skinned vertices. Re-parent animation bones as in the skeleton and relink siblings.
        var skeletonParents = bones.Select(b => b.GetProperty("parent").GetInt32()).ToList();
        for (int i = 0; i < boneNames.Count; ++i) converted.Nodes[i].ParentIndex = (short)skeletonParents[i];
        // Keep the authored bind: each node's FLVER world transform, recomputing its local transform under the new
        // (skeleton) parent. DARK SOULS III FLVERs parent most bones differently from the HKX (Spine under Master, not
        // Root) with locals relative to the FLVER parent; keeping those locals under the skeleton parent moved Yhorm's
        // upper body 4.6 m (spikes in game, 2026-10-26). Exception, the Sekiro case: a root-level FLVER helper node
        // (jaw, weapon, IK target) whose FLVER world disagrees with the skeleton holds a skeleton-relative local, so
        // its skeleton reference-pose world is the authored one.
        var skeletonWorld = new System.Numerics.Matrix4x4[boneNames.Count];
        for (int b = 0; b < boneNames.Count; ++b) {
            float[] V(string key) => bones[b].GetProperty(key).EnumerateArray().Select(x => x.GetSingle()).ToArray();
            var t = V("t"); var r = V("r"); var s = V("s");
            var local = System.Numerics.Matrix4x4.CreateScale(s[0], s[1], s[2]) *
                        System.Numerics.Matrix4x4.CreateFromQuaternion(new System.Numerics.Quaternion(r[0], r[1], r[2], r[3])) *
                        System.Numerics.Matrix4x4.CreateTranslation(t[0], t[1], t[2]);
            skeletonWorld[b] = skeletonParents[b] >= 0 ? local * skeletonWorld[skeletonParents[b]] : local;
        }
        var bindWorld = new System.Numerics.Matrix4x4[converted.Nodes.Count];
        int fromSkeleton = 0;
        for (int i = 0; i < converted.Nodes.Count; ++i) {
            int original = order[i];
            bindWorld[i] = flverWorld[original];
            if (i < boneNames.Count && originalParents[original] < 0 && skeletonParents[i] >= 0 &&
                (flverWorld[original].Translation - skeletonWorld[i].Translation).Length() > 0.05f) {
                bindWorld[i] = skeletonWorld[i];
                ++fromSkeleton;
            }
        }
        for (int i = 0; i < converted.Nodes.Count; ++i) {
            var node = converted.Nodes[i];
            int p = node.ParentIndex;
            if (!System.Numerics.Matrix4x4.Invert(p >= 0 ? bindWorld[p] : System.Numerics.Matrix4x4.Identity, out var inverseParent))
                throw new InvalidDataException($"Node {node.Name}: parent bind is not invertible");
            var local = bindWorld[i] * inverseParent;
            if (!System.Numerics.Matrix4x4.Decompose(local, out var scale, out var rotation, out var translation))
                throw new InvalidDataException($"Node {node.Name}: local bind does not decompose");
            // FLVER.Node.ComputeLocalTransform = Scale * RotX * RotZ * RotY * Translation (row vectors):
            // R = Rx(a) Rz(c) Ry(b) -> M12 = sin c, M11 = cos c cos b, M13 = -cos c sin b, M22 = cos a cos c, M32 = -sin a cos c
            var m = System.Numerics.Matrix4x4.CreateFromQuaternion(rotation);
            float c = MathF.Asin(Math.Clamp(m.M12, -1f, 1f)), bAngle = MathF.Atan2(-m.M13, m.M11), a = MathF.Atan2(-m.M32, m.M22);
            node.Translation = translation; node.Scale = scale;
            bool RoundTrips(System.Numerics.Vector3 euler) {
                node.Rotation = euler;
                var check = node.ComputeLocalTransform();
                for (int k = 0; k < 16; ++k)
                    if (MathF.Abs(check[k / 4, k % 4] - local[k / 4, k % 4]) > 2e-3f * MathF.Max(1f, MathF.Abs(local[k / 4, k % 4])))
                        return false;
                return true;
            }
            // general solution first; at (or numerically next to) gimbal lock (Z = +-90 deg) X and Y couple: with X = 0,
            // row 3 = [sin Y, 0, cos Y] (the Giant Slave's pelvis sits at |M12| = 0.99990, where X = 0 loses 0.8 deg)
            if (!RoundTrips(new System.Numerics.Vector3(a, bAngle, c)) &&
                !RoundTrips(new System.Numerics.Vector3(0, MathF.Atan2(m.M31, m.M33), c)))
                throw new InvalidDataException($"Node {node.Name}: recomputed local bind does not round-trip (Euler order): " +
                    $"local {local} euler ({a}, {bAngle}, {c}) scale {scale} recomposed {node.ComputeLocalTransform()}");
        }
        if (fromSkeleton > 0) Console.Error.WriteLine($"ModelRig: {fromSkeleton} root-level helper node(s) bound at the skeleton reference pose");
        // Dummy points are stored in their parent node's bind space: a node whose bind moved (the helper nodes above, e.g.
        // Yhorm's L_Weapon001 by 4.1 m) would move its hitbox / effect dummies with it (owner test 2026-10-26: weapon
        // attacks missed). Re-express each dummy under its parent's new bind so its model-space placement is unchanged.
        int movedDummies = 0;
        foreach (var dummy in converted.Dummies) {
            int p = dummy.ParentBoneIndex;  // still an ORIGINAL index here (remapped below)
            if (p < 0 || !indices.TryGetValue(p, out int np)) continue;
            var before = flverWorld[p];
            var after = bindWorld[np];
            if (before == after) continue;
            if (!System.Numerics.Matrix4x4.Invert(after, out var inverseAfter)) throw new InvalidDataException("Dummy parent bind is not invertible");
            var change = before * inverseAfter;
            dummy.Position = System.Numerics.Vector3.Transform(dummy.Position, change);
            dummy.Forward = System.Numerics.Vector3.TransformNormal(dummy.Forward, change);
            dummy.Upward = System.Numerics.Vector3.TransformNormal(dummy.Upward, change);
            ++movedDummies;
        }
        if (movedDummies > 0) Console.Error.WriteLine($"ModelRig: {movedDummies} dummy point(s) re-expressed under their parent's new bind");
        foreach (var node in converted.Nodes) { node.FirstChildIndex = -1; node.NextSiblingIndex = -1; node.PreviousSiblingIndex = -1; }
        for (int i = converted.Nodes.Count - 1; i >= 0; --i) {
            int p = converted.Nodes[i].ParentIndex;
            if (p < 0) continue;
            var parent = converted.Nodes[p];
            converted.Nodes[i].NextSiblingIndex = parent.FirstChildIndex;
            if (parent.FirstChildIndex >= 0) converted.Nodes[parent.FirstChildIndex].PreviousSiblingIndex = (short)i;
            parent.FirstChildIndex = (short)i;
        }
        foreach (var dummy in converted.Dummies) {
            dummy.ParentBoneIndex = Node(dummy.ParentBoneIndex); dummy.AttachBoneIndex = Node(dummy.AttachBoneIndex);
        }
        foreach (var mesh in converted.Meshes) {
            mesh.NodeIndex = Node(mesh.NodeIndex);
            foreach (var vertex in mesh.Vertices)
                for (int k = 0; k < 4; ++k) vertex.BoneIndices[k] = indices[vertex.BoneIndices[k]];
        }
        converted.Skeletons = new FLVER2.SkeletonSet();
        foreach (var list in new[] { converted.Skeletons.BaseSkeleton, converted.Skeletons.AllSkeletons })
            for (int i = 0; i < converted.Nodes.Count; ++i) {
                var node = converted.Nodes[i];
                list.Add(new FLVER2.SkeletonSet.Bone(i) { ParentIndex = node.ParentIndex, FirstChildIndex = node.FirstChildIndex,
                    NextSiblingIndex = node.NextSiblingIndex, PreviousSiblingIndex = node.PreviousSiblingIndex });
            }
        // Rigs over 256 nodes need 16-bit bone indices with all four influences: Nightreign's own UShort4 stream
        // (c4900 uses it). The donor's UShort2 stream holds only two indices (measured: a 4-influence vertex read back
        // as 212,265,0,0), so it is never used. A UShort4 layout is taken from the donor or added to this model.
        bool wide = converted.Meshes.Any(m => m.Vertices.Any(v => Enumerable.Range(0, 4).Any(k => v.BoneIndices[k] > 255)));
        if (wide) {
            int narrow = converted.BufferLayouts.FindIndex(l => l.Count == 1 && l[0].Semantic == FLVER.LayoutSemantic.BoneIndices && l[0].Type == FLVER.LayoutType.UByte4);
            if (narrow < 0) throw new InvalidDataException("Donor lacks the plain UByte4 bone-index layout");
            int ushort4 = converted.BufferLayouts.FindIndex(l => l.Count == 1 && l[0].Semantic == FLVER.LayoutSemantic.BoneIndices && l[0].Type == FLVER.LayoutType.UShort4);
            if (ushort4 < 0) {
                var layout = new FLVER2.BufferLayout();
                layout.Add(new FLVER.LayoutMember(converted.BufferLayouts[narrow][0]) { Type = FLVER.LayoutType.UShort4 });
                converted.BufferLayouts.Add(layout);
                ushort4 = converted.BufferLayouts.Count - 1;
            }
            foreach (var mesh in converted.Meshes)
                foreach (var buffer in mesh.VertexBuffers)
                    if (buffer.LayoutIndex == narrow) buffer.LayoutIndex = ushort4;
        }
        foreach (var mesh in converted.Meshes)
            foreach (var vertex in mesh.Vertices)
                for (int k = 0; k < 4; ++k)
                    if (vertex.BoneIndices[k] < 0 || vertex.BoneIndices[k] > (wide ? 65535 : 255))
                        throw new InvalidDataException("Bone index exceeds selected native bone-index stream");
        return new Result(synthetic, folded, wide, boneNames.Count);
    }

    // Readback check shared by the converters: structure and every skin index survive the write.
    public static void CheckReadback(FLVER2 source, FLVER2 converted, FLVER2 check, int syntheticBones)
    {
        if (check.Nodes.Count != source.Nodes.Count + syntheticBones || check.Meshes.Count != source.Meshes.Count || check.Dummies.Count != source.Dummies.Count)
            throw new InvalidDataException("Model readback lost source structure");
        for (int m = 0; m < converted.Meshes.Count; ++m)
            for (int v = 0; v < converted.Meshes[m].Vertices.Count; ++v)
                for (int k = 0; k < 4; ++k)
                    if (check.Meshes[m].Vertices[v].BoneIndices[k] != converted.Meshes[m].Vertices[v].BoneIndices[k])
                        throw new InvalidDataException($"Bone index readback mismatch mesh {m} vertex {v}: wrote " +
                            string.Join(",", Enumerable.Range(0, 4).Select(i => converted.Meshes[m].Vertices[v].BoneIndices[i])) + " read " +
                            string.Join(",", Enumerable.Range(0, 4).Select(i => check.Meshes[m].Vertices[v].BoneIndices[i])) +
                            $" (layout {string.Join("/", converted.BufferLayouts[converted.Meshes[m].VertexBuffers.First(b => converted.BufferLayouts[b.LayoutIndex].Any(x => x.Semantic == FLVER.LayoutSemantic.BoneIndices)).LayoutIndex].Select(x => x.Type))})");
    }
}
