"""Build a portable, allow-listed distribution. Never copy raw histories or secrets."""
import argparse
from pathlib import Path
import shutil
from zipfile import ZipFile, ZIP_DEFLATED

from collection.timeline import write_json
from storage.db import ROOT, read_json

SEED = ROOT / 'attribution/starter'
BASE = ROOT / 'data/attribution/2026-09-22_2026-12-21/v4/base'
FILES = """
README.md .gitignore
replay_engine.py requirements-attention.txt analysis/README.md analysis/daily.py analysis/tuning.py analysis/briefs.py
analysis/watch.py analysis/monitor.py analysis/attention.html sql/attention_watch.sql config/attention_watch.json tests/test_watch.py
sql/attention_daily_schema.sql sql/attention_edges.sql sql/attention_votes.sql sql/attention_metrics.sql
config/attention_rule.json config/attention_experiment.json config/attention_grid.json tests/test_attention_daily.py
collection/README.md collection/history.py collection/ingest.py collection/timeline.py collection/history.html
config/topics.json storage/db.py sql/history.sql sql/schema.sql
attribution/README.md attribution/__main__.py attribution/demo.py
attribution/adjudicate.py attribution/aliases.json attribution/build.py attribution/infer.py
attribution/prepare.py attribution/prompt.txt attribution/recheck.txt attribution/refine.py
attribution/rules_v2.json attribution/schema.json attribution/second.py attribution/taxonomy.json
attribution/tree/__init__.py attribution/tree/__main__.py attribution/tree/boundaries.tsv
attribution/tree/clean.py attribution/tree/consolidate.py attribution/tree/dashboard_v4.html
attribution/tree/incoming.py attribution/tree/increment.py attribution/tree/naming.py
attribution/tree/pipeline.py attribution/tree/publish.py attribution/tree/registry.py
attribution/tree/review.py attribution/tree/runner.py attribution/tree/style.json attribution/tree/vector.py
tests/test_history.py tests/test_attribution_v4.py tests/test_daily.py
""".split()
RESOURCES = 'sample.json crosswalk.json parents.json terms.json boundaries.json active_registry.json words.json.gz'.split()


def export_seed():
    from .tree import clean
    # Derive the vocabulary from the immutable baseline, never from a live batch.
    parents = read_json(BASE/'parents.json')
    terms = read_json(BASE/'terms.json')
    active = clean.lexicon(parents,terms)
    write_json(SEED/'sample.json', [{k:r[k] for k in ('user_id','seed_role')} for r in read_json(BASE/'sample.json')])
    write_json(SEED/'active_registry.json', active)
    write_json(SEED/'parents.json', [dict(name=p['name'],cn=p['cn']) for p in parents])
    write_json(SEED/'boundaries.json',read_json(BASE/'boundaries.json'))
    for name in ('terms.json','crosswalk.json'):
        write_json(SEED/name, [])
    shutil.copyfile(BASE/'words.json.gz',SEED/'words.json.gz')


def build():
    import json
    target=ROOT/'dist/attention_tracing_v4.zip'
    target.parent.mkdir(exist_ok=True)
    fields='cohort id user_id handle name split stratum affiliation collectable focus x_url'.split()
    panel=[{k:p[k] for k in fields} for p in read_json(ROOT/'researchers/panel.json')
           if p['cohort']=='panel' and p['collectable']]
    with ZipFile(target,'w',compression=ZIP_DEFLATED) as out:
        for name in FILES + ['attribution/starter/'+n for n in RESOURCES]:
            out.write(ROOT/name,'attention_tracing/'+name)
        out.writestr('attention_tracing/researchers/panel.json',json.dumps(panel,ensure_ascii=False,indent=2))
    print(target)


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--export-seed',action='store_true')
    if p.parse_args().export_seed:export_seed()
    else:build()
