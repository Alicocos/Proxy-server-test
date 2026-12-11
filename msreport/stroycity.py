"""Спрос и остаток Строи сити в отчёте базы.

Снимок делает scripts/sc_snapshot.py в окружении Строи сити. Здесь он читается и раскладывается по товарам базы:
спрос товара = продажи клиентам базы + продажи клиентам Строи сити, остаток = база + Строи сити.
"""
import json
from datetime import datetime
from pathlib import Path

from .match import key, top_folder

FMT = "%Y-%m-%d %H:%M:%S"


def load(path: str | None, today: datetime, max_age_hours: float = 26) -> tuple[dict | None, str]:
    """Снимок и пояснение для отчёта. Снимок None — Строи сити не учитывается, пояснение говорит почему."""
    if not path:
        return None, "Данных Строи сити нет: закуп и заморозка посчитаны только по продажам клиентам базы."
    p = Path(path)
    if not p.exists():
        return None, f"Файл снимка Строи сити не найден ({p.name}): закуп и заморозка посчитаны только по базе."
    try:
        snap = json.loads(p.read_text(encoding="utf-8"))
        at = datetime.strptime(snap["at"], FMT)
        items = snap["items"]
    except (ValueError, KeyError, TypeError) as e:
        return None, f"Снимок Строи сити повреждён ({e}): закуп и заморозка посчитаны только по базе."
    age = (today - at).total_seconds() / 3600
    if age > max_age_hours:
        return None, f"Снимок Строи сити устарел (от {at:%d.%m.%Y %H:%M}): закуп и заморозка посчитаны только по базе."
    snap["by_key"] = {tuple(r["k"]): r for r in items}
    # продажи клиентам Строи сити по закрытым месяцам (для колонки «Пик продаж за месяц»); в старых снимках их нет
    snap["monthly_by_key"] = {m: {(g, k): q for g, k, q in rows} for m, rows in (snap.get("monthly") or {}).items()} or None
    return snap, f"Учтён Строи сити ({snap.get('org', '')}) на {at:%d.%m.%Y %H:%M}: спрос = клиенты базы + клиенты Строи сити, остаток = база + Строи сити."


def assign(items: dict, s90: dict, snap: dict) -> dict:
    """pid базы -> строка снимка. Если ключ совпал у нескольких товаров базы, Строи сити относится к одному —
    тому, у кого больше остаток + продажи, чтобы не посчитать остаток Строи сити дважды."""
    best = {}
    for pid, it in items.items():
        k = key(it["name"], top_folder(it["folder"]))
        if k not in snap["by_key"]:
            continue
        w = max(it["stock"], 0) + max(s90.get(pid, {}).get("qty", 0), 0)
        if k not in best or w > best[k][0]:
            best[k] = (w, pid)
    return {pid: snap["by_key"][k] for k, (_, pid) in best.items()}
