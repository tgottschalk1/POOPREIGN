using System.Globalization;
using System.Text;
using UnityEngine;

namespace RefLab
{
    // Minimal JSON object writer (one recording line = one object). Values are written with invariant culture and
    // 4 decimals; vectors as arrays.
    sealed class J
    {
        readonly StringBuilder sb = new StringBuilder(256);
        bool first = true;

        public J() { sb.Append('{'); }

        void Key(string k)
        {
            if (!first) sb.Append(',');
            first = false;
            Str(sb, k);
            sb.Append(':');
        }

        public J S(string k, string v) { Key(k); if (v == null) sb.Append("null"); else Str(sb, v); return this; }
        public J N(string k, float v) { Key(k); Num(sb, v); return this; }
        public J N(string k, double v) { Key(k); Num(sb, (float)v); return this; }
        public J I(string k, long v) { Key(k); sb.Append(v.ToString(CultureInfo.InvariantCulture)); return this; }
        public J B(string k, bool v) { Key(k); sb.Append(v ? "true" : "false"); return this; }
        public J V(string k, Vector3 v) { Key(k); sb.Append('['); Num(sb, v.x); sb.Append(','); Num(sb, v.y); sb.Append(','); Num(sb, v.z); sb.Append(']'); return this; }
        public J Q(string k, Quaternion q) { Key(k); sb.Append('['); Num(sb, q.x); sb.Append(','); Num(sb, q.y); sb.Append(','); Num(sb, q.z); sb.Append(','); Num(sb, q.w); sb.Append(']'); return this; }
        public J Raw(string k, string json) { Key(k); sb.Append(json ?? "null"); return this; }
        public J O(string k, J obj) { Key(k); sb.Append(obj == null ? "null" : obj.ToString()); return this; }

        public override string ToString() => sb.ToString() + "}";

        internal static void Num(StringBuilder b, float v)
        {
            if (float.IsNaN(v) || float.IsInfinity(v)) { b.Append("null"); return; }
            b.Append(v.ToString("0.####", CultureInfo.InvariantCulture));
        }

        internal static void Str(StringBuilder b, string s)
        {
            b.Append('"');
            foreach (char c in s)
            {
                switch (c)
                {
                    case '"': b.Append("\\\""); break;
                    case '\\': b.Append("\\\\"); break;
                    case '\n': b.Append("\\n"); break;
                    case '\r': b.Append("\\r"); break;
                    case '\t': b.Append("\\t"); break;
                    default:
                        if (c < 32) b.Append("\\u").Append(((int)c).ToString("x4")); else b.Append(c);
                        break;
                }
            }
            b.Append('"');
        }
    }

    // JSON array builder for lists of values / objects.
    sealed class JA
    {
        readonly StringBuilder sb = new StringBuilder(64);
        bool first = true;
        public JA() { sb.Append('['); }
        void Sep() { if (!first) sb.Append(','); first = false; }
        public JA Add(J o) { Sep(); sb.Append(o.ToString()); return this; }
        public JA Add(string s) { Sep(); J.Str(sb, s); return this; }
        public JA Add(float v) { Sep(); J.Num(sb, v); return this; }
        public JA Add(Vector3 v) { Sep(); sb.Append('['); J.Num(sb, v.x); sb.Append(','); J.Num(sb, v.y); sb.Append(','); J.Num(sb, v.z); sb.Append(']'); return this; }
        public override string ToString() => sb.ToString() + "]";
    }
}
