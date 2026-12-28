// hk-dump <hkx> [regex on type name] : every Havok object of a 2018 tagfile with its fields (reflection over HKLib's
// classes; lists shortened). Used to find bone indices, variable values and names in behaviour/character files.
using System.Collections;
using System.Reflection;
using System.Text.RegularExpressions;
using HKLib.hk2018;

static class HkDump
{
    public static int Run(string path, string? typeFilter)
    {
        var root = NrHavok.Serializer().Read(new MemoryStream(File.ReadAllBytes(path)));
        var rx = typeFilter != null ? new Regex(typeFilter) : null;
        var objs = BehInfo.Walk(root);
        var ids = new Dictionary<object, int>(ReferenceEqualityComparer.Instance);
        for (int i = 0; i < objs.Count; i++) ids[objs[i]] = i;
        foreach (var o in objs)
        {
            if (rx != null && !rx.IsMatch(o.GetType().Name)) continue;
            Console.WriteLine($"#{ids[o]} {o.GetType().Name}");
            foreach (var f in o.GetType().GetFields(BindingFlags.Public | BindingFlags.Instance))
                Console.WriteLine($"    {f.Name} = {Show(f.GetValue(o), ids)}");
        }
        return 0;
    }

    static string Show(object? v, Dictionary<object, int> ids)
    {
        if (v == null) return "null";
        if (v is string s) return $"'{s}'";
        if (ids.TryGetValue(v, out int id)) return $"#{id} {v.GetType().Name}";
        if (v is IEnumerable e && v is not string)
        {
            var items = e.Cast<object?>().ToList();
            return $"[{items.Count}] " + string.Join(", ", items.Take(24).Select(x => Show(x, ids))) + (items.Count > 24 ? ", ..." : "");
        }
        if (v.GetType().IsPrimitive || v.GetType().IsEnum || v is System.Numerics.Vector4 || v is System.Numerics.Quaternion) return v.ToString()!;
        var fs = v.GetType().GetFields(BindingFlags.Public | BindingFlags.Instance);
        return "{" + string.Join(" ", fs.Select(f => $"{f.Name}={Show(f.GetValue(v), ids)}")) + "}";
    }
}
