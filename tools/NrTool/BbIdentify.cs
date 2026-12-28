// bb-identify <BB|DS3> <data dir (dvdroot_ps4)> <chr ids, comma separated> <out.json>
// Finds where the given source characters are placed (every map/mapstudio/*.msb.dcx: MSBB for Bloodborne, MSB3 for the
// DARK SOULS III fixture) and joins each placement to its params: NpcParam (all fields, incl. moveAnimId ->
// MoveParam locomotion animations on Bloodborne), NpcThinkParam (logicId / battleGoalID = the AI goal to read) and
// the English names (msg/engus/*.msgbnd.dcx entries whose id is the NpcParam nameId). Read-only.
//
// ds3-gameparam <Data0.bdt> <out gameparam.parambnd.dcx>  (fixture only) DS3's encrypted regulation -> a plain BND4,
// the shape Bloodborne ships as param/gameparam/gameparam.parambnd.dcx.
using System.Text.Json;
using SoulsFormats;

static class BbIdentify
{
    static readonly JsonSerializerOptions Indented = new() { WriteIndented = true };

    static IBinder Binder(byte[] raw)
    {
        if (DCX.Is(raw)) raw = DCX.Decompress(raw, out _).ToArray();
        return System.Text.Encoding.ASCII.GetString(raw, 0, 4) == "BND4" ? BND4.Read(raw) : BND3.Read(raw);
    }

    // name -> PARAM with the game's Smithbox paramdef applied (null when absent or the layout does not match)
    public static Dictionary<string, PARAM> Params(string gameparam, string game, params string[] names)
    {
        var defs = Path.Combine(Directory.GetCurrentDirectory(), "Assets", "PARAM", game, "Defs");
        var result = new Dictionary<string, PARAM>();
        foreach (var f in Binder(File.ReadAllBytes(gameparam)).Files) {
            var name = Path.GetFileNameWithoutExtension(f.Name);
            if (!names.Contains(name)) continue;
            var param = PARAM.Read(f.Bytes.ToArray());
            var defPath = new[] { name, name + "Param", name.EndsWith("Param") ? name[..^5] : name }
                .Select(n => Path.Combine(defs, n + ".xml")).FirstOrDefault(File.Exists);
            if (defPath == null) throw new InvalidDataException($"{name}: no {game} paramdef");
            var def = PARAMDEF.XmlDeserialize(defPath);
            // Smithbox's XML defs leave DataVersion 0, so the careful check fails on the version alone: require the same
            // param type and the exact row size instead, then apply.
            if (def.ParamType == param.ParamType && def.GetRowSize() == param.DetectedSize) param.ApplyParamdef(def);
            else throw new InvalidDataException($"{name}: {game} paramdef {def.ParamType} v{def.DataVersion} ({def.GetRowSize()} bytes) does not match " +
                    $"param {param.ParamType} v{param.ParamdefDataVersion} ({param.DetectedSize} bytes per row)");
            result[name] = param;
        }
        return result;
    }

    static Dictionary<string, object> Row(PARAM? p, int id) =>
        p?.Rows.FirstOrDefault(r => r.ID == id) is { } row ? row.Cells.ToDictionary(c => c.Def.InternalName, c => (object)c.Value) : new();

    public static int Run(string game, string data, string chrList, string output)
    {
        if (game is not ("BB" or "DS3")) throw new ArgumentException("game must be BB or DS3");
        var wanted = chrList.Split(',', StringSplitOptions.RemoveEmptyEntries).ToHashSet(StringComparer.OrdinalIgnoreCase);
        var placements = new List<Dictionary<string, object>>();
        var maps = Directory.GetFiles(Path.Combine(data, "map", "mapstudio"), "*.msb.dcx").OrderBy(p => p).ToList();
        foreach (var path in maps) {
            dynamic msb = game == "BB" ? MSBB.Read(path) : MSB3.Read(path);
            foreach (dynamic e in msb.Parts.Enemies) {
                string model = e.ModelName;
                if (!wanted.Contains(model)) continue;
                placements.Add(new() { ["map"] = Path.GetFileName(path).Replace(".msb.dcx", ""), ["part"] = (string)e.Name, ["chr"] = model,
                    ["entity_id"] = (int)e.EntityID, ["npc_param"] = (int)e.NPCParamID, ["think_param"] = (int)e.ThinkParamID,
                    ["chara_init"] = (int)e.CharaInitID, ["talk_id"] = (int)e.TalkID,
                    ["position"] = new[] { (float)e.Position.X, (float)e.Position.Y, (float)e.Position.Z } });
            }
        }
        var gameparam = Path.Combine(data, "param", "gameparam", "gameparam.parambnd.dcx");
        var names = game == "BB" ? new[] { "NpcParam", "NpcThinkParam", "MoveParam" } : new[] { "NpcParam", "NpcThinkParam" };
        var ps = File.Exists(gameparam) ? Params(gameparam, game, names) : new();
        var texts = new Dictionary<int, List<string>>();
        foreach (var msg in Directory.Exists(Path.Combine(data, "msg", "engus")) ? Directory.GetFiles(Path.Combine(data, "msg", "engus"), "*.msgbnd.dcx") : [])
            foreach (var f in Binder(File.ReadAllBytes(msg)).Files.Where(f => f.Name.EndsWith(".fmg", StringComparison.OrdinalIgnoreCase)))
                foreach (var entry in FMG.Read(f.Bytes.ToArray()).Entries.Where(x => !string.IsNullOrEmpty(x.Text)))
                    (texts.TryGetValue(entry.ID, out var l) ? l : texts[entry.ID] = new()).Add($"{Path.GetFileNameWithoutExtension(f.Name)}: {entry.Text}");
        var npcs = placements.Select(p => (int)p["npc_param"]).Where(i => i > 0).Distinct().OrderBy(i => i).ToDictionary(i => i, i => {
            var row = Row(ps.GetValueOrDefault("NpcParam"), i);
            var moveId = row.TryGetValue("moveAnimId", out var m) ? Convert.ToInt32(m) : -1;
            var nameId = row.TryGetValue("nameId", out var n) ? Convert.ToInt32(n) : -1;
            return (object)new { fields = row, name = texts.GetValueOrDefault(nameId), move = moveId > 0 ? Row(ps.GetValueOrDefault("MoveParam"), moveId) : null };
        });
        var thinks = placements.Select(p => (int)p["think_param"]).Where(i => i > 0).Distinct().OrderBy(i => i)
            .ToDictionary(i => i, i => Row(ps.GetValueOrDefault("NpcThinkParam"), i));
        File.WriteAllText(output, JsonSerializer.Serialize(new { game, maps_scanned = maps.Count, params_found = ps.Keys, characters = wanted,
            placements, npc_params = npcs, think_params = thinks }, Indented));
        Console.WriteLine($"{placements.Count} placement(s) of {string.Join(",", wanted)} in {maps.Count} map(s); params {string.Join(",", ps.Keys)} -> {output}");
        return 0;
    }

    public static int Ds3GameParam(string regulation, string output)
    {
        var bnd = SFUtil.DecryptDS3Regulation(regulation);
        bnd.Compression = DCX.Type.None;  // the decrypted binder keeps its own DCX setting; compress exactly once
        File.WriteAllBytes(output, DCX.Compress(bnd.Write(), DCX.Type.DCX_DFLT_10000_44_9).ToArray());
        Console.WriteLine($"{bnd.Files.Count} param file(s) -> {output}");
        return 0;
    }

    // ds2-regulation <enc_regulation.bnd.dcx> <out dir>: DARK SOULS II SotFS regulation (AES, SoulsFormats key) -> its
    // loose .param files (EnemyParam, EnemyBehaviorParam, AttackParam, ...), read-only source data for tools/ds2.
    public static int Ds2Regulation(string regulation, string outDir)
    {
        var bnd = SFUtil.DecryptDS2Regulation(regulation);
        Directory.CreateDirectory(outDir);
        foreach (var f in bnd.Files)
            File.WriteAllBytes(Path.Combine(outDir, Path.GetFileName(f.Name.Replace('\\', '/'))), f.Bytes.ToArray());
        Console.WriteLine($"{bnd.Files.Count} param file(s) -> {outDir}");
        return 0;
    }

    // ds3-msb-sounds <map/mapstudio dir> <out.json>: every MSB3 sound region (entity id, sound type, sound id) and every
    // enemy placement's entity id, read-only. DS3 boss music is a BGM sound region the event scripts enable by entity.
    // ds2-msb-sounds <dir of mNN_NN_00_00.msb> <out.json>: DARK SOULS II sound regions (BGM / environment sound ids)
    public static int Ds2MsbSounds(string mapDir, string output)
    {
        var rows = new List<object>();
        foreach (var path in Directory.GetFiles(mapDir, "*.msb").OrderBy(p => p)) {
            var map = Path.GetFileNameWithoutExtension(path);
            try {
                var msb = MSB2.Read(path);
                foreach (var r in msb.Regions.Sounds)
                    rows.Add(new { map, name = r.Name, sound_type = r.SoundType, sound_id = r.SoundID,
                                   position = new[] { r.Position.X, r.Position.Y, r.Position.Z } });
            } catch (Exception e) { Console.Error.WriteLine($"{map}: {e.GetType().Name}: {e.Message}"); }
        }
        File.WriteAllText(output, JsonSerializer.Serialize(rows, Indented));
        Console.WriteLine($"{rows.Count} sound region(s) -> {output}");
        return 0;
    }

    public static int Ds3MsbSounds(string mapDir, string output)
    {
        var rows = new List<object>();
        foreach (var path in Directory.GetFiles(mapDir, "*.msb.dcx").OrderBy(p => p)) {
            var msb = MSB3.Read(path);
            var map = Path.GetFileName(path).Replace(".msb.dcx", "");
            foreach (var r in msb.Regions.Sounds)
                rows.Add(new { map, name = r.Name, entity_id = r.EntityID, sound_type = r.SoundType.ToString(), sound_id = r.SoundID });
        }
        File.WriteAllText(output, JsonSerializer.Serialize(rows, Indented));
        Console.WriteLine($"{rows.Count} sound region(s) -> {output}");
        return 0;
    }
}
