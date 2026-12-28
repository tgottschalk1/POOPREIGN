// nr-anims <clips dir from ds1_anim_export.py> <chrId> <out dir>
// Re-wraps DS1 (hk2015) spline-compressed clips as Nightreign Havok 2018.1 animation tagfiles a0XX_00YYYY.hkx, the same
// container layout as a Nightreign division animation (variant "Animation Container", one spline animation, one binding
// to skeleton <chrId>, hkaDefaultAnimatedReferenceFrame for root motion). The spline data is copied, not re-encoded.
// Every written file is read back with HKLib and compared field by field; failures are reported, never skipped.
using System.Numerics;
using System.Text.Json;
using HKLib.hk2018;
using HKLib.Serialization.hk2018.Binary;

static class NrAnims
{
    public static int Run(string clipsDir, string chrId, string outDir)
    {
        Directory.CreateDirectory(outDir);
        var ser = new HavokBinarySerializer();
        int ok = 0, failed = 0;
        var report = new List<object>();
        foreach (var file in Directory.GetFiles(clipsDir, "*.json").Where(f => Path.GetFileName(f) != "manifest.json").OrderBy(f => long.Parse(Path.GetFileNameWithoutExtension(f))))
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(file));
            var j = doc.RootElement;
            string name = j.GetProperty("nr_name").GetString()!;
            try
            {
                var root = Build(j, chrId);
                string outPath = Path.Combine(outDir, name + ".hkx");
                using (var fs = File.Create(outPath)) ser.Write(root, fs);
                var back = (hkRootLevelContainer)ser.Read(new MemoryStream(File.ReadAllBytes(outPath)));
                string? diff = Compare(root, back);
                if (diff != null) throw new InvalidDataException("read-back differs: " + diff);
                ok++;
                report.Add(new { name, anim_id = j.GetProperty("anim_id").GetInt64(), status = "ok", bytes = new FileInfo(outPath).Length });
                Console.WriteLine($"{name} ok ({new FileInfo(outPath).Length} bytes)");
            }
            catch (Exception e)
            {
                failed++;
                report.Add(new { name, anim_id = j.GetProperty("anim_id").GetInt64(), status = "failed", reason = e.Message });
                Console.WriteLine($"{name} FAILED: {e.Message}");
            }
        }
        File.WriteAllText(Path.Combine(outDir, "nr_anims_report.json"), JsonSerializer.Serialize(report, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"written {ok}, failed {failed}");
        return failed == 0 ? 0 : 1;
    }

    static Vector4 V4(JsonElement e) { var f = e.EnumerateArray().Select(x => (float)x.GetDouble()).ToArray(); return new Vector4(f[0], f[1], f[2], f[3]); }

    static hkRootLevelContainer Build(JsonElement j, string chrId)
    {
        if (j.GetProperty("class").GetString() != "hkaSplineCompressedAnimation") throw new NotSupportedException("only spline-compressed clips");
        var sp = j.GetProperty("spline");
        var sl = j.GetProperty("spline_lists");
        if (j.GetProperty("numberOfFloatTracks").GetInt32() == 0 &&
            sp.GetProperty("maskAndQuantizationSize").GetInt32() != 4 * j.GetProperty("numberOfTransformTracks").GetInt32())
            throw new InvalidDataException("Transform-only spline mask size differs from track header count; native decoding would use the wrong payload offset");
        var a = new hkaSplineCompressedAnimation
        {
            m_type = hkaAnimation.AnimationType.HK_SPLINE_COMPRESSED_ANIMATION,
            m_duration = (float)j.GetProperty("duration").GetDouble(),
            m_numberOfTransformTracks = j.GetProperty("numberOfTransformTracks").GetInt32(),
            m_numberOfFloatTracks = j.GetProperty("numberOfFloatTracks").GetInt32(),
            m_numFrames = sp.GetProperty("numFrames").GetInt32(),
            m_numBlocks = sp.GetProperty("numBlocks").GetInt32(),
            m_maxFramesPerBlock = sp.GetProperty("maxFramesPerBlock").GetInt32(),
            m_maskAndQuantizationSize = sp.GetProperty("maskAndQuantizationSize").GetInt32(),
            m_blockDuration = (float)sp.GetProperty("blockDuration").GetDouble(),
            m_blockInverseDuration = (float)sp.GetProperty("blockInverseDuration").GetDouble(),
            m_frameDuration = (float)sp.GetProperty("frameDuration").GetDouble(),
            m_endian = sp.GetProperty("endian").GetInt32(),
        };
        a.m_blockOffsets.AddRange(sl.GetProperty("blockOffsets").EnumerateArray().Select(x => x.GetUInt32()));
        a.m_floatBlockOffsets.AddRange(sl.GetProperty("floatBlockOffsets").EnumerateArray().Select(x => x.GetUInt32()));
        a.m_transformOffsets.AddRange(sl.GetProperty("transformOffsets").EnumerateArray().Select(x => x.GetUInt32()));
        a.m_floatOffsets.AddRange(sl.GetProperty("floatOffsets").EnumerateArray().Select(x => x.GetUInt32()));
        a.m_data.AddRange(Convert.FromBase64String(j.GetProperty("data_b64").GetString()!));
        if (j.GetProperty("annotations").GetArrayLength() > 0) throw new NotSupportedException("annotations present (not mapped yet)");
        if (j.TryGetProperty("root_motion", out var rm))
        {
            var rf = new hkaDefaultAnimatedReferenceFrame { m_up = V4(rm.GetProperty("up")), m_forward = V4(rm.GetProperty("forward")),
                                                            m_duration = (float)rm.GetProperty("duration").GetDouble() };
            rf.m_referenceFrameSamples.AddRange(rm.GetProperty("samples").EnumerateArray().Select(V4));
            a.m_extractedMotion = rf;
        }
        var bj = j.GetProperty("binding");
        var b = new hkaAnimationBinding { m_originalSkeletonName = chrId, m_animation = a,
                                          m_blendHint = (hkaAnimationBinding.BlendHint)bj.GetProperty("blendHint").GetInt32() };
        b.m_transformTrackToBoneIndices.AddRange(bj.GetProperty("transformTrackToBoneIndices").EnumerateArray().Select(x => (short)x.GetInt32()));
        var c = new hkaAnimationContainer();
        c.m_animations.Add(a);
        c.m_bindings.Add(b);
        var root = new hkRootLevelContainer();
        root.m_namedVariants.Add(new hkRootLevelContainer.NamedVariant { m_name = "Animation Container", m_className = "hkaAnimationContainer", m_variant = c });
        return root;
    }

    static string? Compare(hkRootLevelContainer x, hkRootLevelContainer y)
    {
        var ca = (hkaAnimationContainer)x.m_namedVariants[0].m_variant!;
        var cb = (hkaAnimationContainer)y.m_namedVariants[0].m_variant!;
        var a = (hkaSplineCompressedAnimation)ca.m_animations[0];
        if (cb.m_animations.Count != 1 || cb.m_animations[0] is not hkaSplineCompressedAnimation b) return "animation";
        if (a.m_duration != b.m_duration || a.m_numFrames != b.m_numFrames || a.m_numBlocks != b.m_numBlocks || a.m_numberOfTransformTracks != b.m_numberOfTransformTracks ||
            a.m_maskAndQuantizationSize != b.m_maskAndQuantizationSize || a.m_blockDuration != b.m_blockDuration || a.m_frameDuration != b.m_frameDuration) return "header";
        if (!a.m_data.SequenceEqual(b.m_data)) return "spline data";
        if (!a.m_blockOffsets.SequenceEqual(b.m_blockOffsets) || !a.m_floatBlockOffsets.SequenceEqual(b.m_floatBlockOffsets)) return "block offsets";
        var ra = a.m_extractedMotion as hkaDefaultAnimatedReferenceFrame;
        var rb = b.m_extractedMotion as hkaDefaultAnimatedReferenceFrame;
        if ((ra == null) != (rb == null) || (ra != null && !ra.m_referenceFrameSamples.SequenceEqual(rb!.m_referenceFrameSamples))) return "root motion";
        if (cb.m_bindings.Count != 1 || !ReferenceEquals(cb.m_bindings[0].m_animation, b) ||
            !ca.m_bindings[0].m_transformTrackToBoneIndices.SequenceEqual(cb.m_bindings[0].m_transformTrackToBoneIndices) ||
            cb.m_bindings[0].m_originalSkeletonName != ca.m_bindings[0].m_originalSkeletonName) return "binding";
        return null;
    }
}
