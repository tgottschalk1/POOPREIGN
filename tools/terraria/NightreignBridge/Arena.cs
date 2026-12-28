using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using Terraria;
using Terraria.ID;

namespace NightreignBridge;

// Where the fight stands: the boss's biome (Scenes), an exporter snapshot (.arena.json) set into our world, or a rectangle of the
// loaded .wld (NR_ARENA_RECT = left,top,width,height; NR_ARENA_ENTRY = x,y of the tile under the player's feet).
public static class Arena
{
    public static int Centre = 280, Floor, Left, Top, Width, Height;
    public static Scene Scene; public static int Boss = -1;
    const int HalfTiles = 100, AirTiles = 110, Surface = 323; static double ground;

    static int[] Numbers(string name) => (Environment.GetEnvironmentVariable(name) ?? "").Split(',', StringSplitOptions.RemoveEmptyEntries).Select(int.Parse).ToArray();

    public static void Build(int boss)
    {
        // The generated world differs from PC to PC; the arena stands at the same place in all of them.
        ground = Surface; Main.rockLayer = Math.Max(Main.rockLayer, Surface + 40);
        Boss = boss; Scene = null;
        var rect = Numbers("NR_ARENA_RECT"); var entry = Numbers("NR_ARENA_ENTRY"); var file = Environment.GetEnvironmentVariable("NR_ARENA");
        if (rect.Length == 4 && entry.Length == 2) { (Left, Top, Width, Height) = (rect[0], rect[1], rect[2], rect[3]); Centre = Left + Width / 2; Floor = entry[1]; }
        else if (!string.IsNullOrEmpty(file)) Import(file);
        else Biome(boss);
        Left = Math.Max(1, Left); Top = Math.Max(1, Top); Width = Math.Min(Width, Main.maxTilesX - 1 - Left); Height = Math.Min(Height, Main.maxTilesY - 1 - Top);
        Dump();
        LocalCache.Finish(20000);
        (Scene ?? new Scene { Day = true, Theme = "own" }).Write(boss);
    }
    static void Clear(int left, int top, int right, int bottom)
    { for (int x = Math.Max(1, left); x < right; x++) for (int y = Math.Max(41, top); y < bottom; y++) Main.tile[x, y].ClearEverything(); }

    static void Biome(int boss)
    {
        Floor = (int)ground - 60; Clear(Centre - HalfTiles - 60, Floor - AirTiles, Centre + HalfTiles + 61, Floor + 40);
        (Left, Top, Width, Height) = (Centre - HalfTiles, Floor - AirTiles, HalfTiles * 2, AirTiles + 26);
        Scene = Scenes.Build(boss);
        // Plantera, Golem and the Queen Bee rage above ground; their arenas count as caves.
        Main.worldSurface = Scene.Underground ? Math.Max(20, Top - 30) : ground;
    }

    static void Import(string file)
    {
        using var doc = JsonDocument.Parse(File.ReadAllBytes(file)); var j = doc.RootElement; var b = j.GetProperty("bounds");
        Width = b.GetProperty("width").GetInt32(); Height = b.GetProperty("height").GetInt32();
        int entryRow = j.GetProperty("entry").GetProperty("feet_y_pixels").GetInt32() / 16;
        Floor = (int)ground - 60; Left = Math.Max(45, Centre - Width / 2); Centre = Left + Width / 2; Top = Floor - entryRow;
        if (Top < 45) { Floor += 45 - Top; Top = 45; }
        if (Left + Width >= Main.maxTilesX - 45 || Top + Height >= Main.maxTilesY - 45) throw new InvalidDataException("arena does not fit the worker's world");
        Clear(Left - 60, Top - 40, Left + Width + 60, Top + Height);
        // Type numbers differ between mod sets: go by the recorded names.
        var tiles = j.GetProperty("tile_types").EnumerateArray().ToDictionary(t => t.GetProperty("runtime_id").GetInt32(), t => Id(t.GetProperty("name").GetString(), true));
        var walls = j.GetProperty("wall_types").EnumerateArray().ToDictionary(t => t.GetProperty("runtime_id").GetInt32(), t => Id(t.GetProperty("name").GetString(), false));
        int y = Top;
        foreach (var row in j.GetProperty("rows").EnumerateArray())
        {
            int x = Left;
            foreach (var run in row.EnumerateArray())
            {
                var v = run.EnumerateArray().Select(e => e.GetInt32()).ToArray();
                for (int i = 0; i < v[0]; i++, x++)
                {
                    var t = Main.tile[x, y];
                    if (v[1] != 0 && tiles.TryGetValue(v[2], out int type) && type >= 0)
                    { t.HasTile = true; t.TileType = (ushort)type; t.TileFrameX = (short)v[3]; t.TileFrameY = (short)v[4]; t.IsActuated = v[8] != 0; t.Slope = (SlopeType)v[9]; t.IsHalfBlock = v[10] != 0; }
                    if (v[5] != 0 && walls.TryGetValue(v[5], out int wall) && wall > 0) { t.WallType = (ushort)wall; t.WallFrameX = v[6]; t.WallFrameY = v[7]; }
                    t.LiquidAmount = (byte)v[11]; t.LiquidType = v[12];
                }
            }
            y++;
        }
    }
    static int Id(string name, bool tile)
    {
        var s = name.StartsWith("Terraria/") ? name[9..] : name;
        if (int.TryParse(s, out int n)) return n;
        if ((tile ? TileID.Search : WallID.Search).TryGetId(s, out int id)) return id;
        Console.WriteLine($"bridge: arena {(tile ? "tile" : "wall")} {name} is not loaded, left out"); return -1;
    }

    // arena.bin: "NRAR", left, top, width, height, then 14 bytes a tile (src/lab/terraria_core.hpp ArenaTile).
    static void Dump()
    {
        var cache = Environment.GetEnvironmentVariable("NR_CACHE"); if (cache == null) return;
        Directory.CreateDirectory(cache); var file = Path.Combine(cache, "arena.bin"); using (var o = new BinaryWriter(File.Create(file + ".tmp")))
        {
        o.Write(0x5241524E); o.Write(Left); o.Write(Top); o.Write(Width); o.Write(Height);
        for (int y = Top; y < Top + Height; y++)
            for (int x = Left; x < Left + Width; x++)
            {
                var t = Main.tile[x, y]; bool has = t.HasTile && !t.IsTileInvisible;
                if (!t.HasTile && Scene != null && Scene.Decor.TryGetValue((x, y), out var d))
                {
                    o.Write((ushort)(d.type + 1)); o.Write((ushort)t.WallType); o.Write(d.fx); o.Write(d.fy); o.Write((short)t.WallFrameX); o.Write((short)t.WallFrameY); o.Write((ushort)0);
                    if (t.WallType > 0) LocalCache.Texture("Wall_" + t.WallType);
                    continue;
                }
                o.Write((ushort)(has ? t.TileType + 1 : 0)); o.Write((ushort)(t.IsWallInvisible ? 0 : t.WallType));
                o.Write(t.TileFrameX); o.Write(t.TileFrameY); o.Write((short)t.WallFrameX); o.Write((short)t.WallFrameY);
                o.Write((byte)(!t.HasTile || t.IsActuated ? 0 : Main.tileSolidTop[t.TileType] ? 2 : Main.tileSolid[t.TileType] ? 1 : 0));
                o.Write((byte)((int)t.Slope | (t.IsHalfBlock ? 8 : 0)));
                if (has) LocalCache.Texture("Tiles_" + t.TileType);
                if (t.WallType > 0) LocalCache.Texture("Wall_" + t.WallType);
            }
        }
        File.Move(file + ".tmp", file, true);
    }
}
