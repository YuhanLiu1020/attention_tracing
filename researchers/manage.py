"""Record new candidates, review decisions and explicit panel changes."""
import argparse, datetime as dt, os, tempfile
from pathlib import Path
if __package__:
    from . import registry as reg
else:
    import registry as reg

def save(path,data):
    with tempfile.NamedTemporaryFile("w",encoding="utf8",dir=path.parent,delete=False) as f:
        f.write(reg.dump(data))
    os.replace(f.name,path)

def record_change(root,leaving,joining,reason,at):
    rows,_,_=reg.compute(root)
    candidates={r["handle"].lower():r for r in rows}
    entry={"at":reg.utc(at),"reason":reason.strip()}
    baseline=reg.read(root/"inputs/baseline.json")
    path=root/"inputs/changes.json"
    changes=reg.read(path)
    if leaving:
        old=candidates[reg.check_handle(leaving)]
        if old["cohort"]!="panel": raise ValueError("Not in panel")
        entry["out"]=leaving.lower()
    if joining:
        new=candidates[reg.check_handle(joining)]
        if new["cohort"]!="reserve" or new["observed_at"]>entry["at"]:
            raise ValueError("Require a reviewed reserve at the time of entry")
        if leaving and old["stratum"]!=new["track"]: raise ValueError("Use same-stratum replacements")
        entry.update({"in":joining.lower(),"user_id":new["user_id"],"stratum":new["track"]})
    active,_=reg.membership(baseline,changes+[entry])
    if any(sum(p["stratum"]==g for p in active.values())>10 for g in reg.LABELS):
        raise ValueError("Maximum 10 per group")
    save(path,changes+[entry])
    reg.build(root)

def main():
    root=reg.HERE
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest="cmd",required=True)
    add=sub.add_parser("add")
    add.add_argument("handle")
    add.add_argument("--name",required=True)
    add.add_argument("--source",required=True)
    review=sub.add_parser("review")
    review.add_argument("handle")
    review.add_argument("--id",required=True,help="Confirm the displayed X user_id")
    review.add_argument("--track",choices=list(reg.LABELS)[:-1],required=True)
    review.add_argument("--affiliation",help="Only what is in the current bio")
    review.add_argument("--expertise",nargs="+",required=True)
    review.add_argument("--basis",choices=["x_bio","secondary","mixed"],required=True)
    review.add_argument("--source",action="append",required=True)
    review.add_argument("--reason",required=True)
    change=sub.add_parser("change")
    change.add_argument("--leave")
    change.add_argument("--join")
    change.add_argument("--reason",required=True)
    args=ap.parse_args()
    today=dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    if args.cmd=="change":
        return record_change(root,args.leave,args.join,args.reason,today.isoformat())
    h=reg.check_handle(args.handle.lstrip("@"))
    folder=root/"inputs"
    if args.cmd=="add":
        seeds=reg.read(folder/"seeds.json")
        if any(p["handle"].lower()==h for p in seeds) or not args.source.startswith("https://") or not args.name.strip():
            ap.error("Require a new handle, a name and a public https source")
        seeds.append(dict(handle=h,name=args.name,source_urls=[args.source],identity_evidence="submitted"))
        save(folder/"seeds.json",seeds)
    else:
        row=next(r for r in reg.compute(root)[0] if r["handle"].lower()==h)
        if (row["status"] not in ("needs_review","profile_changed","approved") or row["user_id"]!=args.id
            or not all(u.startswith("https://") for u in args.source) or not args.reason.strip()):
            ap.error("Check profile state, user ID, source and reason")
        path=folder/"reviews.json"
        reviews=reg.read(path)
        reviews[h]=dict(user_id=args.id,reviewed_on=today.date().isoformat(),
          bio_sha256=row["bio_sha256"],name_on_x=row["x_name"],track=args.track,
          affiliation=args.affiliation,expertise=list(dict.fromkeys(args.expertise)),
          expertise_source=args.basis,contribution=args.reason.strip(),evidence=args.source)
        save(path,reviews)
    reg.build(root)

if __name__=="__main__": main()
