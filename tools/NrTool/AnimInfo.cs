// anim-info <animation .hkx> [compendium]
// Prints the structure of a Havok 2018 animation file (container, animation header, spline layout, binding,
// extracted motion, annotations). Nightreign division animations reference a shared TCM0 compendium for their types.
using HKLib.hk2018;
using HKLib.Serialization.hk2018.Binary;

static class AnimInfo
{
    public static int Run(string path, string? compendium)
    {
        var ser = new HavokBinarySerializer();
        if (compendium != null) ser.LoadCompendium(new MemoryStream(File.ReadAllBytes(compendium)));
        var root = (hkRootLevelContainer)ser.Read(new MemoryStream(File.ReadAllBytes(path)));
        Print(root, Path.GetFileName(path));
        using var ms = new MemoryStream();
        ser.Write(root, ms);
        var orig = File.ReadAllBytes(path);
        var again = ms.ToArray();
        Console.WriteLine($"  round trip: {(again.AsSpan().SequenceEqual(orig) ? "byte-identical" : $"different ({again.Length} vs {orig.Length} bytes, header '{System.Text.Encoding.ASCII.GetString(again, 4, 4)}' ... has TCRF {System.Text.Encoding.ASCII.GetString(again).Contains("TCRF")}, orig TCRF {System.Text.Encoding.ASCII.GetString(orig).Contains("TCRF")})")}");
        return 0;
    }

    public static void Print(hkRootLevelContainer root, string label)
    {
        foreach (var nv in root.m_namedVariants)
            Console.WriteLine($"{label}: variant '{nv.m_name}' class '{nv.m_className}' -> {nv.m_variant?.GetType().Name}");
        var c = root.m_namedVariants.Select(v => v.m_variant).OfType<hkaAnimationContainer>().First();
        Console.WriteLine($"  container: skeletons {c.m_skeletons.Count} animations {c.m_animations.Count} bindings {c.m_bindings.Count} attachments {c.m_attachments.Count} skins {c.m_skins.Count}");
        foreach (var a in c.m_animations)
        {
            Console.WriteLine($"  animation {a.GetType().Name} type {a.m_type} duration {a.m_duration} tracks {a.m_numberOfTransformTracks} floats {a.m_numberOfFloatTracks} annotations {a.m_annotationTracks.Count}");
            if (a.m_annotationTracks.Count > 0)
                Console.WriteLine($"    annotation names: {string.Join(",", a.m_annotationTracks.Take(5).Select(t => $"'{t.m_trackName}'({t.m_annotations.Count})"))}{(a.m_annotationTracks.Count > 5 ? ",..." : "")}");
            if (a is hkaSplineCompressedAnimation s)
                Console.WriteLine($"    spline frames {s.m_numFrames} blocks {s.m_numBlocks} maxFramesPerBlock {s.m_maxFramesPerBlock} maskQuant {s.m_maskAndQuantizationSize} " +
                                  $"blockDur {s.m_blockDuration} invBlockDur {s.m_blockInverseDuration} frameDur {s.m_frameDuration} blockOffsets [{string.Join(",", s.m_blockOffsets)}] " +
                                  $"floatBlockOffsets [{string.Join(",", s.m_floatBlockOffsets)}] transformOffsets {s.m_transformOffsets.Count} floatOffsets {s.m_floatOffsets.Count} data {s.m_data.Count} endian {s.m_endian}");
            if (a is hkaInterleavedUncompressedAnimation ia)
                Console.WriteLine($"    interleaved transforms {ia.m_transforms.Count} floats {ia.m_floats.Count}");
            if (a.m_extractedMotion is hkaDefaultAnimatedReferenceFrame rf)
            {
                var f = rf.m_referenceFrameSamples;
                Console.WriteLine($"    root motion: up {rf.m_up} forward {rf.m_forward} duration {rf.m_duration} samples {f.Count}" +
                                  (f.Count > 0 ? $" first {f[0]} last {f[^1]}" : ""));
            }
            else Console.WriteLine($"    root motion: {a.m_extractedMotion?.GetType().Name ?? "none"}");
        }
        foreach (var b in c.m_bindings)
            Console.WriteLine($"  binding skeleton '{b.m_originalSkeletonName}' tracks->bones {b.m_transformTrackToBoneIndices.Count} [{string.Join(",", b.m_transformTrackToBoneIndices.Take(12))}...] " +
                              $"floatSlots {b.m_floatTrackToFloatSlotIndices.Count} partitions {b.m_partitionIndices.Count} blendHint {b.m_blendHint} sameAnim {ReferenceEquals(b.m_animation, c.m_animations.FirstOrDefault())}");
    }
}
