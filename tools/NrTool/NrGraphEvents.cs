// graph-sm-dump <behavior.hkx> <state machine name regex> [state name regex]
// Prints a state machine's states (id, name) and its wildcard + per-state transitions with the event NAMES (from the
// graph's string data), to see how a state is entered (e.g. Event_SM: ForceAnimation -> which event -> which state).
using System.Text.RegularExpressions;
using HKLib.hk2018;

static class NrGraphEvents
{
    public static int Dump(string path, string smPattern, string? statePattern)
    {
        var root = NrHavok.Serializer().Read(new MemoryStream(File.ReadAllBytes(path)));
        var all = BehInfo.Walk(root);
        var graph = all.OfType<hkbBehaviorGraph>().First();
        var events = graph.m_data?.m_stringData?.m_eventNames ?? new List<string?>();
        var vars = graph.m_data?.m_stringData?.m_variableNames ?? new List<string?>();
        Console.WriteLine($"graph events {events.Count}, variables {vars.Count}");
        string Ev(int id) => id >= 0 && id < events.Count ? events[id] ?? "?" : $"#{id}";
        var smRx = new Regex(smPattern);
        var stRx = statePattern != null ? new Regex(statePattern) : null;
        foreach (var sm in all.OfType<hkbStateMachine>().Where(s => smRx.IsMatch(s.m_name ?? "")))
        {
            var names = sm.m_states.Where(s => s != null).ToDictionary(s => s!.m_stateId, s => s!.m_name);
            Console.WriteLine($"SM {sm.m_name}: {sm.m_states.Count} states, start {sm.m_startStateId}");
            void Trans(string from, hkbStateMachine.TransitionInfoArray? arr)
            {
                if (arr == null) return;
                foreach (var t in arr.m_transitions)
                {
                    names.TryGetValue(t.m_toStateId, out var to);
                    if (stRx != null && !stRx.IsMatch(to ?? "") && !stRx.IsMatch(from)) continue;
                    Console.WriteLine($"  {from} --[{Ev(t.m_eventId)}]--> {t.m_toStateId}:{to} flags {t.m_flags} effect {t.m_transition?.m_name}");
                }
            }
            Trans("*", sm.m_wildcardTransitions);
            foreach (var s in sm.m_states.Where(s => s != null))
            {
                if (stRx != null && !stRx.IsMatch(s!.m_name ?? "")) { Trans(s.m_name ?? "", s.m_transitions); continue; }
                Console.WriteLine($"  state {s!.m_stateId}:{s.m_name} enter {s.m_enterNotifyEvents?.m_events.Count ?? 0} exit {s.m_exitNotifyEvents?.m_events.Count ?? 0}");
                Trans(s.m_name ?? "", s.m_transitions);
            }
        }
        return 0;
    }
}

// graph-event-add <in behavior.hkx> <template state> <spec.json [{"id": 701001, "loop": true}, ...]> <out.hkx>
// Adds ForceAnimation-reachable player animations: per id the graph event "W_Event<id>", a clone of the template
// state (e.g. Event_SM's Event60492: StateInfo -> CMSG -> one clip generator) playing a000_<id> (looping when asked) and
// a clone of the template's wildcard transition on the new event. RequestAnimation(player, id) then enters it, exactly
// as native event animations do (2026-11-28: W_Event60492 --> Event60492). Ids already present are skipped.
static class NrGraphEventAdd
{
    public static int Run(string input, string template, string specPath, string output)
    {
        if (Path.GetFullPath(input) == Path.GetFullPath(output)) throw new InvalidDataException("must not overwrite input");
        var ser = NrHavok.Serializer();
        var root = ser.Read(new MemoryStream(File.ReadAllBytes(input)));
        var all = BehInfo.Walk(root);
        var graph = all.OfType<hkbBehaviorGraph>().First();
        var data = graph.m_data!;
        var names = data.m_stringData!.m_eventNames;
        var sm = all.OfType<hkbStateMachine>().Single(s => s.m_states.Any(x => x?.m_name == template));
        var tState = sm.m_states.Single(x => x?.m_name == template)!;
        var tCmsg = (CustomManualSelectorGenerator)tState.m_generator!;
        var tClip = tCmsg.m_generators.OfType<hkbClipGenerator>().Single();
        var tTrans = sm.m_wildcardTransitions!.m_transitions.First(t => t.m_toStateId == tState.m_stateId);
        int nextState = sm.m_states.Max(s => s!.m_stateId) + 1;
        using var doc = System.Text.Json.JsonDocument.Parse(File.ReadAllText(specPath));
        int added = 0;
        foreach (var e in doc.RootElement.EnumerateArray())
        {
            int id = e.GetProperty("id").GetInt32();
            bool loop = e.TryGetProperty("loop", out var l) && l.GetBoolean();
            string clipName = e.TryGetProperty("clip", out var cn) ? cn.GetString()! : $"a000_{id:D6}";
            string ev = $"W_Event{id}";
            if (names.Contains(ev)) continue;
            names.Add(ev);
            data.m_eventInfos.Add(NrReceiverGraph.Copy(data.m_eventInfos[names.IndexOf($"W_Event{tCmsg.m_animId}") is var ti && ti >= 0 ? ti : 0]));
            int evId = names.Count - 1;
            var clip = NrReceiverGraph.Copy(tClip);
            clip.m_name = clipName;
            clip.m_animationName = clipName;
            clip.m_mode = loop ? hkbClipGenerator.PlaybackMode.MODE_LOOPING : hkbClipGenerator.PlaybackMode.MODE_SINGLE_PLAY;
            var cmsg = NrReceiverGraph.Copy(tCmsg);
            cmsg.m_name = $"Event{id}_CMSG";
            cmsg.m_animId = id;
            cmsg.m_generators = new List<hkbGenerator?> { clip };
            NrHavok.SetBasePoseAnim(cmsg, NrHavok.IsBasePoseAnim(tCmsg));
            var state = NrReceiverGraph.Copy(tState);
            state.m_name = $"Event{id}";
            state.m_stateId = nextState++;
            state.m_generator = cmsg;
            // "generator_from": <state name> - reuse another state's generator (e.g. WeaponChangeEnd: the native
            // per-weapon-category equip animation) instead of a single clip
            if (e.TryGetProperty("generator_from", out var gf))
                state.m_generator = all.OfType<hkbStateMachine>().SelectMany(m => m.m_states).First(x => x?.m_name == gf.GetString())!.m_generator;
            sm.m_states.Add(state);
            var tr = NrReceiverGraph.Copy(tTrans);  // a class in HKLib: never edit the template's own transition
            tr.m_eventId = evId;
            tr.m_toStateId = state.m_stateId;
            sm.m_wildcardTransitions.m_transitions.Add(tr);
            added++;
        }
        using var ms = new MemoryStream();
        ser.Write(root, ms);
        var bytes = ms.ToArray();
        var check = BehInfo.Walk(NrHavok.Serializer().Read(new MemoryStream(bytes)));
        if (check.OfType<hkbStateMachine>().Single(s => s.m_name == sm.m_name).m_states.Count != sm.m_states.Count)
            throw new InvalidDataException("event states did not round-trip");
        File.WriteAllBytes(output, bytes);
        Console.WriteLine($"graph-event-add: +{added} event animations in {sm.m_name} ({sm.m_states.Count} states) -> {output}");
        return 0;
    }
}

// graph-set-clip <in.hkx> <CMSG name> <clip name> <out.hkx>: point one CMSG's clip generators at another clip
// (diagnostics: play an imported clip through a native, known-working state).
static class NrGraphSetClip
{
    public static int Run(string input, string cmsgName, string clip, string output)
    {
        var ser = NrHavok.Serializer();
        var root = ser.Read(new MemoryStream(File.ReadAllBytes(input)));
        var c = BehInfo.Walk(root).OfType<CustomManualSelectorGenerator>().Single(x => x.m_name == cmsgName);
        foreach (var g in c.m_generators.OfType<hkbClipGenerator>()) { g.m_animationName = clip; g.m_name = clip; }
        using var ms = new MemoryStream();
        ser.Write(root, ms);
        File.WriteAllBytes(output, ms.ToArray());
        Console.WriteLine($"graph-set-clip: {cmsgName} -> {clip}");
        return 0;
    }
}

static class NrGraphEventNames
{
    public static int Run(string path)
    {
        var root = NrHavok.Serializer().Read(new MemoryStream(File.ReadAllBytes(path)));
        var g = BehInfo.Walk(root).OfType<hkbBehaviorGraph>().First();
        var n = g.m_data!.m_stringData!.m_eventNames;
        int sorted = 0;
        for (int i = 1; i < n.Count; i++) if (string.CompareOrdinal(n[i - 1], n[i]) <= 0) sorted++;
        Console.WriteLine($"infos {g.m_data.m_eventInfos.Count} vars {g.m_data.m_variableInfos.Count}/{g.m_data.m_stringData.m_variableNames.Count} attrs {g.m_data.m_stringData.m_attributeNames.Count} charProps {g.m_data.m_stringData.m_characterPropertyNames.Count} wordMinMax {g.m_data.m_variableBounds.Count}");
        Console.WriteLine($"{n.Count} events, {sorted} of {n.Count - 1} adjacent pairs in ordinal order");
        Console.WriteLine(string.Join(" | ", n.Take(12)));
        Console.WriteLine(string.Join(" | ", n.Skip(n.Count - 6)));
        return 0;
    }
}

// graph-event-alias <in.hkx> <state name> <new id> <out.hkx>: new event W_Event<id> with a wildcard transition into an
// EXISTING state (diagnostics: are new event names honoured?)
static class NrGraphEventAlias
{
    public static int Run(string input, string stateName, int id, string output)
    {
        var ser = NrHavok.Serializer();
        var root = ser.Read(new MemoryStream(File.ReadAllBytes(input)));
        var all = BehInfo.Walk(root);
        var data = all.OfType<hkbBehaviorGraph>().First().m_data!;
        var names = data.m_stringData!.m_eventNames;
        var sm = all.OfType<hkbStateMachine>().Single(s => s.m_states.Any(x => x?.m_name == stateName));
        var st = sm.m_states.Single(x => x?.m_name == stateName)!;
        var t = sm.m_wildcardTransitions!.m_transitions.First(x => x.m_toStateId == st.m_stateId);
        names.Add($"W_Event{id}");
        data.m_eventInfos.Add(NrReceiverGraph.Copy(data.m_eventInfos[t.m_eventId]));
        var tr = NrReceiverGraph.Copy(t);
        tr.m_eventId = names.Count - 1;
        sm.m_wildcardTransitions.m_transitions.Add(tr);
        using var ms = new MemoryStream();
        ser.Write(root, ms);
        File.WriteAllBytes(output, ms.ToArray());
        Console.WriteLine($"graph-event-alias: W_Event{id} -> {stateName}");
        return 0;
    }
}

// graph-event-rename <in.hkx> <old name> <new name> <out.hkx>: rename an event in place (same event index)
static class NrGraphEventRename
{
    public static int Run(string input, string from, string to, string output)
    {
        var ser = NrHavok.Serializer();
        var root = ser.Read(new MemoryStream(File.ReadAllBytes(input)));
        var names = BehInfo.Walk(root).OfType<hkbBehaviorGraph>().First().m_data!.m_stringData!.m_eventNames;
        int i = names.IndexOf(from);
        if (i < 0) throw new InvalidDataException($"no event {from}");
        names[i] = to;
        using var ms = new MemoryStream();
        ser.Write(root, ms);
        File.WriteAllBytes(output, ms.ToArray());
        Console.WriteLine($"graph-event-rename: [{i}] {from} -> {to}");
        return 0;
    }
}

// graph-cmsg-animid <in.hkx> <CMSG name> <anim id> <out.hkx>
static class NrGraphCmsgAnimId
{
    public static int Run(string input, string cmsgName, int id, string output)
    {
        var ser = NrHavok.Serializer();
        var root = ser.Read(new MemoryStream(File.ReadAllBytes(input)));
        var c = BehInfo.Walk(root).OfType<CustomManualSelectorGenerator>().Single(x => x.m_name == cmsgName);
        c.m_animId = id;
        using var ms = new MemoryStream();
        ser.Write(root, ms);
        File.WriteAllBytes(output, ms.ToArray());
        Console.WriteLine($"graph-cmsg-animid: {cmsgName} -> {id}");
        return 0;
    }
}

// graph-cmsg-info <in.hkx> <state name>: the generator tree under one state (CMSG offset type, clip names)
static class NrGraphCmsgInfo
{
    public static int Run(string input, string stateName)
    {
        var root = NrHavok.Serializer().Read(new MemoryStream(File.ReadAllBytes(input)));
        var all = BehInfo.Walk(root);
        var st = all.OfType<hkbStateMachine>().SelectMany(m => m.m_states).First(x => x?.m_name == stateName)!;
        void Show(object? g, string ind)
        {
            switch (g)
            {
                case CustomManualSelectorGenerator c:
                    Console.WriteLine($"{ind}CMSG {c.m_name} animId {c.m_animId} offsetType {c.m_offsetType} gens {c.m_generators.Count}");
                    foreach (var x in c.m_generators.Take(40)) Show(x, ind + "  ");
                    break;
                case hkbClipGenerator clip:
                    Console.WriteLine($"{ind}clip {clip.m_animationName} mode {clip.m_mode}");
                    break;
                case hkbManualSelectorGenerator m:
                    Console.WriteLine($"{ind}MSG {m.m_name} gens {m.m_generators.Count}");
                    foreach (var x in m.m_generators) Show(x, ind + "  ");
                    break;
                default:
                    Console.WriteLine($"{ind}{g?.GetType().Name} {(g as hkbGenerator)?.m_name}");
                    break;
            }
        }
        Show(st.m_generator, "");
        return 0;
    }
}
