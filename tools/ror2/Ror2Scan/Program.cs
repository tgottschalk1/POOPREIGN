// Ror2Scan <RoR2.dll> <out.json> [namespace prefix...]
// For every type under the given namespaces (default "EntityStates"): base type, fields (with constant initial values
// from .cctor/.ctor) and, per method, the instruction stream reduced to literals, field accesses and calls. The Python
// side (tools/ror2/ror2_states.py) pattern-matches PlayAnimation/PlaySound/projectile/hitbox usage from it.
using System.Text.Json;
using Mono.Cecil;
using Mono.Cecil.Cil;

var dll = args[0];
var output = args[1];
var prefixes = args.Length > 2 ? args[2..] : new[] { "EntityStates" };
var resolver = new DefaultAssemblyResolver();
resolver.AddSearchDirectory(Path.GetDirectoryName(Path.GetFullPath(dll))!);
var module = ModuleDefinition.ReadModule(dll, new ReaderParameters { AssemblyResolver = resolver });

object? Literal(Instruction i) => i.OpCode.Code switch
{
    Code.Ldstr => i.Operand as string,
    Code.Ldc_R4 => (float)i.Operand,
    Code.Ldc_R8 => (double)i.Operand,
    Code.Ldc_I4 => (int)i.Operand,
    Code.Ldc_I4_S => (int)(sbyte)i.Operand,
    Code.Ldc_I4_0 => 0, Code.Ldc_I4_1 => 1, Code.Ldc_I4_2 => 2, Code.Ldc_I4_3 => 3, Code.Ldc_I4_4 => 4,
    Code.Ldc_I4_5 => 5, Code.Ldc_I4_6 => 6, Code.Ldc_I4_7 => 7, Code.Ldc_I4_8 => 8, Code.Ldc_I4_M1 => -1,
    _ => null
};

List<object[]> Stream(MethodDefinition m)
{
    var list = new List<object[]>();
    if (!m.HasBody) return list;
    foreach (var i in m.Body.Instructions)
    {
        var lit = Literal(i);
        if (lit != null) { list.Add(new object[] { "lit", lit }); continue; }
        switch (i.Operand)
        {
            case MethodReference mr when i.OpCode.FlowControl == FlowControl.Call:
                list.Add(new object[] { i.OpCode.Code == Code.Newobj ? "new" : "call", mr.DeclaringType.FullName + "::" + mr.Name, mr.Parameters.Count });
                break;
            case FieldReference fr:
                list.Add(new object[] { i.OpCode.Name, fr.DeclaringType.FullName + "::" + fr.Name });
                break;
            case TypeReference tr when i.OpCode.Code == Code.Ldtoken || i.OpCode.Code == Code.Newarr:
                list.Add(new object[] { i.OpCode.Name, tr.FullName });
                break;
        }
    }
    return list;
}

Dictionary<string, object> Defaults(TypeDefinition t)
{
    // stsfld/stfld immediately preceded by a literal in .cctor/.ctor = declared initial value
    var d = new Dictionary<string, object>();
    foreach (var m in t.Methods.Where(m => m.IsConstructor && m.HasBody))
    {
        var ins = m.Body.Instructions;
        for (int k = 1; k < ins.Count; ++k)
            if (k >= 2 && (ins[k].OpCode.Code == Code.Stsfld || ins[k].OpCode.Code == Code.Stfld) && ins[k].Operand is FieldReference hf &&
                ins[k - 1].Operand is MethodReference hm && hm.Name == "StringToHash" && ins[k - 2].Operand is string hs)
                d[hf.Name] = "hash:" + hs;  // Animator.StringToHash("Bite") -> the animator state/parameter name
            else if ((ins[k].OpCode.Code == Code.Stsfld || ins[k].OpCode.Code == Code.Stfld) && ins[k].Operand is FieldReference f && Literal(ins[k - 1]) is object v)
                d[f.Name] = v;
    }
    return d;
}

var types = new List<object>();
foreach (var t in module.GetTypes())
{
    if (!prefixes.Any(p => (t.FullName ?? "").StartsWith(p))) continue;
    types.Add(new
    {
        name = t.FullName,
        @base = t.BaseType?.FullName,
        fields = t.Fields.Select(f => new { f.Name, type = f.FieldType.FullName, f.IsStatic, f.IsPublic,
            serialized = f.CustomAttributes.Any(a => a.AttributeType.Name == "SerializeField") }).ToList(),
        defaults = Defaults(t),
        methods = t.Methods.Where(m => m.HasBody).Select((m, i) => (m, i)).ToDictionary(x => x.m.Name + (t.Methods.Count(y => y.Name == x.m.Name) > 1 ? "#" + x.i : ""), x => Stream(x.m))
    });
}
File.WriteAllText(output, JsonSerializer.Serialize(new { dll = Path.GetFileName(dll), types }, new JsonSerializerOptions { NumberHandling = System.Text.Json.Serialization.JsonNumberHandling.AllowNamedFloatingPointLiterals }));
Console.WriteLine($"{types.Count} types scanned");
