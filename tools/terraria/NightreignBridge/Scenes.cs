using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using Terraria;
using Terraria.ID;

namespace NightreignBridge;

// What a boss's arena shows besides solid tiles, and scene.json (docs/TERRARIA_SCENE.md). Lengths in source pixels, y down.
// Furniture and plants are pictures only (Decor, props): they never stand in the world, so no boss can be caught by them.
public sealed class Scene
{
    public string Theme = "forest"; public bool Day, Stars, Underground;
    public int[] SkyTop = { 60, 120, 215 }, SkyBottom = { 175, 210, 245 }, Ambient = { 255, 255, 255 };
    public object Body;
    public readonly List<object> Glows = new(), Layers = new(), Props = new(), Liquids = new(), Air = new();
    public readonly Dictionary<(int, int), (ushort type, short fx, short fy)> Decor = new();

    public void Light(double x, double y, int radius, int r, int g, int b, double flicker = .08) => Glows.Add(new { x, y, radius, color = new[] { r, g, b }, flicker });
    // `top`: how far above the floor the picture's first drawn row stands while the camera rests.
    public void Layer(int sheet, double parallax, int top, double scale = 1, int[] color = null)
    {
        var (w, h, first) = LocalCache.Measure("Background_" + sheet); if (w == 0) return;
        double bottom = Arena.Floor * 16 - top + (h - first) * scale;
        Layers.Add(new { sheet = "Background_" + sheet, src = new[] { 0, 0, w, h }, parallax, base_y = bottom, scale, repeat = true, color = color ?? new[] { 255, 255, 255, 255 } });
        LocalCache.Texture("Background_" + sheet);
    }
    // A cave's back: rows of one of the game's underground pictures, from far above the arena to below its floor.
    public void Cave(int sheet, double parallax, double scale, int[] color)
    {
        var (w, h, _) = LocalCache.Measure("Background_" + sheet); if (w == 0) return;
        for (double y = Arena.Floor * 16 + 400; y > Arena.Floor * 16 - 1300; y -= h * scale)
            Layers.Add(new { sheet = "Background_" + sheet, src = new[] { 0, 0, w, h }, parallax, base_y = Math.Round(y), scale, repeat = true, color });
        LocalCache.Texture("Background_" + sheet);
    }
    public void Prop(string sheet, int sx, int sy, int w, int h, double x, double y, bool front = false, int[] color = null, double sway = 0)
    {
        Props.Add(new { sheet, src = new[] { sx, sy, w, h }, x, y, layer = front ? "front" : "back", color = color ?? new[] { 255, 255, 255, 255 }, sway }); LocalCache.Texture(sheet);
    }
    public void Liquid(int x, int y, int w, int h, string kind) => Liquids.Add(new { x = x * 16, y = y * 16 + 6, w = w * 16, h = h * 16 - 6, kind });
    public void Breath(string kind, double rate) => Air.Add(new { kind, rate });
    // Furniture on tiles: x,y = its top left tile, frames 18 apart as in the game's sheets.
    public void Thing(int type, int x, int y, int w, int h, int fx, int fy)
    {
        for (int i = 0; i < w; i++) for (int j = 0; j < h; j++)
            if (!Main.tile[x + i, y + j].HasTile) Decor[(x + i, y + j)] = ((ushort)type, (short)(fx + 18 * i), (short)(fy + 18 * j));
        LocalCache.Texture("Tiles_" + type);
    }

    public void Write(int boss)
    {
        var cache = Environment.GetEnvironmentVariable("NR_CACHE"); if (cache == null) return;
        var text = JsonSerializer.Serialize(new
        {
            schema = 1, boss, theme = Theme, day = Day, floor_y = Arena.Floor * 16, centre_x = Arena.Centre * 16, half_width = Arena.Width * 8,
            sky = new { top = SkyTop, bottom = SkyBottom, stars = Stars, body = Body }, light = new { ambient = Ambient, glow = Glows },
            backgrounds = Layers, props = Props, liquid = Liquids, ambient = Air, missing = LocalCache.Missing(),
        });
        var file = Path.Combine(cache, "scene.json"); File.WriteAllText(file + ".tmp", text); File.Move(file + ".tmp", file, true);
    }
}
