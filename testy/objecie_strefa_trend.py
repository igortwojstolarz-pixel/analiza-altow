"""Test: objecie hossy w strefie popytu przy bullish na 4h (i lustrzanie: objecie bessy, podaz, bearish).

Zasady ustalone przed pierwszym uruchomieniem (30.12.2026):
- 12 altow, Binance spot od 2018, swiece 1h (glowny wariant) i 15m;
- objecie: definicja z wzorce.py; strefa: znana przed dotknieciem, niezlamana, dotknieta w jednej z 3 ostatnich swiec;
- trend 4h: regula z tabeli na stronie (cena i EMA 20 po tej samej stronie EMA 50), tylko zamkniete swiece; glownie BTC, dodatkowo sama para;
- wejscie po zamknieciu swiecy, wyjscie po 24 (glowne) i 6 swiecach, koszt 0,10% za obie strony;
- wariant ze stopem: stop 0,1 ATR za dalszym z: knot 3 ostatnich swiec, brzeg strefy; cel 2R; najwyzej 48 swiec; stop liczony pierwszy;
- przewaga: wynik minus srednia wszystkich swiec tej pary w tej samej polowie danych, z tym samym trendem;
- istotnosc: blad liczony na tygodniach, bo alty ruszaja sie razem; polowy: przed 2023 i od 2023.
"""
import bisect
import json
import math
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent))
import analiza_teraz as a
import wzorce

PARY = ["ETH", "BNB", "XRP", "LTC", "ADA", "SOL", "DOGE", "LINK", "AVAX", "DOT", "TRX", "BCH"]
OD, PODZIAL = 1_514_764_800_000, 1_672_531_200_000
BAR = {"1h": a.H, "15m": a.M15}
KOSZT, TYDZ = 0.001, 7 * a.D


def pobierz(para, tf):
    w = {int(x[0]): tuple(map(float, x[1:5])) for x in a.archiwum(para + "USDT", tf, OD, int(time.time() * 1000), "spot")}
    return [(t, *w[t]) for t in sorted(w)]


def trend4h(s1h):
    """(czasy zamkniecia swiec 4h, trend po kazdej z nich)."""
    zam = {}
    for x in s1h:
        zam[x[0] // (4 * a.H)] = x[4]
    k = sorted(zam)
    cz, tr, e20, e50 = [], [], zam[k[0]], zam[k[0]]
    for n, b in enumerate(k):
        c = zam[b]
        e20 += (c - e20) * 2 / 21
        e50 += (c - e50) * 2 / 51
        cz.append((b + 1) * 4 * a.H)
        tr.append(0 if n < 100 else 1 if c > e50 and e20 > e50 else -1 if c < e50 and e20 < e50 else 0)
    return cz, tr


def na_swiece(t, bar, tr):
    cz, v = tr
    j = np.searchsorted(np.array(cz), t + bar, side="right") - 1
    return np.where(j >= 0, np.array(v)[np.maximum(j, 0)], 0)


def koniec_strefy(z, c):
    if z["koniec"] is not None:
        return z["koniec"]
    x = c[z["znana"] + 1:] < z["lo"] if z["kier"] > 0 else c[z["znana"] + 1:] > z["hi"]  # strefy wypchniete z listy 120
    p = int(x.argmax()) if len(x) else 0
    return z["znana"] + 1 + p if len(x) and x[p] else len(c)


def ze_stopem(i, k, st, o, h, l, c, t, bar):
    P = c[i]
    R = k * (P - st)
    if R <= 0 or i + 48 >= len(c) or t[i + 48] - t[i] != 48 * bar:
        return None
    cel, koszt = P + 2 * k * R, KOSZT * P / R
    for j in range(i + 1, i + 49):
        if (l[j] <= st) if k > 0 else (h[j] >= st):
            wyj = min(o[j], st) if k > 0 else max(o[j], st)
            return k * (wyj - P) / R - koszt
        if (h[j] >= cel) if k > 0 else (l[j] <= cel):
            return 2 - koszt
    return k * (c[i + 48] - P) / R - koszt


def licz(arg):
    para, tf, s, tr_btc, tr_para = arg
    bar = BAR[tf]
    w = wzorce.wykryj(s)
    t = np.array([x[0] for x in s], dtype=np.int64)
    o, h, l, c = (np.array([x[k] for x in s]) for k in (1, 2, 3, 4))
    n = len(s)
    TB, TP = na_swiece(t, bar, tr_btc), na_swiece(t, bar, tr_para)
    pol = (t >= PODZIAL).astype(int)
    fwd, tlo = {}, {}
    for H in (6, 24):
        r = np.full(n, np.nan)
        ok = t[H:] - t[:-H] == H * bar
        r[:-H][ok] = (c[H:] / c[:-H] - 1)[ok]
        r[:100] = np.nan
        fwd[H] = r
        for p in (0, 1):
            for nt, T in (("btc", TB), ("para", TP), ("-", None)):
                for x in ((1, -1, 0) if T is not None else (9,)):
                    m = (pol == p) & ~np.isnan(r) & (True if T is None else T == x)
                    if m.any():
                        tlo[H, p, nt, x] = (float(r[m].mean()), float((r[m] > 0).mean()), float((r[m] < 0).mean()))
    ob = {i: k for i, nz, k in w["formacje"] if nz.startswith("objęcie")}
    # strefa znana przed dotknieciem i niezlamana do swiecy i wlacznie
    kosz = defaultdict(list)
    konc = [koniec_strefy(z, c) for z in w["strefy"]]
    zd = sorted(ob)
    for z, kn in zip(w["strefy"], konc):
        q = bisect.bisect_right(zd, z["znana"])
        while q < len(zd) and zd[q] < kn:
            i = zd[q]
            q += 1
            if ob[i] != z["kier"]:
                continue
            for j in range(max(i - 2, z["znana"] + 1), i + 1):
                if (l[j] <= z["hi"]) if z["kier"] > 0 else (h[j] >= z["lo"]):
                    kosz[i].append(z)
                    break
    dot = {i: k for i, nz, k in w["dotkniecia"]}
    zd_ = [(i, k, "ob") for i, k in ob.items()] + [(i, k, "dot") for i, k in dot.items()]
    wyn = []
    for i, k, rodzaj in zd_:
        st = None
        if rodzaj == "ob":
            A = w["atr"][i]
            kr = [l[i - 2:i + 1].min()] + [z["lo"] for z in kosz[i]] if k > 0 else [h[i - 2:i + 1].max()] + [z["hi"] for z in kosz[i]]
            st = min(kr) - 0.1 * A if k > 0 else max(kr) + 0.1 * A
        x = dict(para=para, i=int(i), t=int(t[i]), k=k, r=rodzaj, strefa=bool(kosz.get(i)) if rodzaj == "ob" else True,
                 tb=int(TB[i]) * k, tp=int(TP[i]) * k, pol=int(pol[i]), R=ze_stopem(i, k, st, o, h, l, c, t, bar) if st else None)
        for H in (6, 24):
            v = fwd[H][i]
            if math.isnan(v):
                continue
            x[f"r{H}"] = float(v) * k
            for nt, T in (("btc", TB), ("para", TP), ("-", None)):
                sr, g, d = tlo[H, x["pol"], nt, int(T[i]) if T is not None else 9]
                x[f"b{H}{nt}"], x[f"z{H}{nt}"] = sr * k, g if k > 0 else d
        wyn.append(x)
    return para, tf, n, wyn


def t_tyg(x, v):
    g = defaultdict(lambda: [0.0, 0])
    m = sum(v) / len(v)
    for e, y in zip(x, v):
        g[e["t"] // TYDZ][0] += y - m
    s = math.sqrt(sum(b[0] ** 2 for b in g.values())) / len(v)
    return m / s if s else 0.0, len(g)


WAR = [
    ("samo objęcie", "ob", lambda x: True, "-"),
    ("objęcie + strefa", "ob", lambda x: x["strefa"], "-"),
    ("objęcie + trend 4h BTC", "ob", lambda x: x["tb"] == 1, "btc"),
    ("OBJĘCIE + STREFA + TREND 4h BTC", "ob", lambda x: x["strefa"] and x["tb"] == 1, "btc"),
    ("objęcie + strefa + trend 4h pary", "ob", lambda x: x["strefa"] and x["tp"] == 1, "para"),
    ("objęcie + strefa, trend 4h BTC przeciwny", "ob", lambda x: x["strefa"] and x["tb"] == -1, "btc"),
    ("pierwszy powrót do strefy + trend 4h BTC, bez objęcia", "dot", lambda x: x["tb"] == 1, "btc"),
]


def raport(zdarz, swiec):
    L = ["# Objęcie w strefie, zgodnie z trendem 4h", "", "Wygenerowane przez testy/objecie_strefa_trend.py. Zasady są opisane na początku tego pliku.", ""]
    js = []
    for tf in BAR:
        for k, nk in ((1, "LONG: hossa, popyt, bullish"), (-1, "SHORT: bessa, podaż, bearish")):
            for H in (24, 6):
                L += [f"## {tf}, {nk}, wyjście po {H} świecach", "",
                      "| Wariant | n | trafność | zwykle | wynik brutto | po koszcie | przewaga | t | do 2023 | od 2023 |", "|---|---|---|---|---|---|---|---|---|---|"]
                for nz, r, f, b in WAR:
                    x = [e for e in zdarz[tf] if e["r"] == r and e["k"] == k and f"r{H}" in e and f(e)]
                    if len(x) < 5:
                        L.append(f"| {nz} | {len(x)} | za mało |")
                        continue
                    v = [e[f"r{H}"] for e in x]
                    p = [e[f"r{H}"] - e[f"b{H}{b}"] for e in x]
                    tt, tyg = t_tyg(x, p)
                    pp = [[y for e, y in zip(x, p) if e["pol"] == q] for q in (0, 1)]
                    d = dict(tf=tf, k=k, H=H, nazwa=nz, n=len(x), tygodni=tyg, traf=sum(y > 0 for y in v) / len(v), zwykle=sum(e[f"z{H}{b}"] for e in x) / len(x),
                             brutto=sum(v) / len(v), netto=sum(v) / len(v) - KOSZT, przewaga=sum(p) / len(p), t=tt, pol=[(len(q), sum(q) / len(q) if q else None) for q in pp])
                    js.append(d)
                    L.append(f"| {nz} | {d['n']} | {100 * d['traf']:.1f}% | {100 * d['zwykle']:.1f}% | {100 * d['brutto']:+.2f}% | {100 * d['netto']:+.2f}% | {100 * d['przewaga']:+.2f}% | {tt:.2f} | "
                             + " | ".join(f"{100 * m:+.2f}% ({nn})" if m is not None else "–" for nn, m in d["pol"]) + " |")
                L.append("")
            L += [f"### {tf}, {'LONG' if k > 0 else 'SHORT'}, stop i cel 2R (po kosztach)", "", "| Wariant | n | średnio R | t | do 2023 | od 2023 |", "|---|---|---|---|---|---|"]
            for nz, r, f, b in WAR:
                x = [e for e in zdarz[tf] if e["r"] == "ob" == r and e["k"] == k and e["R"] is not None and f(e)]
                if len(x) < 5:
                    continue
                v = [e["R"] for e in x]
                tt, _ = t_tyg(x, v)
                pp = [[e["R"] for e in x if e["pol"] == q] for q in (0, 1)]
                m = [sum(q) / len(q) if q else None for q in pp]
                js.append(dict(tf=tf, k=k, H="2R", nazwa=nz, n=len(x), R=sum(v) / len(v), t=tt, pol=m))
                L.append(f"| {nz} | {len(x)} | {sum(v) / len(v):+.3f} | {tt:.2f} | " + " | ".join(f"{q:+.3f}" if q is not None else "–" for q in m) + " |")
            L.append("")
    L += ["Świec: " + ", ".join(f"{k} {v}" for k, v in swiec.items())]
    return "\n".join(L) + "\n", js


def main(dane=pobierz, out=Path(__file__).parent):
    btc = trend4h(dane("BTC", "1h"))
    zad = []
    for p in PARY:
        s1 = dane(p, "1h")
        tr = trend4h(s1)
        zad += [(p, "1h", s1, btc, tr), (p, "15m", dane(p, "15m"), btc, tr)]
        print(p, len(s1), flush=True)
    zdarz, swiec = defaultdict(list), {}
    with ProcessPoolExecutor() as ex:
        for p, tf, n, w in ex.map(licz, zad):
            zdarz[tf] += w
            swiec[f"{p} {tf}"] = n
    md, js = raport(zdarz, swiec)
    (out / "wynik_objecie_strefa_trend.md").write_text(md, "utf-8")
    (out / "wynik_objecie_strefa_trend.json").write_text(json.dumps(js, ensure_ascii=False, indent=1), "utf-8")
    print(md)


if __name__ == "__main__":
    main()
