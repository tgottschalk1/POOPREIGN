using System;
using System.Diagnostics;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Threading;
using Microsoft.Xna.Framework;
using Terraria;
using Terraria.Audio;
using Terraria.DataStructures;
using Terraria.ID;
using Terraria.ModLoader;

namespace NightreignBridge;

public sealed class HoldPlayer : ModSystem
{
    public override void PreUpdateNPCs() => Bridge.Hold();       // the player's own update must not move the stand-in
    public override void PreUpdateProjectiles() => Bridge.Hold();
}

public sealed class NoNaturalSpawns : GlobalNPC
{
    public override void EditSpawnRate(Player player, ref int spawnRate, ref int maxSpawns) { spawnRate = int.MaxValue; maxSpawns = 0; }
    public override bool PreKill(NPC npc) { Bridge.NoteKill(npc); return false; }  // no loot, no world progress
}

// The server never has a client. Its idle loop still raises the tick event, and that is where one simulation step runs.
public sealed unsafe class Bridge : Mod
{
    enum State : uint { Loading, Idle, Running, Won, Gone, Error }
    static Shared shared; static Action step; static Process parent;
    static int floorTile; static uint cmdSeen, strikeSeen, tick; static bool arenaReady, killed; static int bossType, emptyTicks;
    static readonly uint[] lastHurt = new uint[Main.maxNPCs + Main.maxProjectiles];

    public override void Load()
    {
        if (!Main.dedServ) return;
        shared = new Shared(Environment.GetEnvironmentVariable("NR_BRIDGE_NAME") ?? "Local\\NightreignTerraria");
        *shared.Head = new Header { Magic = Shared.MagicValue, Version = Shared.VersionValue, Pid = (uint)Environment.ProcessId };
        LocalCache.Start();
        cmdSeen = shared.In->CmdSeq == 0 ? 0 : shared.In->CmdSeq - 1;
        if (int.TryParse(Environment.GetEnvironmentVariable("NR_PARENT_PID"), out int pid))
            try { parent = Process.GetProcessById(pid); } catch (ArgumentException) { Environment.Exit(0); }
        var update = typeof(Main).GetMethod("Update", BindingFlags.Instance | BindingFlags.NonPublic, new[] { typeof(GameTime) });
        step = () => update.Invoke(Main.instance, new object[] { new GameTime() });
        Main.OnTickForThirdPartySoftwareOnly += Tick;
        // No client ever connects: open no port, and keep the client poll from switching the stand-in player off.
        On_Netplay.StartListening += _ => true;
        On_Netplay.UpdateConnectedClients += _ => { };
        On_SoundEngine.PlaySound_refSoundStyle_Nullable1_SoundUpdateCallback += CaptureSound;
    }
    public override void Unload()
    {
        Main.OnTickForThirdPartySoftwareOnly -= Tick;
        shared?.Dispose(); shared = null;
    }

    static ReLogic.Utilities.SlotId CaptureSound(On_SoundEngine.orig_PlaySound_refSoundStyle_Nullable1_SoundUpdateCallback orig,
        ref SoundStyle style, Vector2? at, SoundUpdateCallback callback)
    {
        if (shared != null && (State)shared.Head->State == State.Running)
        {
            var s = &shared.Sounds[shared.Head->SoundWrite % Shared.SoundCount];
            s->X = at?.X ?? float.NaN; s->Y = at?.Y ?? float.NaN; s->Volume = style.Volume; s->Pitch = style.Pitch;
            // Styles with variants name the file without its number.
            string path = style.SoundPath ?? ""; if (style.Variants.Length > 0) path += style.Variants[Random.Shared.Next(style.Variants.Length)];
            LocalCache.Sound(path);
            var bytes = Encoding.UTF8.GetBytes(path);
            for (int i = 0; i < 112; i++) s->Path[i] = i < bytes.Length && i < 111 ? bytes[i] : (byte)0;
            Thread.MemoryBarrier(); shared.Head->SoundWrite++;
        }
        return orig(ref style, at, callback);
    }

    internal static void NoteKill(NPC npc) { if (npc.boss || npc.type == bossType) killed = true; }

    static void Tick()
    {
        if (shared == null) return;
        try
        {
            if (parent != null && parent.HasExited || (shared.In->Flags & 2) != 0) Environment.Exit(0);  // never saves the world
            if (!arenaReady) { BuildArena(int.TryParse(Environment.GetEnvironmentVariable("NR_BOSS"), out int boss) ? boss : 0); arenaReady = true; shared.Head->State = (uint)State.Idle; }
            if (shared.In->CmdSeq != cmdSeen) Command();
            if ((State)shared.Head->State == State.Running && (shared.In->Flags & 1) == 0) Step();
            tick++; shared.Head->Tick = tick;
        }
        catch (Exception e)
        {
            Console.WriteLine("bridge: " + (e.InnerException ?? e)); shared.Head->State = (uint)State.Error;
        }
    }

    static void BuildArena(int boss)
    {
        Arena.Build(boss); LocalCache.Effects(boss); LocalCache.Parts(boss); if (boss > 0) LocalCache.Texture("NPC_" + boss); floorTile = Arena.Floor;
        shared.Head->FloorY = floorTile * 16; shared.Head->CentreX = Arena.Centre * 16; shared.Head->HalfWidth = Arena.Width * 8;
    }

    static int MusicFor(int boss) => boss switch
    {
        NPCID.KingSlime or NPCID.EyeofCthulhu or NPCID.EaterofWorldsHead or NPCID.SkeletronHead or NPCID.SkeletronPrime => MusicID.Boss1,
        NPCID.Retinazer or NPCID.Spazmatism => MusicID.Boss2, NPCID.BrainofCthulhu or NPCID.TheDestroyer => MusicID.Boss3,
        NPCID.Golem => MusicID.Boss4, NPCID.QueenBee or NPCID.CultistBoss => MusicID.Boss5, NPCID.Plantera => MusicID.Plantera,
        NPCID.DukeFishron => MusicID.DukeFishron, NPCID.QueenSlimeBoss => MusicID.QueenSlime, NPCID.HallowBoss => MusicID.EmpressOfLight,
        NPCID.Deerclops => MusicID.Deerclops, NPCID.MoonLordCore => MusicID.LunarBoss, _ => MusicID.Boss1,
    };

    static void Clear()
    {
        foreach (var n in Main.npc) n.active = false;
        foreach (var p in Main.projectile) p.active = false;
        foreach (var i in Main.item) i.active = false;
        Array.Clear(lastHurt); killed = false; emptyTicks = 0;
    }

    static void Command()
    {
        cmdSeen = shared.In->CmdSeq; Clear(); strikeSeen = shared.In->StrikeWrite;
        if (shared.In->Cmd == 1)
        {
            bossType = shared.In->Boss; if (bossType != Arena.Boss) BuildArena(bossType); Main.GameMode = Math.Clamp(shared.In->Difficulty, 0, 2);
            shared.Head->BossType = (uint)bossType; shared.Head->Music = (uint)MusicFor(bossType); LocalCache.Music(MusicFor(bossType));
            var p = Main.player[0] = new Player { whoAmI = 0, name = "Nightfarer", active = true };
            Place(p); Environment_(p); Spawn(p);
            shared.Head->State = (uint)State.Running;
        }
        else { Main.player[0].active = false; shared.Head->State = (uint)State.Idle; }
        Publish();  // the last fight must not show in the new one's first frame
        shared.Head->CmdDone = cmdSeen;
    }

    static void Spawn(Player p)
    {
        // Entry points beside, above or below the player; the game's own helper needs altars, bait or open sites.
        var src = new EntitySource_WorldEvent(); int x = (int)p.Center.X, y = (int)p.Center.Y, floor = floorTile * 16;
        int side = p.direction > 0 ? 1 : -1;
        void At(int type, int dx, int atY) { int i = NPC.NewNPC(src, x + dx, atY, type, 1); if (i < Main.maxNPCs) Main.npc[i].target = 0; }
        switch (bossType)
        {
            case NPCID.Retinazer: case NPCID.Spazmatism:
                At(NPCID.Retinazer, -900, y - 500); At(NPCID.Spazmatism, 900, y - 500); break;
            case NPCID.Golem: case NPCID.CultistBoss: case NPCID.Deerclops: At(bossType, 480 * side, floor - 8); break;
            case NPCID.KingSlime: case NPCID.QueenSlimeBoss: At(bossType, 400 * side, floor - 500); break;
            case NPCID.EaterofWorldsHead: case NPCID.TheDestroyer: At(bossType, 700 * side, floor + 420); break;
            case NPCID.HallowBoss: case NPCID.DukeFishron: At(bossType, 0, y - 400); break;
            case NPCID.MoonLordCore: At(bossType, 0, y); break;
            default: At(bossType, 900 * side, y - 500); break;
        }
    }

    internal static void Hold() { if (shared != null && (State)shared.Head->State == State.Running) Place(Main.player[0]); }

    static void Place(Player p)
    {
        p.active = true; p.dead = false; p.ghost = false; p.statLifeMax2 = p.statLifeMax = Math.Max(1, shared.In->HpMax); p.statLife = Math.Max(1, shared.In->Hp);
        p.velocity = new Vector2(shared.In->VX, shared.In->VY); p.Center = new Vector2(shared.In->X, shared.In->Y);
        p.direction = shared.In->Facing < 0 ? -1 : 1; p.immune = true; p.immuneTime = 2; p.gravity = 0;
    }

    // Biome and time a boss expects; the server takes these from a client, and there is none.
    static void Environment_(Player p)
    {
        bool day = bossType is NPCID.KingSlime or NPCID.QueenBee or NPCID.Plantera or NPCID.Golem or NPCID.DukeFishron
            or NPCID.QueenSlimeBoss or NPCID.EaterofWorldsHead or NPCID.BrainofCthulhu;
        Main.dayTime = day; Main.time = day ? 27000 : 16200;
        Main.bloodMoon = Main.eclipse = Main.raining = Main.pumpkinMoon = Main.snowMoon = false; Main.invasionType = 0; Main.slimeRain = false;
        p.ZoneCorrupt = bossType == NPCID.EaterofWorldsHead; p.ZoneCrimson = bossType == NPCID.BrainofCthulhu;
        p.ZoneJungle = bossType is NPCID.QueenBee or NPCID.Plantera or NPCID.Golem; p.ZoneLihzhardTemple = bossType == NPCID.Golem;
        p.ZoneSnow = bossType == NPCID.Deerclops; p.ZoneHallow = bossType is NPCID.QueenSlimeBoss or NPCID.HallowBoss;
        p.ZoneBeach = bossType == NPCID.DukeFishron; p.ZoneOverworldHeight = Arena.Scene?.Underground != true; p.ZoneDirtLayerHeight = !p.ZoneOverworldHeight;
    }

    static void Step()
    {
        var p = Main.player[0]; Place(p); Environment_(p);
        while (strikeSeen != shared.In->StrikeWrite)
        {
            var s = shared.Strikes[strikeSeen++ % Shared.StrikeCount];
            if ((uint)s.Slot >= Main.maxNPCs) continue;
            var n = Main.npc[s.Slot];
            if (n.active && n.type == s.Type && !n.dontTakeDamage) n.StrikeNPC(new NPC.HitInfo { Damage = Math.Max(1, s.Damage), SourceDamage = Math.Max(1, s.Damage), HitDirection = s.Direction });
        }
        step();
        Hits(p); Publish();
        bool alive = false;
        foreach (var n in Main.npc) alive |= n.active && (n.boss || n.type == bossType || n.realLife >= 0);
        emptyTicks = alive ? 0 : emptyTicks + 1;
        if (emptyTicks > 60) shared.Head->State = (uint)(killed ? State.Won : State.Gone);
    }

    static void Hits(Player p)
    {
        if (shared.In->Immune != 0) return;
        Place(p); var body = p.Hitbox;
        foreach (var n in Main.npc)
        {
            if (!n.active || n.friendly || n.damage <= 0) continue;
            int special = -1; float mult = 1; var box = n.Hitbox;
            NPC.GetMeleeCollisionData(body, n.whoAmI, ref special, ref mult, ref box);
            int slot = 0;
            if (body.Intersects(box) && NPCLoader.CanHitPlayer(n, p, ref slot)) Emit(0, n.whoAmI, n.type, (int)(n.damage * mult), n.Center.X);
        }
        foreach (var q in Main.projectile)
            if (q.active && q.hostile && q.damage > 0 && ProjectileLoader.CanHitPlayer(q, p) && q.Colliding(q.Hitbox, body))
                Emit(1, q.whoAmI, q.type, q.damage * (Main.masterMode ? 6 : Main.expertMode ? 4 : 2), q.Center.X);
    }

    static void Emit(int kind, int slot, int type, int damage, float fromX)
    {
        ref uint last = ref lastHurt[kind * Main.maxNPCs + slot];
        if (last != 0 && tick - last < 6) return;
        last = tick;
        shared.Hurts[shared.Head->HurtWrite % Shared.HurtCount] =
            new Hurt { Kind = kind, Slot = slot, Type = type, Damage = damage, Direction = fromX < shared.In->X ? 1 : -1, Tick = tick };
        Thread.MemoryBarrier(); shared.Head->HurtWrite++;
    }

    static void Publish()
    {
        uint i = (shared.Head->Latest + 1) % Shared.Frames; var f = shared.Frame(i);
        f->SeqA++; Thread.MemoryBarrier();
        var no = (NpcOut*)(f + 1); int nc = 0;
        foreach (var n in Main.npc)
        {
            if (!n.active || n.type == NPCID.None) continue;
            LocalCache.Texture("NPC_" + n.type); LocalCache.Parts(n.type);
            no[nc++] = new NpcOut
            {
                Slot = n.whoAmI, Type = n.type, Width = n.width, Height = n.height, FrameX = n.frame.X, FrameY = n.frame.Y,
                Direction = n.spriteDirection, Alpha = n.alpha, Color = n.color.PackedValue, Life = n.life, LifeMax = n.lifeMax, RealLife = n.realLife,
                Flags = (n.dontTakeDamage ? 1 : 0) | (n.boss ? 2 : 0) | (n.hide ? 4 : 0) | (n.friendly ? 8 : 0), Damage = n.damage,
                X = n.Center.X, Y = n.Center.Y, VX = n.velocity.X, VY = n.velocity.Y, Rotation = n.rotation, Scale = n.scale,
                Ai0 = n.ai[0], Ai1 = n.ai[1], Ai2 = n.ai[2], Ai3 = n.ai[3],
                DrawY = Main.NPCAddHeight(n) + n.gfxOffY, FrameCount = Math.Max(1, Main.npcFrameCount[n.type]),
            };
        }
        var po = (ProjOut*)((NpcOut*)(f + 1) + Main.maxNPCs); int pc = 0;
        foreach (var q in Main.projectile)
        {
            if (!q.active || pc >= 900) continue;
            LocalCache.Texture("Projectile_" + q.type);
            po[pc++] = new ProjOut
            {
                Slot = q.whoAmI, Type = q.type, Width = q.type is 455 or 461 ? (int)q.localAI[1] : q.width, Height = q.height, Frame = q.frame, Direction = q.spriteDirection, Alpha = q.alpha,
                Damage = q.damage, Identity = q.identity, TimeLeft = q.timeLeft, X = q.Center.X, Y = q.Center.Y, VX = q.velocity.X, VY = q.velocity.Y,
                Rotation = q.rotation, Scale = q.scale, Ai0 = q.ai[0], Ai1 = q.ai[1], FrameCount = Math.Max(1, Main.projFrames[q.type]),
            };
        }
        f->Npcs = nc; f->Projectiles = pc; f->Tick = tick; f->Day = Main.dayTime ? 1 : 0;
        Thread.MemoryBarrier(); f->SeqB = f->SeqA; shared.Head->Latest = i;
    }
}
