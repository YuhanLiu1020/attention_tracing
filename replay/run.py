from datetime import date, timedelta
from analysis.trends import snapshot
from signals.report import save


def run(db, start, end, mode, folder):
    day, last = date.fromisoformat(start), date.fromisoformat(end)
    if day > last:
        raise ValueError("起始日不能晚于结束日")
    while day <= last:
        result = snapshot(db, day.isoformat(), mode)
        save(db, result, folder)
        print(day, mode, "人-目标-日记录", len(result["mapping"]),
              "候选", [c["name"] for c in result["candidates"]])
        day += timedelta(days=1)
