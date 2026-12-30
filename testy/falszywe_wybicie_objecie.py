"""Test ukladow zaznaczonych na wykresie BTC 15m (30.12.2026).

Zasady ustalone przed pierwszym uruchomieniem. k = kierunek transakcji, wszystko liczone tez lustrzanie:
- FW: falszywe wybicie z wzorce.py (gora -> short, dol -> long);
- FW + objecie: objecie w te sama strone najwyzej 4 swiece przed lub po; wejscie po pozniejszym z nich;
- FW z konsolidacji: wybicie przyszlo najwyzej 5 swiec po koncu znanej wczesniej konsolidacji;
- objecie po mocnym ruchu: ruch przeciwny >= 5 ATR w ostatnich 24 swiecach (objecie hossy po spadku -> long);
- to samo, a ruch zaczal sie od falszywego wybicia w druga strone w tych 24 swiecach (zielone zaznaczenie);
- glowny wariant: BTC 15m, wyjscie po 24 swiecach; dodatkowo 6 swiec, 1h i 12 altow;
- stop 0,1 ATR za skrajem ruchu z ostatnich 6 swiec, cel 2R, najwyzej 48 swiec; koszt 0,10%;
- przewaga: wynik minus srednia wszystkich swiec tej pary w tej samej polowie danych (przed 2023 / od 2023); blad po tygodniach.
"""
import json
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

import objecie_strefa_trend as T
import wzorce

NAZWY = ["FW", "FW + objęcie", "FW z konsolidacji", "FW z konsolidacji + objęcie", "objęcie po ruchu ≥5 ATR", "objęcie po ruchu ≥5 ATR od FW w drugą stronę"]


def licz(arg):
    para, tf, s = arg
    bar = T.BAR[tf]
    w = wzorce.wykryj(s)
    t = np.array([x[0] for x in s], dtype=np.int64)
    o, h, l, c = (np.array([x[k] for x in s]) for k in (1, 2, 3, 4))
    n, pol = len(s), (t >= T.PODZIAL).astype(int)
    fwd, tlo = {}, {}
    for H in (6, 24):
        r = np.full(n, np.nan)
        ok = t[H:] - t[:-H] == H * bar
        r[:-H][ok] = (c[H:] / c[:-H] - 1)[ok]
        r[:100] = np.nan
        fwd[H] = r
        for p in (0, 1):
            m = (pol == p) & ~np.isnan(r)
            if m.any():
                tlo[H, p] = (float(r[m].mean()), float((r[m] > 0).mean()), float((r[m] < 0).mean()))
    ob = {i: k for i, nz, k in w["formacje"] if nz.startswith("objęcie")}
    fw = defaultdict(list)
    for i, p, poz, k in w["falszywe"]:
        fw[i, k].append(p)
    konce = {b: (znana, b) for _, b, _, _, _, _, znana, trwa in w["konsolidacje"] if not trwa}
    zb = defaultdict(set)
    for (i, k), ps in fw.items():
        kons = any(b in konce and konce[b][0] < p for p in ps for b in range(p - 5, i))
        zb["FW"].add((i, k))
        if kons:
            zb["FW z konsolidacji"].add((i, k))
        for j in range(i - 4, i + 5):
            if ob.get(j) == k:
                zb["FW + objęcie"].add((max(i, j), k))
                if kons:
                    zb["FW z konsolidacji + objęcie"].add((max(i, j), k))
    for i, k in ob.items():
        a = i - 24
        if a < 100:
            continue
        ruch = h[a:i].max() - l[i - 2:i + 1].min() if k > 0 else h[i - 2:i + 1].max() - l[a:i].min()
        if ruch >= 5 * w["atr"][i - 1]:
            zb["objęcie po ruchu ≥5 ATR"].add((i, k))
            if any((j, -k) in fw for j in range(a, i)):
                zb["objęcie po ruchu ≥5 ATR od FW w drugą stronę"].add((i, k))
    wyn = []
    for nz, z in zb.items():
        for i, k in z:
            A = w["atr"][i]
            st = l[i - 5:i + 1].min() - 0.1 * A if k > 0 else h[i - 5:i + 1].max() + 0.1 * A
            x = dict(g="BTC" if para == "BTC" else "12 altów", nz=nz, i=int(i), t=int(t[i]), k=k, pol=int(pol[i]), R=T.ze_stopem(i, k, st, o, h, l, c, t, bar))
            for H in (6, 24):
                v = fwd[H][i]
                if not np.isnan(v):
                    sr, g, d = tlo[H, x["pol"]]
                    x[f"r{H}"], x[f"b{H}"], x[f"z{H}"] = float(v) * k, sr * k, g if k > 0 else d
            wyn.append(x)
    return tf, wyn


def raport(zd):
    L = ["# Fałszywe wybicie i objęcie", "", "Zasady: początek pliku testy/falszywe_wybicie_objecie.py. FW = fałszywe wybicie.", ""]
    js = []
    for g in ("BTC", "12 altów"):
        for tf in ("15m", "1h"):
            for k, nk in ((-1, "SHORT"), (1, "LONG")):
                L += [f"## {g}, {tf}, {nk}", "", "| Układ | wyjście | n | trafność | zwykle | po koszcie | przewaga | t | do 2023 | od 2023 |", "|---|---|---|---|---|---|---|---|---|---|"]
                for nz in NAZWY:
                    e0 = [e for e in zd[tf] if e["g"] == g and e["k"] == k and e["nz"] == nz]
                    for H in (24, 6, "2R"):
                        x = [e for e in e0 if (e["R"] is not None if H == "2R" else f"r{H}" in e)]
                        if len(x) < 5:
                            L.append(f"| {nz} | {H} | {len(x)} | za mało |")
                            continue
                        v = [e["R"] if H == "2R" else e[f"r{H}"] for e in x]
                        p = v if H == "2R" else [e[f"r{H}"] - e[f"b{H}"] for e in x]
                        tt, _ = T.t_tyg(x, p)
                        pp = [[y for e, y in zip(x, p) if e["pol"] == q] for q in (0, 1)]
                        m = [sum(q) / len(q) if q else 0 for q in pp]
                        sr = sum(v) / len(v)
                        js.append(dict(g=g, tf=tf, k=k, nz=nz, H=H, n=len(x), sr=sr, przewaga=sum(p) / len(p), t=tt, pol=m))
                        if H == "2R":
                            L.append(f"| {nz} | stop / 2R | {len(x)} | {100 * sum(y > 0 for y in v) / len(v):.1f}% | – | {sr:+.3f}R | – | {tt:.2f} | {m[0]:+.3f}R ({len(pp[0])}) | {m[1]:+.3f}R ({len(pp[1])}) |")
                        else:
                            L.append(f"| {nz} | {H} | {len(x)} | {100 * sum(y > 0 for y in v) / len(v):.1f}% | {100 * sum(e[f'z{H}'] for e in x) / len(x):.1f}% | {100 * (sr - T.KOSZT):+.2f}% | {100 * sum(p) / len(p):+.2f}% | {tt:.2f} | "
                                     f"{100 * m[0]:+.2f}% ({len(pp[0])}) | {100 * m[1]:+.2f}% ({len(pp[1])}) |")
                L.append("")
    return "\n".join(L) + "\n", js


def main(dane=T.pobierz, out=Path(__file__).parent):
    zad = [(p, tf, dane(p, tf)) for p in ["BTC", *T.PARY] for tf in T.BAR]
    zd = defaultdict(list)
    with ProcessPoolExecutor() as ex:
        for tf, w in ex.map(licz, zad):
            zd[tf] += w
    md, js = raport(zd)
    (out / "wynik_falszywe_wybicie_objecie.md").write_text(md, "utf-8")
    (out / "wynik_falszywe_wybicie_objecie.json").write_text(json.dumps(js, ensure_ascii=False, indent=1), "utf-8")
    print(md)


if __name__ == "__main__":
    main()
