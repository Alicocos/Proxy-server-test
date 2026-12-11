import sys, os, json, shutil, datetime as dt
from zoneinfo import ZoneInfo
from fetch import get, pid, doc_lines, A
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

ACC = sys.argv[1] if len(sys.argv) > 1 else "Строи сити"
OUT = sys.argv[2]
now = dt.datetime.now(ZoneInfo("Asia/Almaty"))
today = now.date()
# 6 полных месяцев + текущий с начала месяца
months = []
y, m = today.year, today.month
for i in range(6, -1, -1):
    mm, yy = m - i, y
    while mm <= 0: mm += 12; yy -= 1
    months.append((yy, mm))
def mrange(yy, mm):
    a = dt.date(yy, mm, 1)
    b = (dt.date(yy + (mm == 12), mm % 12 + 1, 1) - dt.timedelta(days=1))
    return a, min(b, today)
MN = ["", "янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]
labels = [f"{MN[mm]} {yy}" + (" (с 1-го по сегодня)" if (yy, mm) == (y, m) else "") for yy, mm in months]

for d in os.listdir('.'):
    if d.startswith('pages_'): shutil.rmtree(d)

prods = {}
off = 0
while True:
    d = get(f"{A}/entity/product", {"limit": 1000, "offset": off})
    for r in d['rows']:
        prods[r['id']] = dict(group=r.get('pathName') or 'Без группы', name=r['name'], code=r.get('code', ''),
                              article=r.get('article', ''), archived=r.get('archived', False))
    off += 1000
    if off >= d['meta']['size']: break
print('товаров', len(prods), file=sys.stderr)

stock = {}
off = 0
while True:
    d = get(f"{A}/report/stock/all", {"limit": 1000, "offset": off, "filter": "stockMode=all"})
    for r in d['rows']:
        p = pid(r['meta'])
        stock[p] = stock.get(p, 0) + (r.get('stock') or 0)
    off += 1000
    if off >= d['meta']['size']: break

outq = {}
for i, (yy, mm) in enumerate(months):
    a, b = mrange(yy, mm)
    off = 0
    while True:
        d = get(f"{A}/report/turnover/all", {"momentFrom": f"{a} 00:00:00", "momentTo": f"{b} 23:59:59",
                                              "limit": 1000, "offset": off})
        for r in d['rows']:
            p = pid(r['assortment']['meta'])
            if p in prods:
                outq[(p, i)] = outq.get((p, i), 0) + r['outcome']['quantity']
        off += 1000
        if off >= d['meta']['size']: break

start = mrange(*months[0])[0]
def month_idx(ts):
    d0 = dt.date.fromisoformat(ts[:10])
    return months.index((d0.year, d0.month)) if (d0.year, d0.month) in months else None
adj = {}  # списания и возвраты поставщику (входят в расход оборотов, но это не продажи)
ret = {}  # возвраты покупателей
for ent, tgt in (("loss", adj), ("purchasereturn", adj), ("salesreturn", ret)):
    try:
        doc_lines(ent, f"moment>={start} 00:00:00;applicable=true", f"{ent}.json")
    except Exception as e:
        print('пропуск', ent, e, file=sys.stderr); continue
    for row in json.load(open(f"{ent}.json")):
        p, q, i = row[4], row[6], month_idx(row[0])
        if p in prods and i is not None:
            tgt[(p, i)] = tgt.get((p, i), 0) + q

wb = Workbook(); ws = wb.active; ws.title = "Сток и продажи"
hdr = ["Группа", "Код", "Артикул", "Товар", "Остаток, шт"] + [f"Продано {l}, шт" for l in labels] + ["Всего за 6 мес, шт", "В среднем в месяц, шт", "Запас, месяцев"]
ws.append([f"{ACC}: остаток и продажи в штуках, все товары. На {now:%d.%m.%Y %H:%M} (Алматы). Продано = отгрузки минус возвраты покупателей."])
ws.append(hdr)
fill = PatternFill("solid", fgColor="1F4E78")
for c in ws[2]: c.font = Font(bold=True, color="FFFFFF"); c.fill = fill; c.alignment = Alignment(wrap_text=True, vertical="center")
ws["A1"].font = Font(bold=True)
rows = []
for p, info in prods.items():
    sold = [max(0, outq.get((p, i), 0) - adj.get((p, i), 0)) - ret.get((p, i), 0) for i in range(len(months))]
    st = stock.get(p, 0)
    if info['archived'] and st == 0 and not any(sold): continue
    tot6 = sum(sold[:6]); avg = tot6 / 6
    rows.append([info['group'], info['code'], info['article'], info['name'], round(st, 2)] + [round(s, 2) for s in sold] +
                [round(tot6, 2), round(avg, 1), round(st / avg, 1) if avg > 0 else ("нет продаж" if st else "")])
rows.sort(key=lambda r: (r[0].lower(), -r[12]))
for r in rows: ws.append(r)
widths = [12, 10, 12, 45, 11] + [12] * len(months) + [12, 12, 11]
for i, w in enumerate(widths, 1): ws.column_dimensions[get_column_letter(i)].width = w
ws.row_dimensions[2].height = 45
ws.freeze_panes = "E3"; ws.auto_filter.ref = f"A2:{get_column_letter(len(hdr))}{ws.max_row}"
ws2 = wb.create_sheet("Итоги по группам")
ws2.append(["Группа", "Позиций", "Остаток, шт"] + [f"Продано {l}, шт" for l in labels] + ["Всего за 6 мес, шт"])
for c in ws2[1]: c.font = Font(bold=True, color="FFFFFF"); c.fill = fill; c.alignment = Alignment(wrap_text=True, vertical="center")
agg = {}
for r in rows:
    g = agg.setdefault(r[0], [0, 0] + [0] * (len(months) + 1))
    g[0] += 1; g[1] += r[4]
    for k in range(len(months) + 1): g[2 + k] += r[5 + k]
for gname in sorted(agg, key=lambda x: -agg[x][-1]): ws2.append([gname] + [round(v, 2) for v in agg[gname]])
ws2.column_dimensions["A"].width = 30
for i in range(2, len(months) + 5): ws2.column_dimensions[get_column_letter(i)].width = 12
ws2.row_dimensions[1].height = 45; ws2.freeze_panes = "B2"
wb.save(OUT)
grp = {}
for r in rows:
    g = grp.setdefault(r[0], [0, 0, 0]); g[0] += 1; g[1] += r[4]; g[2] += r[12]
print(json.dumps({"file": OUT, "rows": len(rows), "groups": grp, "labels": labels}, ensure_ascii=False))
