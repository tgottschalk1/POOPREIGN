using System;
using System.Collections;
using System.Collections.Generic;
using System.Reflection;
using UnityEngine;

namespace RefLab
{
    // Reflection dumps of component / entity-state data as JSON. Only plain data is written: numbers, strings, enums,
    // vectors, colours, curves (keys), names of referenced Unity objects, and arrays of those.
    static class Refl
    {
        static readonly Dictionary<(Type, bool), FieldInfo[]> cache = new Dictionary<(Type, bool), FieldInfo[]>();

        internal static FieldInfo[] Fields(Type type, bool isStatic, Type stopAt)
        {
            if (cache.TryGetValue((type, isStatic), out var list)) return list;
            var fields = new List<FieldInfo>();
            var flags = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.DeclaredOnly | (isStatic ? BindingFlags.Static : BindingFlags.Instance);
            for (var t = type; t != null && t != stopAt && t != typeof(object) && t != typeof(MonoBehaviour); t = t.BaseType)
                foreach (var f in t.GetFields(flags))
                    if (!f.IsLiteral && !f.Name.Contains("<") && Simple(f.FieldType)) fields.Add(f);
            list = fields.ToArray();
            cache[(type, isStatic)] = list;
            return list;
        }

        static bool Simple(Type t)
        {
            if (t.IsArray) return Simple(t.GetElementType());
            return t.IsPrimitive || t.IsEnum || t == typeof(string) || t == typeof(Vector3) || t == typeof(Vector2) || t == typeof(Color)
                   || t == typeof(Quaternion) || t == typeof(AnimationCurve) || typeof(UnityEngine.Object).IsAssignableFrom(t)
                   || t.FullName == "EntityStates.SerializableEntityStateType" || t.FullName == "RoR2.Skills.SkillDef";
        }

        internal static string Value(object v, int depth = 0)
        {
            if (v == null) return "null";
            switch (v)
            {
                case string s: { var sb = new System.Text.StringBuilder(); J.Str(sb, s); return sb.ToString(); }
                case bool b: return b ? "true" : "false";
                case float f: { var sb = new System.Text.StringBuilder(); J.Num(sb, f); return sb.ToString(); }
                case double d: { var sb = new System.Text.StringBuilder(); J.Num(sb, (float)d); return sb.ToString(); }
                case Enum e: { var sb = new System.Text.StringBuilder(); J.Str(sb, e.ToString()); return sb.ToString(); }
                case Vector3 v3: return new JA().Add(v3.x).Add(v3.y).Add(v3.z).ToString();
                case Vector2 v2: return new JA().Add(v2.x).Add(v2.y).ToString();
                case Quaternion q: return new JA().Add(q.x).Add(q.y).Add(q.z).Add(q.w).ToString();
                case Color c: return new JA().Add(c.r).Add(c.g).Add(c.b).Add(c.a).ToString();
                case AnimationCurve curve:
                {
                    var arr = new JA();
                    if (curve.keys != null)
                        foreach (var k in curve.keys) arr.Add(new J().N("t", k.time).N("v", k.value).N("in", k.inTangent).N("out", k.outTangent));
                    return arr.ToString();
                }
                case UnityEngine.Object o:
                {
                    var sb = new System.Text.StringBuilder();
                    if (!o) return "null";
                    J.Str(sb, o.name);
                    return sb.ToString();
                }
                case Array a:
                {
                    if (depth > 0) return "null";
                    var sb = new System.Text.StringBuilder("[");
                    int n = 0;
                    foreach (var item in a)
                    {
                        if (n++ > 0) sb.Append(',');
                        if (n > 64) { sb.Append("\"...\""); break; }
                        sb.Append(Value(item, depth + 1));
                    }
                    return sb.Append(']').ToString();
                }
            }
            var type = v.GetType();
            if (type.IsPrimitive) return Convert.ToString(v, System.Globalization.CultureInfo.InvariantCulture);
            if (type.FullName == "EntityStates.SerializableEntityStateType")
            {
                var st = type.GetProperty("stateType")?.GetValue(v) as Type;
                return Value(st?.FullName);
            }
            if (type.FullName == "RoR2.Skills.SkillDef" || type.IsSubclassOf(typeof(ScriptableObject)))
                return Value(((ScriptableObject)v).name);
            return "null";
        }

        // {"field": value, ...} for the declared fields of `obj` down to (excluding) `stopAt`.
        internal static string Dump(object obj, Type stopAt, bool isStatic = false, Type typeOverride = null)
        {
            var type = typeOverride ?? obj.GetType();
            var sb = new System.Text.StringBuilder("{");
            bool first = true;
            foreach (var f in Fields(type, isStatic, stopAt))
            {
                string value;
                try { value = Value(f.GetValue(isStatic ? null : obj)); }
                catch (Exception) { continue; }
                if (!first) sb.Append(',');
                first = false;
                J.Str(sb, f.Name);
                sb.Append(':').Append(value);
            }
            return sb.Append('}').ToString();
        }

        internal static string Path(Transform t, Transform root)
        {
            var parts = new List<string>();
            for (var x = t; x != null && x != root; x = x.parent) parts.Add(x.name);
            parts.Reverse();
            return string.Join("/", parts);
        }
    }
}
