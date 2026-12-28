using System;
using System.IO.MemoryMappedFiles;
using System.Runtime.InteropServices;

namespace NightreignBridge;

// Layout shared with src/lab/terraria_shared.hpp and tools/terraria/bridge_client.py. Little endian, pixels, 60 Hz.
[StructLayout(LayoutKind.Sequential, Pack = 4)]
public struct Header { public uint Magic, Version, Tick, State, Latest, HurtWrite, SoundWrite, BossType, Pid, CmdDone; public float FloorY, CentreX, HalfWidth; public uint Music; }
[StructLayout(LayoutKind.Sequential, Pack = 4)]
public struct Input { public uint Seq; public float X, Y, VX, VY; public int Facing, Hp, HpMax, Flags; public uint CmdSeq; public int Cmd, Boss, Difficulty; public uint StrikeWrite; public int Immune; }
[StructLayout(LayoutKind.Sequential, Pack = 4)]
public struct Strike { public int Slot, Type, Damage, Direction; }
[StructLayout(LayoutKind.Sequential, Pack = 4)]
public struct FrameHead { public uint SeqA, Tick; public int Npcs, Projectiles, Day; public uint SeqB; public int Pad0, Pad1; }
[StructLayout(LayoutKind.Sequential, Pack = 4)]
public struct NpcOut
{
    public int Slot, Type, Width, Height, FrameX, FrameY, Direction, Alpha; public uint Color;
    public int Life, LifeMax, RealLife, Flags, Damage; public float X, Y, VX, VY, Rotation, Scale, Ai0, Ai1, Ai2, Ai3, DrawY; public int FrameCount;
}
[StructLayout(LayoutKind.Sequential, Pack = 4)]
public struct ProjOut { public int Slot, Type, Width, Height, Frame, Direction, Alpha, Damage, Identity, TimeLeft; public float X, Y, VX, VY, Rotation, Scale, Ai0, Ai1; public int FrameCount; }
[StructLayout(LayoutKind.Sequential, Pack = 4)]
public struct Hurt { public int Kind, Slot, Type, Damage, Direction; public uint Tick; }
[StructLayout(LayoutKind.Sequential, Pack = 4)]
public unsafe struct Sound { public float X, Y, Volume, Pitch; public fixed byte Path[112]; }

public sealed unsafe class Shared : IDisposable
{
    public const uint MagicValue = 0x4254524E, VersionValue = 3;
    public const int InputAt = 256, StrikesAt = 512, StrikeCount = 64, HurtAt = 2048, HurtCount = 64, SoundAt = 4096, SoundCount = 64;
    public const int FramesAt = 16384, Stride = 131072, Frames = 3, Size = FramesAt + Stride * Frames;
    readonly MemoryMappedFile file; readonly MemoryMappedViewAccessor view; public readonly byte* P;
    public Header* Head => (Header*)P;
    public Input* In => (Input*)(P + InputAt);
    public Strike* Strikes => (Strike*)(P + StrikesAt);
    public Hurt* Hurts => (Hurt*)(P + HurtAt);
    public Sound* Sounds => (Sound*)(P + SoundAt);
    public FrameHead* Frame(uint i) => (FrameHead*)(P + FramesAt + Stride * (int)i);
    public Shared(string name)
    {
        file = MemoryMappedFile.CreateOrOpen(name, Size);
        view = file.CreateViewAccessor(0, Size);
        byte* p = null; view.SafeMemoryMappedViewHandle.AcquirePointer(ref p); P = p;
    }
    public void Dispose() { view.SafeMemoryMappedViewHandle.ReleasePointer(); view.Dispose(); file.Dispose(); }
}
