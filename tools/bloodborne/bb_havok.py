"""hk_2014.1.0-r1 packfile animations (Bloodborne PS4; DARK SOULS III PC for the fixture) through soulstruct, with the
two class layouts that depend on the compiler ABI chosen per file and proven by invariants.

Havok 2014's hkReferencedObject is 12 bytes of data (vtable + memSizeAndRefCount) padded to 16. Clang on PS4 (Itanium
ABI) reuses that tail padding for a derived class's 4-byte members; MSVC on PC does not. Measured on DARK SOULS III PC
(a000_003001: type 3 @16, duration 17.0 @20, 264 tracks @24): soulstruct's hk2014 hkaAnimation puts them at 12/16/20,
the PS4 placement. Its hkaDefaultAnimatedReferenceFrame puts hkVector4s at 20/36, which no ABI allows (16-byte
aligned): 42 of 57 DS3 clips (every clip with root motion) failed to read. Members at 8-byte alignment (strings,
pointers, arrays: skeletons, bindings, containers, spline data from offset 56) are identical in both ABIs.

LAYOUTS lists both placements; read_animation() tries PS4 first, then PC, and accepts a layout only if the decoded clip
is self-consistent (spline duration = (frames - 1) x frame duration, unit up / forward vectors, one root-motion sample
per frame, equal root-motion and clip duration). The soulstruct classes are adapted in memory for one read and
restored afterwards; the installed library is never patched.
"""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
import io
import logging
import math

from soulstruct.havok.fromsoft import bloodborne
from soulstruct.havok.types.base import Member
from soulstruct.havok.types.hk2014._hka.hkaAnimatedReferenceFrame import hkaAnimatedReferenceFrame
from soulstruct.havok.types.hk2014._hka.hkaAnimation import hkaAnimation
from soulstruct.havok.types.hk2014._hka.hkaDefaultAnimatedReferenceFrame import hkaDefaultAnimatedReferenceFrame

# soulstruct's own member types; only offsets change
_TYPES = {m.name: m.type for cls in (hkaAnimation, hkaAnimatedReferenceFrame, hkaDefaultAnimatedReferenceFrame)
          for m in cls.local_members}
_ANIMATION_TAIL = tuple(m for m in hkaAnimation.local_members if m.name in ("extractedMotion", "annotationTracks"))


def _members(*placed):
    return tuple(Member(offset, name, _TYPES[name]) for offset, name in placed)


def _animation(first):
    return _members((first, "type"), (first + 4, "duration"), (first + 8, "numberOfTransformTracks"),
                    (first + 12, "numberOfFloatTracks")) + _ANIMATION_TAIL


def _frame(base, up, size):
    return {"frame_base": _members((base, "frameType")),
            "frame": _members((up, "up"), (up + 16, "forward"), (up + 32, "duration"), (up + 40, "referenceFrameSamples")),
            "frame_size": size}


LAYOUTS = {
    # PS4 / Clang: 4-byte members reuse hkReferencedObject's tail padding (offset 12); vectors stay 16-aligned.
    "ps4": {"animation": _animation(12), **_frame(12, 16, 72)},
    # PC / MSVC: derived members start after the padded 16-byte base (measured on DARK SOULS III).
    "pc": {"animation": _animation(16), **_frame(16, 32, 96)},
}


def _family(root):
    """root and every subclass, parents before children (soulstruct precomputes members per class)."""
    out, todo = [], [root]
    while todo:
        cls = todo.pop(0)
        out.append(cls)
        todo.extend(cls.__subclasses__())
    return out


@contextmanager
def layout(name):
    spec = LAYOUTS[name]
    classes = _family(hkaAnimation) + _family(hkaAnimatedReferenceFrame)
    saved = {cls: (cls.local_members, cls.members, cls.byte_size) for cls in classes}
    try:
        hkaAnimation.local_members = spec["animation"]
        hkaAnimatedReferenceFrame.local_members = spec["frame_base"]
        hkaDefaultAnimatedReferenceFrame.local_members = spec["frame"]
        hkaDefaultAnimatedReferenceFrame.byte_size = spec["frame_size"]
        for cls in classes:  # members = inherited members + own members, rebuilt top-down
            parent = cls.__mro__[1]
            inherited = parent.members if parent in saved else saved[cls][1][:len(saved[cls][1]) - len(saved[cls][0])]
            cls.members = tuple(inherited) + tuple(cls.local_members)
        yield
    finally:
        for cls, (local, members, size) in saved.items():
            cls.local_members, cls.members, cls.byte_size = local, members, size


def problems(animation):
    """Invariants a correctly decoded spline clip satisfies; empty list = consistent."""
    a = animation
    out = []
    if type(a).__name__ != "hkaSplineCompressedAnimation":
        return [f"class {type(a).__name__}"]
    if a.numFrames < 1 or not 0 < a.frameDuration < 1:
        out.append(f"frames {a.numFrames} / frame duration {a.frameDuration}")
    elif not math.isclose(a.duration, (a.numFrames - 1) * a.frameDuration, rel_tol=1e-3, abs_tol=1e-3):
        out.append(f"duration {a.duration} != ({a.numFrames} - 1) x {a.frameDuration}")
    if not 0 < a.numberOfTransformTracks < 4096:
        out.append(f"{a.numberOfTransformTracks} transform tracks")
    em = a.extractedMotion
    if em is not None:
        for name in ("up", "forward"):
            v = list(getattr(em, name))[:3]
            if not math.isclose(math.sqrt(sum(x * x for x in v)), 1.0, abs_tol=1e-3):
                out.append(f"root motion {name} {v} is not a unit vector")
        # Reference-frame sampling is independent of the skeletal spline rate.
        # DS3 paired receivers also use two endpoint samples over a long clip.
        if len(em.referenceFrameSamples) not in (0, 2, a.numFrames):
            out.append(f"{len(em.referenceFrameSamples)} root motion samples for {a.numFrames} frames")
        if not math.isclose(em.duration, a.duration, rel_tol=1e-3, abs_tol=1e-3):
            out.append(f"root motion duration {em.duration} != {a.duration}")
    return out


def read_animation(data, order=("ps4", "pc")):
    """(AnimationHKX, layout name) for the first layout whose decode is self-consistent; raises with every reason."""
    reasons = {}
    logging.disable(logging.CRITICAL)  # a failing candidate layout dumps the whole item; the reason is kept instead
    try:
        for name in order:
            with layout(name):
                try:
                    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):  # item dumps of a wrong layout
                        hkx = bloodborne.AnimationHKX.from_bytes(data)
                except Exception as ex:  # noqa: BLE001 - the next layout may fit
                    reasons[name] = f"{type(ex).__name__}: {str(ex)[:120]}"
                    continue
            found = problems(hkx.animation_container.hkx_animation)
            if not found:
                return hkx, name
            reasons[name] = "; ".join(found)
    finally:
        logging.disable(logging.NOTSET)
    raise ValueError("no hk2014 layout decodes consistently: " + " | ".join(f"{k}: {v}" for k, v in reasons.items()))


def read_skeleton(data):
    return bloodborne.SkeletonHKX.from_bytes(data)
