using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.RegularExpressions;
using Terraria;
using Terraria.ID;
using Terraria.ModLoader;

namespace NightreignArenaExporter;

public sealed class NightreignArenaExporter : Mod { }

public sealed class ArenaSelection : ModSystem
{
    internal static (int X, int Y)? First, Second, Entry;
    public override void OnWorldLoad() => Clear();
    public override void OnWorldUnload() => Clear();
    private static void Clear() { First = Second = Entry = null; }
}

public sealed class ArenaExportCommand : ModCommand
{
    public override string Command => "nrarena";
    public override CommandType Type => CommandType.Chat;
    public override string Usage => "/nrarena corner1 | corner2 | entry | status | export <name>";
    public override string Description => "Select and export a read-only arena tile snapshot.";

    public override void Action(CommandCaller caller, string input, string[] args)
    {
        if (Main.netMode != NetmodeID.SinglePlayer)
            throw new UsageException("Export from a single-player world copy.");
        if (args.Length == 0) throw new UsageException(Usage);
        var point = ((int)(caller.Player.Center.X / 16), (int)(caller.Player.Bottom.Y / 16));
        switch (args[0]) {
            case "corner1": ArenaSelection.First = point; break;
            case "corner2": ArenaSelection.Second = point; break;
            case "entry": ArenaSelection.Entry = point; break;
            case "status": break;
            case "export":
                if (args.Length != 2 || !Regex.IsMatch(args[1], @"^[a-z0-9][a-z0-9_-]{0,63}$"))
                    throw new UsageException("Use /nrarena export <name>, with letters, numbers, underscores or hyphens.");
                try { caller.Reply("Arena snapshot: " + Export(args[1])); }
                catch (IOException error) { throw new UsageException("Export failed: " + error.Message); }
                catch (UnauthorizedAccessException error) { throw new UsageException("Export failed: " + error.Message); }
                return;
            default: throw new UsageException(Usage);
        }
        caller.Reply($"Corner 1: {ArenaSelection.First}; corner 2: {ArenaSelection.Second}; entry: {ArenaSelection.Entry}");
    }

    private static int[] TileValues(Tile tile) => new[] {
        1, tile.HasTile ? 1 : 0, tile.TileType, tile.TileFrameX, tile.TileFrameY,
        tile.WallType, tile.WallFrameX, tile.WallFrameY,
        tile.IsActuated ? 1 : 0, (int)tile.Slope, tile.IsHalfBlock ? 1 : 0,
        tile.LiquidAmount, tile.LiquidType, tile.TileColor, tile.WallColor,
        tile.RedWire ? 1 : 0, tile.BlueWire ? 1 : 0, tile.GreenWire ? 1 : 0, tile.YellowWire ? 1 : 0,
        tile.HasActuator ? 1 : 0, tile.IsTileInvisible ? 1 : 0, tile.IsWallInvisible ? 1 : 0,
        tile.IsTileFullbright ? 1 : 0, tile.IsWallFullbright ? 1 : 0
    };

    private static bool Same(int[] left, int[] right)
    {
        for (int i = 1; i < left.Length; i++) if (left[i] != right[i]) return false;
        return true;
    }

    private static string Export(string label)
    {
        if (ArenaSelection.First is not { } a || ArenaSelection.Second is not { } b || ArenaSelection.Entry is not { } entry)
            throw new UsageException("Set corner1, corner2 and entry first. Select the rectangle by standing at each corner.");
        int left = Math.Min(a.X, b.X), top = Math.Min(a.Y, b.Y);
        int width = Math.Abs(a.X - b.X) + 1, height = Math.Abs(a.Y - b.Y) + 1;
        if (left < 1 || top < 1 || left + width >= Main.maxTilesX - 1 || top + height >= Main.maxTilesY - 1 ||
            (long)width * height > 1048576)
            throw new UsageException("Select an interior rectangle of at most 1,048,576 tiles.");
        if (entry.X < left || entry.X >= left + width || entry.Y < top || entry.Y >= top + height)
            throw new UsageException("The entry must be inside the selected rectangle.");
        var tiles = new SortedSet<int>(); var walls = new SortedSet<int>();
        var rows = new List<List<int[]>>(height);
        for (int y = top; y < top + height; y++) {
            var row = new List<int[]>();
            for (int x = left; x < left + width; x++) {
                Tile tile = Main.tile[x, y];
                if (tile.HasTile) tiles.Add(tile.TileType);
                if (tile.WallType != WallID.None) walls.Add(tile.WallType);
                int[] values = TileValues(tile);
                if (row.Count > 0 && Same(row[^1], values)) row[^1][0]++;
                else row.Add(values);
            }
            rows.Add(row);
        }
        var tileTypes = tiles.Select(id => new {
            runtime_id = id,
            name = TileLoader.GetTile(id)?.FullName ?? "Terraria/" + (TileID.Search.GetName(id) ?? id.ToString()),
            solid = Main.tileSolid[id], solid_top = Main.tileSolidTop[id], frame_important = Main.tileFrameImportant[id]
        }).ToArray();
        var wallTypes = walls.Select(id => new {
            runtime_id = id,
            name = WallLoader.GetWall(id)?.FullName ?? "Terraria/" + (WallID.Search.GetName(id) ?? id.ToString())
        }).ToArray();
        var snapshot = new {
            schema = 1, label, exported_utc = DateTime.UtcNow.ToString("O"),
            purpose = "Arena tile snapshot only; Nightreign runtime and asset conversion are not implemented",
            source_world = Main.worldName, source_world_path = Main.ActiveWorldFileData.Path,
            source_is_cloud_save = Main.ActiveWorldFileData.IsCloudSave,
            source_tile_pixels = 16,
            bounds = new { left, top, width, height },
            entry = new { x_pixels = entry.X * 16 - left * 16, feet_y_pixels = entry.Y * 16 - top * 16 },
            world = new { width = Main.maxTilesX, height = Main.maxTilesY, game_mode = Main.GameMode,
                world_surface = Main.worldSurface, rock_layer = Main.rockLayer, day_time = Main.dayTime, time = Main.time,
                hard_mode = Main.hardMode, world_seed = Main.ActiveWorldFileData.SeedText },
            mods = ModLoader.Mods.Select(mod => new { name = mod.Name, version = mod.Version.ToString() }).ToArray(),
            tile_types = tileTypes, wall_types = wallTypes,
            row_encoding = "Horizontal runs; each run uses fields in tile_fields; run lengths sum to bounds.width",
            tile_fields = new[] { "run_length", "has_tile", "tile_type", "tile_frame_x", "tile_frame_y",
                "wall_type", "wall_frame_x", "wall_frame_y", "actuated", "slope", "half_block",
                "liquid_amount", "liquid_type", "tile_paint", "wall_paint", "wire_red", "wire_blue", "wire_green", "wire_yellow",
                "actuator", "tile_invisible", "wall_invisible", "tile_fullbright", "wall_fullbright" },
            rows,
            limitations = new[] { "Keep the original .wld and matching .twld: this snapshot does not serialize every mod's world data.",
                "Sprites, animated tiles, shaders, lighting, wiring simulation and boss AI require the future importer/runtime." }
        };
        string directory = Path.Combine(Main.SavePath, "NightreignExports");
        Directory.CreateDirectory(directory);
        string path = Path.Combine(directory, label + "-" + DateTime.UtcNow.ToString("yyyyMMdd-HHmmss-fffffff") + ".arena.json");
        // CreateNew preserves any previous export, including another process's.
        using var stream = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None);
        JsonSerializer.Serialize(stream, snapshot, new JsonSerializerOptions { WriteIndented = true });
        return path;
    }
}
