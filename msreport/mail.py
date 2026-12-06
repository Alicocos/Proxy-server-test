"""Текст письма с отчётом и отправка на почту через API Brevo (бывший Sendinblue).

Ключ API подставляет прокси окружения в заголовок api-key, поэтому в коде его нет.
Адреса передаются при запуске и в репозитории не хранятся.
"""
import base64
from pathlib import Path

import requests

URL = "https://api.brevo.com/v3/smtp/email"


def _fmt(v, pct=False):
    if v is None:
        return "—"
    return f"{v:.0%}" if pct else f"{v:,.0f}".replace(",", " ")


def summary_html(rep: dict, sales: dict | None = None, debts: dict | None = None) -> str:
    """Текст письма: главные цифры и три короткие таблицы. Без вложения — Excel остаётся в чате."""
    from . import analytics as a
    k = rep["kpi"]
    td = lambda v, right=True: f"<td{' align=\"right\"' if right else ''}>{v}</td>"  # noqa: E731
    def table(head, rows):
        h = "".join(f"<th{' align=\"left\"' if i == 0 else ''}>{x}</th>" for i, x in enumerate(head))
        b = "".join("<tr>" + "".join(td(v, i > 0) for i, v in enumerate(r)) + "</tr>" for r in rows)
        return ('<table border="1" cellpadding="4" style="border-collapse:collapse;font-size:13px;border-color:#ddd">'
                f'<tr style="background:#1F4E78;color:#fff">{h}</tr>{b}</table>')
    kpi = [
        ("Запас на складах", _fmt(k["stock_value"])),
        *([("Остаток Строи сити (по себестоимости базы)", _fmt(k["sc_value"]))] if k.get("sc_on") else []),
        ("Заморожено в товаре" + (" (база + Строи сити)" if k.get("sc_on") else ""), f"{_fmt(k['frozen'])} ({_fmt(k['frozen_share'], True)})"),
        ("Срочно заказать, позиций", _fmt(k["urgent_sku"])),
        ("Рекомендовано к заказу", _fmt(k["rec_value"])),
        ("Товар в пути", _fmt(k["transit_value"])),
        ("Открытых заказов / просрочено", f"{k['orders_open']} / {k['orders_overdue']}"),
        ("Депозиты у заводов", f"{_fmt(k['deposits'])} (без движения {_fmt(k['stale'])})"),
        ("Наш долг заводам", _fmt(k["debts"])),
        ("Оплачено заводам за 30 дней", _fmt(k["pay30"])),
        ("Отгружено на базар за 90 дней", f"{_fmt(k['baz_sum'])} ({_fmt(k['baz_share'], True)} отгрузок)"),
    ]
    head = "".join(f"<tr><td>{x}</td><td align=\"right\"><b>{v}</b></td></tr>" for x, v in kpi)
    if k.get("sc_note"):
        color = "#777" if k.get("sc_on") else "#C00000"
        head += f'<tr><td colspan="2" style="color:{color};font-size:12px">{k["sc_note"]}</td></tr>'
    urgent = sorted((p for p in rep["products"] if p["status"] == a.URGENT), key=lambda p: -p["rec_value"])[:15]
    frozen = sorted((p for p in rep["products"] if p["frozen"] > 0), key=lambda p: -p["frozen"])[:10]
    stale = [s for s in rep["suppliers"] if s["flag"] and (s["deposit"] or 0) >= 100000]
    late = [o for o in rep.get("orders", []) if o["status"] in ("Просрочен", "Нет плановой даты")]
    parts = [
        f'<div style="font-family:Arial,sans-serif;font-size:14px"><p>Отчёт по закупу и логистике на '
        f'{rep["today"]:%d.%m.%Y %H:%M} (Алматы). Суммы в тенге, товар по себестоимости МойСклад.</p>',
        f'<table cellpadding="4" style="border-collapse:collapse;font-size:13px">{head}</table>',
        f"<h3>Стокаут: нет в наличии {k['so_out']} позиций, упущенная выручка {_fmt(k['so_lost_day'])} в день</h3>",
        table(["Товар", "Последняя продажа", "Дней без товара", "Упущено в день", "В пути, шт"],
              [[p["name"], f"{p['last_sale']:%d.%m.%Y}" if p["last_sale"] else "—", _fmt(p["days_out"]),
                _fmt(p["lost_day"]), _fmt(p["transit"]) if p["transit"] else "—"]
               for p in [r for r in rep.get("stockout", []) if r["so_status"] == "Нет в наличии"][:15]]),
        f"<h3>Скоро кончится: {k['so_low']} позиций, запаса меньше чем на {k['so_days']} дней</h3>",
        table(["Товар", "Остаток база", "Остаток Строи сити", "Хватит, дней", "Продано за 30 дней", "В пути, шт"],
              [[p["name"], _fmt(p["stock"]), _fmt(p.get("sc_stock")), f"{p['cover']:.0f}" if p["cover"] is not None else "—",
                _fmt(p["q30"]), _fmt(p["transit"]) if p["transit"] else "—"]
               for p in sorted((r for r in rep.get("stockout", []) if r["so_status"] == "Скоро кончится"),
                               key=lambda r: (r["cover"] if r["cover"] is not None else 0, -r["daily"]))[:25]]),
        "<p style='color:#777;font-size:12px'>Сначала то, что кончится раньше всего. Остаток и продажи — база + Строи сити. "
        "Полный список — лист «Стокаут» в файле.</p>",
        "<h3>Товар в пути по этапам</h3>",
        table(["Этап", "Заказов", "Штук", "Сумма по цене заказа"],
              [[st["stage"], st["orders"], _fmt(st["qty"]), _fmt(st["sum"])] for st in rep.get("stages", [])]),
        "<p style='color:#777;font-size:12px'>Этап — статус заказа поставщику в МойСклад. По каждому товару этапы и сколько дозаказать — "
        "лист «Контрольная закупка» в файле.</p>",
        "<h3>Срочно заказать — топ-15 по сумме</h3>",
        table(["Товар", "Остаток", "Хватит, дней", "Заказать, шт", "Сумма"],
              [[p["name"], _fmt(p["stock"]), _fmt(p["cover_transit"]), _fmt(p["rec"]), _fmt(p["rec_value"])] for p in urgent]),
        "<h3>Больше всего заморожено — топ-10</h3>",
        table(["Товар", "Статус", "Запас, дней", "Заморожено"],
              [[p["name"], p["status"], _fmt(p["cover"]), _fmt(p["frozen"])] for p in frozen]),
    ]
    if sales:
        from .sales import html_section
        parts.append(html_section(sales))
    if debts:
        from .sales import debts_html
        parts.append(debts_html(debts))
    if late:
        parts += ["<h3>Заказы поставщикам, требующие внимания</h3>",
                  table(["Заказ", "Завод", "Статус", "Ещё не принято"],
                        [[o["name"], o["agent"], o["status"], _fmt(o["left_sum"])] for o in late])]
    if stale:
        parts += ["<h3>Предоплата без движения</h3>",
                  table(["Завод", "Депозит", "Предоплата с", "Дней без приёмок"],
                        [[s["agent"], _fmt(s["deposit"]),
                          f"{s['dep_since']:%d.%m.%Y}" if s.get("dep_since") else (s.get("dep_text") or "—"),
                          _fmt(s["days_no_sup"]) if s["days_no_sup"] is not None else "приёмок за год не было"] for s in stale])]
    parts.append('<p style="color:#777;font-size:12px">«Хватит, дней» — на сколько дней хватит остатка вместе с товаром в пути. '
                 "«Заморожено» — сумма сверх нормы запаса или весь остаток без продаж за 90 дней. Продажи — отгрузки клиентам (группы «клиенты») минус возвраты, по дате документа; отгрузки на базар продажей не считаются. "
                 "Полный отчёт — в файле Excel во вложении. Продажи по клиентам и дебиторка приходят отдельными письмами.</p></div>")
    return "".join(parts)


def send(path: Path, rep: dict, to: list[str], sender: str, sender_name: str = "Отчёт закуп и логистика",
         api_key: str = "proxy-injected", session=None) -> dict:
    if not to:
        raise ValueError("Не указаны адреса получателей")
    payload = {
        "sender": {"name": sender_name, "email": sender},
        "to": [{"email": a} for a in to],
        "subject": f"Отчёт закуп и логистика — {rep['today']:%d.%m.%Y %H:%M}",
        "htmlContent": summary_html(rep),
        "attachment": [{"name": Path(path).name, "content": base64.b64encode(Path(path).read_bytes()).decode()}],
    }
    r = (session or requests).post(URL, json=payload, timeout=60,
                                   headers={"api-key": api_key, "accept": "application/json"})
    if r.status_code >= 300:
        raise RuntimeError(f"Brevo вернул {r.status_code}: {r.text[:300]}")
    return r.json()
