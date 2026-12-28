"""Exercise the native selector over hypothetical day 1/2/3 encounter runs.

Reports every eligible registry actor, source-game totals, ratings, repeat
rates, and the installed package's actual baked distribution separately.
The simulated day bias matches native alternative selection. Script-owned
single-actor contracts retain their original identity; actual package scenarios
are reported separately from independent registry draws.
"""
import argparse
import collections
import json
import math
from pathlib import Path
import sys

from native_encounters import Compiler

ROOT=Path(__file__).resolve().parents[2]


def difficulty_markdown(result):
    days=result["days"]
    # JSON receipts use string keys; freshly simulated counters use integers.
    getday=lambda day:days.get(day,days.get(str(day)))
    ratings=sorted({int(r) for d in days.values() for r in d["difficulty"]})
    lines=["","## Difficulty frequencies","",
           "Ratings are rounded into reporting bins; selection uses the original continuous ratings.","",
           "| Rounded rating | Day 1 draws | Day 2 draws | Day 3 draws |","|---|---:|---:|---:|"]
    for rating in ratings:
        values=[]
        for day in (1,2,3):
            hist=getday(day)["difficulty"];n=hist.get(rating,hist.get(str(rating),0));total=sum(hist.values())
            values.append(f"{n:,} ({n/total:.2%})")
        lines.append("| "+str(rating)+" | "+" | ".join(values)+" |")
    lines += ["","## Most common selections",""]
    for day in (1,2,3):
        d=getday(day)
        lines.append(f"- Day {day}: "+", ".join(f"`{id_}` ({count:,})" for id_,count in d["most_common"][:5])+
                     ". Never selected: "+(", ".join(d["never_selected"]) or "none")+".")
    return lines


def simulate(plan,runs=1000,picks=60):
    pool=plan["actor_pool"]
    targets=[e["original_difficulty"] for e in plan["encounters"] if e["category"]!="night_boss" and e.get("selection_day",1)==1]
    result={"runs_per_day":runs,"picks_per_run":picks,"day_bias":{1:0,2:1.5,3:3},"days":{}}
    for day in (1,2,3):
        counts=collections.Counter();sources=collections.Counter();ratings=collections.Counter();repeats=0
        for run in range(runs):
            selector=Compiler.__new__(Compiler);selector.seed=run+123456;selector.cfg={};selector.recent=collections.deque(maxlen=24)
            previous=""
            for n in range(picks):
                baseline=targets[(run*61+n*37)%len(targets)]
                e,_=selector.select(pool,baseline+1.5*(day-1),f"simulation/{day}/{n}")
                actor=e["spawn"]["stages"][0]["actors"][0]["id"]
                counts[actor]+=1;sources[actor.split('.')[0]]+=1;ratings[int(round(e["difficulty"]))]+=1
                repeats+=actor==previous;previous=actor
        total=runs*picks
        result["days"][day]=dict(by_enemy=dict(sorted(counts.items())),by_game=dict(sources),difficulty=dict(sorted(ratings.items())),
                                  most_common=counts.most_common(10),never_selected=[e["id"] for e in pool if not counts[e["spawn"]["stages"][0]["actors"][0]["id"]]],
                                  consecutive_repeat_rate=repeats/total,largest_share=max(counts.values())/total,
                                  mean_difficulty=sum(e["difficulty"]*counts[e["spawn"]["stages"][0]["actors"][0]["id"]] for e in pool)/total)
    actual=collections.Counter(m["registry"] for e in plan["encounters"] if e["category"]!="night_boss" for m in e["members"])
    result["actual_baked_package"]=dict(by_enemy=dict(actual),by_game=dict(collections.Counter({g:sum(n for a,n in actual.items() if a.startswith(g+'.')) for g in {a.split('.')[0] for a in actual}})),
                                         most_common=actual.most_common(10),unique=len(actual),largest_share=max(actual.values())/sum(actual.values()))
    result["native_day_slots"]=len({e["alternative_group"] for e in plan["encounters"] if e.get("alternative_group")})
    result["fixed_native_contracts"]=sum(e["category"]=="native_placement" for e in plan["encounters"])
    result["package_by_first_visit_day"]={}
    actor_ratings={e["spawn"]["stages"][0]["actors"][0]["id"]:e["difficulty"] for e in pool}
    for day in (1,2,3):
        scenario=[e for e in plan["encounters"] if e["category"]!="night_boss" and e.get("selection_day",day)==day]
        actors=collections.Counter(m["registry"] for e in scenario for m in e["members"])
        histogram=collections.Counter()
        for e in scenario:
            for m in e["members"]:histogram[round(actor_ratings.get(m["registry"],e["difficulty"]))]+=1
        result["package_by_first_visit_day"][day]=dict(by_enemy=dict(actors),by_game=dict(collections.Counter({g:sum(n for a,n in actors.items() if a.startswith(g+'.')) for g in {a.split('.')[0] for a in actors}})),
            difficulty=dict(histogram),unique=len(actors),most_common=actors.most_common(10),largest_share=max(actors.values())/sum(actors.values()),
            mean_difficulty=sum(actor_ratings.get(m["registry"],e["difficulty"]) for e in scenario for m in e["members"])/sum(actors.values()),
            never_selected=[e["id"] for e in pool if not actors[e["spawn"]["stages"][0]["actors"][0]["id"]]])
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("plan",type=Path);p.add_argument("--runs",type=int,default=1000);args=p.parse_args()
    result=simulate(json.loads(args.plan.read_text()),args.runs)
    out=ROOT/"extracted/poopreign/selection_simulation.json";out.write_text(json.dumps(result,indent=1)+"\n")
    lines=["# POOPREIGN selection simulation","",f"{args.runs:,} hypothetical runs per day; 60 draws per run, using the native compiler's actual selector and registry pool.","",
           f"Day targets shift by +0 / +1.5 / +3. The package has {result['native_day_slots']:,} native slots that latch their day alternative on first approach. {result['fixed_native_contracts']:,} single-actor native script contracts retain their fixed actor identity. Cleared/claimed slots do not reroll or respawn on later days. Runtime activation still requires an in-game check.","",
           "| Day | Mean rating | Largest actor share | Consecutive repeats | Never selected |","|---|---:|---:|---:|---:|"]
    for day,d in result["days"].items():
        lines.append(f"| {day} | {d['mean_difficulty']:.2f} | {d['largest_share']:.2%} | {d['consecutive_repeat_rate']:.2%} | {len(d['never_selected'])} |")
    actors=sorted(set(a for d in result["days"].values() for a in d["by_enemy"]))
    lines += ["","| Registry actor | Day 1 draws | Day 2 draws | Day 3 draws |","|---|---:|---:|---:|"]
    lines += ["| "+a+" | "+" | ".join(str(result["days"][d]["by_enemy"].get(a,0)) for d in (1,2,3))+" |" for a in actors]
    lines += ["","| Source game | Day 1 draws | Day 2 draws | Day 3 draws |","|---|---:|---:|---:|"]
    games=sorted({a.split('.')[0] for a in actors})
    lines += ["| "+g+" | "+" | ".join(str(result["days"][d]["by_game"].get(g,0)) for d in (1,2,3))+" |" for g in games]
    lines += difficulty_markdown(result)
    lines += ["","## Compiled native package scenarios","","Each scenario assumes all still-unclaimed slots are first approached on that day, alongside the fixed native contracts. These are package definitions, including reserved phase actors, not a measurement of enemies fought in one run.","",
              "| First visit day | Mean actor rating | Unique actors | Largest share |","|---|---:|---:|---:|"]
    for day,d in result["package_by_first_visit_day"].items():
        lines.append(f"| {day} | {d['mean_difficulty']:.2f} | {d['unique']} | {d['largest_share']:.2%} |")
    lines += ["","Full difficulty histograms, top tens, exclusions and the package's actual composition: `extracted/poopreign/selection_simulation.json`.","",
              f"Actual package: {result['actual_baked_package']['unique']} distinct non-Night actor IDs; largest share {result['actual_baked_package']['largest_share']:.2%}."]
    (ROOT/"docs/POOPREIGN_SELECTION_SIMULATION.md").write_text("\n".join(lines)+"\n")
    print(json.dumps({d:{k:v for k,v in row.items() if k not in ('by_enemy','difficulty')} for d,row in result["days"].items()},indent=1))


if __name__=="__main__":main()
