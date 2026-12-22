"""Deterministic local markdown and opt-in HTTPS delivery. No language model."""
from hashlib import sha256
from http.client import HTTPSConnection
import json
import os
from urllib.parse import urlsplit

from storage.db import utc


def brief(db, day, tag):
    run = db.execute("SELECT * FROM daily_runs WHERE target_date=?", (day,)).fetchone()
    lines = [f"# Attention | {day} UTC | {tag}", "",
             f"当前窗活跃作者 {run['current_authors']} 人，基线窗 {run['baseline_authors']} 人。"
             f"发出 {run['emitted']} 条，冷却抑制 {run['suppressed']} 条。"]
    if not run["emitted"]:
        lines.extend(["","没有可发出的强信号。"])
    for m in db.execute("SELECT * FROM alerts WHERE target_date=? ORDER BY momentum DESC,topic_id",(day,)):
        lines.extend(["", "## "+m["topic"],"",
            f"近 3 天 {m['breadth']} 人关注，平均个人份额从此前 14 天的 {m['baseline_share']:.2%} "
            f"升至 {m['mean_share']:.2%}（{m['momentum']:.2f} 倍），强行为占 {m['strong_ratio']:.1%}。",
            "跟进依据：关注人数、相对份额增幅和强行为比例同时达标。建议核对下列作者是否在讨论同一项具体技术。"])
        if m["reason"]=="accelerated":
            lines.append(f"冷却期内再次加速：上次信号动量 {m['previous_momentum']:.2f} 倍。")
        for r in json.loads(m["changes_json"]).values():
            delta = "新增关注" if r['change']=='new' else f"强度跃升 {r['previous_peak']} → {r['peak_score']}"
            lines.append(f"- @{r['handle']}：{delta}")
        lines.extend(["","原文证据：",""])
        for e in json.loads(m["evidence_json"]):
            quote=" ".join(e["evidence_quote"].split()).replace("<","&lt;").replace(">","&gt;")
            lines.append(f"- [@{e['handle']} · {e['post_date']}]({e['url']}) {e['action']}：{quote}")
    return "\n".join(lines)+"\n"


def send(db, day, content, namespace):
    """Receiver should deduplicate Idempotency-Key if a success response is lost."""
    url = urlsplit(os.environ.get("ATTENTION_WEBHOOK_URL",""))
    if url.scheme!="https" or not url.hostname or url.username or url.fragment:
        raise ValueError("Set ATTENTION_WEBHOOK_URL to a valid HTTPS endpoint")
    uid = sha256(f"{namespace}:{day}:{url.geturl()}".encode()).hexdigest()
    if db.execute("SELECT 1 FROM deliveries WHERE delivery_id=?", (uid,)).fetchone():
        return False
    client=HTTPSConnection(url.hostname,url.port,timeout=15)
    try:
        body=json.dumps(dict(id=uid,target_date=day,markdown=content),ensure_ascii=False).encode()
        client.request("POST",(url.path or "/")+("?"+url.query if url.query else ""),body,
                       {"Content-Type":"application/json","Idempotency-Key":uid})
        response=client.getresponse()
        if not 200<=response.status<300:
            raise RuntimeError(f"Webhook HTTP {response.status}; re-run daily to retry")
    finally:
        client.close()
    with db:
        db.execute("INSERT INTO deliveries VALUES(?,?,?)",(uid,day,utc()))
    return True

