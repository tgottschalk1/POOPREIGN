using System;
using System.Collections.Generic;
using System.Linq;
using Terraria;
using Terraria.ID;

namespace NightreignBridge;

// One arena per boss: ground, hills, walls, platforms, trees and lamps of the biome it belongs to.
public static class Scenes
{
    const int Flat = 47, Out = 160, Deep = 36, RowGap = 7;  // flat walkway each side, filled ground each side, filled depth
    static Scene s; static Random rnd; static int C, F, seed;

    // --- helpers ---------------------------------------------------------------------------------------------------------
    static double Hash(int x, int y) { uint h = (uint)(x * 374761393 + y * 668265263 + seed * 1442695); h = (h ^ h >> 13) * 1274126177; return (h ^ h >> 16) / (double)uint.MaxValue; }
    static double Noise(double x, double y)
    {
        int ix = (int)Math.Floor(x), iy = (int)Math.Floor(y); double u = x - ix, v = y - iy; u = u * u * (3 - 2 * u); v = v * v * (3 - 2 * v);
        return (Hash(ix, iy) * (1 - u) + Hash(ix + 1, iy) * u) * (1 - v) + (Hash(ix, iy + 1) * (1 - u) + Hash(ix + 1, iy + 1) * u) * v;
    }
    static void Put(int x, int y, int type) { if (x < 2 || y < 42) return; var t = Main.tile[x, y]; t.HasTile = true; t.TileType = (ushort)type; t.Slope = 0; t.IsHalfBlock = false; }
    static void Wall(int x, int y, int type) { if (x >= 2 && y >= 42) Main.tile[x, y].WallType = (ushort)type; }
    static void Dig(int x, int y) { var t = Main.tile[x, y]; t.HasTile = false; }
    static bool Solid(int x, int y) { var t = Main.tile[x, y]; return t.HasTile && Main.tileSolid[t.TileType] && !Main.tileSolidTop[t.TileType]; }
    static readonly Dictionary<int, int> surface = new();
    static int Top(int x) => surface.TryGetValue(x, out int y) ? y : F;

    // rise > 0: hills beside the fight, < 0: the land falls away (shore).
    static void Ground(Func<int, int, int> soil, Func<int, int, int> wall, double rise, double rough = 4)
    {
        surface.Clear();
        for (int x = C - Out; x <= C + Out; x++)
        {
            int away = Math.Max(0, Math.Abs(x - C) - Flat); double k = Math.Min(1, away / 26.0);
            int y = F - (int)Math.Round(k * k * (3 - 2 * k) * (rise + rough * (Noise(x / 9.0, 3) - .4) + rough * .5 * (Noise(x / 4.0, 9) - .5)));
            surface[x] = y;
        }
        for (int x = C - Out + 1; x < C + Out; x++)
        {
            int top = Top(x);
            for (int y = top; y < F + Deep; y++) { Put(x, y, soil(x, y - top)); if (y > top + 1) Wall(x, y, wall(x, y - top)); }
            if (Math.Abs(x - C) <= Flat) continue;
            bool left = Top(x - 1) > top, right = Top(x + 1) > top; var t = Main.tile[x, top];
            if (left != right) t.Slope = right ? SlopeType.SlopeDownLeft : SlopeType.SlopeDownRight; else if (left) t.IsHalfBlock = true;
        }
    }
    // Small hollows under the walkway, with a wall behind and something to find in them.
    static List<(int x, int y)> Hollows(int count, int depth = 5)
    {
        var floors = new List<(int, int)>();
        for (int i = 0; i < count; i++)
        {
            int cx = C - 66 + (int)((i + .25 + rnd.NextDouble() * .5) * 132 / count), cy = F + depth + rnd.Next(4), w = 4 + rnd.Next(4), h = 2 + rnd.Next(2);
            for (int x = cx - w; x <= cx + w; x++) for (int y = cy - h; y <= cy + h; y++)
            {
                double d = Math.Pow((x - cx) / (double)w, 2) + Math.Pow((y - cy) / (double)h, 2) + (Noise(x / 2.0, y / 2.0) - .5) * .5;
                if (d < .95 && y >= Top(x) + 3) Dig(x, y);
            }
            for (int x = cx - 2; x <= cx + 2; x++) { for (int y = cy; y <= cy + h - 1; y++) Dig(x, y); Put(x, cy + h, Main.tile[x, cy + h + 2].TileType); }
            floors.Add((cx, cy + h - 1));
        }
        return floors;
    }
    static void Veins(int count, int size, int from, params int[] types)
    {
        for (int i = 0; i < count; i++)
        {
            int x = C - 78 + rnd.Next(156), y = F + from + rnd.Next(18), type = types[rnd.Next(types.Length)];
            for (int k = 0; k < size; k++) { if (Solid(x, y) && y > Top(x) + 2) Put(x, y, type); x += rnd.Next(3) - 1; y += rnd.Next(3) - 1; }
        }
    }
    static readonly List<(int left, int right, int y)> planks = new();
    // Three layouts. In each one the next row up can be reached from every plank, and gaps let the player drop.
    static int layout;
    static void Planks(int style, int rows = 5)
    {
        planks.Clear(); layout = seed switch { 4 or 13 or 134 or 370 or 636 => 0, 50 or 266 or 668 or 245 or 439 => 1, _ => 2 };
        for (int r = 1; r <= rows; r++)
        {
            int y = F - r * RowGap, start = -1; bool even = r % 2 == 0, last = r == rows;
            for (int x = C - 44; x <= C + 45; x++)
            {
                int d = x - C, a = Math.Abs(d); bool on = layout switch
                {
                    0 => ((d + 9 + (even ? 12 : 0) - (last ? 3 : 0)) % 24 + 24) % 24 < (last ? 12 : 18),
                    1 => even ? a is > 4 and < 38 : a is < 13 or > 24,             // long wings, a bridge in the middle
                    _ => even ? a is < 7 or (> 13 and < 32) : a is > 4 and < 17 or > 25 and < 42,  // many short steps
                } && a <= 44;
                if (on) { Put(x, y, TileID.Platforms); Main.tile[x, y].TileFrameY = (short)(style * 18); if (start < 0) start = x; }
                else if (start >= 0) { planks.Add((start, x - 1, y)); start = -1; }
            }
        }
    }
    // noTileActions: sand over a hollow must stay where it was put.
    static void Frame() { WorldGen.noTileActions = true; WorldGen.RangeFrame(C - 105, F - 105, C + 105, F + Deep - 2); }

    static readonly int[] White = { 255, 255, 255, 255 };
    static int[] Tint(int[] c, double k) => new[] { (int)(c[0] * k), (int)(c[1] * k), (int)(c[2] * k), c[3] };
    // bark: column block of Tiles_5; leaves: number of the tree top sheet, `wide`,`tall` one crown, `kinds` crowns in the sheet.
    static void Tree(int x, int height, int bark, int leaves, int wide, int tall, int first, int kinds, int[] color, bool branches = true)
    {
        int y = Top(x) - 1, off = bark * 176;
        void Bit(int bx, int by, int fx, int fy) => s.Prop("Tiles_5", off + fx, fy, 20, 20, bx * 16 - 2, by * 16, false, color);
        for (int i = 0; i < height; i++)
        {
            Bit(x, y - i, 0, rnd.Next(6) * 22);
            if (!branches || i < 3 || i > height - 3 || rnd.Next(3) != 0) continue;
            int row = rnd.Next(3) * 42;
            if (rnd.Next(2) == 0) s.Prop("Tree_Branches_" + leaves, 0, row, 40, 40, x * 16 - 24, (y - i) * 16 - 12, false, color, 2);
            else s.Prop("Tree_Branches_" + leaves, 42, row, 40, 40, x * 16 + 16, (y - i) * 16 - 12, false, color, 2);
        }
        if (Top(x + 1) == y + 1) Bit(x + 1, y, 22, 132 + rnd.Next(3) * 22);
        if (Top(x - 1) == y + 1) Bit(x - 1, y, 44, 132 + rnd.Next(3) * 22);
        s.Prop("Tree_Tops_" + leaves, (first + rnd.Next(kinds)) * (wide + 2), 0, wide, tall, x * 16 + 8 - wide / 2, (y - height + 1) * 16 - tall + 2, false, color, 5);
    }
    // A darker row behind, a clear row in front of it; the middle of the fight stays open.
    static void Trees(int bark, int[] leaves, int wide, int tall, int kinds, int low, int high, int[] color, bool branches = true, int step = 9, int clear = 12)
    {
        for (int pass = 0; pass < 2; pass++)
            for (int x = C - 92 + pass * 4 + rnd.Next(3); x < C + 92; x += step - 2 + rnd.Next(5))
            {
                if (Math.Abs(x - C) < clear && pass == 1) continue;
                if (pass == 0 && rnd.Next(3) == 0) continue;
                int l = leaves[rnd.Next(leaves.Length)]; Tree(x, low + rnd.Next(high - low + 1) + (pass == 0 ? 3 : 0), bark, l, wide, tall, 0, kinds, pass == 0 ? Tint(color, .62) : color, branches);
            }
    }
    static void Palm(int x, int height, int row, int[] color)
    {
        int y = Top(x) - 1; double lean = 0, dir = rnd.Next(2) == 0 ? 1 : -1;
        for (int i = 0; i < height; i++)
        {
            s.Prop("Tiles_323", i == 0 ? 66 : (rnd.Next(3)) * 22, row * 22, 20, 20, x * 16 - 2 + lean, (y - i) * 16, false, color); if (i > 1) lean += dir * 2;
        }
        s.Prop("Tree_Tops_15", rnd.Next(3) * 82, row * 82, 80, 80, x * 16 - 32 + lean, (y - height + 1) * 16 - 62, false, color, 6);
    }
    // Grass and flowers standing on the surface: sheet cells 18 apart, 20 (or 32) high, their roots sunk into the ground.
    static void Plants(string sheet, int[] cells, double share, int high = 20, bool front = false, int[] color = null)
    {
        for (int x = C - 96; x < C + 96; x++)
        {
            if (rnd.NextDouble() > share) continue; var t = Main.tile[x, Top(x)]; if (!t.HasTile || t.Slope != 0 || t.IsHalfBlock) continue;
            s.Prop(sheet, cells[rnd.Next(cells.Length)] * 18, 0, 16, high, x * 16, Top(x) * 16 + 4 - high, front, color, 2);
        }
    }
    static int[] Cells(int from, int to) => Enumerable.Range(from, to - from + 1).ToArray();
    static bool Level(int x, int w) { for (int i = 0; i < w; i++) if (Top(x + i) != Top(x)) return false; return true; }
    static void OnGround(int type, int dx, int w, int h, int fx, int fy = 0) { int x = C + dx; if (Level(x, w)) s.Thing(type, x, Top(x) - h, w, h, fx, fy); }
    static void Piles(int type, int from, int to, int fy, int count, int w = 3, int cell = 54)
    { for (int i = 0; i < count; i++) OnGround(type, -88 + rnd.Next(176), w, 2, (from + rnd.Next(to - from + 1)) * cell, fy); }
    static void Campfire(int dx, int style, int r, int g, int b) { OnGround(TileID.Campfire, dx, 3, 2, style * 54); s.Light((C + dx) * 16 + 24, F * 16 - 16, 190, r, g, b, .15); }
    static void Lamp(int dx, int style, int r, int g, int b, int column = 0) { OnGround(TileID.Lamps, dx, 1, 3, column * 36, style * 54); s.Light((C + dx) * 16 + 8, Top(C + dx) * 16 - 40, 170, r, g, b); }
    static void Torch(int x, int y, int style, int r, int g, int b, int radius = 150)
    { s.Decor[(x, y)] = (TileID.Torches, 2, (short)(style * 22)); LocalCache.Texture("Tiles_4"); s.Light(x * 16 + 8, y * 16 + 5, radius, r, g, b, .12); }
    // Lanterns under the planks, as a player's own arena has them.
    static void Lanterns(int r, int g, int b, params int[] styles)
    {
        int n = 0;
        foreach (var (left, right, y) in planks)
        {
            int k = n++; if (layout > 0 && k % 2 == 1) continue;  // not under every plank
            int style = k % 8 == 4 ? 9 : k % 8 == 6 ? 7 : styles[0], x = layout == 1 ? left + 3 : (left + right) / 2; s.Thing(TileID.HangingLanterns, x, y + 1, 1, 2, 0, style * 36);
            var c = style == 9 ? (r: 255, g: 90, b: 110) : style == 7 ? (r: 110, g: 160, b: 255) : (r, g, b); s.Light(x * 16 + 8, y * 16 + 36, 130, c.r, c.g, c.b, .04);
        }
    }
    static void PlankTorches(int style, int r, int g, int b)
    {
        foreach (var (left, right, y) in planks)
            if (layout == 0) { Torch(left + 1, y - 1, style, r, g, b, 110); Torch(right - 1, y - 1, style, r, g, b, 110); }
            else if (layout == 1) for (int x = left + 5; x <= right - 4; x += 12) Torch(x, y - 1, style, r, g, b, 120);
            else Torch((left + right) / 2, y - 1, style, r, g, b, 130);
    }
    static void InHollows(List<(int x, int y)> at, int potRow, int torch, int r, int g, int b, params (int type, int w, int h, int fx, int fy)[] finds)
    {
        int i = 0;
        foreach (var (x, y) in at)
        {
            if (finds.Length > 0 && i % 2 == 0) { var f = finds[i / 2 % finds.Length]; s.Thing(f.type, x - 1, y - f.h + 1, f.w, f.h, f.fx, f.fy); } else s.Thing(TileID.Pots, x - 1, y - 1, 2, 2, rnd.Next(3) * 36, potRow * 36);
            Torch(x + 2, y - 1, torch, r, g, b, 120); i++;
        }
    }
    static void Moon(int kind, double x, double y, double scale = 1) { s.Body = new { sheet = "Moon_" + kind, src = new[] { 0, 0, 50, 50 }, x, y, scale }; LocalCache.Texture("Moon_" + kind); }
    static void Sun(double x, double y) { var (w, h, _) = LocalCache.Measure("Sun"); s.Body = new { sheet = "Sun", src = new[] { 0, 0, w, h }, x, y, scale = .7 }; LocalCache.Texture("Sun"); }
    static readonly int[] Night = { 92, 104, 160, 255 }, Dusk = { 150, 130, 180, 255 };
    static void NightSky(int[] top = null, int[] bottom = null)
    { s.Day = false; s.Stars = true; s.SkyTop = top ?? new[] { 7, 9, 28 }; s.SkyBottom = bottom ?? new[] { 38, 46, 98 }; s.Ambient = new[] { 168, 174, 212 }; }

    static Func<int, int, int> Earth(int grass, int dirt, int stone, int skin = 7) => (x, d) =>
        d == 0 ? grass : d < skin + Noise(x / 7.0, 40) * 5 - 2 ? (d > 3 && Noise(x / 3.0, d / 2.5) > .8 ? stone : dirt) : Noise(x / 4.0, d / 3.0 + 60) > .74 ? dirt : stone;
    static Func<int, int, int> Back(int near, int far) => (x, d) => d < 8 + Noise(x / 6.0, 80) * 4 ? near : far;

    // --- the bosses ------------------------------------------------------------------------------------------------------
    public static Scene Build(int boss)
    {
        s = new Scene(); C = Arena.Centre; F = Arena.Floor; seed = boss; rnd = new Random(boss * 7919);
        switch (boss)
        {
            case NPCID.EyeofCthulhu: Forest(true); break;
            case NPCID.EaterofWorldsHead: Corruption(); break;
            case NPCID.BrainofCthulhu: Crimson(); break;
            case NPCID.QueenBee: Hive(); break;
            case NPCID.SkeletronHead: Dungeon(false); break;
            case NPCID.CultistBoss: Dungeon(true); break;
            case NPCID.Deerclops: Snow(); break;
            case NPCID.QueenSlimeBoss: Hallow(false); break;
            case NPCID.HallowBoss: Hallow(true); break;
            case NPCID.Retinazer: case NPCID.Spazmatism: case NPCID.TheDestroyer: case NPCID.SkeletronPrime: Steel(boss); break;
            case NPCID.Plantera: Jungle(); break;
            case NPCID.Golem: Temple(); break;
            case NPCID.DukeFishron: Ocean(); break;
            case NPCID.MoonLordCore: Moonfall(); break;
            default: Forest(false); break;
        }
        return s;
    }

    static void Forest(bool night)
    {
        s.Theme = "forest"; Ground(Earth(TileID.Grass, TileID.Dirt, TileID.Stone), Back(WallID.DirtUnsafe, WallID.CaveUnsafe), 7);
        Veins(16, 9, 8, TileID.Copper, TileID.Iron, TileID.Silver, TileID.Gold); Veins(7, 12, 3, TileID.ClayBlock); var holes = Hollows(6); Planks(night ? 23 : 0); Frame();
        InHollows(holes, 0, 0, 255, 190, 110, (TileID.Heart, 2, 2, 0, 0), (TileID.Containers, 2, 2, 36, 0), (TileID.LargePiles, 3, 2, 16 * 54, 0));
        var c = night ? Night : White;
        if (night) { NightSky(); Moon(0, .74, .2, 1.3); } else { s.Day = true; Sun(.2, .16); }
        s.Layer(night ? 93 : 7, .08, 330, 1, c); s.Layer(night ? 94 : 8, .15, 270, 1, c);
        s.Layer(night ? 50 : 9, .28, 250, 1, c); s.Layer(night ? 51 : 10, .4, 215, 1, c); s.Layer(night ? 52 : 11, .55, 180, 1, c);
        Trees(0, night ? new[] { 0, 9, 6 } : new[] { 0, 0, 7 }, 80, 80, 3, 7, 13, night ? new[] { 175, 185, 225, 255 } : White);
        Plants("Tiles_3", Cells(0, 5), .55); Plants("Tiles_3", Cells(6, 44), .28); Plants("Tiles_73", Cells(0, 20), .12, 32);
        if (!night) for (int i = 0; i < 9; i++) OnGround(TileID.Sunflower, -72 + i * 17 + rnd.Next(6), 2, 4, rnd.Next(3) * 36);
        Piles(TileID.LargePiles, 7, 12, 0, 6); Piles(TileID.LargePiles2, 14, 16, 0, 5);
        foreach (int dx in new[] { -34, -11, 11, 34 }) Campfire(dx, 0, 255, 170, 90);
        Lanterns(255, 200, 120, 1, 9, 7); PlankTorches(0, 255, 190, 110); s.Breath("leaves", .8); if (night) s.Breath("dust", .3);
    }
    static void Corruption()
    {
        s.Theme = "corruption"; Ground(Earth(TileID.CorruptGrass, TileID.Dirt, TileID.Ebonstone, 5), Back(WallID.CorruptGrassUnsafe, WallID.EbonstoneUnsafe), 8, 7);
        Veins(16, 9, 5, TileID.Demonite); Veins(6, 8, 8, TileID.Iron, TileID.Silver); var holes = Hollows(7); Planks(1); Frame();
        InHollows(holes, 16, 4, 190, 90, 255, (TileID.ShadowOrbs, 2, 2, 0, 0), (TileID.DemonAltar, 3, 2, 0, 0));
        s.Day = true; s.SkyTop = new[] { 58, 48, 98 }; s.SkyBottom = new[] { 158, 136, 178 }; s.Ambient = new[] { 205, 195, 225 };
        s.Layer(240, .08, 340); s.Layer(56, .2, 300); s.Layer(57, .35, 250); s.Layer(58, .52, 210);
        Trees(1, new[] { 1 }, 80, 80, 3, 7, 13, new[] { 235, 225, 245, 255 });
        Plants("Tiles_24", Cells(0, 5), .6); Plants("Tiles_24", Cells(6, 22), .25); Piles(TileID.LargePiles, 7, 12, 0, 8);
        foreach (int dx in new[] { -34, -11, 11, 34 }) Campfire(dx, 1, 150, 255, 90);
        foreach (int dx in new[] { -45, -23, 0, 23, 45 }) Lamp(dx, 2, 190, 110, 255);
        Lanterns(190, 120, 255, 11, 9, 7); PlankTorches(4, 200, 90, 255); s.Breath("spores", .5); s.Breath("dust", .6);
    }
    static void Crimson()
    {
        s.Theme = "crimson"; Ground(Earth(TileID.CrimsonGrass, TileID.Dirt, TileID.Crimstone, 5), Back(WallID.CrimsonGrassUnsafe, WallID.CrimstoneUnsafe), 8, 6);
        Veins(16, 9, 5, TileID.Crimtane); Veins(6, 8, 8, TileID.Iron, TileID.Silver); var holes = Hollows(7); Planks(5); Frame();
        InHollows(holes, 22, 2, 255, 80, 70, (TileID.ShadowOrbs, 2, 2, 36, 0), (TileID.DemonAltar, 3, 2, 54, 0));
        s.Day = true; s.SkyTop = new[] { 92, 40, 48 }; s.SkyBottom = new[] { 208, 138, 128 }; s.Ambient = new[] { 235, 200, 200 };
        s.Layer(214, .08, 330); s.Layer(105, .2, 300); s.Layer(106, .35, 250); s.Layer(107, .52, 200);
        Trees(5, new[] { 5 }, 80, 80, 3, 7, 13, White);
        Plants("Tiles_201", Cells(0, 14), .6); Plants("Tiles_201", Cells(15, 22), .2); Piles(TileID.LargePiles, 0, 5, 0, 9);
        foreach (int dx in new[] { -34, -11, 11, 34 }) Campfire(dx, 11, 255, 90, 80);
        Lanterns(255, 120, 90, 5, 9, 7); PlankTorches(2, 255, 90, 80); s.Breath("spores", .4); s.Breath("dust", .6);
    }
    static void Snow()
    {
        s.Theme = "snow"; Ground((x, d) => d < 5 + Noise(x / 6.0, 40) * 5 ? TileID.SnowBlock : Noise(x / 4.0, d / 3.0 + 60) > .7 ? TileID.SnowBlock : TileID.IceBlock, Back(WallID.SnowWallUnsafe, WallID.IceUnsafe), 9, 6);
        Veins(9, 9, 8, TileID.Silver, TileID.Gold, TileID.Iron); Veins(10, 10, 6, TileID.BreakableIce, TileID.Slush); var holes = Hollows(6); Planks(19); Frame();
        InHollows(holes, 4, 9, 120, 200, 255, (TileID.LargePiles, 3, 2, 26 * 54, 0), (TileID.Containers, 2, 2, 11 * 36, 0));
        NightSky(new[] { 8, 14, 38 }, new[] { 62, 86, 140 }); Moon(1, .3, .18, 1.3); s.Ambient = new[] { 165, 180, 220 };
        var c = new[] { 120, 135, 190, 255 }; s.Layer(98, .08, 340, 1, c); s.Layer(99, .16, 300, 1, c); s.Layer(37, .3, 235, 1, c); s.Layer(38, .42, 205, 1, c); s.Layer(39, .55, 175, 1, c);
        Trees(4, new[] { 17, 18, 12, 17 }, 80, 80, 3, 8, 14, new[] { 195, 205, 240, 255 });
        Piles(TileID.LargePiles, 26, 31, 0, 12);
        foreach (int dx in new[] { -34, -11, 11, 34 }) Campfire(dx, 0, 255, 175, 95);
        foreach (int dx in new[] { -46, -23, 0, 23, 46 }) Lamp(dx, 5, 150, 210, 255);
        Lanterns(170, 215, 255, 18, 9, 7); PlankTorches(9, 130, 200, 255); s.Breath("snow", 1.6);
    }
    static void Hallow(bool night)
    {
        s.Theme = "hallow"; Ground(Earth(TileID.HallowedGrass, TileID.Dirt, TileID.Pearlstone, 5), Back(WallID.HallowedGrassUnsafe, WallID.HallowUnsafe1), 7);
        Veins(10, 9, 7, TileID.Cobalt, TileID.Mythril, TileID.Adamantite); Veins(8, 6, 5, TileID.CrystalBlock); var holes = Hollows(6); Planks(night ? 30 : 3); Frame();
        InHollows(holes, 0, 5, 255, 170, 255, (TileID.Heart, 2, 2, 0, 0), (TileID.Containers, 2, 2, 36, 0));
        var c = night ? new[] { 130, 125, 200, 255 } : White;
        if (night) { NightSky(new[] { 18, 10, 48 }, new[] { 104, 66, 142 }); Moon(2, .72, .2, 1.3); s.Ambient = new[] { 178, 168, 220 }; }
        else { s.Day = true; s.SkyTop = new[] { 92, 128, 224 }; s.SkyBottom = new[] { 240, 200, 238 }; Sun(.8, .16); }
        if (night) { s.Layer(41, .08, 330, 1, c); s.Layer(102, .24, 290, 1, c); s.Layer(103, .38, 245, 1, c); s.Layer(104, .55, 215, 1, c); }
        else { s.Layer(41, .08, 330); s.Layer(29, .22, 270); s.Layer(261, .36, 250); s.Layer(262, .55, 190); }
        Trees(3, new[] { 3 }, 80, 140, 9, 6, 11, night ? new[] { 205, 200, 245, 255 } : White, false);
        Plants("Tiles_110", Cells(0, 5), .55); Plants("Tiles_110", Cells(6, 22), .3); Plants("Tiles_113", Cells(0, 7), .12, 32);
        foreach (int dx in new[] { -34, -11, 11, 34 }) Campfire(dx, 5, 235, 170, 255);
        foreach (int dx in new[] { -46, -23, 0, 23, 46 }) Lamp(dx, 7, 255, 220, 170);
        Lanterns(255, 180, 240, 21, 9, 7); PlankTorches(5, 255, 190, 255); s.Breath("petals", 1); s.Breath("spores", .3);
    }
    static void Steel(int boss)
    {
        s.Theme = "steel"; int kind = boss == NPCID.TheDestroyer ? 1 : boss == NPCID.SkeletronPrime ? 2 : 0;
        int plate = kind == 0 ? TileID.TinPlating : kind == 1 ? TileID.CopperPlating : TileID.Titanstone;
        var earth = Earth(TileID.Grass, TileID.Dirt, TileID.Stone);
        Ground((x, d) => Math.Abs(x - C) > Flat ? earth(x, d) : d == 0 ? TileID.GrayBrick : d == 1 ? plate : d < 5 ? ((x - C) % 12 == 0 ? TileID.IronBrick : d == 3 && Math.Abs(x - C) % 12 is > 3 and < 9 ? TileID.Cog : plate) : d == 5 ? TileID.GrayBrick : earth(x, d + 2),
            Back(WallID.DirtUnsafe, WallID.CaveUnsafe), 7);
        Veins(16, 9, 10, kind == 0 ? TileID.Cobalt : TileID.Mythril, TileID.Iron, TileID.Adamantite); var holes = Hollows(5, 10); Planks(kind == 0 ? 9 : kind == 1 ? 21 : 10); Frame();
        InHollows(holes, 0, 0, 255, 190, 110, (TileID.LargePiles, 3, 2, 22 * 54, 0));
        NightSky(kind == 2 ? new[] { 22, 8, 20 } : null, kind == 2 ? new[] { 84, 40, 66 } : kind == 1 ? new[] { 44, 52, 84 } : null); Moon(kind == 2 ? 0 : 3 + kind, kind == 1 ? .28 : .72, .2, 1.4);
        var c = kind == 2 ? new[] { 135, 100, 140, 255 } : Night;
        if (kind == 0) { s.Layer(7, .08, 330, 1, c); s.Layer(8, .15, 280, 1, c); s.Layer(53, .3, 255, 1, c); s.Layer(54, .42, 220, 1, c); s.Layer(55, .55, 185, 1, c); }
        else if (kind == 1) { s.Layer(93, .08, 350, 1, c); s.Layer(94, .18, 300, 1, c); s.Layer(278, .36, 245, 1, c); s.Layer(279, .54, 215, 1, c); }
        else { s.Layer(7, .08, 330, 1, c); s.Layer(90, .15, 280, 1, c); s.Layer(91, .3, 230, 1, c); s.Layer(92, .5, 210, 1, c); }
        for (int side = -1; side <= 1; side += 2) for (int i = 0; i < 5; i++) Tree(C + side * (51 + i * 8 + rnd.Next(4)), 7 + rnd.Next(6), 0, kind == 1 ? 16 : 0, 80, 80, 0, 3, new[] { 165, 175, 215, 255 });
        // Iron fences behind the walkway and girders up to the planks.
        for (int x = C - Flat; x <= C + Flat; x++) for (int y = F - 3; y < F; y++) Wall(x, y, WallID.IronFence);
        foreach (int dx in new[] { -36, -24, -12, 0, 12, 24, 36 }) for (int y = F - 5 * RowGap; y < F; y++) for (int i = 0; i < 2; i++) Wall(C + dx + i, y, kind == 0 ? WallID.TinPlating : kind == 1 ? WallID.CopperPlating : WallID.IronBrick);
        Frame();
        foreach (int dx in new[] { -42, -18, 18, 42 }) Lamp(dx, 4, 220, 235, 255);
        foreach (int dx in new[] { -31, -7, 7, 31 }) Campfire(dx, 0, 255, 170, 90);
        Lanterns(255, 205, 130, 2, 9, 7); PlankTorches(kind == 2 ? 2 : 0, 255, kind == 2 ? 100 : 190, kind == 2 ? 80 : 110); s.Breath("embers", .5); s.Breath("dust", .4);
    }
    // A brick front in the hills: towers with battlements, arched windows, banners. Outside it the forest at night.
    static void Dungeon(bool lunar)
    {
        s.Theme = lunar ? "dungeon_lunar" : "dungeon"; int brick = lunar ? TileID.PinkDungeonBrick : TileID.BlueDungeonBrick, crack = lunar ? TileID.CrackedPinkDungeonBrick : TileID.CrackedBlueDungeonBrick;
        int back = lunar ? WallID.PinkDungeonUnsafe : WallID.BlueDungeonUnsafe, slab = lunar ? WallID.PinkDungeonSlabUnsafe : WallID.BlueDungeonSlabUnsafe, tile = lunar ? WallID.PinkDungeonTileUnsafe : WallID.BlueDungeonTileUnsafe;
        var earth = Earth(TileID.Grass, TileID.Dirt, TileID.Stone);
        Ground((x, d) => Math.Abs(x - C) > Flat + 4 + Noise(d / 3.0, 5) * 3 ? earth(x, d) : d > 2 && Noise(x / 3.0, d / 2.0) > .8 ? crack : brick, (x, d) => Math.Abs(x - C) > Flat + 4 ? WallID.DirtUnsafe : Noise(x / 8.0, d / 6.0) > .5 ? slab : back, 7);
        var holes = Hollows(7); Planks(lunar ? 7 : 6);
        for (int x = C - 46; x <= C + 46; x++)
        {
            int a = Math.Abs(x - C), high = a <= 9 ? 38 : a <= 26 ? 24 : a <= 34 ? 31 : a <= 43 ? 15 : 0; if (high == 0) continue;
            if (x % 4 < 2) high += 2; bool pillar = a is 9 or 8 or 26 or 27 or 34 or 33 or 43 or 42;
            for (int y = F - high; y < F; y++)
            {
                int up = F - y, wx = a <= 7 ? a : Math.Abs((a - 18)) <= 4 ? Math.Abs(a - 18) : 99; bool arch = wx < 99 && (up is > 4 and < 14 || up is > 17 and < 23 || a <= 7 && up is > 26 and < 34);
                int head = up < 14 ? 14 - up : up < 23 ? 23 - up : 34 - up; if (arch && wx <= (head < 2 ? 0 : head < 4 ? 1 : 2)) { Wall(x, y, lunar ? WallID.PurpleStainedGlass : WallID.BlueStainedGlass); continue; }
                Wall(x, y, pillar ? tile : up % 12 < 2 ? slab : back);
            }
        }
        Frame(); InHollows(holes, 10, lunar ? 14 : 1, lunar ? 230 : 110, lunar ? 110 : 160, 255, (TileID.Containers, 2, 2, 2 * 36, 0), (TileID.LargePiles, 3, 2, 0, 0), (TileID.Bookcases, 3, 4, 54, 0));
        NightSky(lunar ? new[] { 14, 8, 44 } : null, lunar ? new[] { 92, 58, 140 } : null); Moon(lunar ? 4 : 0, .8, .17, 1.4);
        var c = lunar ? Dusk : Night; s.Layer(7, .08, 330, 1, c); s.Layer(8, .15, 280, 1, c); s.Layer(9, .3, 245, 1, c); s.Layer(10, .42, 215, 1, c); s.Layer(11, .55, 180, 1, c);
        for (int side = -1; side <= 1; side += 2) for (int i = 0; i < 5; i++) Tree(C + side * (54 + i * 8 + rnd.Next(4)), 7 + rnd.Next(6), 0, 0, 80, 80, 0, 3, new[] { 165, 175, 215, 255 });
        foreach (int dx in new[] { -34, -26, -9, 9, 26, 34 }) for (int k = 0; k < 2; k++) s.Thing(TileID.Banners, C + dx, F - 13 - k * 7, 1, 3, (10 + (Math.Abs(dx) + k) % 6) * 18, 0);
        foreach (int dx in new[] { -38, -30, -13, 13, 30, 38 }) { Torch(C + dx, F - 5, lunar ? 14 : 1, lunar ? 235 : 120, lunar ? 120 : 170, 255); }
        for (int i = 0; i < 6; i++) OnGround(TileID.Statues, new[] { -44, -29, -5, 4, 28, 43 }[i], 2, 3, new[] { 12, 17, 16, 16, 17, 12 }[i] * 36);
        foreach (int dx in new[] { -21, 19 }) Campfire(dx, lunar ? 10 : 7, 170, 120, 255); Piles(TileID.LargePiles, 0, 5, 0, 7);
        Lanterns(150, 190, 255, 2, 9, 7); PlankTorches(lunar ? 14 : 1, lunar ? 235 : 120, lunar ? 120 : 170, 255); s.Breath("dust", .8); if (lunar) s.Breath("spores", .5);
    }
    // Closed caves: a rough ceiling above the highest camera, walls with holes that show the far cave.
    static void Cavern(Func<int, int, int> rock, Func<int, int, int> wall, double holes)
    {
        s.Underground = true;
        for (int x = C - 105; x <= C + 105; x++)
        {
            int roof = F - 62 + (int)(Noise(x / 7.0, 21) * 12 - Noise(x / 2.5, 5) * 4);
            for (int y = F - 108; y < roof; y++) Put(x, y, rock(x, y));
            for (int y = F - 108; y < Top(x) + 2; y++) if (y < roof + 1 || y >= Top(x) - 1 || Noise(x / 13.0, y / 9.0) + .35 * Noise(x / 4.0, y / 3.0) > holes) Wall(x, y, wall(x, y));
        }
    }
    static void Vines(int type, double share)
    {
        for (int x = C - 100; x <= C + 100; x++)
        {
            if (rnd.NextDouble() > share) continue; int y = F - 75; while (y < F && Solid(x, y)) y++; if (y >= F - 45) continue; int n = 4 + rnd.Next(14);
            for (int i = 0; i < n; i++) s.Thing(type, x, y + i, 1, 1, rnd.Next(i == n - 1 ? 13 : 9) * 18, i == n - 1 ? 72 : rnd.Next(3) * 18);
        }
        foreach (var (left, right, y) in planks) for (int x = left; x <= right; x++) if (rnd.Next(4) == 0) for (int i = 0, n = 1 + rnd.Next(4); i < n; i++) if (!s.Decor.ContainsKey((x, y + 1 + i))) s.Thing(type, x, y + 1 + i, 1, 1, rnd.Next(9) * 18, i == n - 1 ? 72 : rnd.Next(3) * 18);
    }
    static void Hive()
    {
        s.Theme = "hive"; var mud = Earth(TileID.JungleGrass, TileID.Mud, TileID.Stone);
        Ground((x, d) => Math.Abs(x - C) > Flat + 6 ? mud(x, d) : d > 3 && Noise(x / 5.0, d / 3.0) > .72 ? TileID.HoneyBlock : d > 5 && Noise(x / 6.0, d / 4.0 + 30) > .74 ? TileID.CrispyHoneyBlock : TileID.Hive, (x, d) => Math.Abs(x - C) > Flat + 8 ? WallID.JungleUnsafe : WallID.HiveUnsafe, 10, 7);
        var holes = Hollows(7); Planks(24);
        Cavern((x, y) => Noise(x / 6.0, y / 5.0) > .7 ? TileID.HoneyBlock : TileID.Hive, (x, y) => Math.Abs(x - C) > 58 + Noise(y / 5.0, 2) * 10 ? WallID.JungleUnsafe : WallID.HiveUnsafe, .50); Frame();
        s.Day = true; s.SkyTop = new[] { 44, 34, 14 }; s.SkyBottom = new[] { 96, 72, 26 }; s.Ambient = new[] { 225, 205, 170 };
        s.Cave(154, .25, 1, new[] { 150, 135, 90, 255 }); s.Layer(222, .4, 330, 1, new[] { 190, 160, 90, 255 }); s.Layer(223, .55, 230, 1, new[] { 215, 185, 100, 255 });
        foreach (var (x, y) in holes) { s.Liquid(x - 3, y, 7, 1, "honey"); s.Light(x * 16, y * 16, 130, 255, 180, 60, .03); }
        foreach (int dx in new[] { -40, -20, 18, 38 }) OnGround(TileID.Larva, dx, 3, 3, 0);
        foreach (int dx in new[] { -30, -9, 8, 28 }) Campfire(dx, 0, 255, 180, 80);
        foreach (int dx in new[] { -46, -25, 0, 24, 46 }) Lamp(dx, 6, 255, 190, 100);
        for (int x = C - 60; x < C + 60; x += 3 + rnd.Next(4)) { int y = F - 75; while (y < F && Solid(x, y)) y++; if (y < F - 45) s.Thing(TileID.Stalactite, x, y, 1, 2, (9 + rnd.Next(3)) * 18, 0); }
        Vines(TileID.JungleVines, .12); Lanterns(255, 200, 90, 24, 9, 7); PlankTorches(0, 255, 190, 90); s.Breath("spores", .6); s.Breath("dust", .5);
    }
    static void Jungle()
    {
        s.Theme = "underground_jungle"; Ground(Earth(TileID.JungleGrass, TileID.Mud, TileID.Stone, 9), Back(WallID.JungleUnsafe, WallID.MudUnsafe), 11, 8);
        Veins(18, 9, 5, TileID.Chlorophyte, TileID.Chlorophyte, TileID.Mythril); var holes = Hollows(7); Planks(2);
        int[] walls = { WallID.JungleUnsafe, WallID.JungleUnsafe1, WallID.JungleUnsafe2, WallID.JungleUnsafe3 };
        Cavern((x, y) => Solid(x, y + 1) || Noise(x / 5.0, y / 4.0) > .3 ? TileID.Mud : TileID.Stone, (x, y) => walls[(int)(Noise(x / 11.0, y / 8.0) * 3.99)], .62);
        for (int x = C - 104; x <= C + 104; x++) for (int y = F - 80; y < F - 40; y++) if (Solid(x, y) && (!Main.tile[x, y + 1].HasTile || !Main.tile[x - 1, y].HasTile || !Main.tile[x + 1, y].HasTile)) Put(x, y, TileID.JungleGrass);
        Frame(); InHollows(holes, 7, 3, 120, 255, 120, (TileID.LifeFruit, 2, 2, 0, 0), (TileID.Containers, 2, 2, 10 * 36, 0));
        s.SkyTop = new[] { 10, 22, 16 }; s.SkyBottom = new[] { 24, 48, 30 }; s.Ambient = new[] { 175, 190, 165 };
        s.Cave(156, .2, 1, new[] { 130, 150, 125, 255 }); s.Layer(60, .38, 420, 1, new[] { 105, 135, 115, 255 }); s.Layer(61, .55, 300, 1, new[] { 130, 150, 120, 255 });
        Vines(TileID.JungleVines, .4); Plants("Tiles_61", Cells(0, 5), .55, 20, true); Plants("Tiles_61", Cells(6, 22), .3, 20, true); Plants("Tiles_74", Cells(0, 16), .15, 32, true);
        for (int i = 0; i < 16; i++) OnGround(TileID.PlantDetritus, -88 + rnd.Next(176), 3, 2, rnd.Next(9) * 54);
        foreach (int dx in new[] { -27, 25 }) { OnGround(TileID.PlanteraBulb, dx, 2, 2, 0); s.Light((C + dx + 1) * 16, F * 16 - 16, 150, 255, 120, 200, .1); }
        foreach (int dx in new[] { -34, -11, 11, 34 }) Campfire(dx, 13, 170, 255, 120);
        foreach (int dx in new[] { -45, -19, 0, 19, 45 }) Lamp(dx, 6, 255, 190, 110);
        Lanterns(255, 200, 120, 10, 9, 7); PlankTorches(3, 130, 255, 130); s.Breath("spores", 1.4); s.Breath("leaves", .3);
    }
    static void Temple()
    {
        s.Theme = "temple"; s.Underground = true; surface.Clear();
        for (int x = C - Out; x <= C + Out; x++) for (int y = F - 108; y < F + Deep; y++)
        {
            int a = Math.Abs(x - C), up = F - y; bool rock = up <= 0 || a > 62 || up > 66 - Math.Max(0, a - 40) / 2; Wall(x, y, up > 0 && a < 50 ? WallID.ObsidianBrickUnsafe : WallID.LihzahrdBrickUnsafe);
            if (rock) Put(x, y, TileID.LihzahrdBrick);
        }
        // Stairs up to the side walls, crossing beams, and temple brick columns between dark panels (a brown golem must stand out).
        for (int side = -1; side <= 1; side += 2) for (int i = 0; i < 12; i++) for (int k = 0; k <= i / 2; k++) { int x = C + side * (51 + i); Put(x, F - 1 - k, TileID.LihzahrdBrick); surface[x] = Math.Min(Top(x), F - 1 - k); }
        foreach (int dx in new[] { -50, -38, -26, -14, 13, 25, 37, 49 }) for (int y = F - 66; y < F; y++) for (int i = 0; i < 3; i++) Wall(C + dx + i, y, WallID.LihzahrdBrickUnsafe);
        foreach (int up in new[] { 16, 17, 38, 39, 58, 59 }) for (int x = C - 61; x <= C + 61; x++) Wall(x, F - up, WallID.LihzahrdBrickUnsafe);
        var holes = Hollows(8, 6); Planks(33); Frame();
        InHollows(holes, 28, 0, 255, 180, 90, (TileID.Containers, 2, 2, 16 * 36, 0), (TileID.LihzahrdAltar, 3, 2, 0, 0));
        s.SkyTop = new[] { 22, 12, 8 }; s.SkyBottom = new[] { 40, 24, 14 }; s.Ambient = new[] { 225, 205, 185 }; s.Cave(84, .3, 1, new[] { 120, 90, 70, 255 });
        foreach (int dx in new[] { -44, -32, -20, -8, 7, 19, 31, 43 }) { Torch(C + dx, F - 5, 0, 255, 180, 90, 200); Torch(C + dx, F - 27, 0, 255, 180, 90, 200); Torch(C + dx, F - 48, 0, 255, 180, 90, 200); }
        int n = 0; foreach (int dx in new[] { -47, -35, -23, 22, 34, 46 }) OnGround(TileID.Statues, dx, 2, 3, (43 + n++ % 3) * 36);
        OnGround(TileID.LihzahrdAltar, -1, 3, 2, 0); foreach (int dx in new[] { -41, -17, 16, 40 }) Lamp(dx, 8, 255, 185, 90); foreach (int dx in new[] { -29, -11, 11, 29 }) Campfire(dx, 0, 255, 170, 80);
        foreach (int dx in new[] { -32, -8, 7, 31 }) s.Thing(TileID.Banners, C + dx, F - 13, 1, 3, 0, 0);
        for (int i = 0; i < 10; i++) OnGround(TileID.Pots, -46 + rnd.Next(92), 2, 2, rnd.Next(3) * 36, 28 * 36);
        Lanterns(255, 190, 90, 19, 9, 7); PlankTorches(0, 255, 180, 90); s.Breath("embers", .7); s.Breath("dust", .8);
    }
    static void Ocean()
    {
        s.Theme = "ocean"; Ground((x, d) => d < 7 + Noise(x / 6.0, 40) * 5 ? TileID.Sand : d < 14 + Noise(x / 5.0, 44) * 4 ? (Noise(x / 4.0, d / 3.0) > .7 ? TileID.ShellPile : TileID.HardenedSand) : TileID.Sandstone, (x, d) => WallID.Sandstone, -11, 3);
        var holes = Hollows(6, 7); Planks(17); Frame();
        InHollows(holes, 25, 0, 255, 200, 120, (TileID.Containers, 2, 2, 17 * 36, 0), (TileID.LargePiles, 3, 2, 22 * 54, 0));
        s.Day = true; s.SkyTop = new[] { 50, 122, 214 }; s.SkyBottom = new[] { 190, 228, 246 }; Sun(.22, .16); s.Layer(112, .05, 390, 1, new[] { 255, 255, 255, 200 }); s.Layer(283, .12, 215); s.Layer(28, .3, 150, 1, new[] { 255, 255, 255, 235 });
        // Water stands on the falling shore, never in front of the ground: one box for each step of the sea floor.
        for (int x = C - 104, from = x; x <= C + 104; x++) if (x == C + 104 || Top(x + 1) != Top(from)) { if (Top(from) > F + 2) s.Liquid(from, F + 1, x - from + 1, Top(from) - F - 1, "water"); from = x + 1; }
        foreach (int dx in new[] { -44, -37, -29, -15, 14, 27, 36, 43 }) Palm(C + dx + rnd.Next(3), 9 + rnd.Next(7), 0, White);
        for (int i = 0; i < 26; i++) { int x = C - 46 + rnd.Next(92); s.Prop("Tiles_324", rnd.Next(3) * 22, rnd.Next(5) * 22, 20, 20, x * 16, F * 16 - 18); }
        for (int x = C - 95; x < C + 95; x++) if (Top(x) > F + 5 && rnd.Next(3) == 0) s.Prop("Tiles_81", rnd.Next(6) * 26, 0, 24, 26, x * 16 - 4, Top(x) * 16 - 24);
        foreach (int dx in new[] { -34, -11, 11, 34 }) Campfire(dx, 0, 255, 180, 100); foreach (int dx in new[] { -46, -22, 0, 22, 46 }) Lamp(dx, 0, 255, 190, 110);
        Lanterns(255, 220, 160, 25, 9, 7); PlankTorches(0, 255, 190, 110); s.Breath("bubbles", .5);
    }
    static void Moonfall()
    {
        s.Theme = "moon"; var earth = Earth(TileID.Grass, TileID.Dirt, TileID.Stone);
        Ground((x, d) => Math.Abs(x - C) > Flat ? earth(x, d) : d == 0 ? TileID.MarbleBlock : d < 3 ? TileID.LunarBrick : d == 3 ? TileID.MarbleBlock : Noise(x / 4.0, d / 3.0) > .8 ? TileID.LunarOre : earth(x, d + 2), Back(WallID.DirtUnsafe, WallID.CaveUnsafe), 8);
        Veins(18, 8, 6, TileID.LunarOre, TileID.LunarOre, TileID.Adamantite); var holes = Hollows(6, 8); Planks(29);
        foreach (int dx in new[] { -45, -33, -21, -9, 8, 20, 32, 44 })
        {
            int high = 14 + (int)(Hash(dx, 5) * 16);  // broken columns
            for (int y = F - high; y < F; y++) for (int i = 0; i < 2; i++) if (y > F - high || i == 0) Wall(C + dx + i, y, WallID.MarbleBlock);
            for (int i = -1; i < 3; i++) { Wall(C + dx + i, F - 1, WallID.MarbleBlock); if (high > 22) Wall(C + dx + i, F - high + 3, WallID.MarbleBlock); }
        }
        Frame(); InHollows(holes, 0, 14, 120, 255, 220, (TileID.Heart, 2, 2, 0, 0));
        NightSky(new[] { 4, 8, 20 }, new[] { 30, 78, 92 }); Moon(0, .5, .16, 2.2); s.Ambient = new[] { 150, 172, 190 };
        var c = new[] { 84, 118, 140, 255 }; s.Layer(7, .08, 330, 1, c); s.Layer(8, .15, 280, 1, c);
        LocalCache.Pillars("NR_Pillars", NPCID.LunarTowerSolar, NPCID.LunarTowerVortex, NPCID.LunarTowerNebula, NPCID.LunarTowerStardust);
        s.Layers.Add(new { sheet = "NR_Pillars", src = new[] { 0, 0, 1240, 400 }, parallax = .2, base_y = F * 16 - 70.0, scale = 1.0, repeat = true, color = new[] { 185, 195, 215, 255 } });
        s.Layer(53, .3, 245, 1, c); s.Layer(54, .42, 215, 1, c); s.Layer(55, .55, 180, 1, c);
        for (int side = -1; side <= 1; side += 2) for (int i = 0; i < 5; i++) Tree(C + side * (51 + i * 8 + rnd.Next(4)), 7 + rnd.Next(6), 0, 10, 80, 80, 0, 3, new[] { 150, 175, 200, 255 });
        foreach (int dx in new[] { -39, -15, 14, 38 }) Campfire(dx, 6, 110, 255, 220); foreach (int dx in new[] { -27, 0, 26 }) Lamp(dx, 4, 200, 245, 255);
        Lanterns(170, 240, 255, 2, 9, 7); PlankTorches(12, 110, 255, 210); s.Breath("dust", .8); s.Breath("spores", .4);
    }
}
