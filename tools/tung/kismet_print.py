"""Print a blueprint's Kismet bytecode (CUE4Parse JSON from TungExtract `json`) as readable pseudocode.

    tools/.venv/Scripts/python.exe tools/tung/kismet_print.py extracted/tung/json/.../BP_TUNG.json [function-substring]
"""
import json
import sys


def name_of(ref):
    if isinstance(ref, dict):
        if "Path" in ref:
            return ".".join(ref["Path"])
        if "Property" in ref:
            return ref["Property"]["Name"]
        if "ObjectName" in ref:
            n = ref["ObjectName"]
            return n.split("'")[1] if "'" in n else n
    return str(ref)


def ex(e):
    try:
        return _ex(e)
    except (KeyError, TypeError, AttributeError):
        rest = {a: b for a, b in (e or {}).items() if a != "StatementIndex"}
        return f"?{json.dumps(rest)[:240]}"


def _ex(e):
    if e is None:
        return "null"
    t = e.get("Token", "?")
    k = t[3:] if t.startswith("EX_") else t
    if k in ("LocalVariable", "InstanceVariable", "LocalOutVariable", "DefaultVariable"):
        return name_of(e["Variable"])
    if k in ("FloatConst", "DoubleConst", "IntConst", "ByteConst", "Int64Const", "NameConst", "IntConstByte"):
        return repr(e.get("Value"))
    if k == "StringConst" or k == "UnicodeStringConst":
        return json.dumps(e.get("Value"))
    if k == "TextConst":
        v = e.get("Value", {})
        return "TEXT" + json.dumps(v.get("SourceString") or v.get("Text") or v)[:120]
    if k in ("True", "False", "Self", "NoObject", "Nothing", "IntZero", "IntOne", "NoInterface"):
        return {"True": "true", "False": "false", "Self": "self", "NoObject": "None", "Nothing": "",
                "IntZero": "0", "IntOne": "1", "NoInterface": "None"}[k]
    if k == "ObjectConst":
        return "<" + name_of(e.get("Value")) + ">"
    if k in ("VectorConst", "RotationConst", "TransformConst", "Vector3fConst"):
        return k[:-5] + json.dumps(e.get("Value"))
    if k in ("FinalFunction", "LocalFinalFunction", "VirtualFunction", "LocalVirtualFunction", "CallMath"):
        fn = e.get("Function") or e.get("VirtualFunctionName")
        return f"{name_of(fn)}({', '.join(ex(p) for p in e.get('Parameters', []))})"
    if k in ("Context", "Context_FailSilent", "ClassContext"):
        return f"{ex(e['ObjectExpression'])}.{ex(e['ContextExpression'])}"
    if k in ("Let", "LetObj", "LetBool", "LetWeakObjPtr", "LetDelegate", "LetMulticastDelegate", "LetValueOnPersistentFrame"):
        target = e.get("Variable") or e.get("DestinationProperty")
        return f"{ex(target) if isinstance(target, dict) and 'Token' in target else name_of(target)} = {ex(e.get('Expression') or e.get('Assignment'))}"
    if k == "StructConst":
        return f"{name_of(e.get('Struct'))}{{{', '.join(ex(p) for p in e.get('Properties', []))}}}"
    if k == "StructMemberContext":
        return f"{ex(e['StructExpression'])}.{name_of(e['Property'])}"
    if k in ("DynamicCast", "MetaCast", "ObjToInterfaceCast", "CrossInterfaceCast", "InterfaceToObjCast"):
        return f"Cast<{name_of(e.get('ClassPtr') or e.get('InterfaceClass'))}>({ex(e['Target'])})"
    if k in ("PrimitiveCast",):
        return f"({e.get('ConversionType')}){ex(e['Target'])}"
    if k == "InstanceDelegate":
        return f"&{e.get('FunctionName')}"
    if k == "BindDelegate":
        return f"{ex(e['Delegate'])}.Bind({ex(e['ObjectTerm'])}, {e.get('FunctionName')})"
    if k in ("AddMulticastDelegate", "RemoveMulticastDelegate"):
        return f"{ex(e['Delegate'])} {'+=' if k.startswith('Add') else '-='} {ex(e.get('DelegateToAdd') or e.get('DelegateToRemove') or e.get('DelegateToClear'))}"
    if k == "SetArray":
        return f"[{', '.join(ex(p) for p in e.get('Elements', []))}]"
    if k == "ArrayConst":
        return f"[{', '.join(ex(p) for p in e.get('Elements', []))}]"
    if k == "SoftObjectConst":
        return "soft:" + ex(e.get("Value"))
    if k == "SwitchValue":
        cases = "; ".join(f"{ex(c['CaseIndexValueTerm'])}: {ex(c['CaseTerm'])}" for c in e.get("Cases", []))
        return f"switch({ex(e['IndexTerm'])}) {{{cases}; default: {ex(e['DefaultTerm'])}}}"
    if k == "Return":
        return f"return {ex(e.get('ReturnExpression'))}"
    if k in ("Jump",):
        return f"goto {e.get('CodeOffset')}"
    if k == "JumpIfNot":
        return f"if not {ex(e['BooleanExpression'])}: goto {e.get('CodeOffset')}"
    if k == "ComputedJump":
        return f"goto computed {ex(e['CodeOffsetExpression'])}"
    if k == "PushExecutionFlow":
        return f"push flow {e.get('PushingAddress')}"
    if k == "PopExecutionFlow":
        return "pop flow"
    if k == "PopExecutionFlowIfNot":
        return f"pop flow if not {ex(e['BooleanExpression'])}"
    if k == "SkipOffsetConst":
        return repr(e.get("Value"))
    if k == "Skip":
        return ex(e.get("SkipExpression"))
    if k in ("EndOfScript", "Tracepoint", "WireTracepoint", "Breakpoint"):
        return f"<{k}>"
    if k == "InterfaceContext":
        return ex(e.get("InterfaceValue"))
    rest = {a: b for a, b in e.items() if a not in ("Token", "StatementIndex")}
    return f"{k}{json.dumps(rest)[:200]}"


def main(path, only=None):
    exports = json.load(open(path, encoding="utf-8"))
    for e in exports:
        if e["Type"] != "Function" or (only and only.lower() not in e["Name"].lower()):
            continue
        print(f"\n=== {e['Name']}  [{e.get('FunctionFlags', '')}]")
        for st in e.get("ScriptBytecode") or []:
            print(f"  {st.get('StatementIndex', ''):>5}: {ex(st)}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
