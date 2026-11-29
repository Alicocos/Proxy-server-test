"""Сопоставление товаров базы и Строи сити по названию.

В двух аккаунтах МойСклад один и тот же товар называется по-разному («шпон 5007 блеск 3м» и «Ш 5007 3м»).
key(name, folder) сводит название к ключу (группа, код/модель/цвет); одинаковый ключ — один товар.
"""
import re

HOMO = str.maketrans("авекмнорстухп", "abekmhopctyxp")
COLORS = [("золото глянец","зг"),("золото мат","зм"),("золото.мат","зм"),("роз.голд","рг"),("роз голд","рг"),("роз год","рг"),
          ("шампан","шамп"),("бронз","бронз"),("черн","черн"),("бел","бел"),("серый","сер")]
def color(s):
    s = re.sub(r"\bзм\b", " золото мат ", s)
    for k, v in COLORS:
        if k in s: return v
    return ""
def clean(s):
    s = s.lower().replace("ё","е").replace("ақ","ак").replace("ә","а").replace("\\","/")
    s = re.sub(r"\(?\s*\d+\s*-?\s*ш[тп]?\.?\s*/*\s*\.?уп[ .а]*\)?", " ", s)   # 20шт/уп, 14-шт/уп
    s = re.sub(r"\d+\s*/+\s*уп\.?|/\s*\d*уп\.?|\d+\s*уп\b|\bуп\b|\d+\s*шт\b|\bшт\b", " ", s)
    s = re.sub(r"\(\s*\d+\s*шт\s*\)", " ", s)
    return s
def key(name, folder):
    f = folder or "прочее"; s = clean(name); col = color(s)
    if f == "белый" and "галтель" in s:
        d = re.findall(r"(\d{2,3})\s*[*\-]\s*(\d{2,3})", s)
        return f, "галтель " + ("%s*%s" % d[0] if d else s.strip())
    if f == "профиль":
        if "уголок" in s:
            m = re.search(r"(\d+)\s*[*,]\s*\d+", s)
            size = {"1":"10","10":"10","15":"15","2":"20","20":"20"}.get(m.group(1) if m else "", "?")
            if m and m.group(0).startswith("1,5"): size = "15"
            return f, f"уголок {size} {col}"
        m = re.search(r"\b(5501|5011|1175|1220|750|888|400|410|414|502|516|211|712)\b", s)
        if m: return f, f"{m.group(1)} {col or 'черн'}"
        if "теневой" in s and "потол" in s: return f, "888 черн"
        return f, re.sub(r"\s+"," ",s).strip()
    if f == "подложка":
        brand = "artdec" if "artdec" in s else "arthome"
        th = "3" if re.search(r"3\s*(m|м)", s) else "2"
        return f, f"{brand} {th}мм {'неперф' if 'не перф' in s else 'перф'}"
    if f == "клей":
        for k, v in (("nail","nail"),("найл","nail"),("nice","nice"),("наис","nice"),("артдек","artdec")):
            if k in s: return f, v
    if f == "светильник" or re.search(r"молдинг|лепнина", s):
        w = " ".join(x for x in re.findall(r"[a-zа-я0-9]+", s) if x not in ("пара",) and not (f == "светильник" and x.isdigit())).replace("ракушака","ракушка")
        return f, w
    s = s.replace("кз", "kz").replace("пс ", "ps ")
    s = re.sub(r"\(?\d{3,4}\s*\*\s*\d{2,4}(\s*\*\s*\d{1,3})?\)?", " ", s)   # размеры
    s = re.sub(r"\b\d[.,]\d{1,2}(\s*\*\s*\d[.,]\d{1,2})?\s*(м|метр)?\b", " ", s)  # 2.9  1,15  2,4метр
    s = re.sub(r"\b3\s*(м|m|метр[а]?)\b", " ", s)
    s = s.replace("домалак","круглый").replace("лайт","light").replace("без стыка","стык")
    quals = [q for q in ("ак","жасыл","круглый","лоток","стык","light") if re.search(r"\b%s\b" % q, s)]
    t = s.translate(HOMO)
    t = re.sub(r"\bл\b", "l", t)
    t = re.sub(r"\b([a-z]{1,3})[\s\-]*(\d)", r"\1\2", t)
    t = t.replace("/", "-")
    codes = re.findall(r"\b[a-z]{0,3}\d[\w\-]*", t)
    if f == "белый": codes = ["ps"+c if re.match(r"^703-", c) else c for c in codes]
    if f == "акустика панель": codes = [c.replace("c","s") for c in codes]
    if f == "скала": codes = [c for c in codes if c.startswith("a")] or codes
    if codes: return f, " ".join(codes[:1] + quals)
    words = [w for w in re.findall(r"[a-zа-я]+", s) if w not in ("шпон","лувр","лувер","ш","новый","про","профиль","панель","скала")]
    w = " ".join(words); w = w.replace("ракушака","ракушка")
    return f, w


def top_folder(path: str | None) -> str:
    return (path or "").split("/")[0] or "прочее"
