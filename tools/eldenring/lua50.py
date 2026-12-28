"""Relocate data constants in original Lua 5.0 AI chunks, without recompiling.

Instruction bytes, branch offsets, stack sizes and function ordering are kept.
Layout reference: the workspace DSLuaDecompiler LuaFile.cs reader.
"""
import struct
import re
import hashlib


def relocate_goals(raw, goals, relocate_numbers=True, numeric_goals=None, inspect=None):
    if raw[:5] != b"\x1bLua\x50" or raw[5:10] != bytes((1,4,8,4,6)) or raw[13] != 8:
        raise ValueError("Unsupported source AI bytecode header")
    data, position, changes = bytearray(raw), 22, []
    numeric_goals=goals if numeric_goals is None else numeric_goals
    def read(fmt):
        nonlocal position
        size = struct.calcsize("<"+fmt)
        if position+size > len(data):raise ValueError("Truncated original Lua chunk")
        value = struct.unpack_from("<"+fmt,data,position)[0]
        position += size
        return value
    def string():
        nonlocal position
        length = read("Q")
        if position+length > len(data):raise ValueError("Invalid original Lua string length")
        if length:
            text = bytes(data[position:position+length])
            if inspect is not None:
                inspect["strings"].append(text[:-1].decode("utf-8", errors="replace"))
            def substitute(match):
                old = int(match[0])
                if old not in goals:
                    return match[0]
                replacement = str(goals[old]).encode()
                if len(match[0]) != len(replacement):
                    raise ValueError("Goal-name relocation must preserve string lengths")
                changes.append({"string_offset":position,"from_name_id":old,"to_name_id":goals[old]})
                return replacement
            text = re.sub(rb"(?<!\d)\d+(?!\d)", substitute, text)
            data[position:position+length]=text
        position += length
    def count():
        value=read("i")
        if not 0<=value<10000000:raise ValueError("Invalid original Lua array count")
        return value
    def function():
        nonlocal position
        string();read("i")
        position += 4  # upvalues, params, vararg, stack
        line_count=count();position += line_count*4
        for _ in range(count()):string();read("i");read("i")
        for _ in range(count()):string()
        for _ in range(count()):
            kind=read("B")
            if kind==1:read("B")
            elif kind==3:
                at=position;number=read("d")
                if relocate_numbers and number in numeric_goals:
                    struct.pack_into("<d",data,at,numeric_goals[number])
                    changes.append({"offset":at,"from":int(number),"to":numeric_goals[number]})
            elif kind in (4,20):string()
            elif kind!=0:raise ValueError(f"Unsupported original Lua constant tag {kind}")
        for _ in range(count()):function()
        instruction_count=count()
        if inspect is not None:
            inspect["instructions"].append(hashlib.sha256(data[position:position + instruction_count*4]).hexdigest())
        position += instruction_count*4
        if position>len(data):raise ValueError("Truncated original Lua instructions")
    function()
    if position!=len(data):raise ValueError("Unparsed original Lua tail")
    return bytes(data),changes


def inspect_chunk(raw):
    result = {"strings": [], "instructions": []}
    relocate_goals(raw, {}, inspect=result)
    return result
