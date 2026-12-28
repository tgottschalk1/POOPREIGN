// MHW reference lab recorder: records what a monster does so the Nightreign import can reproduce it exactly.
// Output (JSON lines, <lab>/records/<session>.jsonl):
//   {"ev":"action", ...}   every AI action the monster starts (action set + id)
//   {"ev":"anim", ...}     every animation it starts: LMT bank, motion id, start / interpolation frames
//   {"ev":"frame", ...}    per frame while recording: position, rotation, animation frame / speed, HP
// Commands (<lab>/reflab_cmd.txt, one per line, consumed): record on|off <label> | force <actionId> |
//   speed <x> | target <monster type id> | snapshot | quest <id> (accept + depart through the game's quest manager:
//   no menus, no story unlock) | warp <dx> <dz> (hunter beside the target monster) | status | god on|off
// Hunter (MHW weapon import, docs/MHW_GREATSWORD.md): hrec on|off <label> logs {"ev":"hframe"} every frame (action,
//   motion, frame, position, rotation, pad); padfile <path> plays a virtual Xbox pad script on the game clock (an
//   XInput hook answers controller 0 while a script runs): lines "<buttons hex> <lt> <rt> <lx> <ly> <seconds>",
//   "label <name>" (hrec on <name>), "wait <seconds>" (neutral pad), "end" (hrec off).
// Read-only towards the game except the explicit force / speed commands. No save code is touched here; the lab
// launcher backs up and restores the save around a session.
using System.Numerics;
using System.Text;
using SharpPluginLoader.Core;
using SharpPluginLoader.Core.Actions;
using SharpPluginLoader.Core.Components;
using SharpPluginLoader.Core.Entities;
using SharpPluginLoader.Core.Memory;

namespace MhwRefLab;

public sealed class Plugin : IPlugin
{
    public string Name => "MhwRefLab recorder";
    public string Author => "NightreignBossMashup";

    private static readonly string Lab = Environment.GetEnvironmentVariable("MHW_REFLAB_DIR") ?? AppContext.BaseDirectory;
    private readonly object _lock = new();
    private StreamWriter? _out;
    private bool _record;
    private string _label = "";
    private uint _target = (uint)MonsterType.Rathalos;
    private double _clock;
    private float _cmdTimer;
    private bool _god;

    // ---- virtual Xbox pad ------------------------------------------------------------------------------------------
    private delegate uint XInputGetStateFn(uint user, nint state);
    private static Hook<XInputGetStateFn>? _xHook, _xHookEx;
    private static volatile bool _padOn;
    private static ushort _padButtons;
    private static byte _padLt, _padRt;
    private static short _padLx, _padLy;
    private static uint _padPacket;
    private readonly LinkedList<string[]> _padSteps = new();
    private float _padLeft;
    private bool _hrec;
    private string _hlabel = "";

    private static uint FakeState(uint user, nint state, uint real)
    {
        if (!_padOn || user != 0 || state == 0) return real;
        unsafe
        {
            var b = (byte*)state;
            *(uint*)b = ++_padPacket;
            *(ushort*)(b + 4) = _padButtons;
            b[6] = _padLt; b[7] = _padRt;
            *(short*)(b + 8) = _padLx; *(short*)(b + 10) = _padLy;
            *(short*)(b + 12) = 0; *(short*)(b + 14) = 0;
        }
        return 0;
    }

    [System.Runtime.InteropServices.DllImport("kernel32", CharSet = System.Runtime.InteropServices.CharSet.Ansi)]
    private static extern nint GetModuleHandleA(string name);
    [System.Runtime.InteropServices.DllImport("kernel32", CharSet = System.Runtime.InteropServices.CharSet.Ansi)]
    private static extern nint GetProcAddress(nint module, string name);
    [System.Runtime.InteropServices.DllImport("kernel32")]
    private static extern nint GetProcAddress(nint module, nint ordinal);
    [System.Runtime.InteropServices.DllImport("kernel32", CharSet = System.Runtime.InteropServices.CharSet.Ansi)]
    private static extern nint LoadLibraryA(string name);

    private void HookPad()
    {
        if (_xHook != null) return;
        foreach (var dll in new[] { "xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll" })
        {
            var mod = GetModuleHandleA(dll);
            if (mod == 0) continue;
            var fn = GetProcAddress(mod, "XInputGetState");
            if (fn != 0)
                _xHook = Hook.Create<XInputGetStateFn>(fn, (u, st) => FakeState(u, st, _xHook!.Original(u, st)));
            var ex = GetProcAddress(mod, (nint)100);  // XInputGetStateEx (guide button), used by some games
            if (ex != 0 && ex != fn)
                _xHookEx = Hook.Create<XInputGetStateFn>(ex, (u, st) => FakeState(u, st, _xHookEx!.Original(u, st)));
            Write($"{{\"ev\":\"padhook\",\"dll\":{Json(dll)},\"ok\":{(_xHook != null).ToString().ToLower()},\"ex\":{(_xHookEx != null).ToString().ToLower()}}}");
            return;
        }
        Write("{\"ev\":\"padhook\",\"ok\":false}");
    }

    private void PadTick(float dt)
    {
        if (_padLeft > 0) { _padLeft -= dt; if (_padLeft > 0) return; }
        while (_padSteps.Count > 0)
        {
            var w = _padSteps.First!.Value;
            _padSteps.RemoveFirst();
            if (w[0] == "drawn")  // weapon out: a sheathed hunter (common action set 1) draws with Y first
            {
                if (Player.MainPlayer is { } hp && hp.ActionController.CurrentAction.ActionSet == 1)
                {
                    _padSteps.AddFirst(new[] { "wait", "1.000" });
                    _padSteps.AddFirst(new[] { "8000", "0", "0", "0", "0", "0.050" });
                }
                continue;
            }
            if (w[0] == "label") { _hrec = true; _hlabel = w.Length > 1 ? w[1] : ""; Write($"{{\"ev\":\"hlabel\",\"t\":{_clock:0.000},\"label\":{Json(_hlabel)}}}"); continue; }
            if (w[0] == "end") { _hrec = false; continue; }
            if (w[0] == "wait") { _padButtons = 0; _padLt = _padRt = 0; _padLx = _padLy = 0; _padLeft = float.Parse(w[1], System.Globalization.CultureInfo.InvariantCulture); return; }
            _padButtons = Convert.ToUInt16(w[0], 16);
            _padLt = byte.Parse(w[1]); _padRt = byte.Parse(w[2]);
            _padLx = short.Parse(w[3]); _padLy = short.Parse(w[4]);
            _padLeft = float.Parse(w[5], System.Globalization.CultureInfo.InvariantCulture);
            Write($"{{\"ev\":\"pad\",\"t\":{_clock:0.000},\"b\":\"{w[0]}\",\"lt\":{_padLt},\"rt\":{_padRt},\"lx\":{_padLx},\"ly\":{_padLy},\"s\":{w[5]}}}");
            return;
        }
        if (_padOn) { _padOn = false; _padButtons = 0; Write($"{{\"ev\":\"padend\",\"t\":{_clock:0.000}}}"); }
    }

    private void HunterFrame()
    {
        if (!_hrec || Player.MainPlayer is not { } h) return;
        var a = h.ActionController.CurrentAction;
        uint anim = h.CurrentAnimation;
        Write($"{{\"ev\":\"hframe\",\"t\":{_clock:0.000},\"l\":{Json(_hlabel)},\"a\":[{a.ActionSet},{a.ActionId}],\"m\":[{anim >> 12},{anim & 0xFFF}]," +
              $"\"f\":{F(h.AnimationFrame)},\"mx\":{F(h.MaxAnimationFrame)},\"p\":{V(h.Position)}," +
              $"\"r\":[{F(h.Rotation.X)},{F(h.Rotation.Y)},{F(h.Rotation.Z)},{F(h.Rotation.W)}],\"b\":{_padButtons},\"rt\":{_padRt}}}");
    }


    private FileStream? _memFile;
    private float _memHz;
    private double _memNext;
    private const int MemWeapon = 0x4000, MemHunter = 0x10000;
    [System.Runtime.InteropServices.DllImport("kernel32")]
    private static extern bool ReadProcessMemory(nint process, nint address, byte[] buffer, nint size, out nint read);

    // one sample: double clock, int action set, int action id, float motion frame, int pad buttons | rt << 16, weapon
    // object bytes, hunter bytes (unreadable parts stay zero: read through ReadProcessMemory, never a crash)
    private void MemTick()
    {
        if (_memFile is null || _clock < _memNext || Player.MainPlayer is not { } h) return;
        _memNext = _clock + 1.0 / _memHz;
        var act = h.ActionController.CurrentAction;
        var bw = new BinaryWriter(_memFile, Encoding.UTF8, true);
        bw.Write(_clock); bw.Write(act.ActionSet); bw.Write(act.ActionId); bw.Write(h.AnimationFrame);
        bw.Write(_padButtons | _padRt << 16);
        foreach (var (at, size) in new[] { (h.CurrentWeapon?.Instance ?? 0, MemWeapon), (h.Instance, MemHunter) })
        {
            var buf = new byte[size];
            for (int o = 0; o < size && at != 0; o += 0x1000)
            {
                var page = new byte[0x1000];
                if (ReadProcessMemory(-1, at + o, page, 0x1000, out _)) page.CopyTo(buf, o);
            }
            bw.Write(buf);
        }
        bw.Flush();
    }

    public PluginData Initialize() => new();

    public void OnLoad()
    {
        Directory.CreateDirectory(Path.Combine(Lab, "records"));
        var path = Path.Combine(Lab, "records", $"session-{DateTime.Now:yyyyMMdd-HHmmss}.jsonl");
        _out = new StreamWriter(path, false, new UTF8Encoding(false)) { AutoFlush = true };
        Write($"{{\"ev\":\"start\",\"lab\":{Json(Lab)}}}");
    }

    private void Write(string line)
    {
        lock (_lock) _out?.WriteLine(line);
    }

    private static string Json(string s) => "\"" + s.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\"";
    private static string F(float v) => v.ToString("0.#####", System.Globalization.CultureInfo.InvariantCulture);
    private static string V(Vector3 v) => $"[{F(v.X)},{F(v.Y)},{F(v.Z)}]";

    private int _targetVariant = -1;  // -1 = any; "target <type> <variant>": Leshen's quest 50910 holds two (variant 0 / 1)
    private bool Tracked(Monster m) => (uint)m.Type == _target && (_targetVariant < 0 || m.Variant == _targetVariant);

    private Monster? Target() => Monster.GetAllMonsters().FirstOrDefault(Tracked);

    public void OnMonsterAction(Monster monster, ref int actionId)
    {
        if (!Tracked(monster)) return;
        Write($"{{\"ev\":\"action\",\"t\":{_clock:0.000},\"label\":{Json(_label)},\"id\":{actionId},\"variant\":{monster.Variant}}}");
    }

    public void OnEntityAnimation(Entity entity, ref AnimationId animationId, ref float startFrame, ref float interFrame)
    {
        // Never read type info from an arbitrary entity (menus pass objects whose DTI is unreadable: an access
        // violation kills the game). Match the pointer against the tracked monsters instead.
        var inst = entity.Instance;
        // The hunter (MHW weapon import, docs/MHW_GREATSWORD.md): every motion the player starts + its current action.
        if (inst != 0 && Player.MainPlayer is { } me && me.Instance == inst)
        {
            uint h = animationId;
            var act = me.ActionController.CurrentAction;
            Write($"{{\"ev\":\"hanim\",\"t\":{_clock:0.000},\"label\":{Json(_label)},\"lmt\":{h >> 12},\"motion\":{h & 0xFFF}," +
                  $"\"start\":{F(startFrame)},\"inter\":{F(interFrame)},\"action\":[{act.ActionSet},{act.ActionId}]," +
                  $"\"weapon\":{(int)me.CurrentWeaponType}}}");
            return;
        }
        if (inst == 0 || !Monster.GetAllMonsters().Any(m => m.Instance == inst && Tracked(m))) return;
        uint full = animationId;
        Write($"{{\"ev\":\"anim\",\"t\":{_clock:0.000},\"label\":{Json(_label)},\"lmt\":{full >> 12},\"motion\":{full & 0xFFF}," +
              $"\"start\":{F(startFrame)},\"inter\":{F(interFrame)}}}");
    }

    public void OnUpdate(float deltaTime)
    {
        _clock += deltaTime;
        PadTick(deltaTime);
        HunterFrame();
        MemTick();
        if ((_cmdTimer -= deltaTime) <= 0)
        {
            _cmdTimer = 0.25f;
            Commands();
        }
        if (_god && Player.MainPlayer is { } hunter && hunter.MaxHealth > 0)
        {
            // A drop since last frame is a hit: log it (with the monster's motion frame) before refilling.
            if (hunter.Health < hunter.MaxHealth - 0.5f && Target() is { } src)
            {
                uint hitAnim = src.CurrentAnimation;
                Write($"{{\"ev\":\"hit\",\"t\":{_clock:0.000},\"label\":{Json(_label)},\"dmg\":{F(hunter.MaxHealth - hunter.Health)}," +
                      $"\"action\":{src.ActionController.CurrentAction.ActionId},\"anim\":[{hitAnim >> 12},{hitAnim & 0xFFF}]," +
                      $"\"frame\":{F(src.AnimationFrame)},\"hunter\":{V(hunter.Position)},\"pos\":{V(src.Position)}}}");
            }
            // A 9999 HP pool: no single hit can kill (a one-shot used to land before the refill, owner 2026-11-01:
            // three carts ended the lab quest).
            if (hunter.MaxHealth < 9999f) hunter.MaxHealth = 9999f;
            hunter.Health = hunter.MaxHealth;
        }
        if (!_record) return;
        var m = Target();
        if (m is null) return;
        var a = m.ActionController.CurrentAction;
        uint anim = m.CurrentAnimation;
        var hunterNow = Player.MainPlayer;
        Write($"{{\"ev\":\"frame\",\"t\":{_clock:0.000},\"dt\":{F(deltaTime)},\"pos\":{V(m.Position)}," +
              $"\"rot\":[{F(m.Rotation.X)},{F(m.Rotation.Y)},{F(m.Rotation.Z)},{F(m.Rotation.W)}]," +
              $"\"action\":[{a.ActionSet},{a.ActionId}],\"anim\":[{anim >> 12},{anim & 0xFFF}],\"frame\":{F(m.AnimationFrame)},\"max\":{F(m.MaxAnimationFrame)}," +
              $"\"speed\":{F(m.AnimationSpeed)},\"hp\":{F(m.Health)},\"hunter\":{(hunterNow is null ? "null" : V(hunterNow.Position))}}}");
    }

    private void Commands()
    {
        var path = Path.Combine(Lab, "reflab_cmd.txt");
        if (!File.Exists(path)) return;
        string[] lines;
        try { lines = File.ReadAllLines(path); File.Delete(path); }
        catch (IOException) { return; }
        foreach (var raw in lines)
        {
            var w = raw.Trim().Split(' ', 3, StringSplitOptions.RemoveEmptyEntries);
            if (w.Length == 0) continue;
            var m = Target();
            Write($"{{\"ev\":\"cmd\",\"t\":{_clock:0.000},\"cmd\":{Json(raw.Trim())},\"monster\":{(m is null ? "false" : "true")}}}");
            switch (w[0])
            {
                case "padhook":
                    HookPad();
                    break;
                case "padfile" when w.Length > 1:
                {
                    HookPad();
                    _padSteps.Clear();
                    foreach (var line in File.ReadAllLines(raw.Trim().Substring(8).Trim()))
                    {
                        var t = line.Split('#')[0].Trim().Split(' ', StringSplitOptions.RemoveEmptyEntries);
                        if (t.Length > 0) _padSteps.AddLast(t);
                    }
                    _padLeft = 0;
                    _padOn = true;
                    Write($"{{\"ev\":\"padfile\",\"steps\":{_padSteps.Count}}}");
                    break;
                }
                case "padstop":
                    _padSteps.Clear(); _padLeft = 0; _padOn = false; _padButtons = 0; _hrec = false;
                    break;
                case "hdumplmts" when Player.MainPlayer is { } hl:
                {
                    int i = 0;
                    foreach (var lmt in hl.MotionLists)
                        Write($"{{\"ev\":\"hlmt\",\"index\":{i++},\"path\":{Json(lmt?.FilePath ?? "")}}}");
                    break;
                }
                // hmem <hz> <label> | hmem 0: raw memory of the hunter's weapon object + the hunter itself, <hz> times a
                // second, to records/hmem-<label>.bin: finds gauges / charge clocks (tools/mhw/reflab/hmem.py)
                case "hmem" when w.Length > 1:
                    _memFile?.Dispose();
                    _memFile = null;
                    _memHz = float.Parse(w[1], System.Globalization.CultureInfo.InvariantCulture);
                    if (_memHz > 0) _memFile = File.Create(Path.Combine(Lab, "records", $"hmem-{(w.Length > 2 ? w[2] : "x")}.bin"));
                    _memNext = 0;
                    break;
                case "hrec":
                    _hrec = w.Length > 1 && w[1] == "on";
                    _hlabel = w.Length > 2 ? w[2] : "";
                    break;
                case "record":
                    _record = w.Length > 1 && w[1] == "on";
                    _label = w.Length > 2 ? w[2] : "";
                    break;
                case "force" when m is not null && w.Length > 1 && int.TryParse(w[1], out var id):
                    m.ForceAction(id);
                    break;
                case "speed" when m is not null && w.Length > 1 && float.TryParse(w[1], System.Globalization.NumberStyles.Float,
                                                                                   System.Globalization.CultureInfo.InvariantCulture, out var s):
                    Monster.DisableSpeedReset();
                    m.Speed = s;
                    break;
                case "target" when w.Length > 1 && uint.TryParse(w[1], out var t):
                    _target = t;
                    _targetVariant = w.Length > 2 && int.TryParse(w[2], out var v) ? v : -1;
                    break;
                case "quest" when w.Length > 1 && int.TryParse(w[1], out var questId):
                    StartQuest(questId);
                    break;
                case "warp" when m is not null:
                {
                    var p = Player.MainPlayer;
                    float dx = w.Length > 1 && float.TryParse(w[1], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var x) ? x : 1500f;
                    var rest = w.Length > 2 ? w[2].Split(' ')[0] : "0";
                    float dz = float.TryParse(rest, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var z) ? z : 0f;
                    if (p is not null) p.Teleport(m.Position + new Vector3(dx, 0, dz));
                    break;
                }
                case "abandon":
                {
                    var abandon = CachedAddress("Quest:AbandonQuest");
                    if (abandon != 0) unsafe { ((delegate* unmanaged<nint, uint, void>)abandon)(Quest.SingletonInstance.Instance, 0); }
                    break;
                }
                case "front" when m is not null:
                {
                    // hunter <dist> cm straight ahead of the monster (attack timing passes)
                    float dist = w.Length > 1 && float.TryParse(w[1], System.Globalization.NumberStyles.Float,
                        System.Globalization.CultureInfo.InvariantCulture, out var fd) ? fd : 400f;
                    var fwd = m.Forward;
                    if (Player.MainPlayer is { } hp) hp.Teleport(m.Position + new Vector3(fwd.X, 0, fwd.Z) * dist);
                    break;
                }
                case "hunterdump" when Player.MainPlayer is { } hd:
                    // the hunter's action tables with MHW's own class names (weapon actions: nActWp00:: ...)
                    Write($"{{\"ev\":\"hweapon\",\"type\":{(int)hd.CurrentWeaponType}}}");
                    for (int set = 0; set < 4; set++)  // sets 4+ do not exist: reading them crashes the game
                    {
                        var list = hd.ActionController.GetActionList(set);
                        for (int i = 0; i < list.Count; i++)
                            if (list[i] is { } act)
                                Write($"{{\"ev\":\"hactionname\",\"set\":{set},\"id\":{i},\"name\":{Json(act.GetDti()?.Name ?? "")}}}");
                    }
                    break;
                // NOTE: ActionController.DoAction on the HUNTER crashes MHW (2026-11-28); drive inputs instead.
                case "hunterforce_disabled" when Player.MainPlayer is { } hf && w.Length > 2 && int.TryParse(w[1], out var hs)
                                      && int.TryParse(w[2], out var hi):
                    hf.ActionController.DoAction(hs, hi);
                    break;
                case "hunterweapon" when Player.MainPlayer is { } hw && w.Length > 2 && int.TryParse(w[1], out var wt)
                                       && int.TryParse(w[2], out var wid):
                {
                    // the game's own weapon swap (SharpPluginLoader "Player:ChangeWeapon"): type 0 = Great Sword
                    var change = CachedAddress("Player:ChangeWeapon");
                    if (change != 0) unsafe { ((delegate* unmanaged<nint, uint, uint, void>)change)(hw.Instance, (uint)wt, (uint)wid); }
                    Write($"{{\"ev\":\"hunterweapon\",\"ok\":{(change != 0).ToString().ToLower()},\"type\":{wt},\"id\":{wid}}}");
                    break;
                }
                case "god":
                    _god = w.Length < 2 || w[1] != "off";
                    break;
                case "status":
                {
                    var p = Player.MainPlayer;
                    Write($"{{\"ev\":\"status\",\"t\":{_clock:0.000},\"quest\":{Quest.CurrentQuestId},\"player\":{(p is null ? "null" : V(p.Position))}," +
                          $"\"monsters\":[{string.Join(",", Monster.GetAllMonsters().Select(x => $"[{(uint)x.Type},{x.Variant},{V(x.Position)}]"))}]}}");
                    break;
                }
                case "dumpactions" when m is not null:
                    // the monster's action tables with MHW's own class names (Leviathon only lists group 1 for most
                    // monsters): {"ev":"actionname","set":S,"id":I,"name":"..."}
                    for (int set = 0; set < 4; set++)
                    {
                        var list = m.ActionController.GetActionList(set);
                        for (int i = 0; i < list.Count; i++)
                        {
                            var act = list[i];
                            if (act is null) continue;
                            Write($"{{\"ev\":\"actionname\",\"set\":{set},\"id\":{i},\"name\":{Json(act.GetDti()?.Name ?? "")}}}");
                        }
                    }
                    break;
                case "dumplmts" when m is not null:
                {
                    // the monster's loaded motion lists in bank order (an animation id's bank indexes this list)
                    int i = 0;
                    foreach (var lmt in m.MotionLists)
                        Write($"{{\"ev\":\"lmt\",\"index\":{i++},\"path\":{Json(lmt?.FilePath ?? "")}}}");
                    break;
                }
                case "snapshot" when m is not null:
                    Write($"{{\"ev\":\"snapshot\",\"t\":{_clock:0.000},\"type\":{(uint)m.Type},\"variant\":{m.Variant},\"pos\":{V(m.Position)}," +
                          $"\"hp\":{F(m.Health)},\"max_hp\":{F(m.MaxHealth)}}}");
                    break;
            }
        }
    }

    // Addresses SharpPluginLoader resolved for the running build (nativePC/plugins/CSharp/Loader/NativeAddressCache.json);
    // the byte patterns published in its repository are older than the shipped release.
    private static nint CachedAddress(string name)
    {
        var path = Path.Combine(Lab, "nativePC", "plugins", "CSharp", "Loader", "NativeAddressCache.json");
        if (!File.Exists(path)) return 0;
        using var doc = System.Text.Json.JsonDocument.Parse(File.ReadAllText(path));
        return doc.RootElement.GetProperty("Addresses").TryGetProperty(name, out var v) ? (nint)v.GetInt64() : 0;
    }

    private unsafe void StartQuest(int questId)
    {
        var accept = CachedAddress("Quest:AcceptQuest");
        var depart = CachedAddress("Quest:DepartOnQuest");
        var mgr = Quest.SingletonInstance.Instance;
        Write($"{{\"ev\":\"quest\",\"id\":{questId},\"accept\":{(accept != 0).ToString().ToLower()},\"depart\":{(depart != 0).ToString().ToLower()}}}");
        if (accept == 0 || depart == 0 || mgr == 0) return;
        ((delegate* unmanaged<nint, int, byte, void>)accept)(mgr, questId, 0);
        ((delegate* unmanaged<nint, byte, void>)depart)(mgr, 0);
    }
}
