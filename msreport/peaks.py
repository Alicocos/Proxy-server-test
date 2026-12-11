"""Пик продаж за месяц: лучший из последних закрытых месяцев, только продажи клиентам.

Закрытые месяцы не меняются, поэтому они кэшируются: в отчёте базы — в файле reports/.cache, в снимке Строи сити —
в самом снимке (следующий снимок берёт их из предыдущего). Выгружаются только месяцы, которых в кэше нет.
"""
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from .api import ApiError, MoySklad

FMT = "%Y-%m-%d %H:%M:%S"
MONTHS = 12
KINDS = (("demand", 1), ("retaildemand", 1), ("salesreturn", -1), ("retailsalesreturn", -1))


def closed_months(today: datetime, n: int = MONTHS) -> list[str]:
    """n последних закрытых месяцев, «ГГГГ-ММ», по возрастанию. Текущий месяц не входит."""
    y, m, out = today.year, today.month, []
    for _ in range(n):
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
        out.append(f"{y:04d}-{m:02d}")
    return sorted(out)


def month_sales(ms: MoySklad, month: str, agent_ids: set, log=print) -> tuple[dict, dict]:
    """Продажи клиентам за месяц по товарам: {id товара: шт} и {id товара: название}. Возвраты вычитаются."""
    from .fetch import _id
    a = datetime.strptime(month + "-01", "%Y-%m-%d")
    b = datetime(a.year + (a.month == 12), a.month % 12 + 1, 1)
    qty, names = defaultdict(float), {}
    for kind, sign in KINDS:
        try:
            docs = ms.rows(f"entity/{kind}", {"filter": f"moment>={a.strftime(FMT)};moment<{b.strftime(FMT)}",
                                              "expand": "positions.assortment"})
        except ApiError as e:
            if e.status != 403:
                raise
            continue
        for d in docs:
            if d.get("applicable") is False or _id(d.get("agent")) not in agent_ids:
                continue
            pos = d.get("positions") or {}
            rows = pos.get("rows", [])
            if pos.get("meta", {}).get("size", 0) > len(rows):  # в документе больше 100 позиций
                rows = ms.rows(f"entity/{kind}/{d['id']}/positions", {"expand": "assortment"})
            for p in rows:
                asr = p.get("assortment") or {}
                pid = _id(asr)
                if not pid or asr.get("meta", {}).get("type") == "service":
                    continue
                qty[pid] += sign * (p.get("quantity") or 0)
                names[pid] = asr.get("name", "")
    log(f"  пик продаж: выгружен {month}")
    return dict(qty), names


def base_monthly(ms: MoySklad, agent_ids: set, today: datetime, cache: Path, log=print) -> dict:
    """{месяц: {id товара: шт}} за закрытые месяцы для отчёта базы, с кэшем в файле."""
    months = closed_months(today)
    try:
        have = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        have = {}
    out = {m: have[m] for m in months if m in have}
    for m in months:
        if m not in out:
            out[m] = month_sales(ms, m, agent_ids, log)[0]
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def peak(base_months: dict | None, pid: str, sc_months: dict | None, k: tuple | None) -> float | None:
    """Лучший месяц по сумме база + Строи сити (Строи сити — по ключу товара, если он сопоставлен с этим товаром)."""
    if not base_months:
        return None
    best = 0.0
    for m, rows in base_months.items():
        q = max(rows.get(pid, 0), 0)
        if sc_months and k is not None:
            q += max((sc_months.get(m) or {}).get(k, 0), 0)
        best = max(best, q)
    return best
