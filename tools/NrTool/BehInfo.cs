// beh-info <behavior .hkx> [regex on names]
// Lists what a Nightreign behavior graph can play: every CustomManualSelectorGenerator (the FromSoft node that picks a
// clip by TAE animation id) with its clip generators, plus state machines and their states. Walks the object graph by
// reflection over HKLib's hk2018 types.
using System.Collections;
using System.Reflection;
using System.Text.RegularExpressions;
using HKLib.hk2018;
using HKLib.Serialization.hk2018.Binary;

static class BehInfo
{
    public static int Run(string path, string? filter)
    {
        var ser = NrHavok.Serializer();
        var orig = File.ReadAllBytes(path);
        var root = ser.Read(new MemoryStream(orig));
        using (var ms = new MemoryStream())
        {
            ser.Write(root, ms);
            var again = ms.ToArray();
            Console.WriteLine($"round trip: {(again.AsSpan().SequenceEqual(orig) ? "byte-identical" : $"different ({again.Length} vs {orig.Length} bytes)")}");
            var re = Walk(ser.Read(new MemoryStream(again)));
            Console.WriteLine($"re-read objects: {re.Count}, isBasePoseAnim set: {re.OfType<CustomManualSelectorGenerator>().Count(NrHavok.IsBasePoseAnim)}");
        }
        var all = Walk(root);
        var matched = filter == null ? new HashSet<object>() : all.OfType<CustomManualSelectorGenerator>()
            .Where(c => Regex.IsMatch(c.m_name ?? "", filter)).Cast<object>().ToHashSet(ReferenceEqualityComparer.Instance);
        for (int depth = 0; depth < 4 && matched.Count > 0; depth++)
        {
            var parents = new HashSet<object>(ReferenceEqualityComparer.Instance);
            foreach (var candidate in all)
            foreach (var field in candidate.GetType().GetFields(BindingFlags.Public | BindingFlags.Instance))
            {
                var value = field.GetValue(candidate);
                bool contains = value != null && (matched.Contains(value) ||
                    (value is IEnumerable list && value is not string && list.Cast<object>().Any(x => x != null && matched.Contains(x))));
                if (!contains) continue;
                Console.WriteLine($"OWNER depth{depth} {candidate.GetType().Name} name={candidate.GetType().GetField("m_name")?.GetValue(candidate)} field={field.Name}");
                foreach (var detail in candidate.GetType().GetFields(BindingFlags.Public | BindingFlags.Instance))
                {
                    var v = detail.GetValue(candidate);
                    if (v == null) continue;
                    if (detail.FieldType.IsPrimitive || detail.FieldType.IsEnum || v is string)
                        Console.WriteLine($"  {detail.Name}={v}");
                    if (v is hkbVariableBindingSet bindings)
                        foreach (var binding in bindings.m_bindings)
                            Console.WriteLine($"  binding {binding.m_memberPath} variable={binding.m_variableIndex} bit={binding.m_bitIndex}");
                }
                parents.Add(candidate);
            }
            matched = parents;
        }
        Console.WriteLine($"{Path.GetFileName(path)}: {all.Count} objects");
        foreach (var g in all.GroupBy(o => o.GetType().Name).OrderByDescending(g => g.Count()).Take(40))
            Console.WriteLine($"  {g.Count(),6} {g.Key}");
        var rx = filter != null ? new Regex(filter) : null;
        foreach (var c in all.OfType<CustomManualSelectorGenerator>())
        {
            var clips = c.m_generators.OfType<hkbClipGenerator>().ToList();
            string line = $"CMSG '{c.m_name}' animId {c.m_animId} offsetType {c.m_offsetType} enableTae {c.m_enableTae} enableScript {c.m_enableScript} " +
                          $"endEvent {c.m_animeEndEventType} gens {c.m_generators.Count}: " +
                          string.Join(", ", c.m_generators.Select(x => x is hkbClipGenerator cg ? $"{cg.m_animationName}({cg.m_mode})" : x?.GetType().Name ?? "null"));
            if (rx == null || rx.IsMatch(line)) Console.WriteLine(line);
        }
        // Show selector ownership and its actual runtime fields for reviewed
        // append-only graph extensions; never mutate the inspected graph.
        if (rx != null)
        foreach (var selector in all.OfType<hkbManualSelectorGenerator>())
        {
            if (!Walk(selector).OfType<CustomManualSelectorGenerator>()
                .Any(c => rx.IsMatch(c.m_name ?? ""))) continue;
            Console.WriteLine($"SELECTOR '{selector.m_name}' children {selector.m_generators.Count} type {selector.GetType().Name}");
            foreach (var child in selector.m_generators.OfType<CustomManualSelectorGenerator>())
                Console.WriteLine($"  child '{child.m_name}' animId {child.m_animId}");
            var index = selector.m_indexSelector;
            if (index == null) continue;
            Console.WriteLine($"  indexSelector {index.GetType().Name}");
            foreach (var field in index.GetType().GetFields(BindingFlags.Public | BindingFlags.Instance))
            {
                var value = field.GetValue(index);
                var rendered = value is IEnumerable items && value is not string
                    ? string.Join(",", items.Cast<object>().Take(256)) : value?.ToString();
                Console.WriteLine($"    {field.Name} = {rendered}");
            }
        }
        foreach (var sm in all.OfType<hkbStateMachine>())
        {
            string line = $"SM '{sm.m_name}' states {sm.m_states.Count}: " + string.Join(", ", sm.m_states.Select(s => $"{s?.m_stateId}:{s?.m_name}"));
            if (rx == null || rx.IsMatch(line)) Console.WriteLine(line.Length > 600 ? line[..600] + " ..." : line);
        }
        return 0;
    }

    public static List<object> Walk(object root)
    {
        var seen = new HashSet<object>(ReferenceEqualityComparer.Instance);
        var order = new List<object>();
        var stack = new Stack<object>();
        stack.Push(root);
        while (stack.Count > 0)
        {
            var o = stack.Pop();
            if (o == null || o is string || o.GetType().IsPrimitive || o.GetType().IsEnum || !seen.Add(o)) continue;
            if (o is IHavokObject) order.Add(o);
            if (o is IEnumerable en) { foreach (var x in en) if (x != null) stack.Push(x); continue; }
            foreach (var f in o.GetType().GetFields(BindingFlags.Public | BindingFlags.Instance))
            {
                if (f.FieldType.IsPrimitive || f.FieldType.IsEnum || f.FieldType == typeof(string)) continue;
                var v = f.GetValue(o);
                if (v != null && !(f.FieldType.IsValueType && !f.FieldType.Namespace!.StartsWith("HKLib"))) stack.Push(v);
            }
        }
        return order;
    }
}
