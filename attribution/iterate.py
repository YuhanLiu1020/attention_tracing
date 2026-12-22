"""Reproducible pilot entry point. Offline by default."""
import argparse,subprocess,sys

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--online',action='store_true',help='Fill missing DeepSeek caches using DEEPSEEK_API_KEY or hidden terminal input')
    p.add_argument('--budget',type=float,default=5,help='Estimated cumulative USD limit for this entire window')
    args=p.parse_args()
    def run(module,*opts):
        subprocess.run([sys.executable,'-B','-m',module,*opts],check=True)
    budget=['--budget',str(args.budget)]
    if args.online:
        run('attribution.second',*budget)
        try:run('attribution.adjudicate',*budget)
        except subprocess.CalledProcessError as exc:
            if exc.returncode!=2:raise
            from .prepare import WORK
            import json
            if any(json.loads(line).get('status','').startswith('http_') for line in (WORK/'usage.jsonl').read_text().splitlines()[-8:]):raise
            run('attribution.adjudicate','--split',*budget)
        run('attribution.concepts',*budget)
    run('attribution.publish')
    run('analysis.pilot',*(['--explain']+budget if args.online else []))
    run('analysis.pilot','--mode','observed')
if __name__=='__main__':main()
