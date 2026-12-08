"""plsi: the command line. Run `python3 -m plsi.cli help`."""
import sys, os, json, argparse
from . import db, analyze, brief, research
from .ingest import inbox, forkcast


def main(argv=None):
    a = argparse.ArgumentParser(prog="plsi", description="Personal longevity research, private to this machine.")
    a.add_argument("cmd", choices=["demo", "profile", "ingest", "forkcast", "status", "brief", "research", "nightly", "experiment", "help"])
    a.add_argument("paths", nargs="*")
    a.add_argument("--profile", default=os.environ.get("PLSI_PROFILE", "Me")); a.add_argument("--dob"); a.add_argument("--sex"); a.add_argument("--maintenance", type=float)
    a.add_argument("--day", help="collection date for a lab PDF that does not print one (YYYY-MM-DD)")
    a.add_argument("--no-model", action="store_true"); a.add_argument("--json", action="store_true")
    a.add_argument("--name"); a.add_argument("--metric"); a.add_argument("--direction", choices=["up", "down"]); a.add_argument("--start"); a.add_argument("--end")
    a.add_argument("--hypothesis"); a.add_argument("--baseline-days", type=int, default=28)
    o = a.parse_args(argv)
    if o.cmd == "help": a.print_help(); return
    if o.cmd == "demo":
        from . import demo
        print(json.dumps(demo.load(), indent=1, default=str)); return
    c = db.connect(); prof = db.profile(c, o.profile, dob=o.dob, sex=o.sex, maintenance_kcal=o.maintenance)
    show = lambda x: print(json.dumps(x, indent=1, default=str))
    if o.cmd == "profile": show(dict(prof))
    elif o.cmd == "ingest":
        show([inbox.import_file(c, prof["id"], p, day=o.day) for p in o.paths] if o.paths else inbox.sweep(c, prof))
    elif o.cmd == "forkcast": show(forkcast.ingest(c, prof["id"]))
    elif o.cmd == "status":
        s = analyze.summary(c, prof, with_discovery=False)
        show(s) if o.json else print("\n".join(f"{t}: " + " ".join(l) for t, l in brief.findings(s)[:2]))
    elif o.cmd == "brief": print(brief.build(c, prof, use_model=not o.no_model)["markdown"])
    elif o.cmd == "research": show(research.run(c, prof))
    elif o.cmd == "experiment":
        import time
        c.execute("INSERT INTO experiments(profile,name,hypothesis,metric,direction,start,end,baseline_days,registered) VALUES(?,?,?,?,?,?,?,?,?)",
                  (prof["id"], o.name, o.hypothesis, o.metric, o.direction, o.start, o.end, o.baseline_days, int(time.time()))); c.commit()
        show(analyze.experiments(c, prof)[0])
    elif o.cmd == "nightly":
        log = {"imported": inbox.sweep(c, prof)}
        try: log["forkcast"] = forkcast.ingest(c, prof["id"])
        except Exception as e: log["forkcast"] = {"error": str(e)}
        s = analyze.summary(c, prof)
        if s["coverage"]["draws"] or s["coverage"]["daily_metrics"]:
            log["brief"] = bool(brief.build(c, prof, s, use_model=not o.no_model)["markdown"])
            log["research"] = [t["topic"] for t in research.run(c, prof, s)]
        show(log)


if __name__ == "__main__":
    main()
