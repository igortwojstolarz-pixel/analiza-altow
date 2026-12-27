"""Formacje swiecowe, konsolidacje, falszywe wybicia oraz strefy popytu i podazy.

Swieca = (czas, open, high, low, close). Kazde zdarzenie ma numer swiecy, po ktorej
zamknieciu bylo juz znane, wiec na historii nie zaglada w przyszlosc.
kier: +1 = klasycznie odczytywane jako wzrostowe, -1 = spadkowe.
"""

OKNO_KONS, SZER_KONS = 24, 3.5   # co najmniej 24 swiece w pasie do 3,5 ATR
WYBICIE = 40                     # poziom = szczyt/dolek z ostatnich 40 swiec
IMPULS = 2.5                     # strefa powstaje po ruchu >= 2,5 ATR w 3 swiece


def wykryj(s):
    n = len(s)
    o, h, l, c = ([x[k] for x in s] for k in (1, 2, 3, 4))
    tr = [h[0] - l[0]] + [max(h[i], c[i - 1]) - min(l[i], c[i - 1]) for i in range(1, n)]
    atr, atr100, s14, s100 = [0.0] * n, [0.0] * n, 0.0, 0.0
    for i in range(n):
        s14 += tr[i] - (tr[i - 14] if i >= 14 else 0)
        s100 += tr[i] - (tr[i - 100] if i >= 100 else 0)
        atr[i], atr100[i] = s14 / min(i + 1, 14), s100 / min(i + 1, 100)

    formacje, falszywe, kons, strefy, dotk = [], [], [], [], []
    otwarta, zywe, czeka = None, [], []
    for i in range(100, n):
        A = atr[i - 1]
        if A <= 0:
            continue
        kor, zak = abs(c[i] - o[i]), h[i] - l[i]
        dol_k, gora_k = min(o[i], c[i]) - l[i], h[i] - max(o[i], c[i])
        na_dole = min(l[i - 2:i + 1]) <= min(l[i - 10:i + 1]) and c[i - 3] < c[i - 11]
        na_gorze = max(h[i - 2:i + 1]) >= max(h[i - 10:i + 1]) and c[i - 3] > c[i - 11]

        # --- formacje swiecowe, tylko po wczesniejszym ruchu w przeciwna strone
        kp, sr = c[i - 1] - o[i - 1], (o[i - 2] + c[i - 2]) / 2
        maly = abs(kp) <= 0.3 * A
        if na_dole and maly and o[i - 2] - c[i - 2] >= 0.7 * A and c[i] > o[i] and c[i] > sr:
            formacje.append((i, "gwiazda poranna", 1))
        elif na_gorze and maly and c[i - 2] - o[i - 2] >= 0.7 * A and c[i] < o[i] and c[i] < sr:
            formacje.append((i, "gwiazda wieczorna", -1))
        elif na_dole and kp < 0 and c[i] > o[i - 1] and o[i] <= c[i - 1] + 0.05 * A and kor >= 0.7 * A:
            formacje.append((i, "objęcie hossy", 1))
        elif na_gorze and kp > 0 and c[i] < o[i - 1] and o[i] >= c[i - 1] - 0.05 * A and kor >= 0.7 * A:
            formacje.append((i, "objęcie bessy", -1))
        elif zak >= 0.8 * A and na_dole and l[i] <= min(l[i - 10:i]) and dol_k >= max(2 * kor, 0.6 * zak) and gora_k <= 0.15 * zak:
            formacje.append((i, "młot", 1))
        elif zak >= 0.8 * A and na_gorze and h[i] >= max(h[i - 10:i]) and gora_k >= max(2 * kor, 0.6 * zak) and dol_k <= 0.15 * zak:
            formacje.append((i, "spadająca gwiazda", -1))

        # --- falszywe wybicie: przebicie poziomu i powrot zamkniecia w ciagu 3 swiec
        nowe = []
        for p, poz, k in czeka:
            if (c[i] < poz) if k < 0 else (c[i] > poz):
                falszywe.append((i, p, poz, k))
            elif i - p < 2:
                nowe.append((p, poz, k))
        czeka = nowe
        szczyt, dolek = max(h[i - WYBICIE:i - 4]), min(l[i - WYBICIE:i - 4])
        for warunek, wrocila, poz, k in ((h[i] >= szczyt + 0.1 * A and max(h[i - 4:i]) < szczyt, c[i] < szczyt, szczyt, -1),
                                         (l[i] <= dolek - 0.1 * A and min(l[i - 4:i]) > dolek, c[i] > dolek, dolek, 1)):
            if warunek:
                (falszywe.append((i, i, poz, k)) if wrocila else czeka.append((i, poz, k)))

        # --- konsolidacja: waski pas; nazwa zalezy od ruchu, ktory ja poprzedzil
        if otwarta:
            a, b, lo, hi, typ, k, znana, lim = otwarta
            if lo <= c[i] <= hi and max(hi, h[i]) - min(lo, l[i]) <= lim * 1.15:
                otwarta = (a, i, min(lo, l[i]), max(hi, h[i]), typ, k, znana, lim)
            else:
                kons.append((*otwarta[:7], False))
                otwarta = None
        else:
            a = i - OKNO_KONS + 1
            lo, hi, lim = min(l[a:i + 1]), max(h[a:i + 1]), SZER_KONS * atr100[a - 1]
            if hi - lo <= lim and (not kons or a > kons[-1][1]):
                ruch = c[a] - c[max(0, a - 30)]
                typ, k = ("akumulacja", 1) if ruch < -1.5 * atr100[a - 1] else ("dystrybucja", -1) if ruch > 1.5 * atr100[a - 1] else ("konsolidacja", 0)
                otwarta = (a, i, lo, hi, typ, k, i, lim)

        # --- strefy: ostatnia przeciwna swieca przed gwaltownym ruchem
        zost = []
        for z in zywe:
            k = z["kier"]
            if (c[i] < z["lo"]) if k > 0 else (c[i] > z["hi"]):
                z["koniec"] = i  # zamkniecie po drugiej stronie uniewaznia strefe
                continue
            wewn = l[i] <= z["hi"] if k > 0 else h[i] >= z["lo"]
            if wewn and not z["w"]:
                z["testy"] += 1
                if z["testy"] == 1:
                    dotk.append((i, "powrót do strefy popytu" if k > 0 else "powrót do strefy podaży", k))
            z["w"] = wewn
            zost.append(z)
        zywe = zost[-120:]
        for k in (1, -1):
            if k * (c[i] - c[i - 3]) >= IMPULS * atr[i - 3]:
                b = next((j for j in range(i - 2, i - 7, -1) if k * (c[j] - o[j]) < 0), None)
                if b is None or any(z["i"] == b and z["kier"] == k for z in zywe):
                    continue
                if k > 0:
                    lo = min(l[b], l[b + 1])
                    hi = min(max(o[b], c[b]), lo + 1.5 * A)
                else:
                    hi = max(h[b], h[b + 1])
                    lo = max(min(o[b], c[b]), hi - 1.5 * A)
                if (c[i] > hi) if k > 0 else (c[i] < lo):
                    z = dict(i=b, znana=i, lo=lo, hi=hi, kier=k, testy=0, w=False, koniec=None)
                    zywe.append(z)
                    strefy.append(z)
    if otwarta:
        kons.append((*otwarta[:7], True))
    return dict(formacje=formacje, falszywe=falszywe, konsolidacje=kons, strefy=strefy, dotkniecia=dotk, atr=atr)


def najblizsze_strefy(w, cena, ile=3):
    """Niezlamane strefy najblizej ceny: (popyt, podaz). Nakladajace sie sa laczone w jedna."""
    wyn = []
    for k in (1, -1):
        z = sorted((dict(x) for x in w["strefy"] if x["koniec"] is None and x["kier"] == k), key=lambda x: x["lo"])
        zl = []
        for x in z:
            if zl and x["lo"] <= zl[-1]["hi"]:
                p = zl[-1]
                p.update(hi=max(p["hi"], x["hi"]), i=min(p["i"], x["i"]), testy=max(p["testy"], x["testy"]))
            else:
                zl.append(x)
        wyn.append(sorted(zl, key=lambda x: abs((x["hi"] if k > 0 else x["lo"]) - cena))[:ile])
    return wyn
