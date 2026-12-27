"""Dziennik: cicha analiza co 4 godziny i rozliczanie wczesniejszych.

Uruchamia go Harmonogram zadan Windows (zadanie "Analiza co 4h"). Nie otwiera okien i nie sklada zlecen:
czyta publiczne ceny BingX, a wyniki liczy na papierze. Dane: dziennik.json, do czytania: dziennik.html.

python dziennik.py           -> rozlicza otwarte pozycje i dopisuje nowa analize
python dziennik.py --wyniki  -> tylko rozlicza i odswieza strone
"""
import html
import json
import os
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

import analiza_teraz as a

DZIENNIK, STRONA, LOG = a.TU / "dziennik.json", a.TU / "dziennik.html", a.TU / "dziennik_log.txt"
MIN, H = 60_000, a.H
GODZINY = (12, 48)
OPLATY = 0.001


def minutowe(symbol, od, do):
    """Swiece 1 min (czas, o, h, l, c) z przedzialu [od, do), tylko zamkniete."""
    w = {}
    while od < do:
        kon = min(do, od + 1440 * MIN)
        k = a.bingx(f"/openApi/swap/v3/quote/klines?symbol={symbol}&interval=1m&limit=1440&startTime={od}&endTime={kon - 1}")
        for x in k:
            if od <= int(x["time"]) < kon:
                w[int(x["time"])] = tuple(float(x[p]) for p in ("open", "high", "low", "close"))
        od = kon
    return [(t, *w[t]) for t in sorted(w)]


def rozlicz(sw, czas, wejscie, stop, kier, godzin, teraz):
    """Wynik pozycji po `godzin` albo na teraz, gdy jeszcze trwa. R = wielokrotnosc ryzyka, po oplatach."""
    koniec = czas + godzin * H
    od = -(-czas // MIN) * MIN  # pierwsza pelna minuta po wejsciu
    sw = [x for x in sw if od <= x[0] and x[0] + MIN <= koniec]
    if not sw:
        return None
    wyj, kiedy, stopout = sw[-1][4], sw[-1][0] + MIN, False
    for t, o, h, l, _ in sw:
        if (l <= stop) if kier > 0 else (h >= stop):
            wyj, kiedy, stopout = (min(o, stop) if kier > 0 else max(o, stop)), t + MIN, True  # luka: gorsza cena
            break
    ruch = kier * (wyj / wejscie - 1)
    # koniec dopiero, gdy sa swiece do ostatnich minut; inaczej brak danych wygladalby jak wynik
    zamkniete = stopout or teraz >= koniec and kiedy >= koniec - 10 * MIN
    return dict(R=(ruch - OPLATY) * wejscie / abs(wejscie - stop), ruch=ruch, cena=wyj, czas=kiedy, stop=stopout, zamkniete=zamkniete)


def odswiez(wpisy, teraz):
    """Dolicza wyniki wszystkich pozycji, ktore nie sa jeszcze ostatecznie rozliczone."""
    otwarte = [(w["czas"], p) for w in wpisy for p in w["pary"]
               if not all(p["wyniki"].get(f"{z}{g}", {}).get("zamkniete") for z in ("plan", "btc") for g in GODZINY)]
    zakres = {}
    for czas, p in otwarte:
        od, do = zakres.get(p["para"], (czas, 0))
        zakres[p["para"]] = min(od, czas), max(do, min(teraz, czas + max(GODZINY) * H))
    with ThreadPoolExecutor(3) as ex:
        zad = {s: ex.submit(minutowe, s, od // MIN * MIN, do) for s, (od, do) in zakres.items()}
    bledy = []
    for czas, p in otwarte:
        try:
            sw = zad[p["para"]].result()
        except Exception as e:  # jedna para bez danych nie moze zatrzymac reszty
            bledy.append(f"{p['para']}: {e}")
            continue
        for z, kier, stop in (("plan", p["kier"], p["stop"]), ("btc", p["kier_btc"], p["stop_btc"])):
            for g in GODZINY:
                if not p["wyniki"].get(f"{z}{g}", {}).get("zamkniete"):
                    r = rozlicz(sw, czas, p["wejscie"], stop, kier, g, teraz)
                    if r:
                        p["wyniki"][f"{z}{g}"] = r
    return bledy


def nowa(wpisy, teraz):
    """Zwraca (wpis, bledy, pelny plan do narysowania)."""
    # pary z poprzedniego wpisu sa pomijane, tak jak w planie
    p = a.plan(teraz, zapis=False, hist=[w for w in wpisy if w["pary"]])
    w = dict(czas=teraz, btc=p["cena"], dyst=p["dyst"], stan=p["stan"], mnoznik=p["w"], pary=[])
    for x in p["pary"]:
        w["pary"].append({k: x[k] for k in ("para", "kier", "kier_btc", "z_wykresu", "gora", "dol", "wejscie", "stop", "stop_btc", "zmiana")} | dict(wyniki={}))
    return w, [f"historia: {e}" for e in p.get("bledy", [])], p


# ---------- strona ----------

def r_(x):
    x = round(x, 2) or 0.0  # bez "-0,00"
    return ("+" if x > 0 else "") + a.liczba(x, 2) + "R"


def podsumowanie(wpisy):
    poz = [p for w in wpisy for p in w["pary"]]
    wier = ""
    for g in GODZINY:
        for z, n in (("plan", "Podobne wykresy (Twoja zasada)"), ("btc", "Sam kierunek BTC")):
            # te same pozycje w obu wierszach, inaczej porownanie byloby nierowne
            r = [p["wyniki"][f"{z}{g}"] for p in poz if all(p["wyniki"].get(f"{q}{g}", {}).get("zamkniete") for q in ("plan", "btc"))]
            if r:
                s = [x["R"] for x in r]
                wier += (f'<tr><td>{g} h</td><td>{n}</td><td>{len(r)}</td><td>{100 * sum(x > 0 for x in s) / len(s):.0f}%</td><td>{sum(x["stop"] for x in r)}</td>'
                         f'<td>{r_(sum(s) / len(s))}</td><td><b>{r_(sum(s))}</b></td></tr>')
            else:
                wier += f"<tr><td>{g} h</td><td>{n}</td><td>0</td><td>–</td><td>–</td><td>–</td><td>–</td></tr>"
    return (f'<div class="przewin"><table><tr><th>Trzymanie</th><th>Kierunek według</th><th>Zamknięte</th><th>Zyskowne</th><th>Stopy</th><th>Średnio</th><th>Razem</th></tr>{wier}</table></div>')


def komorka(p, klucz):
    r = p["wyniki"].get(klucz)
    if not r:
        return "czeka"
    kl = "plus" if r["R"] > 0 else "minus"
    stan = "stop" if r["stop"] else "" if r["zamkniete"] else "trwa"
    return f'<span class="{kl}">{r_(r["R"])}</span> <span class="maly">{a.proc(r["ruch"], True)}{", " + stan if stan else ""}</span>'


def strona(wpisy, teraz, plik=None, menu="", kiedy_dziala="gdy komputer jest włączony"):
    wier = ""
    for w in reversed(wpisy[-400:]):
        kiedy = a.czas(w["czas"])
        if not w["pary"]:
            wier += f'<tr><td>{kiedy}</td><td colspan="9" class="maly">Brak wejść: BTC {a.proc(w["dyst"], True)} od otwarcia tygodnia, za blisko</td></tr>'
        for i, p in enumerate(w["pary"]):
            k = "long" if p["kier"] > 0 else "short"
            b = "long" if p["kier_btc"] > 0 else "short"
            wier += (f'<tr><td>{kiedy if i == 0 else ""}</td><td><b>{html.escape(p["para"].removesuffix("-USDT"))}</b></td><td><b>{k}</b></td>'
                     f'<td>{"wykres" if p["z_wykresu"] else "BTC"} ({p["gora"]} / {p["dol"]})</td><td>{a.liczba(p["wejscie"])}</td><td>{a.liczba(p["stop"])}</td>'
                     f'<td>{komorka(p, "plan12")}</td><td>{komorka(p, "plan48")}</td><td>{b}</td><td>{komorka(p, "btc48") if b != k else "to samo"}</td></tr>')
    n = sum(bool(w["pary"]) for w in wpisy)
    dop = ".plus{color:var(--gora);font-weight:600}.minus{color:var(--dol);font-weight:600}main{max-width:1280px}td .maly{font-size:13px}"
    (plik or STRONA).write_text(f"""<!DOCTYPE html><html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dziennik analiz</title><style>{a.CSS}{dop}</style></head><body><main>{menu}<h1>Dziennik analiz</h1>
<p class="maly">Stan na {a.czas(teraz)}. Analiz: {len(wpisy)}, z wejściami: {n}. Analiza co 4 godziny, {kiedy_dziala}.</p>
<section><h2>Podsumowanie</h2>{podsumowanie(wpisy)}
<p class="uwaga">R to kwota ryzykowana na jednej parze: +1R znaczy zysk równy ryzyku. Wyniki są po opłatach 0,1%, bez fundingu i poślizgu.
Kolejne analizy zachodzą na siebie w czasie, a alty ruszają się razem, więc do wniosków potrzeba kilkuset pozycji z wielu tygodni.</p></section>
<section><h2>Pozycje na papierze</h2><div class="przewin"><table><tr><th>Analiza</th><th>Para</th><th>Kierunek</th><th>Decyduje (w górę / w dół)</th><th>Wejście</th><th>Stop</th><th>Po 12 h</th><th>Po 48 h</th><th>BTC mówi</th><th>Wynik BTC po 48 h</th></tr>{wier}</table></div></section>
<p class="maly">Dziennik jest na papierze: program nie składa zleceń. To analiza informacyjna, nie porada inwestycyjna.</p></main></body></html>""", "utf-8")


def zapisz(wpisy):
    tym = DZIENNIK.with_suffix(".tmp")  # przerwany zapis nie moze zniszczyc dziennika
    tym.write_text(json.dumps(wpisy, indent=1, ensure_ascii=False), "utf-8")
    os.replace(tym, DZIENNIK)


def log(t):
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {t}\n")


def z_ponowieniem(wpisy):
    for proba in range(3):  # po wybudzeniu komputera internet wraca z opoznieniem
        try:
            return nowa(wpisy, int(time.time() * 1000))
        except Exception:
            if proba == 2:
                raise
            time.sleep(60)


def main():
    wpisy = json.loads(DZIENNIK.read_text("utf-8")) if DZIENNIK.exists() else []
    teraz = int(time.time() * 1000)
    bledy = odswiez(wpisy, teraz)
    zapisz(wpisy)
    if "--wyniki" not in sys.argv and (not wpisy or teraz - wpisy[-1]["czas"] >= H):
        try:
            w, b, _ = z_ponowieniem(wpisy)
        except Exception:
            strona(wpisy, teraz)
            raise
        wpisy.append(w)
        bledy += b
        zapisz(wpisy)
    strona(wpisy, teraz)
    ost = wpisy[-1] if wpisy else dict(pary=[], stan="pusty")
    log(f"ok, wpisow {len(wpisy)}, ostatni: " + (", ".join(f"{p['para']} {'long' if p['kier'] > 0 else 'short'}" for p in ost["pary"]) or ost["stan"])
        + (f" | bledy: {'; '.join(bledy)[:500]}" if bledy else ""))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log("BLAD " + traceback.format_exc())
        raise
