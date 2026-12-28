"""TUNG sounds and death screen for the Tung controller (mod/tung/, local only: source-game assets are never committed).

    tools/.venv/Scripts/python.exe tools/tung/tung_assets.py

Sounds: USoundWave BINKA - the `ABEU` header (0x1C bytes, inline in the package) + the .ubulk (data with its SEEK
chunks) is a UE Bink Audio stream that tools/vgmstream decodes (.ueba). tungjump is played from 1.0 s at volume 3
(BP_Player.jumpscare PlaySound2D), so its WAV starts there; volume above 1 is applied by the controller (clamped).
Death screen (WB_DEAD): the Image_43 texture, the four TextBlocks rasterised with TUNG's own Roboto-Regular at
UMG's 88 pt (Slate: 96 dpi -> 117.3 px at the 1080p reference), and the FadeIn animation's curves (ticks 60000/s,
cubic keys with flat tangents -> Hermite between keys).
"""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "extracted/tung/raw/TUNG/Content/SYSTEM/Sounds"
JSON = ROOT / "extracted/tung/json/TUNG/Content/SYSTEM/Widgets/WB_DEAD.json"
EXPORT = ROOT / "extracted/tung/export"
FONT = ROOT / "extracted/tung/raw/Engine/Content/Slate/Fonts/Roboto-Regular.ttf"
OUT = ROOT / "mod/tung"
VGM = ROOT / "tools/vgmstream/vgmstream-cli.exe"
SOUNDS = {  # role -> (package under SYSTEM/Sounds, start offset s)
    "chase_loop": ("TUNG", 0.0),
    "tungjump": ("tungjump", 1.0),
    "body_drop": ("body-drop-SBA-300071769", 0.0),
    "tackle": ("hit/football-tackle-impact-SBA-300118919", 0.0),
    "mud": ("hit/impact-mud-splatter-SBA-300130112", 0.0),
    "punch": ("hit/punch-face-hard-SBA-300114853", 0.0),
    "heaven": ("heaven_tung", 0.0),
}
TICKS = 60000.0
PT_TO_PX = 96.0 / 72.0


def decode(package, start_s, wav):
    head = (RAW / f"{package}.uasset").read_bytes()
    i = head.find(b"ABEU")
    if i < 0:
        raise ValueError(f"{package}: no BINKA header")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "s.ueba"
        src.write_bytes(head[i:i + 0x1C] + (RAW / f"{package}.ubulk").read_bytes())
        full = Path(tmp) / "s.wav"
        subprocess.run([str(VGM), "-o", str(full), str(src)], check=True, capture_output=True)
        if start_s <= 0:
            wav.write_bytes(full.read_bytes())
            return
        import wave
        with wave.open(str(full)) as r:
            rate, ch, width = r.getframerate(), r.getnchannels(), r.getsampwidth()
            r.setpos(min(r.getnframes(), int(start_s * rate)))
            data = r.readframes(r.getnframes())
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(ch)
            w.setsampwidth(width)
            w.setframerate(rate)
            w.writeframes(data)


def build_audio():
    (OUT / "sounds").mkdir(parents=True, exist_ok=True)
    files = {}
    for role, (package, start) in SOUNDS.items():
        wav = OUT / "sounds" / f"{role}.wav"
        decode(package, start, wav)
        files[role] = wav.relative_to(ROOT / "mod").as_posix()
    return files


def etdi(img, path):
    rgba = img.convert("RGBA")
    path.write_bytes(b"ETDI" + struct.pack("<II", *rgba.size) + rgba.tobytes())


def curve(c):
    keys = [[t["Value"] / TICKS, v["Value"]] for t, v in zip(c["Times"], c["Values"])]
    return keys


def build_death_screen():
    (OUT / "death").mkdir(parents=True, exist_ok=True)
    exports = json.loads(JSON.read_text(encoding="utf-8"))
    by_name = {e["Name"]: e for e in exports}

    def at(r):  # ObjectPath "<package>.<export index>": names repeat across outers (every MovieSceneFloatSection_0)
        return exports[int(r["ObjectPath"].rsplit(".", 1)[1])]
    # FadeIn: possessable GUID -> widget, binding -> tracks -> sections -> curves
    scene = next(e for e in exports if e["Type"] == "MovieScene")["Properties"]
    widget_of = {p["Guid"]: p["Name"] for p in scene["Possessables"]}
    tracks = {}
    for binding in scene["ObjectBindings"]:
        w = widget_of[binding["ObjectGuid"]]
        for t in binding["Tracks"]:
            track = at(t)["Properties"]
            section = at(track["Sections"][0])["Properties"]
            prop = track["PropertyBinding"]["PropertyName"]
            if "FloatCurve" in section:
                tracks[w] = {"property": prop, "keys": curve(section["FloatCurve"])}
            else:
                tracks[w] = {"property": prop, **{c: curve(section[f"{n}Curve"]) for c, n in
                                                  (("r", "Red"), ("g", "Green"), ("b", "Blue"), ("a", "Alpha"))}}
    # the image: stretched over the whole canvas, render scale 1.01, starts at its ColorAndOpacity (black)
    img = Image.open(EXPORT / "tex/dead_image.png")
    etdi(img, OUT / "death" / "image.etdi")
    image_props = by_name["Image_43"]["Properties"]
    widgets = [{"name": "Image_43", "texture": "tung/death/image.etdi", "anchors": [0, 0, 1, 1], "offsets": [0, 0, 0, 0],
                "scale": image_props["RenderTransform"]["Scale"]["X"], "color": [0, 0, 0, 1], "opacity": 1.0}]
    font = ImageFont.truetype(str(FONT), round(88 * PT_TO_PX))
    for e in exports:
        if e["Type"] != "TextBlock":
            continue
        p = e["Properties"]
        slot = at(p["Slot"])["Properties"]
        layout = slot["LayoutData"]
        off = layout.get("Offsets", {})
        anchors = layout.get("Anchors", {})
        amin, amax = anchors.get("Minimum", {}), anchors.get("Maximum", anchors.get("Minimum", {}))
        text = p["Text"]["LocalizedString"]
        spec = p.get("ColorAndOpacity", {}).get("SpecifiedColor")
        color = [spec["R"], spec["G"], spec["B"], spec["A"]] if spec else [1.0, 1.0, 1.0, 1.0]
        # glyphs drawn white on transparent (linear colour applied at draw time, as Slate tints text)
        x0, y0, x1, y1 = font.getbbox(text)
        ascent, descent = font.getmetrics()
        label = Image.new("RGBA", (x1 + 4, ascent + descent), (0, 0, 0, 0))
        ImageDraw.Draw(label).text((0, 0), text, font=font, fill=(255, 255, 255, 255))
        name = e["Name"]
        etdi(label, OUT / "death" / f"{name}.etdi")
        widgets.append({"name": name, "texture": f"tung/death/{name}.etdi", "text_size": list(label.size),
                        "anchors": [amin.get("X", 0), amin.get("Y", 0), amax.get("X", amin.get("X", 0)), amax.get("Y", amin.get("Y", 0))],
                        "offsets": [off.get("Left", 0), off.get("Top", 0), off.get("Right", 0), off.get("Bottom", 0)],
                        "auto_size": bool(slot.get("bAutoSize")), "justify": p.get("Justification", "ETextJustify::Left").split("::")[-1],
                        "color": color, "opacity": float(p.get("RenderOpacity", 1.0))})
    spec = {"reference": [1920, 1080], "widgets": widgets, "fade_in": tracks,
            "fade_in_length": max(k[0] for t in tracks.values() for c in t.values() if isinstance(c, list) for k in c)}
    (OUT / "death" / "death_screen.json").write_text(json.dumps(spec, indent=1))
    return "tung/death/death_screen.json"


if __name__ == "__main__":
    print(build_audio())
    print(build_death_screen())
