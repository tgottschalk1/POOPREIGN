// Converts textures of the owner's own Terraria install to the overlay's ETDI format (local use, nothing shipped).
// usage: TextureConvert <Images dir> <out dir> <name> [<name>...]
using System; using System.IO; using System.Reflection; using System.Text;
var lzx = typeof(Microsoft.Xna.Framework.Vector2).Assembly.GetType("Microsoft.Xna.Framework.Content.LzxDecoder", true);
const BindingFlags All = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
var ctor = lzx.GetConstructors(All)[0]; var decompress = lzx.GetMethod("Decompress", All);
Directory.CreateDirectory(args[1]); int bad = 0;
foreach (var name in args[2..])
    try
    {
        var file = File.ReadAllBytes(Path.Combine(args[0], name + ".xnb"));
        if (Encoding.ASCII.GetString(file, 0, 3) != "XNB") throw new InvalidDataException("not an XNB file");
        byte[] data;
        if ((file[5] & 0x80) != 0)
        {
            int size = BitConverter.ToInt32(file, 10); var output = new MemoryStream(size); var input = new MemoryStream(file);
            var decoder = ctor.Invoke(new object[] { 16 }); int at = 14;
            while (at < file.Length)
            {
                int hi = file[at], lo = file[at + 1], block = hi << 8 | lo, frame = 0x8000, head = 2;
                if (hi == 0xFF) { frame = lo << 8 | file[at + 2]; block = file[at + 3] << 8 | file[at + 4]; head = 5; }
                if (block == 0 || frame == 0) break;
                input.Position = at + head; decompress.Invoke(decoder, new object[] { input, block, output, frame }); at += head + block;
            }
            data = output.ToArray();
        }
        else data = file[10..];
        var r = new BinaryReader(new MemoryStream(data));
        int readers = r.Read7BitEncodedInt(); for (int i = 0; i < readers; i++) { r.ReadString(); r.ReadInt32(); }
        r.Read7BitEncodedInt(); r.Read7BitEncodedInt();
        int format = r.ReadInt32(), w = r.ReadInt32(), h = r.ReadInt32(); r.ReadInt32(); int bytes = r.ReadInt32();
        if (format != 0 || bytes != w * h * 4) throw new InvalidDataException($"format {format} {w}x{h}");
        var px = r.ReadBytes(bytes);
        for (int i = 0; i < px.Length; i += 4)   // premultiplied -> straight alpha, as the overlay blends
            if (px[i + 3] is > 0 and < 255) for (int c = 0; c < 3; c++) px[i + c] = (byte)Math.Min(255, px[i + c] * 255 / px[i + 3]);
        using var o = new BinaryWriter(File.Create(Path.Combine(args[1], name + ".etdi")));
        o.Write(Encoding.ASCII.GetBytes("ETDI")); o.Write(w); o.Write(h); o.Write(px);
    }
    catch (Exception e) { bad++; Console.WriteLine($"{name}: {(e.InnerException ?? e).Message}"); }
Console.WriteLine($"{args.Length - 2 - bad} converted, {bad} failed"); return bad == 0 ? 0 : 1;
