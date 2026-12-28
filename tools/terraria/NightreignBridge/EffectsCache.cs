// Ready to use for ARENAS: copy to tools/terraria/NightreignBridge/EffectsCache.cs, write "public static PARTIAL class LocalCache" in LocalCache.cs,
// and call LocalCache.Effects(bossType) once where the boss is known (NR_BOSS at start, and in the begin command: asking twice costs nothing).
using System; using System.Collections.Generic; using System.IO; using System.Text;
namespace NightreignBridge;

public static partial class LocalCache
{
    // Gores of NPC.HitEffect and the head icons of NPCID.Sets.BossHeadTextures, by the boss a fight starts with.
    static (int[] heads, int[] gores) EffectsOf(int boss) => boss switch
    {
        4 => (new[] { 0, 1 }, new[] { 2, 6, 7, 9, 10 }), 13 => (new[] { 2 }, new[] { 24, 25, 26, 27, 28, 29 }),
        35 => (new[] { 19 }, new[] { 54, 55, 56, 57 }), 50 => (new[] { 7 }, new[] { 734 }),
        125 or 126 => (new[] { 15, 16, 20, 21 }, new[] { 2, 7, 9, 145, 146, 61, 62, 63 }), 127 => (new[] { 18 }, new[] { 147, 148, 149, 150, 61, 62, 63 }),
        134 => (new[] { 25 }, new[] { 156, 61, 62, 63 }), 222 => (new[] { 14 }, new[] { 303, 304, 305, 306, 307, 308 }),
        245 => (new[] { 5 }, new[] { 360, 361, 362, 363, 364, 365, 366, 367, 368, 369, 370, 371 }),
        262 => (new[] { 11, 12 }, new[] { 381, 382, 383, 384, 385, 386, 387, 388, 389, 390, 391 }), 266 => (new[] { 23 }, new[] { 396, 397, 398, 399, 400, 401, 402 }),
        370 => (new[] { 4 }, new[] { 573, 574, 575, 576 }), 398 => (new[] { 8 }, new[] { 61, 62, 63 }), 439 => (new[] { 24 }, new[] { 11, 12, 13, 901, 902, 903 }),
        636 => (new[] { 37 }, new[] { 1262, 1263, 1264, 1265, 1266, 1267, 1268 }), 657 => (new[] { 38 }, new[] { 1258, 1259, 1260 }),
        668 => (new[] { 39 }, new[] { 1270, 1271, 1272, 1273, 1274 }), _ => (Array.Empty<int>(), Array.Empty<int>()),
    };
    // The white silhouette a struck body flashes with. Call it beside Texture("NPC_" + type) for every drawn NPC (Bridge.Publish, Parts).
    public static void White(int type) => Ask($"textures/NPC_{type}_white.etdi", () =>
    {
        var sheet = TextureFile(Open("Images/NPC_" + type)); for (int i = 12; i < sheet.Length; i += 4) if (sheet[i + 3] > 0) sheet[i] = sheet[i + 1] = sheet[i + 2] = 255; return sheet;
    });
    public static void Effects(int boss)
    {
        Texture("Dust"); Ask("textures/UI_BossBar.etdi", () => TextureFile(Open("Images/UI/UI_BossBar")));
        foreach (var f in new[] { "Combat_Text", "Combat_Crit", "Mouse_Text", "Item_Stack" })
        {
            Ask($"textures/Font_{f}.etdi", () => FontPart.Pack(Open("Fonts/" + f)).sheet); Ask($"textures/Font_{f}.txt", () => FontPart.Pack(Open("Fonts/" + f)).list);
        }
        var (heads, gores) = EffectsOf(boss);
        foreach (var h in heads) Texture("NPC_Head_Boss_" + h);
        foreach (var g in new[] { 11, 12, 13, 61, 62, 63 }) Texture("Gore_" + g); foreach (var g in gores) Texture("Gore_" + g);
    }
}
public static class FontPart
{
    // The game's own letters (ASCII) as one sheet and a list: "line spacing", then per letter: code x y w h padX padY left width right.
    public static (byte[] sheet, byte[] list) Pack(BinaryReader r)
    {
        const int Wide = 512; float spacing = r.ReadSingle(); int line = r.ReadInt32(); r.ReadChar(); int pages = r.ReadInt32();
        var text = new StringBuilder(FormattableString.Invariant($"{line} {spacing}\n")); var rows = new List<byte[]>(); int penX = 1, penY = 1, tall = 0;
        for (int p = 0; p < pages; p++)
        {
            r.Read7BitEncodedInt(); int format = r.ReadInt32(), w = r.ReadInt32(), h = r.ReadInt32(); r.ReadInt32(); var px = Pixels(format, w, h, r.ReadBytes(r.ReadInt32()));
            int[][] Rects() { r.Read7BitEncodedInt(); var a = new int[r.ReadInt32()][]; for (int i = 0; i < a.Length; i++) a[i] = new[] { r.ReadInt32(), r.ReadInt32(), r.ReadInt32(), r.ReadInt32() }; return a; }
            var glyphs = Rects(); var pads = Rects(); r.Read7BitEncodedInt(); var chars = new char[r.ReadInt32()]; for (int i = 0; i < chars.Length; i++) chars[i] = r.ReadChar();
            r.Read7BitEncodedInt(); int n = r.ReadInt32();
            for (int i = 0; i < n; i++)
            {
                float a = r.ReadSingle(), b = r.ReadSingle(), c = r.ReadSingle(); if (chars[i] < 32 || chars[i] > 126) continue;
                var g = glyphs[i]; if (penX + g[2] + 1 > Wide) { penX = 1; penY += tall + 1; tall = 0; }
                while (rows.Count < penY + g[3] + 1) rows.Add(new byte[Wide * 4]);
                for (int y = 0; y < g[3]; y++) Array.Copy(px, ((g[1] + y) * w + g[0]) * 4, rows[penY + y], penX * 4, g[2] * 4);
                text.Append(FormattableString.Invariant($"{(int)chars[i]} {penX} {penY} {g[2]} {g[3]} {pads[i][0]} {pads[i][1]} {a} {b} {c}\n")); penX += g[2] + 1; tall = Math.Max(tall, g[3]);
            }
        }
        var o = new MemoryStream(); var bw = new BinaryWriter(o); bw.Write(Encoding.ASCII.GetBytes("ETDI")); bw.Write(Wide); bw.Write(rows.Count); foreach (var row in rows) bw.Write(row);
        return (o.ToArray(), Encoding.ASCII.GetBytes(text.ToString()));
    }
    // 32 bit or DXT3, premultiplied -> straight alpha.
    static byte[] Pixels(int format, int w, int h, byte[] d)
    {
        var px = d;
        if (format == 5)
        {
            px = new byte[w * h * 4]; int at = 0; var pal = new int[4, 3];
            for (int by = 0; by < h; by += 4) for (int bx = 0; bx < w; bx += 4, at += 16)
            {
                ulong alpha = BitConverter.ToUInt64(d, at); int c0 = BitConverter.ToUInt16(d, at + 8), c1 = BitConverter.ToUInt16(d, at + 10); uint bits = BitConverter.ToUInt32(d, at + 12);
                for (int k = 0; k < 2; k++) { int c = k == 0 ? c0 : c1; pal[k, 0] = (c >> 11) * 255 / 31; pal[k, 1] = (c >> 5 & 63) * 255 / 63; pal[k, 2] = (c & 31) * 255 / 31; }
                for (int k = 0; k < 3; k++) { pal[2, k] = (2 * pal[0, k] + pal[1, k]) / 3; pal[3, k] = (pal[0, k] + 2 * pal[1, k]) / 3; }
                for (int i = 0; i < 16; i++)
                {
                    int x = bx + i % 4, y = by + i / 4; if (x >= w || y >= h) continue; int q = (y * w + x) * 4, s = (int)(bits >> i * 2 & 3);
                    for (int k = 0; k < 3; k++) px[q + k] = (byte)pal[s, k]; px[q + 3] = (byte)((alpha >> i * 4 & 15) * 17);
                }
            }
        }
        else if (format != 0) throw new InvalidDataException("font format " + format);
        for (int i = 0; i < px.Length; i += 4) if (px[i + 3] is > 0 and < 255) for (int c = 0; c < 3; c++) px[i + c] = (byte)Math.Min(255, px[i + c] * 255 / px[i + 3]);
        return px;
    }
}
