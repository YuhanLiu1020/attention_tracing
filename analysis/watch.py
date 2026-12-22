"""A separate, lower-severity attention gate. Never write to the strong signal log."""
from dataclasses import dataclass, asdict
from math import isfinite
from .daily import decision
from storage.db import ROOT, read_json

QUERY = (ROOT/'sql/attention_watch.sql').read_text()


@dataclass(frozen=True)
class Watch:
    min_active: int
    min_breadth: int
    min_momentum: float
    min_delta: float
    cooldown: int
    repeat_multiple: float

    def __post_init__(self):
        if (not all(isfinite(x) for x in asdict(self).values()) or
                any(type(x) is not int or x < 1 for x in (self.min_active,self.min_breadth,self.cooldown))
                or self.min_momentum < 1 or not 0 <= self.min_delta <= 1 or self.repeat_multiple < 1):
            raise ValueError('Invalid watch gate')

    @classmethod
    def load(cls):
        return cls(**read_json(ROOT/'config/attention_watch.json'))


def evaluate(db, gate, start, end):
    # Always warm up from the first computed date, even for a one-day report.
    first=db.execute('SELECT min(target_date) FROM daily_runs').fetchone()[0]
    rows=db.execute(QUERY,dict(start=first,end=end,**asdict(gate)))
    strong={tuple(r) for r in db.execute('SELECT target_date,topic_id FROM alerts WHERE target_date<=?',(end,))}
    previous={}
    output=[]
    for item in rows:
        row=dict(item)
        day,topic=row['target_date'],row['topic_id']
        last=previous.get(topic)
        state,reason=decision(day,row['momentum'],last,gate)
        if (day,topic) in strong:
            state,reason='escalated','strong'
        if state!='suppressed':
            previous[topic]=(day,row['momentum'])
        if day>=start:
            output.append(dict(row,status=state,reason=reason,previous_watch=last[0] if last else None))
    return output


def notice(db, rows):
    lines=[]
    for r in rows:
        if r['status']!='emitted':
            continue
        lines.extend(['',f"## 关注提醒 · {r['topic']}",
            f"{r['target_date']} UTC，{r['breadth']}/{r['active_authors']} 位活跃作者，"
            f"个人平均份额 {r['baseline_share']:.1%} → {r['mean_share']:.1%}，"
            f"增加 {100*r['delta']:.1f} 个百分点，动量 {r['momentum']:.2f} 倍。",
            "建议核对以下原帖。此提醒不等于强信号。"])
        refs=db.execute("""SELECT a.handle,a.action,a.url FROM attention_votes_daily v
            JOIN attributions a USING(event_id)
            WHERE v.target_date=? AND v.period='current' AND a.topic_id=?
            ORDER BY a.action_score DESC,a.posted_at,a.event_id""",(r['target_date'],r['topic_id']))
        seen=set()
        for who,action,url in refs:
            if who not in seen:
                lines.append(f"- [@{who} · {action}]({url})")
                seen.add(who)
    return '\n'.join(lines)

