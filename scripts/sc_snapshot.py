#!/usr/bin/env python3
"""Снимок Строи сити для отчёта базы: остаток и продажи клиентам за 30 и 90 дней по каждому товару.

Запускается в окружении, где прокси подставляет ключ МойСклад Строи сити:
    MOYSKLAD_TOKEN=proxy-injected python scripts/sc_snapshot.py <файл.json> [--prev <предыдущий снимок.json>]

Ещё в снимке — продажи клиентам по 12 закрытым месяцам («monthly», для колонки «Пик продаж за месяц»).
Закрытые месяцы не меняются: с --prev они берутся из прошлого снимка, выгружается только недостающий месяц.

Продажа — только отгрузка контрагентам с тегом групп [accounts.stroycity] groups (клиенты) минус их возвраты.
Товары сведены по ключу msreport.match.key, чтобы база могла сопоставить их со своими.
"""
import json
import sys
import tomllib
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from msreport.api import ApiError, MoySklad  # noqa: E402
from msreport.fetch import FMT, _docs_with_positions, _id, sales_from_docs  # noqa: E402
from msreport.match import key, top_folder  # noqa: E402
from msreport.peaks import closed_months, month_sales  # noqa: E402


def main(out: str, prev: str | None = None) -> int:
    cfg = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))
    acc = cfg["accounts"]["stroycity"]
    ms = MoySklad("proxy-injected", acc.get("base_url", "https://api.moysklad.ru/api/remap/1.2"))
    org = ms.get("entity/organization")["rows"][0]["name"]
    today = datetime.now(ZoneInfo(cfg["files"]["timezone"])).replace(microsecond=0, tzinfo=None)
    t30, t90 = (today - timedelta(days=30)).strftime(FMT), (today - timedelta(days=90)).strftime(FMT)
    tags = {g["tag"].lower() for g in acc["groups"]}
    clients = {c["id"] for c in ms.rows("entity/counterparty") if tags & {t.lower() for t in c.get("tags", [])}}
    stock = ms.rows("report/stock/all", {"stockMode": "all"})

    def docs(kind):
        try:
            return _docs_with_positions(ms, kind, t90)
        except ApiError as e:
            if e.status != 403:
                raise
            print(f"нет прав на {kind} — пропускаю", flush=True)
            return []
    dem = docs("demand") + docs("retaildemand")
    ret = docs("salesreturn") + docs("retailsalesreturn")
    costs = {_id(r): r.get("price") or 0 for r in stock}
    s30 = {_id(r["assortment"]): r for r in sales_from_docs(dem, ret, costs, t30, agent_ids=clients)}
    s90 = {_id(r["assortment"]): r for r in sales_from_docs(dem, ret, costs, t90, agent_ids=clients)}
    net = lambda r: (r["sellQuantity"] - r["returnQuantity"]) if r else 0  # noqa: E731
    items = defaultdict(lambda: {"names": [], "stock": 0.0, "q30": 0.0, "q90": 0.0})
    seen = set()
    for r in stock:
        pid = _id(r); seen.add(pid)
        fo = r.get("folder") or {}
        x = items[key(r.get("name", ""), top_folder(fo.get("pathName") or fo.get("name")))]
        x["names"].append(r.get("name", "")); x["stock"] += max(r.get("stock") or 0, 0)
        x["q30"] += net(s30.get(pid)); x["q90"] += net(s90.get(pid))
    for pid, r in s90.items():  # продано, но строки остатка нет
        if pid not in seen:
            x = items[key(r["assortment"]["name"], "прочее")]
            x["names"].append(r["assortment"]["name"]); x["q30"] += net(s30.get(pid)); x["q90"] += net(r)
    rows = [{"k": list(k), **v} for k, v in items.items() if v["stock"] > 0 or v["q90"] > 0]

    # продажи клиентам по закрытым месяцам, по ключу товара: {месяц: [[группа, модель, шт], ...]}
    folders = {_id(r): top_folder((r.get("folder") or {}).get("pathName") or (r.get("folder") or {}).get("name")) for r in stock}
    old = {}
    if prev:
        try:
            p = json.loads(Path(prev).read_text(encoding="utf-8"))
            if p.get("org") == org:
                old = p.get("monthly") or {}
        except (OSError, ValueError) as e:
            print(f"прошлый снимок не прочитан ({e}) — выгружаю все месяцы", flush=True)
    monthly = {}
    for m in closed_months(today):
        if m in old:
            monthly[m] = old[m]
            continue
        qty, names = month_sales(ms, m, clients)
        agg = defaultdict(float)
        for pid, q in qty.items():
            agg[key(names.get(pid, ""), folders.get(pid) or "прочее")] += q
        monthly[m] = [[g, k, q] for (g, k), q in agg.items() if q]
    snap = {"org": org, "at": today.strftime(FMT), "rule": "продажи клиентам (теги: " + ", ".join(sorted(tags)) + ")", "items": rows,
            "monthly": monthly}
    Path(out).write_text(json.dumps(snap, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{org} {snap['at']}: товаров {len(rows)}, продано клиентам за 90 дн {sum(r['q90'] for r in rows):,.0f} шт -> {out}")
    return 0


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?", default="sc_snapshot.json")
    ap.add_argument("--prev", help="прошлый снимок: закрытые месяцы берутся из него")
    a = ap.parse_args()
    sys.exit(main(a.out, a.prev))
