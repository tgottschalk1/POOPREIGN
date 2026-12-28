"""Deterministic final-fight choreography; no game/file/process side effects.

Segments are complete encounters. A round is one shared health bar: start,
health-threshold joins and death branches share it; clear barriers, repeat waves
and intermissions get fresh rounds. Future rounds never enter the current gauge.
"""
from copy import deepcopy
import math

HUD_POLICY = dict(mode="shared_per_round", reveal="on_activation", show_future=False,
                  show_phase_count=False, suppress_individual=True)


def positive_int(value, field):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(field + " must be an explicit positive integer")
    return value


def prepare(design, boss_pool, choose, max_active=256, max_reserved=1024):
    """Expand a design without substituting missing actors/counts or dropping waves.

    choose(pool,key) is a seeded selector supplied by the native compiler. Random
    intermissions draw complete non-meta encounters, never this custom pool.
    """
    if design.get("status") != "APPROVED":
        raise ValueError("design is not approved")
    segments, rounds = [], []
    stages = design.get("stages", [])
    if not stages:
        raise ValueError("no authored stages")
    all_eligible = sorted((e for e in boss_pool if e.get("enabled") and e.get("status") == "IMPLEMENTED"
                       and not e.get("meta") and not e.get("authored_custom") and not e["id"].startswith("custom.nightlord.")
                       ), key=lambda e: e["id"])
    eligible = [e for e in all_eligible if "boss" in e.get("pools", [])]

    def new_round(name):
        rounds.append(dict(index=len(rounds), name=name, segments=[]))
        return len(rounds) - 1

    def actors(values):
        if not values:
            raise ValueError("empty stage")
        for a in values:
            if not a.get("id") or any(k in a for k in ("missing", "unspecified", "roster")):
                raise ValueError("unresolved actor: " + str(a.get("missing") or a.get("unspecified") or a.get("roster") or a))
            positive_int(a.get("count"), "actor count for " + a["id"])
            offset = a.get("offset", [0, 0])
            if len(offset) != 2 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in offset):
                raise ValueError("invalid actor offset")
        return deepcopy(values)

    def segment(values, gate, round_, key, stage, branches=(), ancestry=()):
        if len(segments) >= max_reserved:
            raise ValueError("reserved segment budget exceeded")
        index = len(segments)
        item = dict(index=index, key=key, actors=actors(values), gate=gate, round=round_,
                    source_stage=stage, branches=[], completion=[])
        segments.append(item)
        rounds[round_]["segments"].append(index)
        # Branch once for EACH actual parent, preserving live siblings. The
        # emitter binds the gate to that instance's terminal required phase.
        for branch in branches:
            parent = branch["parent"]
            depth = branch.get("at_depth")
            if depth is not None and depth != len(ancestry):
                continue
            matches = [(a, n) for a in values if a["id"] == parent for n in range(a["count"])]
            if not matches:
                continue
            token = (parent, depth)
            if token in ancestry:
                raise ValueError("cyclic death branch: " + parent)
            for ordinal, _ in enumerate(matches):
                child_values = actors(branch["spawn"])
                # The death of the only body is a real phase break (e.g. the
                # Asylum Demon opening). Its children get a fresh gauge. When
                # siblings can survive, children overlap and retain that gauge.
                child_round = round_
                future_overlap = False
                for later in stages[stage + 1:]:
                    if later.get("trigger") == "previous_cleared" or (stages[stage].get("phase") == "pre_boss" and later.get("phase", "main") == "main" and not later.get("survivors_join")):
                        break
                    future_overlap = True
                if sum(a["count"] for a in values) == 1 and len(rounds[round_]["segments"]) == 1 and not future_overlap:
                    child_round = new_round(rounds[round_]["name"])
                child = segment(child_values, dict(kind="death", segment=index, actor=parent, instance=ordinal),
                                child_round, key + f"/death/{parent}/{ordinal}", stage, branches, (*ancestry, token))
                item["branches"].append(child)
        item["completion"] = [index, *[n for child in item["branches"] for n in segments[child]["completion"]]]
        return index

    def append_encounters(entries, gate, round_, key, stage):
        result = []
        for ordinal, e in enumerate(entries):
            ss = e.get("spawn", {}).get("stages", [])
            if len(ss) != 1 or any(ss[0].get(k) for k in ("branches", "intermission", "roster")) or ss[0].get("repeat", 1) != 1:
                raise ValueError("intermission/roster requires a complete canonical registry encounter: " + e["id"])
            result.append(segment(ss[0]["actors"], gate, round_, key + f"/boss{ordinal}", stage))
        return result

    previous = []
    previous_round = None
    latest = {}
    for stage_index, stage in enumerate(stages):
        survivors_join = bool(stage.get("survivors_join"))
        if survivors_join and (not stage_index or stage.get("trigger") not in ("delay", "health_below")):
            raise ValueError("surviving pre-boss troops need an explicit main-stage entrance trigger")
        if stage.get("interpreted"):
            raise ValueError("legacy interpreted trigger needs an explicit reviewed timing")
        if stage.get("staggered") and not stage.get("stagger_s"):
            raise ValueError("staggered entrance spacing is unspecified")
        trigger = stage.get("trigger", "start" if not stage_index else "previous_cleared")
        if trigger not in ("start", "previous_cleared", "health_below", "delay"):
            raise ValueError("unsupported stage trigger: " + trigger)
        after_pre = bool(stage_index and not survivors_join and stage.get("phase", "main") == "main" and stages[stage_index - 1].get("phase") == "pre_boss")
        if not stage_index:
            if trigger in ("previous_cleared", "health_below"):
                raise ValueError("first stage has no predecessor")
            gate = dict(kind="start")
        elif after_pre or trigger == "previous_cleared":
            gate = dict(kind="cleared", segments=previous)
        elif trigger == "start":
            gate = dict(kind="released", segment=previous[0])
        elif trigger == "delay":
            delay = stage.get("delay_s", stage.get("delay"))
            if isinstance(delay, bool) or not isinstance(delay, (int, float)) or not math.isfinite(delay) or delay < 0:
                raise ValueError("delay must be an explicit nonnegative number")
            gate = dict(kind="delay", segment=previous[0], delay_s=delay)
        else:
            of = stage.get("of") or stages[stage_index - 1]["actors"][0].get("id")
            fraction = stage.get("fraction")
            if of not in latest or isinstance(fraction, bool) or not isinstance(fraction, (int, float)) or not math.isfinite(fraction) or not 0 < fraction <= 1:
                raise ValueError("health trigger requires an earlier actor and explicit fraction")
            gate = dict(kind="health_below", segment=latest[of], actor=of, fraction=fraction)
        if not stage_index and trigger == "delay":
            delay = stage.get("delay_s", stage.get("delay"))
            if isinstance(delay, bool) or not isinstance(delay, (int, float)) or not math.isfinite(delay) or delay < 0:
                raise ValueError("delay must be explicit and nonnegative")
            gate = dict(kind="initial_delay", delay_s=delay)
        separate = previous_round is None or after_pre or trigger == "previous_cleared"
        round_ = new_round(stage.get("name") or design["name"]) if separate else previous_round
        repeat = positive_int(stage.get("repeat", 1), "repeat")
        values = stage.get("actors", [])
        # Never silently discard a misspelled/unmapped branch parent. Descendant
        # parents are valid, but every branch must be reachable from this stage.
        branches = stage.get("branches", [])
        parents = [(b["parent"], b.get("at_depth")) for b in branches]
        if any(b.get("at_depth") is not None and (type(b["at_depth"]) is not int or not 0<=b["at_depth"]<=16) for b in branches):
            raise ValueError("death branch generation must be an integer in 0..16")
        if len(parents) != len(set(parents)):
            raise ValueError("duplicate death branch parent")
        reachable = {a.get("id") for a in values}
        pending = list(branches)
        while pending:
            released = [b for b in pending if b["parent"] in reachable]
            if not released:
                raise ValueError("unreachable death branch parent: " + str(pending[0]["parent"]))
            for b in released:
                reachable.update(a.get("id") for a in b["spawn"])
                pending.remove(b)
        roster = next((a for a in values if "roster" in a), None)
        if roster:
            if len(values) != 1 or roster["roster"] not in ("every_boss", "source_roster") or repeat != 1 or stage.get("branches") or stage.get("intermission"):
                raise ValueError("unsupported roster rule")
            batch = positive_int(roster.get("batch"), "roster batch size")
            selected = eligible
            if roster["roster"] == "source_roster":
                prefix = roster["source"] + "."
                role = roster["role"]
                selected = [e for e in all_eligible if role in e.get("pools", []) and e.get("canonical_registry", "").startswith(prefix)]
                if roster.get("require_full_source"):
                    expected = roster.get("required_ids")
                    if not expected:
                        raise ValueError("full source roster coverage must be inventoried: " + roster["source"] + "/" + role)
                    absent = set(expected) - {e["canonical_registry"] for e in selected}
                    if absent:
                        raise ValueError("unavailable source roster members: " + ", ".join(sorted(absent)))
            if not selected:
                raise ValueError("no complete eligible boss encounters for roster")
            batches = [selected[i:i + batch] for i in range(0, len(selected), batch)]
        else:
            actors(values)
            batches = [None] * repeat
        for wave, batch in enumerate(batches):
            if wave:
                if stage.get("intermission"):
                    rule = stage["intermission"]
                    if isinstance(rule, dict) and rule.get("actors"):
                        r = new_round(rule.get("name") or design["name"])
                        inter = [segment(rule["actors"], dict(kind="cleared", segments=previous), r,
                                         f"stage{stage_index}/intermission{wave}", stage_index)]
                    else:
                        pool_name = rule.get("pool") if isinstance(rule, dict) else rule
                        if pool_name != "boss_encounter" or not eligible:
                            raise ValueError("no complete eligible non-meta intermission boss pool")
                        pick = choose(eligible, f"{design['id']}/stage{stage_index}/intermission{wave}")
                        if pick not in eligible:
                            raise ValueError("intermission selector returned an ineligible encounter")
                        r = new_round(pick.get("health_bar") or pick["name"])
                        inter = append_encounters([pick], dict(kind="cleared", segments=previous), r,
                                                  f"stage{stage_index}/intermission{wave}", stage_index)
                    previous = inter
                round_ = new_round(stage.get("name") or design["name"])
                gate = dict(kind="cleared", segments=previous)
            if batch:
                produced = append_encounters(batch, gate, round_, f"stage{stage_index}/batch{wave}", stage_index)
            else:
                if stage.get("staggered"):
                    spacing = stage["stagger_s"]
                    if isinstance(spacing, bool) or not isinstance(spacing, (int, float)) or not math.isfinite(spacing) or spacing <= 0:
                        raise ValueError("invalid staggered entrance spacing")
                    produced = []
                    for a in values:
                        for _ in range(a["count"]):
                            delay_gate = gate if not produced else dict(kind="delay", segment=produced[-1], delay_s=spacing)
                            produced.append(segment([{**a, "count": 1}], delay_gate, round_, f"stage{stage_index}/stagger{len(produced)}", stage_index, stage.get("branches", [])))
                else:
                    produced = [segment(values, gate, round_, f"stage{stage_index}/wave{wave}", stage_index, stage.get("branches", []))]
            previous = [n for index in produced for n in segments[index]["completion"]]
            for a in values:
                if "id" in a:
                    latest[a["id"]] = produced[0]
        previous_round = round_
    if len(segments) > max_reserved:
        raise ValueError("reserved segment budget exceeded")
    # A death branch replaces its dead parent. Count the largest surviving
    # frontier, not every dead ancestor in a 1->2->...->128 nesting tree.
    for r in rounds:
        members = set(r["segments"])
        def peak(n):
            children = [c for c in segments[n]["branches"] if c in members]
            return sum(a["count"] for a in segments[n]["actors"]) - len(children) + sum(peak(c) for c in children)
        roots = [n for n in members if segments[n]["gate"]["kind"] != "death" or segments[n]["gate"]["segment"] not in members]
        cost = sum(peak(n) for n in roots)
        r["peak_roots"] = cost
        if cost > max_active:
            raise ValueError(f"round requires {cost} actors; configured final-fight budget is {max_active}")
    return dict(design=design["id"], name=design["name"], health_bar=deepcopy(HUD_POLICY),
                segments=segments, rounds=rounds, completion=list(range(len(segments))))

