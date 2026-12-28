"""Runtime fixes for the installed soulstruct (the venv package is not edited). Import before decoding spline clips.

- spline_compression.unpack_quantized_quaternion: ThreeComp48 rotations called reader.unpack_value("3h"), which raises
  for three values; DS3 Midir's clips use ThreeComp48 (2026-10-26). Same decoding with reader.unpack("3h").
"""
from soulstruct.havok import spline_compression as _sc

_original = _sc.unpack_quantized_quaternion


def _unpack_quantized_quaternion(reader, rotation_quantization_type):
    if rotation_quantization_type == _sc.RotationQuantizationType.ThreeComp48:
        x, y, z = reader.unpack("3h")
        return _sc.Quaternion.decode_ThreeComp48(x, y, z)
    return _original(reader, rotation_quantization_type)


_sc.unpack_quantized_quaternion = _unpack_quantized_quaternion
