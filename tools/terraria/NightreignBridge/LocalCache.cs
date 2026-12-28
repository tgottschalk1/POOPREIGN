using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Threading;
using Terraria;

namespace NightreignBridge;

// Unpacks what a fight uses from the owner's own Terraria install into a local cache the overlay can load.
// Nothing here is shipped: without the install there is nothing to show.
public static partial class LocalCache
{
    static readonly BlockingCollection<Action> work = new(); static readonly HashSet<string> asked = new();
    static string content, cache; static ConstructorInfo lzx; static MethodInfo decompress; static Dictionary<string, int> cues;

    public static bool Start()
    {
        cache = Environment.GetEnvironmentVariable("NR_CACHE"); content = Environment.GetEnvironmentVariable("NR_TERRARIA_CONTENT");
        if (cache == null || content == null || !Directory.Exists(content)) { Console.WriteLine("bridge: no Terraria content folder, no cache"); cache = null; return false; }
        foreach (var d in new[] { "textures", "sounds", "music" }) Directory.CreateDirectory(Path.Combine(cache, d));
        const BindingFlags all = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
        var t = typeof(Microsoft.Xna.Framework.Vector2).Assembly.GetType("Microsoft.Xna.Framework.Content.LzxDecoder", true);
        lzx = t.GetConstructors(all)[0]; decompress = t.GetMethod("Decompress", all);
        new Thread(() => { foreach (var job in work.GetConsumingEnumerable()) try { job(); } catch (Exception e) { Console.WriteLine("bridge: asset " + (e.InnerException ?? e).Message); } })
        { IsBackground = true, Priority = ThreadPriority.BelowNormal }.Start();
        return true;
    }
    static void Ask(string file, Func<byte[]> make)
    {
        if (cache == null) return;
        lock (asked) if (!asked.Add(file)) return;
        var path = Path.Combine(cache, file); if (File.Exists(path)) return;
        Interlocked.Increment(ref waiting);
        work.Add(() =>
        {
            try { var data = make(); File.WriteAllBytes(path + ".tmp", data); File.Move(path + ".tmp", path, true); }
            catch (Exception e) { lock (missing) missing.Add(file); Console.WriteLine($"bridge: MISSING {file}: {(e.InnerException ?? e).Message}"); }
            finally { Interlocked.Decrement(ref waiting); }
        });
    }
    static int waiting; static readonly SortedSet<string> missing = new();
    public static string[] Missing() { lock (missing) return missing.ToArray(); }
    // Waits until everything asked for so far is unpacked.
    public static void Finish(int milliseconds)
    {
        var clock = System.Diagnostics.Stopwatch.StartNew(); int begun = Volatile.Read(ref waiting);
        while (Volatile.Read(ref waiting) > 0 && clock.ElapsedMilliseconds < milliseconds) Thread.Sleep(2);
        Console.WriteLine($"bridge: {begun - Volatile.Read(ref waiting)} files unpacked in {clock.ElapsedMilliseconds} ms, {Volatile.Read(ref waiting)} open, {Missing().Length} missing");
    }
    // Width, height and first drawn row of a sheet; zeros when the install has none.
    static readonly Dictionary<string, (int, int, int)> sizes = new();
    public static (int width, int height, int first) Measure(string name)
    {
        if (content == null || !Directory.Exists(content)) return default; if (sizes.TryGetValue(name, out var known)) return known;
        try
        {
            var px = TextureFile(Open("Images/" + name)); int w = BitConverter.ToInt32(px, 4), h = BitConverter.ToInt32(px, 8), y = 0;
            for (; y < h; y++) { int seen = 0; for (int x = 0; x < w; x++) if (px[12 + (y * w + x) * 4 + 3] > 40) seen++; if (seen > w / 200) break; }
            return sizes[name] = (w, h, y);
        }
        catch (Exception e) { lock (missing) missing.Add($"textures/{name}.etdi"); Console.WriteLine($"bridge: MISSING {name}: {(e.InnerException ?? e).Message}"); return sizes[name] = default; }
    }
    public static void Texture(string name) => Ask($"textures/{name}.etdi", () => TextureFile(Open("Images/" + name)));
    // The four celestial pillars side by side on one 1240 x 400 picture, for Moon Lord's horizon.
    public static void Pillars(string name, params int[] npcs) => Ask($"textures/{name}.etdi", () =>
    {
        const int wide = 1240, high = 400; var all = new byte[12 + wide * high * 4]; Encoding.ASCII.GetBytes("ETDI").CopyTo(all, 0); BitConverter.GetBytes(wide).CopyTo(all, 4); BitConverter.GetBytes(high).CopyTo(all, 8);
        for (int i = 0; i < npcs.Length; i++)
        {
            var px = TextureFile(Open("Images/NPC_" + npcs[i])); int w = BitConverter.ToInt32(px, 4), h = BitConverter.ToInt32(px, 8) / Math.Max(1, Main.npcFrameCount[npcs[i]]), left = 155 + i * 310 - w / 2, top = Math.Max(0, 350 - h - i % 2 * 45);
            for (int y = 0; y < h && y + top < high; y++) Array.Copy(px, 12 + y * w * 4, all, 12 + ((y + top) * wide + left) * 4, Math.Min(w, wide - left) * 4);
        }
        return all;
    });
    // Sheets the game lays around a body: bones, chains, eyes, wings, lights.
    static string[] PartsOf(int type) => type switch
    {
        35 or 36 => new[] { "Arm_Bone" }, 50 => new[] { "Ninja", "Extra_39" }, 125 => new[] { "Eye_Laser" }, 126 => new[] { "Chain12" }, 127 => new[] { "Bone_Eyes", "Arm_Bone_2" },
        128 or 129 or 130 => new[] { "Arm_Bone_2" }, 131 => new[] { "Arm_Bone_2", "Bone_Laser" }, 134 => new[] { "Dest1" }, 135 => new[] { "Dest2" }, 136 => new[] { "Dest3" }, 139 => new[] { "Probe" },
        245 => new[] { "GolemLights3" }, 246 or 249 => new[] { "GolemLights1", "GolemLights2", "Extra_106", "Extra_107", "Glow_11" }, 247 or 248 => new[] { "Chain21" }, 263 => new[] { "Chain26" }, 264 => new[] { "Chain27" },
        370 => new[] { "DukeFishron" }, 396 => new[] { "Extra_18", "Extra_19", "Extra_25", "Extra_26", "Extra_29" }, 397 => new[] { "Extra_17", "Extra_19", "Extra_26" },
        398 => new[] { "Extra_13", "Extra_14", "Extra_15", "Extra_16", "Extra_21", "Extra_22", "Extra_23", "Extra_24" },
        439 or 440 => new[] { "Extra_30", "Extra_33", "Extra_34", "Extra_35" }, 522 => new[] { "Extra_57" },
        636 => new[] { "Extra_98", "Extra_157", "Extra_158", "Extra_159", "Extra_160", "Extra_178", "Extra_187", "Extra_188" },
        657 => new[] { "Extra_177", "Extra_185", "Extra_186" }, 668 => new[] { "Extra_98", "Extra_245" }, _ => Array.Empty<string>(),
    };
    static readonly HashSet<int> known = new();
    public static void Parts(int type)
    {
        if (!known.Add(type)) return;
        White(type); foreach (var name in PartsOf(type)) Texture(name);
        if (type == 657) Ask("textures/NPC_657_gel.etdi", GelFile);
    }
    // Queen Slime's sheet holds shades (red up, green down); the game colours them from its own gradient sheet, so do that once here.
    static byte[] GelFile()
    {
        byte[] sheet = TextureFile(Open("Images/NPC_657")), ramp = TextureFile(Open("Images/Extra_180"));
        int width = BitConverter.ToInt32(ramp, 4), line = 12 + BitConverter.ToInt32(ramp, 8) / 2 * width * 4;
        for (int i = 12; i < sheet.Length; i += 4)
        {
            if (sheet[i + 3] == 0) continue;
            int shade = sheet[i], from = line + (int)(width * (.04 + .36 * (1 - shade / 210.0))) * 4; bool rim = sheet[i + 1] == 0;
            for (int c = 0; c < 3; c++) sheet[i + c] = (byte)(rim ? ramp[from + c] * .45 : ramp[from + c]);
        }
        return sheet;
    }
    // "Terraria/Sounds/NPC_Hit_1" -> cache sounds/NPC_Hit_1.wav
    public static void Sound(string path)
    {
        const string head = "Terraria/Sounds/"; if (!path.StartsWith(head)) return;
        var name = path[head.Length..]; Ask($"sounds/{name.Replace('/', '_')}.wav", () => SoundFile(Open("Sounds/" + name)));
    }
    public static void Music(int id) => Ask($"music/Music_{id}.wav", () => MusicFile($"Music_{id}"));

    static BinaryReader Open(string name)
    {
        var file = File.ReadAllBytes(Path.Combine(content, name + ".xnb")); byte[] data;
        if ((file[5] & 0x80) != 0)
        {
            var output = new MemoryStream(BitConverter.ToInt32(file, 10)); var input = new MemoryStream(file); var decoder = lzx.Invoke(new object[] { 16 });
            for (int at = 14; at + 2 < file.Length;)
            {
                int frame = 0x8000, block = file[at] << 8 | file[at + 1], head = 2;
                if (file[at] == 0xFF) { frame = file[at + 1] << 8 | file[at + 2]; block = file[at + 3] << 8 | file[at + 4]; head = 5; }
                if (block == 0 || frame == 0) break;
                input.Position = at + head; decompress.Invoke(decoder, new object[] { input, block, output, frame }); at += head + block;
            }
            data = output.ToArray();
        }
        else data = file[10..];
        var r = new BinaryReader(new MemoryStream(data)); int n = r.Read7BitEncodedInt();
        for (int i = 0; i < n; i++) { r.ReadString(); r.ReadInt32(); }
        r.Read7BitEncodedInt(); r.Read7BitEncodedInt(); return r;
    }
    static byte[] TextureFile(BinaryReader r)
    {
        int format = r.ReadInt32(), w = r.ReadInt32(), h = r.ReadInt32(); r.ReadInt32(); int size = r.ReadInt32();
        if (format != 0 || size != w * h * 4) throw new InvalidDataException("texture format " + format);
        var px = r.ReadBytes(size);
        for (int i = 0; i < size; i += 4) if (px[i + 3] is > 0 and < 255) for (int c = 0; c < 3; c++) px[i + c] = (byte)Math.Min(255, px[i + c] * 255 / px[i + 3]);
        var o = new MemoryStream(); var b = new BinaryWriter(o); b.Write(Encoding.ASCII.GetBytes("ETDI")); b.Write(w); b.Write(h); b.Write(px); return o.ToArray();
    }
    static byte[] Wav(byte[] format, byte[] data)
    {
        var o = new MemoryStream(); var b = new BinaryWriter(o);
        b.Write(Encoding.ASCII.GetBytes("RIFF")); b.Write(20 + format.Length + data.Length); b.Write(Encoding.ASCII.GetBytes("WAVEfmt ")); b.Write(format.Length); b.Write(format);
        b.Write(Encoding.ASCII.GetBytes("data")); b.Write(data.Length); b.Write(data); return o.ToArray();
    }
    static byte[] SoundFile(BinaryReader r) { var f = r.ReadBytes(r.ReadInt32()); return Wav(f, r.ReadBytes(r.ReadInt32())); }

    static byte[] MusicFile(string cue)
    {
        if (cues == null)
        {
            var s = File.ReadAllBytes(Path.Combine(content, "Sound Bank.xsb")); int count = BitConverter.ToUInt16(s, 19), at = BitConverter.ToInt32(s, 34);
            var names = Encoding.ASCII.GetString(s, BitConverter.ToInt32(s, 42), s.Length - BitConverter.ToInt32(s, 42)).Split('\0'); cues = new();
            for (int i = 0; i < count; i++) { int o = BitConverter.ToInt32(s, at + i * 5 + 1); if ((s[o] & 1) == 0) cues[names[i]] = BitConverter.ToUInt16(s, o + 9); }
        }
        using var f = new BinaryReader(File.OpenRead(Path.Combine(content, "Wave Bank.xwb"))); f.BaseStream.Position = 12;
        var seg = new int[10]; for (int i = 0; i < 10; i++) seg[i] = f.ReadInt32();
        f.BaseStream.Position = seg[2] + cues[cue] * 24 + 4; uint format = f.ReadUInt32(); int offset = f.ReadInt32(), length = f.ReadInt32();
        int tag = (int)(format & 3), channels = (int)(format >> 2 & 7), rate = (int)(format >> 5 & 0x3FFFF), align = (int)(format >> 23 & 255);
        if (tag != 2) throw new InvalidDataException("music codec " + tag);
        int block = (align + 22) * channels, samples = (block / channels - 7) * 2 + 2;
        var h = new MemoryStream(); var b = new BinaryWriter(h); b.Write((short)2); b.Write((short)channels); b.Write(rate); b.Write(rate * block / samples); b.Write((short)block); b.Write((short)4);
        b.Write((short)32); b.Write((short)samples); b.Write((short)7); foreach (short c in new short[] { 256, 0, 512, -256, 0, 0, 192, 64, 240, 0, 460, -208, 392, -232 }) b.Write(c);
        f.BaseStream.Position = seg[8] + offset; return Wav(h.ToArray(), f.ReadBytes(length));
    }
}
