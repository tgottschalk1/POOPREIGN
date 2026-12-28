"""Render original Sekiro FMOD events to WAV through the user's installed libraries.

Preserves FEV sound-definition routing, variation and gain instead of guessing wave
names. Headless non-real-time output; source game is never launched or modified.
No FMOD binaries or original sound assets belong in Git.
"""
import argparse
import ctypes as c
import hashlib
import json
import os
from pathlib import Path
import re
import wave

P, I, U, S = c.c_void_p, c.c_int, c.c_uint, c.c_char_p
PP, PI, PS = c.POINTER(P), c.POINTER(I), c.POINTER(S)


class Renderer:
    def __init__(self, game):
        self.core = c.WinDLL(str(game / "fmodex64.dll"))
        self.event = c.WinDLL(str(game / "fmod_event64.dll"))
        self.functions = {}
        for name, args in {
            "EventSystem_Create": [PP], "EventSystem_GetSystemObject": [P, PP],
            "EventSystem_Init": [P, I, U, P, U], "EventSystem_SetMediaPath": [P, S],
            "EventSystem_Load": [P, S, P, PP], "EventSystem_Update": [P], "EventSystem_Release": [P],
            "EventProject_GetNumGroups": [P, PI], "EventProject_GetGroupByIndex": [P, I, I, PP],
            "EventGroup_GetInfo": [P, PI, PS], "EventGroup_GetNumGroups": [P, PI],
            "EventGroup_GetGroupByIndex": [P, I, I, PP], "EventGroup_GetNumEvents": [P, PI],
            "EventGroup_GetEventByIndex": [P, I, U, PP], "EventGroup_GetEvent": [P, S, U, PP],
            "Event_GetInfo": [P, PI, PS, P], "Event_Start": [P], "Event_GetState": [P, c.POINTER(U)],
            "Event_Stop": [P, I]
        }.items():
            fn = getattr(self.event, "FMOD_" + name)
            fn.argtypes = args
            self.functions[name] = fn
        self.core.FMOD_System_SetOutput.argtypes = [P, I]
        self.core.FMOD_System_SetDSPBufferSize.argtypes = [P, U, I]

    def call(self, name, *args):
        code = self.functions[name](*args)
        if code:
            raise RuntimeError(f"FMOD {name} returned {code}")

    def open(self, bank, output=None):
        system, core = P(), P()
        self.call("EventSystem_Create", c.byref(system))
        try:
            self.call("EventSystem_GetSystemObject", system, c.byref(core))
            code = self.core.FMOD_System_SetOutput(core, 5 if output else 2)
            if code:
                raise RuntimeError(f"FMOD SetOutput: {code}")
            code = self.core.FMOD_System_SetDSPBufferSize(core, 512, 2)
            if code:
                raise RuntimeError(f"FMOD SetDSPBufferSize: {code}")
            filename = c.create_string_buffer(str(output).encode()) if output else None
            self.call("EventSystem_Init", system, 32, 0, c.cast(filename, P) if filename else None, 0)
            self.call("EventSystem_SetMediaPath", system, (bank.parent.as_posix() + "/").encode())
            project = P()
            # FMOD prepends its media path even to an absolute load filename.
            self.call("EventSystem_Load", system, bank.name.encode(), None, c.byref(project))
            return system, project, filename
        except Exception:
            self.call("EventSystem_Release", system)
            raise

    def groups(self, project):
        result = {}

        def visit(group, prefix):
            index, name = I(), S()
            self.call("EventGroup_GetInfo", group, c.byref(index), c.byref(name))
            path = prefix + (name.value.decode(),)
            count = I()
            self.call("EventGroup_GetNumEvents", group, c.byref(count))
            for i in range(count.value):
                event = P()
                self.call("EventGroup_GetEventByIndex", group, i, 4, c.byref(event))
                self.call("Event_GetInfo", event, c.byref(index), c.byref(name), None)
                key = name.value.decode()
                if key in result:
                    raise ValueError(f"Ambiguous event name {key}")
                result[key] = path
            self.call("EventGroup_GetNumGroups", group, c.byref(count))
            for i in range(count.value):
                sub = P()
                self.call("EventGroup_GetGroupByIndex", group, i, 0, c.byref(sub))
                visit(sub, path)

        count = I()
        self.call("EventProject_GetNumGroups", project, c.byref(count))
        for i in range(count.value):
            group = P()
            self.call("EventProject_GetGroupByIndex", project, i, 0, c.byref(group))
            visit(group, ())
        return result

    def render(self, bank, name, output, bounded_loops=False):
        system, project, filename = self.open(bank, output)
        try:
            groups = self.groups(project)
            path = groups[name]
            group = project
            get_group = "EventProject_GetGroupByIndex"
            for component in path:
                # Enumerating by name is unnecessary: the source bank's group
                # tree is re-read and selected through its actual group indices.
                count = I()
                self.call("EventProject_GetNumGroups" if get_group.startswith("EventProject") else "EventGroup_GetNumGroups", group, c.byref(count))
                found = None
                for i in range(count.value):
                    candidate, index, group_name = P(), I(), S()
                    self.call(get_group, group, i, 0, c.byref(candidate))
                    self.call("EventGroup_GetInfo", candidate, c.byref(index), c.byref(group_name))
                    if group_name.value.decode() == component:
                        found = candidate
                        break
                if found is None:
                    raise ValueError("Source event group vanished")
                group, get_group = found, "EventGroup_GetGroupByIndex"
            event = P()
            self.call("EventGroup_GetEvent", group, name.encode(), 0, c.byref(event))
            self.call("Event_Start", event)
            state = U()
            for _ in range(1875):  # bounded20-second non-real-time rendering
                self.call("EventSystem_Update", system)
                self.call("Event_GetState", event, c.byref(state))
                if not state.value & 8:
                    break
            else:
                self.call("Event_Stop", event, 1)
                if not bounded_loops:
                    raise ValueError(f"Event {name} loops or exceeds the rendering limit")
        finally:
            self.call("EventSystem_Release", system)
        with wave.open(str(output), "rb") as wav:
            frames = wav.readframes(wav.getnframes())
            if not frames or not any(frames):
                raise ValueError(f"Silent decoded event {name}")
            return {"file": output.name, "frames": wav.getnframes(), "rate": wav.getframerate(), "bounded_loop": bool(state.value & 8),
                    "channels": wav.getnchannels(), "duration": wav.getnframes() / wav.getframerate(),
                    "sha256": hashlib.sha256(output.read_bytes()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bank", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--variants", type=int, default=2)
    parser.add_argument("--events-json", type=Path, help="JSON list of requested event names")
    parser.add_argument("--resume", action="store_true", help="Reuse authenticated successful renders and recorded failures for the same bank hash")
    parser.add_argument("--bounded-loops", action="store_true", help="retain bounded 20-second loop renders; playback must supply event cutoff")
    args = parser.parse_args()
    if not 1 <= args.variants <= 4:
        raise ValueError("variants must be1–4")
    game = Path(os.environ.get("SEKIRO_GAME_DIR", "C:/Program Files (x86)/Steam/steamapps/common/Sekiro"))
    renderer = Renderer(game)
    bank, out = args.bank.resolve(), args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    system, project, _ = renderer.open(bank)
    try:
        available = renderer.groups(project)
    finally:
        renderer.call("EventSystem_Release", system)
    wanted = json.loads(args.events_json.read_text()) if args.events_json else sorted(available)
    report = {"source_bank": bank.name, "source_sha256": hashlib.sha256(bank.read_bytes()).hexdigest(), "events": {}, "failures": {}}
    cached=out / "render_manifest.json"
    if args.resume and cached.exists():
        previous=json.loads(cached.read_text())
        if previous.get("source_sha256")==report["source_sha256"]:
            report=previous
    for name in sorted(set(wanted)):
        if not re.fullmatch(r"[a-z]\d{9}", name):
            raise ValueError(f"Unsafe/unsupported event name {name}")
        retry_loop = args.bounded_loops and "loops or exceeds" in report["failures"].get(name, "")
        if args.resume and (name in report["failures"] and not retry_loop or name in report["events"] and all(
                (out/s["file"]).is_file() and hashlib.sha256((out/s["file"]).read_bytes()).hexdigest()==s["sha256"]
                for s in report["events"][name])):
            continue
        if name not in available:
            report["failures"][name] = "Not present in this source event bank"
            continue
        try:
            samples = [renderer.render(bank, name, out / f"{name}_{i}.wav", args.bounded_loops) for i in range(args.variants)]
            report["events"][name] = list({s["sha256"]: s for s in samples}.values())
            report["failures"].pop(name, None)
        except Exception as error:
            report["failures"][name] = str(error)
        (out / "render_manifest.json").write_text(json.dumps(report, indent=2))
    (out / "render_manifest.json").write_text(json.dumps(report, indent=2))
    print(f"Rendered {len(report['events'])} original events; {len(report['failures'])} unresolved; {out}")


if __name__ == "__main__":
    main()
