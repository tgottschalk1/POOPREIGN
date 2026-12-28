// Reconstruct source cloth field values into native classes; never copy source layouts.
using System.Collections;
using System.Globalization;
using System.Numerics;
using System.Reflection;
using System.Text.Json;
using HKLib.hk2018;

static class NrMetadataCloth
{
    public static int Run(string source, string output, string report)
    {
        using var document = JsonDocument.Parse(File.ReadAllText(source));
        var assembly = typeof(hkRootLevelContainer).Assembly;
        var adapted = new HashSet<string>();
        var identities = new Dictionary<(long, Type), object>();
        object? ConvertValue(JsonElement value, Type expected, string path)
        {
            if (value.ValueKind == JsonValueKind.Null) return null;
            if (value.ValueKind == JsonValueKind.Object && value.TryGetProperty("omitted", out _))
                throw new InvalidDataException($"Source value omitted: {path}");
            if (expected == typeof(string)) return value.GetString();
            if (expected == typeof(bool)) return value.GetBoolean();
            if (expected.IsEnum) return Enum.ToObject(expected, value.GetInt64());
            if (expected.IsPrimitive) return value.Deserialize(expected);
            if (value.ValueKind == JsonValueKind.Array)
            {
                var values = value.EnumerateArray().ToArray();
                if (expected == typeof(hkPropertyBag) && values.Length == 0) return new hkPropertyBag();
                if (expected == typeof(Vector4)) return new Vector4(values[0].GetSingle(), values[1].GetSingle(), values[2].GetSingle(), values[3].GetSingle());
                if (expected == typeof(Quaternion)) return new Quaternion(values[0].GetSingle(), values[1].GetSingle(), values[2].GetSingle(), values[3].GetSingle());
                if (expected == typeof(Vector3)) return new Vector3(values[0].GetSingle(), values[1].GetSingle(), values[2].GetSingle());
                if (expected == typeof(Matrix4x4))
                {
                    var f = (values.Length == 16 ? values : values.SelectMany(v => v.EnumerateArray()).ToArray()).Select(v => v.GetSingle()).ToArray();
                    if (f.Length != 16) throw new InvalidDataException($"Invalid matrix {path}");
                    return new Matrix4x4(f[0],f[1],f[2],f[3],f[4],f[5],f[6],f[7],f[8],f[9],f[10],f[11],f[12],f[13],f[14],f[15]);
                }
                if (expected.IsArray)
                {
                    var type = expected.GetElementType()!;
                    var array = Array.CreateInstance(type, values.Length);
                    for (int i = 0; i < values.Length; i++) array.SetValue(ConvertValue(values[i], type, path + $"[{i}]"), i);
                    return array;
                }
                if (typeof(IList).IsAssignableFrom(expected))
                {
                    var list = (IList)Activator.CreateInstance(expected)!;
                    var type = expected.GetGenericArguments().Single();
                    for (int i = 0; i < values.Length; i++) list.Add(ConvertValue(values[i], type, path + $"[{i}]"));
                    return list;
                }
                throw new InvalidDataException($"Unsupported source array {path}: {expected}");
            }
            string name = value.GetProperty("__type").GetString()!;
            if (!(name.StartsWith("hcl", StringComparison.Ordinal) || name.StartsWith("hk", StringComparison.Ordinal)))
                throw new InvalidDataException($"Unexpected cloth class {name}");
            var concrete = assembly.GetType("HKLib.hk2018." + name.Replace("::", "+"))
                ?? (expected.IsGenericType && expected.Name.Split('`')[0] == name ? expected : null)
                ?? throw new InvalidDataException($"Missing native cloth class {name} at {path}");
            if (!expected.IsAssignableFrom(concrete)) throw new InvalidDataException($"Class mismatch {path}: {name}/{expected}");
            var identity = (value.GetProperty("__source_address").GetInt64(), concrete);
            if (identities.TryGetValue(identity, out var existing))
            {
                if (!expected.IsInstanceOfType(existing)) throw new InvalidDataException($"Source identity type mismatch {path}");
                return existing;
            }
            var instance = Activator.CreateInstance(concrete)!;
            identities.Add(identity, instance);
            var fields = concrete.GetFields(BindingFlags.Public | BindingFlags.Instance);
            var set = new HashSet<string>();
            foreach (var member in value.EnumerateObject().Where(p => !p.Name.StartsWith("__", StringComparison.Ordinal)))
            {
                var field = fields.SingleOrDefault(f => f.Name == "m_" + member.Name);
                if (field == null) throw new InvalidDataException($"Native field missing {path}.{member.Name} ({name})");
                field.SetValue(instance, ConvertValue(member.Value, field.FieldType, path + "." + member.Name));
                set.Add(field.Name);
            }
            foreach (var field in fields.Where(f => !set.Contains(f.Name))) adapted.Add(name + "." + field.Name);
            if (name == "hclSimClothData")
            {
                var constraints = (IList)concrete.GetField("m_staticConstraintSets")!.GetValue(instance)!;
                for (int i = 0; i < constraints.Count; i++)
                {
                    var constraint = constraints[i]!;
                    var idField = constraint.GetType().GetField("m_constraintId")!;
                    var handle = idField.GetValue(constraint)!;
                    var valueField = handle.GetType().GetField("m_value")!;
                    valueField.SetValue(handle, System.Convert.ChangeType(i, valueField.FieldType, CultureInfo.InvariantCulture));
                    idField.SetValue(constraint, handle);
                }
            }
            if (instance is hclBufferDefinition buffer && System.Convert.ToInt32(buffer.m_type) == 4)
            {
                // Converted FLVER uses native separate position/normal/tangent
                // streams, exactly as the local c3010 cloth buffer layout.
                var layout = buffer.m_bufferLayout!;
                for (int i = 0; i < 3; i++)
                {
                    layout.m_elementsLayout[i].m_slotId = (byte)i;
                    layout.m_elementsLayout[i].m_slotStart = 0;
                    layout.m_slots[i].m_stride = (byte)(i == 0 ? 12 : 4);
                }
                layout.m_slots[3].m_stride = 0;
            }
            return instance;
        }
        var root = (hkRootLevelContainer)ConvertValue(document.RootElement, typeof(hkRootLevelContainer), "root")!;
        if (!root.m_namedVariants.Any(v => v.m_variant is hclClothContainer))
            throw new InvalidDataException("Source has no cloth container");
        var ser = NrHavok.Serializer();
        using (var stream = File.Create(output)) ser.Write(root, stream);
        var check = (hkRootLevelContainer)ser.Read(new MemoryStream(File.ReadAllBytes(output)));
        if (check.m_namedVariants.Count != root.m_namedVariants.Count) throw new InvalidDataException("Cloth root count changed");
        var visited = new HashSet<(object, object)>();
        int valuesChecked = 0;
        void Verify(object? before, object? after, string path)
        {
            if (before == null || after == null)
            {
                if (before != after) throw new InvalidDataException($"Readback null changed: {path}");
                return;
            }
            if (before.GetType() != after.GetType()) throw new InvalidDataException($"Readback type changed: {path}");
            var type = before.GetType();
            if (type.IsPrimitive || type.IsEnum || before is string || type.IsValueType && type.Namespace == "System.Numerics")
            {
                valuesChecked++;
                if (!before.Equals(after)) throw new InvalidDataException($"Readback value changed: {path}: {before} -> {after}");
                return;
            }
            if (!visited.Add((before, after))) return;
            if (before is IEnumerable sequence)
            {
                var a = sequence.Cast<object?>().ToArray(); var b = ((IEnumerable)after).Cast<object?>().ToArray();
                if (a.Length != b.Length) throw new InvalidDataException($"Readback count changed: {path}");
                for (int i = 0; i < a.Length; i++) Verify(a[i], b[i], path + $"[{i}]");
                return;
            }
            foreach (var field in type.GetFields(BindingFlags.Public | BindingFlags.Instance))
                Verify(field.GetValue(before), field.GetValue(after), path + "." + field.Name);
        }
        Verify(root, check, "root");
        File.WriteAllText(report, JsonSerializer.Serialize(new { status = "STAGED_PENDING_GAMEPLAY", sourceObjects = identities.Count, valuesChecked,
            nativeAdaptedFields = adapted.Order().ToArray(),
            limitations = "Cloth solver behavior, native default fields and asset mapping require review and in-game testing" }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Cloth reconstructed: {root.m_namedVariants.Count} variants; {adapted.Count} native default fields");
        return 0;
    }
}
