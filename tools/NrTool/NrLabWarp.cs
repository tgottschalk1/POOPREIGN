using System.Text.Json;
using SoulsFormats;

// nr-lab-warp <native common.emevd.dcx> <spec.json> <out common.emevd.dcx>: Boss Lab test-arena warps. Per spec entry
// one restarting event: wait until the local player has the trigger SpEffect (4[05]), WarpToMap(area, block, 0, 0,
// default start) (2003[14], the argument layout of every native return-to-Roundtable warp), wait 5 s (the trigger
// lasts 1.5 s, so one warp per application), restart. The constructor starts each event first; native events stay.
static class NrLabWarp
{
    static byte[] Bytes(params object[] parts)
    {
        using var ms = new MemoryStream();
        using var w = new BinaryWriter(ms);
        foreach (var p in parts)
            switch (p)
            {
                case byte b: w.Write(b); break;
                case sbyte s: w.Write(s); break;
                case int i: w.Write(i); break;
                case uint u: w.Write(u); break;
                case float f: w.Write(f); break;
                case short h: w.Write(h); break;
                default: throw new ArgumentException("unsupported argument " + p.GetType());
            }
        return ms.ToArray();
    }

    public static int Run(string input, string specPath, string output)
    {
        var events = EMEVD.Read(input);
        using var spec = JsonDocument.Parse(File.ReadAllText(specPath));
        var ctor = events.Events.Single(e => e.ID == 0);
        var starts = new List<EMEVD.Instruction>();
        foreach (var w in spec.RootElement.GetProperty("warps").EnumerateArray())
        {
            long id = w.GetProperty("event").GetInt64();
            if (events.Events.Any(e => e.ID == id)) throw new InvalidDataException($"event {id} already exists in common.emevd");
            int effect = w.GetProperty("speffect").GetInt32();
            byte area = w.GetProperty("area").GetByte(), block = w.GetProperty("block").GetByte();
            var ev = new EMEVD.Event(id, EMEVD.Event.RestBehaviorType.Default);
            // IfCharacterSpecialEffectState(MAIN, PLAYER 10000, effect, has, comparison 1, count 0)
            ev.Instructions.Add(new EMEVD.Instruction(4, 5, Bytes((sbyte)0, (byte)0, (byte)0, (byte)0, 10000u, effect, (byte)1, (byte)1, (short)0, 0f)));
            // lab arena flag (quiets the arena's fight music, see NrLabQuiet): on for arenas, off for the way back
            if (w.TryGetProperty("lab_flag", out var lf))
                ev.Instructions.Add(new EMEVD.Instruction(2003, 66, Bytes((byte)0, (byte)0, (byte)0, (byte)0, lf.GetUInt32(),
                    (byte)(w.GetProperty("flag_on").GetBoolean() ? 1 : 0), (byte)0, (byte)0, (byte)0)));
            // WarpToMap(area, block, 0, 0, player start 0 = the map's default start, 0)
            ev.Instructions.Add(new EMEVD.Instruction(2003, 14, Bytes(area, block, (byte)0, (byte)0, 0u, 0)));
            // WaitFixedTimeSeconds(5)
            ev.Instructions.Add(new EMEVD.Instruction(1001, 0, Bytes(5f)));
            // Return(Restart)
            ev.Instructions.Add(new EMEVD.Instruction(1000, 4, Bytes((byte)1, (byte)0, (byte)0, (byte)0)));
            events.Events.Add(ev);
            starts.Add(new EMEVD.Instruction(2000, 0, Bytes(0, (uint)id, 0u)));
        }
        // "awards" (tools/weapons/er_weapons.py): wait for the trigger SpEffect, AwardItemLot(lot) (2003[4], as the
        // native m11 events use it), wait 5 s, restart. The Boss Lab applies the trigger with `speffect <id>`.
        if (spec.RootElement.TryGetProperty("awards", out var awards))
            foreach (var w in awards.EnumerateArray())
            {
                long id = w.GetProperty("event").GetInt64();
                if (events.Events.Any(e => e.ID == id)) throw new InvalidDataException($"event {id} already exists in common.emevd");
                int effect = w.GetProperty("speffect").GetInt32();
                var ev = new EMEVD.Event(id, EMEVD.Event.RestBehaviorType.Default);
                ev.Instructions.Add(new EMEVD.Instruction(4, 5, Bytes((sbyte)0, (byte)0, (byte)0, (byte)0, 10000u, effect, (byte)1, (byte)1, (short)0, 0f)));
                ev.Instructions.Add(new EMEVD.Instruction(2003, 4, Bytes(w.GetProperty("lot").GetInt32())));
                ev.Instructions.Add(new EMEVD.Instruction(1001, 0, Bytes(5f)));
                ev.Instructions.Add(new EMEVD.Instruction(1000, 4, Bytes((byte)1, (byte)0, (byte)0, (byte)0)));
                events.Events.Add(ev);
                starts.Add(new EMEVD.Instruction(2000, 0, Bytes(0, (uint)id, 0u)));
            }
        // "clears": the lab arena flag goes off every time the player is in the given map (the Hold), however they got back:
        // IfPlayerInMap (3[08]), flag off, wait until they left it, restart. Without it, leaving an arena other than through
        // the Boss Lab's way back would silence the music of a real expedition's Nightlord.
        if (spec.RootElement.TryGetProperty("clears", out var clears))
            foreach (var w in clears.EnumerateArray())
            {
                long id = w.GetProperty("event").GetInt64();
                if (events.Events.Any(e => e.ID == id)) throw new InvalidDataException($"event {id} already exists in common.emevd");
                byte area = w.GetProperty("area").GetByte(), block = w.GetProperty("block").GetByte();
                var ev = new EMEVD.Event(id, EMEVD.Event.RestBehaviorType.Default);
                ev.Instructions.Add(new EMEVD.Instruction(3, 8, Bytes((sbyte)0, (byte)1, area, block, 0)));
                ev.Instructions.Add(new EMEVD.Instruction(2003, 66, Bytes(0, w.GetProperty("flag").GetUInt32(), 0)));
                ev.Instructions.Add(new EMEVD.Instruction(3, 8, Bytes((sbyte)0, (byte)0, area, block, 0)));
                ev.Instructions.Add(new EMEVD.Instruction(1000, 4, Bytes((byte)1, (byte)0, (byte)0, (byte)0)));
                events.Events.Add(ev);
                starts.Add(new EMEVD.Instruction(2000, 0, Bytes(0, (uint)id, 0u)));
            }
        // "keep_off": while the player is in the given map (the Hold) this flag goes off again whenever something sets it
        if (spec.RootElement.TryGetProperty("keep_off", out var keep))
            foreach (var w in keep.EnumerateArray())
            {
                long id = w.GetProperty("event").GetInt64();
                if (events.Events.Any(e => e.ID == id)) throw new InvalidDataException($"event {id} already exists in common.emevd");
                byte area = w.GetProperty("area").GetByte(), block = w.GetProperty("block").GetByte();
                uint flag = w.GetProperty("flag").GetUInt32();
                var ev = new EMEVD.Event(id, EMEVD.Event.RestBehaviorType.Default);
                ev.Instructions.Add(new EMEVD.Instruction(3, 8, Bytes((sbyte)0, (byte)1, area, block, 0)));
                ev.Instructions.Add(new EMEVD.Instruction(3, 0, Bytes((sbyte)0, (byte)1, (byte)0, (byte)0, flag)));   // IfEventFlag(MAIN, on)
                ev.Instructions.Add(new EMEVD.Instruction(2003, 66, Bytes(0, flag, 0)));
                ev.Instructions.Add(new EMEVD.Instruction(1001, 0, Bytes(1f)));
                ev.Instructions.Add(new EMEVD.Instruction(1000, 4, Bytes((byte)1, (byte)0, (byte)0, (byte)0)));
                events.Events.Add(ev);
                starts.Add(new EMEVD.Instruction(2000, 0, Bytes(0, (uint)id, 0u)));
            }
        ctor.Instructions.InsertRange(0, starts);
        foreach (var p in ctor.Parameters) p.InstructionIndex += starts.Count;
        events.Write(output);
        var check = EMEVD.Read(output);
        if (check.Events.Count != events.Events.Count || check.Events.Single(e => e.ID == 0).Instructions.Count != ctor.Instructions.Count)
            throw new InvalidDataException("lab warp events did not round-trip");
        Console.WriteLine($"common.emevd: {starts.Count} Boss Lab warp / award event(s) added");
        return 0;
    }
}

// nr-lab-quiet <map.emevd.dcx> <common_func.emevd.dcx> <flag> <wrapper base id> <out.emevd.dcx>: while the Boss Lab
// arena flag is on, the map's fight music never starts (owner 2026-10-26: no Night Aspect music in the lab arena).
// Every constructor call to a common event that sets boss music (2010[10]) is routed through a wrapper event
// (ReturnIfFlagState(End, on, flag) + the original RunCommonEvent); map events that set it themselves get that check
// prepended. With the flag off (every real expedition) the map behaves exactly as before.
static class NrLabQuiet
{
    public static int Run(string mapPath, string commonFuncPath, string flagText, string baseText, string output)
    {
        uint flag = uint.Parse(flagText);
        long next = long.Parse(baseText);
        var map = EMEVD.Read(mapPath);
        var music = EMEVD.Read(commonFuncPath).Events.Where(e => e.Instructions.Any(i => i.Bank == 2010 && i.ID == 10)).Select(e => e.ID).ToHashSet();
        byte[] guard = new byte[8];
        guard[1] = 1;  // ReturnIfFlagState(End = 0, state On = 1, absolute flag = 0, pad, flag)
        BitConverter.GetBytes(flag).CopyTo(guard, 4);
        var ctor = map.Events.Single(e => e.ID == 0);
        int wrapped = 0, guarded = 0;
        for (int k = 0; k < ctor.Instructions.Count; ++k)
        {
            var ins = ctor.Instructions[k];
            if (ins.Bank != 2000 || ins.ID != 6 || ins.ArgData.Length < 8) continue;
            long target = BitConverter.ToUInt32(ins.ArgData, 4);
            if (!music.Contains(target) || ctor.Parameters.Any(p => p.InstructionIndex == k)) continue;
            while (map.Events.Any(e => e.ID == next)) ++next;
            var wrapper = new EMEVD.Event(next, EMEVD.Event.RestBehaviorType.Default);
            wrapper.Instructions.Add(new EMEVD.Instruction(1003, 2, guard));
            wrapper.Instructions.Add(new EMEVD.Instruction(2000, 6, ins.ArgData.ToArray()));
            map.Events.Add(wrapper);
            var call = new byte[12];
            BitConverter.GetBytes((uint)next).CopyTo(call, 4);
            ctor.Instructions[k] = new EMEVD.Instruction(2000, 0, call);
            ++next; ++wrapped;
        }
        foreach (var ev in map.Events.Where(e => e.ID != 0 && e.Instructions.Any(i => i.Bank == 2010 && i.ID == 10)).ToList())
        {
            ev.Instructions.Insert(0, new EMEVD.Instruction(1003, 2, guard));
            foreach (var p in ev.Parameters) p.InstructionIndex += 1;
            ++guarded;
        }
        map.Write(output);
        var check = EMEVD.Read(output);
        if (check.Events.Count != map.Events.Count) throw new InvalidDataException("lab quiet events did not round-trip");
        Console.WriteLine($"{Path.GetFileName(mapPath)}: {wrapped} music call(s) wrapped, {guarded} map event(s) guarded by flag {flag}");
        return 0;
    }
}
