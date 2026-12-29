"""Analiza na zadanie: plan na alty (BingX) i nalozony wykres BTC na biezaca chwile.

Uruchamia sie dwuklikiem w "Analiza.cmd". Nie wymaga dodatkowych bibliotek.
Program tylko czyta publiczne ceny: nie loguje sie nigdzie i nie sklada zlecen.
"""
import csv
import html
import io
import json
import math
import sys
import time
import urllib.error
import urllib.request
import webbrowser
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import wzorce

TU = Path(__file__).parent
STRONA, HISTORIA, DANE = TU / "analiza.html", TU / "historia_analiz.json", TU / "dane"
M15, H, D = 900_000, 3_600_000, 86_400_000
POZA = {"BTC-USDT", "ETH-USDT", "USDC-USDT", "XAUT-USDT"}
KONTO = 100
WIDOKI = [  # swiece z gieldy, nazwa, przycisk, co ktora swieca, dlugosc, horyzont, wynik testu
    ("15m", M15, "15 min", "15 min (24 h)", 1, 96, 48,
     "W teście 2020–2026 kierunek wskazany przez większość sprawdzał się w 52,8% przypadków, ale po kosztach nie dawał zysku. "
     "Przy zgodzie co najmniej 60% było to 58%, z zyskiem ok. 0,06% na transakcję, co jeszcze nie jest potwierdzone."),
    ("1h", H, "1h", "1h (2 dni)", 1, 48, 24,
     "W teście 2020–2026 kierunek wskazany przez większość sprawdzał się w 52,5% przypadków, ale po kosztach nie dawał zysku."),
    ("1h", H, "4h", "4h (10 dni)", 4, 60, 48,
     "W teście 2020–2026 kierunek wskazany przez większość sprawdzał się w około 50% przypadków, czyli jak rzut monetą."),
]
OPIS_ALT = ("Ostatnie 24 h pary nałożone na jej własną historię z 2 lat. W teście na 232 parach z planu (2020–2026, zamknięcie po 48 h), gdy wykres "
            "mówił przeciwnie niż BTC, pójście za wykresem traciło średnio 0,12R na transakcję, a pójście za BTC zyskiwało 0,06R.")
DNI = ["pon.", "wt.", "śr.", "czw.", "pt.", "sob.", "niedz."]


# ---------- dane ----------

def pobierz(url):
    for proba in range(4):
        try:
            z = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(z, timeout=20) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError) as e:
            if getattr(e, "code", 0) in (400, 403, 404, 451):
                raise  # zly symbol albo blokada kraju: ponawianie nic nie da
            if proba == 3:
                raise
            time.sleep(1.5)


def bingx(sciezka):
    for _ in range(4):
        d = pobierz("https://open-api.bingx.com" + sciezka)
        if d.get("code") == 0 and d.get("data"):
            return d["data"]
        time.sleep(1.5)
    raise RuntimeError(f"BingX nie zwrócił danych: {d.get('msg') or sciezka}")


def swiece(symbol, interwal, ile):
    """Lista (czas, open, high, low, close), od najstarszej."""
    k = bingx(f"/openApi/swap/v3/quote/klines?symbol={symbol}&interval={interwal}&limit={ile}")
    return sorted((int(x["time"]), *(float(x[p]) for p in ("open", "high", "low", "close"))) for x in k)


def binance(sciezka):
    """Rynek spot Binance; w krajach z blokada ten sam wykres oddaje publiczny serwer danych."""
    try:
        return pobierz("https://api.binance.com" + sciezka)
    except urllib.error.HTTPError as e:
        if e.code not in (403, 451):
            raise
        return pobierz("https://data-api.binance.vision" + sciezka)


def archiwum(symbol, interwal, od, do, rynek="futures/um"):
    """Miesieczne archiwa Binance: wiersze [t, o, h, l, c, v] za pelne miesiace; brakujace sa pomijane."""
    def miesiac(rm):
        n = f"{symbol}-{interwal}-{rm[0]}-{rm[1]:02d}"
        for proba in range(4):
            try:
                z = urllib.request.Request(f"https://data.binance.vision/data/{rynek}/monthly/klines/{symbol}/{interwal}/{n}.zip", headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(z, timeout=30) as r:
                    t = zipfile.ZipFile(io.BytesIO(r.read())).read(n + ".csv").decode()
                break
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return []
                raise
            except (urllib.error.URLError, TimeoutError):
                if proba == 3:
                    raise
                time.sleep(1.5)
        w = [x[:6] for x in csv.reader(t.splitlines()) if x and x[0].isdigit()]
        return [[int(x[0]) // (1000 if len(x[0]) > 13 else 1), *x[1:]] for x in w]  # nowsze pliki maja mikrosekundy

    a, b = (datetime.fromtimestamp(x / 1000, timezone.utc) for x in (od, do))
    mies = [divmod(m, 12) for m in range(a.year * 12 + a.month - 1, b.year * 12 + b.month - 1)]
    with ThreadPoolExecutor(8) as ex:
        return [x for c in ex.map(miesiac, [(r, m + 1) for r, m in mies]) for x in c if x[0] >= od]


def historia_btc(interwal, bar):
    """Zamkniecia BTC od 2017 (Binance); z dysku, dociagane sa tylko nowe swiece."""
    DANE.mkdir(exist_ok=True)
    plik, w = DANE / f"BTCUSDT_{interwal}.csv", []
    if plik.exists():
        with plik.open(newline="") as f:
            r = csv.reader(f)
            next(r)  # naglowek: t, o, h, l, c, v
            w = [(int(x[0]), float(x[4])) for x in r]
    else:
        print(f"Pierwsze pobranie historii {interwal}, to potrwa parę minut...")
    nowe = [] if w else archiwum("BTCUSDT", interwal, 1_502_928_000_000, int(time.time() * 1000), "spot")
    od = w[-1][0] + bar if w else nowe[-1][0] + bar if nowe else 1_502_928_000_000
    while od + bar <= time.time() * 1000:
        k = binance(f"/api/v3/klines?symbol=BTCUSDT&interval={interwal}&startTime={od}&limit=1000")
        k = [x for x in k if x[0] + bar <= time.time() * 1000]  # bez swiecy, ktora jeszcze trwa
        if not k:
            break
        nowe += [x[:6] for x in k]
        od = k[-1][0] + bar
    if nowe:
        with plik.open("a", newline="") as f:
            csv.writer(f).writerows(nowe if w else [list("tohlcv"), *nowe])
    w += [(x[0], float(x[4])) for x in nowe]
    return [x[0] for x in w], [math.log(x[1]) for x in w]


def historia_alta(para):
    """Zamkniecia 15 min pary z ostatnich 2 lat: kontrakty Binance (dluzsza historia), a gdy jej tam nie ma, BingX."""
    DANE.mkdir(exist_ok=True)
    plik, w, teraz = DANE / f"alt_{para}_15m.csv", [], time.time() * 1000
    if plik.exists():
        with plik.open(newline="") as f:
            w = sorted({int(x[0]): float(x[1]) for x in csv.reader(f) if len(x) == 2}.items())
    ile, od = len(w), w[-1][0] + M15 if w else int(teraz - 730 * D)
    try:
        while od + M15 <= teraz:
            k = pobierz(f"https://fapi.binance.com/fapi/v1/klines?symbol={para.replace('-', '')}&interval=15m&startTime={od}&limit=1000")
            k = [(x[0], float(x[4])) for x in k if x[0] + M15 <= teraz]
            if not k:
                break
            w += k
            od = k[-1][0] + M15
    except urllib.error.HTTPError as e:
        if not w and e.code != 400:  # blokada kraju: historia z archiwum, a 400 znaczy, ze Binance nie ma tej pary
            w = [(x[0], float(x[4])) for x in archiwum(para.replace("-", ""), "15m", od, int(teraz))]
        od = w[-1][0] + M15 if w else int(teraz - 90 * D)  # BingX oddaje tylko ostatnie miesiace
        while od + M15 <= teraz:
            do = od + 1000 * M15
            for _ in range(4):
                d = pobierz(f"https://open-api.bingx.com/openApi/swap/v3/quote/klines?symbol={para}&interval=15m&limit=1000&startTime={od}&endTime={do - 1}")
                if d.get("code") == 0:
                    break
                time.sleep(1.5)
            else:
                raise RuntimeError(f"BingX nie zwrócił danych: {d.get('msg')}")
            w += sorted((int(x["time"]), float(x["close"])) for x in d.get("data") or [] if od <= int(x["time"]) < do and int(x["time"]) + M15 <= teraz)
            od = do
    if len(w) > ile:
        with plik.open("a", newline="") as f:
            csv.writer(f).writerows(w[ile:])
    w = [x for x in w if x[0] >= teraz - 730 * D]
    return [x[0] for x in w], [math.log(x[1]) for x in w]


# ---------- plan na alty ----------

def zakresy(s):
    return [max(b[2], a[4]) - min(b[3], a[4]) for a, b in zip(s, s[1:])]


def rangi(x):
    """Percentyl; rowne wartosci dostaja srednie miejsce."""
    return [(sum(b < a for b in x) + (sum(b == a for b in x) + 1) / 2) / len(x) for a in x]


def podziel(s, teraz):
    """Zamkniete dni i dzisiejsza, trwajaca swieca."""
    dzis = teraz // D * D
    return [x for x in s if x[0] < dzis], [x for x in s if x[0] == dzis]


def ranking(pary, btc, kier, teraz):
    """pary: {symbol: (swiece D1, cena)}. Zwraca [(suma, symbol)] od najlepszej."""
    zb, cb = podziel(btc[0], teraz)[0], btc[1]
    miary = {}
    for s, (sw, P) in pary.items():
        z, dz = podziel(sw, teraz)
        if len(z) < 61:
            continue
        hh, ll = max(x[2] for x in z[-20:] + dz), min(x[3] for x in z[-20:] + dz)
        atr = sum(zakresy(z[-15:])) / 14
        ema = z[0][4]
        for x in z[1:]:
            ema += (x[4] - ema) * 2 / 21
        if hh <= ll or atr <= 0:
            continue
        miary[s] = [kier * m for m in ((P - ll) / (hh - ll), (P - (P * 2 / 21 + ema * 19 / 21)) / atr,
                                       P / z[-30][4] - cb / zb[-30][4])]
    r = [rangi(k) for k in zip(*miary.values())]
    return sorted(((sum(x), s) for x, s in zip(zip(*r), miary)), key=lambda a: -a[0])


def mnoznik(btc, teraz):
    z = podziel(btc, teraz)[0]
    tr = zakresy(z)
    atrp = [sum(tr[i - 14:i]) / 14 / z[i][4] for i in range(14, len(tr) + 1)][-120:]
    return min(2, max(0.5, sum(atrp) / len(atrp) / atrp[-1]))


def stop(h1, P, kier):
    """Cena stopu wedlug planu; h1 to tylko zamkniete swiece."""
    atr = sum(zakresy(h1[-15:])) / 14
    x = [s[3] if kier > 0 else -s[2] for s in h1]
    odl = 2.5 * atr
    for k in range(len(x) - 5, max(3, len(x) - 121), -1):
        if x[k] < kier * P and x[k] < min(x[k - 4:k]) and x[k] < min(x[k + 1:k + 5]):
            odl = min(2.5 * atr, max(atr, kier * P - x[k] + 0.5 * atr))
            break
    return P - kier * odl


def kierunek(n, btc):
    """Kierunek pary: wiekszosc podobnych wykresow; przy remisie (45-55%) albo mniej niz 20 podobnych decyduje BTC.

    Decyzja uzytkownika z 27.12.2026. Zwraca (kierunek, czy z wykresu, w gore, w dol).
    """
    g = sum(p["potem"][-1] > 0 for p in n["pod"]) if n else 0
    ile = len(n["pod"]) if n else 0
    if ile < 20 or 0.45 <= g / ile <= 0.55:
        return btc, False, g, ile - g
    return (1 if g * 2 > ile else -1), True, g, ile - g


def plan(teraz, zapis=True, zawsze=False, te_same=False, hist=None):
    # hist: wczesniejsze analizy; bez niej licza sie te uruchomione przyciskiem
    # gramy caly tydzien, takze w weekend (decyzja uzytkownika z 27.12.2026)
    bilety = {x["symbol"]: x for x in bingx("/openApi/swap/v2/quote/ticker")}
    btc, cena = swiece("BTC-USDT", "1d", 200), float(bilety["BTC-USDT"]["lastPrice"])
    dzien = (teraz // D + 3) % 7
    pon = (teraz // D - dzien) * D
    otw = next(x[1] for x in btc if x[0] == pon)
    dyst = cena / otw - 1
    kier = 1 if dyst > 0 else -1
    w = dict(cena=cena, otwarcie=otw, dyst=dyst, kier=kier, w=mnoznik(btc, teraz), pary=[], top=[], wykluczone=[])
    if abs(dyst) < 0.01 and not zawsze:
        return w | dict(stan="niezdecydowana")
    pula = [s for s, x in bilety.items() if s.endswith("-USDT") and not s.startswith("NC") and s not in POZA and not set(s) & set("<>&\"'")
            and float(x["quoteVolume"]) >= 5e6]
    print(f"Sprawdzam {len(pula)} par na BingX...")
    with ThreadPoolExecutor(3) as ex:
        dni = dict(zip(pula, ex.map(lambda s: swiece(s, "1d", 200), pula)))
    rank = ranking({s: (dni[s], float(bilety[s]["lastPrice"])) for s in pula}, (btc, cena), kier, teraz)
    # ponowne klikniecie w ciagu godziny to ta sama analiza, wiec nie wyklucza wlasnych par
    if hist is None:
        hist = json.loads(HISTORIA.read_text("utf-8")) if HISTORIA.exists() else []
    wczesniejsze = [a for a in hist if teraz - a["czas"] >= H]
    wykl = {p["para"] for p in wczesniejsze[-1]["pary"]} if wczesniejsze else set()
    if te_same and hist:  # przeliczenie par z ostatniej analizy
        wykl, ost = set(), [p["para"] for p in hist[-1]["pary"]]
        rank = sorted((x for x in rank if x[1] in ost), key=lambda x: ost.index(x[1])) + [x for x in rank if x[1] not in ost]
    rank = [(r, s) for r, s in rank if s not in wykl]
    w |= dict(stan="setup", top=rank[:5], wykluczone=sorted(wykl), ile=len(pula), wykresy={}, bledy=[])
    print("Szukam podobnych wykresów 3 par...")
    with ThreadPoolExecutor(3) as ex:
        ceny = {s: ex.submit(historia_alta, s) for _, s in rank[:3]}
    for _, s in rank[:3]:
        try:
            n = nakladka(*ceny[s].result(), 1, 96, 48, bar=M15) | dict(nazwa="15 min")
        except Exception as e:
            n = None
            w["bledy"].append(e)
        w["wykresy"][s] = n
        k, z_wykresu, gora, dol = kierunek(n, kier)
        h1 = [x for x in swiece(s, "1h", 200) if x[0] + H <= teraz]
        P = float(bilety[s]["lastPrice"])
        st = stop(h1, P, k)
        st_btc = stop(h1, P, kier)
        proc = abs(P - st) / P
        wart = 0.02 * w["w"] / 3 * KONTO / proc
        w["pary"].append(dict(para=s, kier=k, kier_btc=kier, z_wykresu=z_wykresu, gora=gora, dol=dol, wejscie=P, stop=st, stop_btc=st_btc, proc=proc, wartosc=wart, ilosc=wart / P, zmiana=float(bilety[s]["priceChangePercent"].rstrip("%")) / 100,
                              do=teraz + 48 * H, atr=sum(zakresy(h1[-15:])) / 14))
    if zapis:
        HISTORIA.write_text(json.dumps(wczesniejsze + [dict(czas=teraz, btc=cena, mnoznik=w["w"], pary=w["pary"])], indent=1), "utf-8")
    return w


# ---------- trend BTC na 5 interwalach ----------

TRENDY = [("15m", "15 min"), ("1h", "1h"), ("4h", "4h"), ("1d", "1 dzień"), ("1w", "1 tydzień")]


def trend(c):
    """Trend z cen zamkniecia (ostatnia = biezaca cena): (1 bullish / -1 bearish / 0 mieszany, cena wzgledem EMA 50, EMA 20 wzgledem EMA 50).

    To samo liczy w przegladarce JS_TREND; zmiany trzeba robic w obu miejscach.
    """
    if len(c) < 100:
        raise RuntimeError("Za mało świec do policzenia trendu.")
    e20 = e50 = c[0]
    for x in c[1:]:
        e20 += (x - e20) * 2 / 21
        e50 += (x - e50) * 2 / 51
    a, b = c[-1] / e50 - 1, e20 / e50 - 1
    return (1 if a > 0 and b > 0 else -1 if a < 0 and b < 0 else 0), a, b


def sekcja_trend(teraz):
    """Tabela trendu BTC; zwraca (html, lista bledow). Otwarta strona sama odswieza ja co minute."""
    wiersze, bledy = "", []
    for interwal, nazwa in TRENDY:
        try:
            k, a, b = trend([float(x[4]) for x in binance(f"/api/v3/klines?symbol=BTCUSDT&interval={interwal}&limit=1000")])
            kom = (f'<td class="{["tr-m", "tr-g", "tr-d"][k]}">{["● Mieszany", "▲ Bullish", "▼ Bearish"][k]}</td>'
                   f'<td>{"+" if a > 0 else ""}{liczba(100 * a, 1)}%</td><td>{"nad" if b > 0 else "pod"}</td>')
        except Exception as e:
            bledy.append(e)
            kom = '<td class="tr-m">brak danych</td><td>–</td><td>–</td>'
        wiersze += f'<tr data-i="{interwal}"><td>{nazwa}</td>{kom}</tr>'
    return (f'<section id="trend"><h2>Trend BTC</h2><div class="przewin"><table><thead><tr><th>Interwał</th><th>Trend</th><th>Od EMA 50</th><th>EMA 20</th></tr></thead>'
            f'<tbody>{wiersze}</tbody></table></div><p class="maly" id="trend-czas">Stan na {czas(teraz)}.</p>'
            '<p class="maly">„Od EMA 50” to odległość ceny od tej średniej. Bullish: cena i EMA 20 są nad EMA 50. Bearish: obie są pod nią. Mieszany: jedna nad, druga pod. Liczy się też trwająca świeca, więc wynik może się zmienić do jej zamknięcia. '
            'To opis trendu, nie sygnał, i nie zmienia planu na alty: plan patrzy na cenę względem otwarcia tygodnia.</p></section>'), bledy


# ---------- nalozony wykres ----------

def nakladka(t, lc, krok, okno, horyzont, prog=0.8, bar=H):
    """Ostatnie `okno` punktow co `krok` swiec i wszystkie podobne fragmenty historii."""
    dl = (okno - 1) * krok
    n = len(lc)
    teraz = lc[n - 1 - dl::krok]
    sr = sum(teraz) / okno
    x = [a - sr for a in teraz]
    nx = math.sqrt(math.sumprod(x, x))
    kand = []
    for k in range(n - 1 - 2 * dl - horyzont):  # dalszy ciag konczy sie przed poczatkiem obecnego wykresu
        if t[k + dl] - t[k] != dl * bar:
            continue  # przerwa w pracy gieldy
        y = lc[k:k + dl + 1:krok]
        kow = math.sumprod(x, y)
        if kow <= 0:
            continue
        s = math.fsum(y) / okno
        ny = math.sqrt(max(math.sumprod(y, y) - okno * s * s, 0))
        if ny > 0 and kow >= prog * nx * ny:
            kand.append((kow / nx / ny, k))
    kand.sort(key=lambda a: -a[0])
    wyb, od = [], dl + krok
    zajete = bytearray(n + 2 * od)
    for kor, k in kand:  # z grupy prawie tych samych fragmentow zostaje najlepszy
        if not zajete[k + od]:
            wyb.append((kor, k))
            zajete[k + 1:k + 2 * od] = b"\1" * (2 * od - 1)
    pod = []
    for kor, k in wyb:
        y = lc[k:k + dl + 1:krok]
        s = sum(y) / okno
        skala = nx / math.sqrt(sum((a - s) ** 2 for a in y))
        e = k + dl
        pod.append(dict(kor=kor, t=t[e] + bar, przed=[100 * math.expm1((a - y[-1]) * skala) for a in y],
                        potem=[100 * math.expm1(lc[e + i] - lc[e]) for i in range(horyzont + 1)]))
    return dict(krok=krok, okno=okno, h=horyzont, bh=bar / H, t=t[-1] + bar, cena=math.exp(lc[-1]),
                teraz=[100 * math.expm1(a - teraz[-1]) for a in teraz], pod=pod)


# ---------- strona ----------

def czas(ms, dzien=True):
    d = datetime.fromtimestamp(ms / 1000)
    return (DNI[d.weekday()] + " " if dzien else "") + d.strftime("%d.%m.%Y, %H:%M")


def liczba(x, miejsc=None):
    if miejsc is None:
        miejsc = 0 if abs(x) >= 10000 else 2 if abs(x) >= 100 else min(10, max(2, 4 - math.floor(math.log10(abs(x))))) if x else 0
    return f"{x:,.{miejsc}f}".replace(",", " ").replace(".", ",").replace("-", "−")


def miejsca(cena):
    """Ile miejsc po przecinku pokazywac dla cen tej wielkosci."""
    return max(0, min(10, 4 - math.floor(math.log10(cena))))


def proc(x, znak=False):
    return ("+" if znak and x > 0 else "") + liczba(100 * x, 1) + "%"


def rysuj(n, nr):
    W, Hs, L, R, G, B = 960, 430, 52, 12, 14, 34
    lewo = -(n["okno"] - 1) * n["krok"]
    rys = n["pod"][:40]
    war = n["teraz"] + [v for p in rys for v in p["przed"] + p["potem"]]
    lo, hi = min(war), max(war)
    lo, hi = lo - 0.04 * (hi - lo), hi + 0.04 * (hi - lo)
    X = lambda g: L + (g - lewo) / (n["h"] - lewo) * (W - L - R)
    Y = lambda v: G + (hi - v) / (hi - lo) * (Hs - G - B)
    linia = lambda pk, kl: f'<polyline class="{kl}" points="{" ".join(f"{X(a):.1f},{Y(b):.1f}" for a, b in pk)}"/>'
    osx = [lewo + i * n["krok"] for i in range(n["okno"])]
    o = []
    skok = next(s for s in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 5000) if (hi - lo) / s <= 8)
    for i in range(math.ceil(lo / skok), math.floor(hi / skok) + 1):
        v = i * skok
        o.append(f'<line class="siatka" x1="{L}" x2="{W - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}"/>'
                 f'<text x="{L - 8}" y="{Y(v) + 4:.1f}" text-anchor="end">{"+" if v > 0 else ""}{str(v).replace("-", "−")}%</text>')
    bh = n["bh"]  # ile godzin trwa jedna swieca
    dzg = 48 if -lewo * bh > 100 else 12 if -lewo * bh > 30 else 6
    dz = round(dzg / bh)
    for g in range(-(-lewo // dz) * dz, n["h"] + 1, dz):
        op = "teraz" if g == 0 else ("+" if g > 0 else "−") + (f"{abs(g * bh):.0f} h" if dzg < 24 else f"{abs(g * bh) / 24:.0f} dni")
        o.append(f'<text x="{X(g):.1f}" y="{Hs - 10}" text-anchor="{"end" if g == n["h"] else "middle"}">{op}</text>')
    o += [linia(zip(osx, p["przed"]), "dawne") for p in rys]
    o += [linia(enumerate(p["potem"]), "malo" if len(n["pod"]) < 20 else "gora" if p["potem"][-1] > 0 else "dol") for p in rys]
    o.append(f'<line class="teraz" x1="{X(0):.1f}" x2="{X(0):.1f}" y1="{G}" y2="{Hs - B}"/>')
    o.append(linia(zip(osx, n["teraz"]), "obecny"))
    o.append(f'<line class="kursor" y1="{G}" y2="{Hs - B}" visibility="hidden"/>')
    potem = []
    for i in range(n["h"] + 1):
        w = sorted(p["potem"][i] for p in n["pod"])
        potem.append([sum(v > 0 for v in w), len(w), round((w[(len(w) - 1) // 2] + w[len(w) // 2]) / 2, 2)] if w else [0, 0, 0])
    dane = dict(lewo=lewo, bh=bh, h=n["h"], krok=n["krok"], L=L, R=R, W=W, teraz=[round(v, 2) for v in n["teraz"]], potem=potem)
    return (f'<div class="wykres" data-w="{html.escape(json.dumps(dane))}"><svg viewBox="0 0 {W} {Hs}" role="img" '
            f'aria-label="Obecny wykres i podobne wykresy z przeszłości">{"".join(o)}</svg><div class="dymek" hidden></div></div>')


def sekcja_wykres(n, nr, opis_testu, dalej="", kto="BTC", x=None):
    ile = len(n["pod"])
    g = sum(p["potem"][-1] > 0 for p in n["pod"])
    dalszy = ('<span><i class="k-gora"></i>Potem w górę</span><span><i class="k-dol"></i>Potem w dół</span>' if ile >= 20
              else '<span><i class="k-malo"></i>Dalszy ciąg, za mało do wniosków</span>' if ile else "")
    zgoda = ""
    if x:
        strona, btc = ("long" if k > 0 else "short" for k in (x["kier"], x["kier_btc"]))
        if x["z_wykresu"]:
            zgoda = f"bo po podobnych wykresach cena częściej {'rosła' if x['kier'] > 0 else 'spadała'} ({max(g, ile - g)} z {ile})."
            zgoda += " Tygodniówka BTC wskazuje to samo." if strona == btc else f" <b>Tygodniówka BTC wskazuje przeciwnie: {btc}.</b>"
        else:
            zgoda = (f"bo tak wskazuje tygodniówka BTC. Podobnych wykresów jest za mało ({ile}), żeby zdecydowały." if ile < 20
                     else f"bo tak wskazuje tygodniówka BTC. Podobne wykresy dają remis ({g} do {ile - g}).")
        zgoda = f'<p class="uwaga"><b>Kierunek: {strona}</b>, {zgoda}</p>'
    if ile < 20:
        tyt = f"Za mało podobnych wykresów ({ile}), żeby cokolwiek powiedzieć"
    else:
        tyt = f"Po {ile} podobnych wykresach cena {g} razy rosła, {ile - g} razy spadała"
    wiersze = "".join(f'<tr><td>{czas(p["t"], False)}</td><td>{proc(p["kor"])}</td><td>{proc(p["potem"][-1] / 100, True)}</td></tr>' for p in n["pod"][:5])
    tab = (f'<details><summary>5 najbardziej podobnych</summary><div class="przewin"><table><tr><th>Koniec wykresu</th><th>Podobieństwo</th>'
           f'<th>Ruch po {n["h"] * n["bh"]:.0f} h</th></tr>{wiersze}</table></div></details>') if ile else ""
    dopisek = " Narysowane jest 40 najbardziej podobnych." if ile > 40 else ""
    return (f'<div class="panel" data-n="{kto}, świece {n["nazwa"]}"{" hidden" if nr else ""}><h3>{tyt}</h3>'
            f'<p class="maly">Cena {liczba(n["cena"], miejsca(n["cena"]))} USDT, stan na {czas(n["t"])}. Świece {n["nazwa"]}, horyzont {n["h"] * n["bh"]:.0f} h, podobieństwo co najmniej 80%.{dopisek}</p>'
            f'{rysuj(n, nr)}<div class="legenda"><span><i class="k-obecny"></i>Obecny wykres</span><span><i class="k-dawne"></i>Podobne z przeszłości</span>'
            f'{dalszy}</div>{zgoda}'
            f'<p class="uwaga"><b>Podgląd, nie sygnał.</b> {opis_testu}</p>{tab}{dalej}</div>')


def swiece_btc(interwal, bar):
    """Ostatnie zamkniete swiece BTC; dluzsza historia jest potrzebna do odnalezienia stref."""
    k = binance(f"/api/v3/klines?symbol=BTCUSDT&interval={interwal}&limit=1000")
    return [(x[0], *map(float, x[1:5])) for x in k if x[0] + bar <= time.time() * 1000]


def rysuj_swiece(sw, w, ile, stop_=None):
    W, Hs, L, R, G, B = 960, 470, 58, 168, 22, 30
    n, od = len(sw), len(sw) - ile
    wid = sw[od:]
    cena, atr = sw[-1][4], w["atr"][-1]
    m = miejsca(cena)
    lo, hi = min(x[3] for x in wid), max(x[2] for x in wid)
    widac = stop_ and lo - (hi - lo) < stop_ < hi + (hi - lo)
    if widac:
        lo, hi = min(lo, stop_), max(hi, stop_)
    popyt, podaz = wzorce.najblizsze_strefy(w, cena)
    # najblizsza strefa z kazdej strony miesci sie na wykresie, o ile nie splaszczy swiec
    for st in (popyt[:1], podaz[:1]):
        for x in st:
            if x["lo"] > hi - 8 * atr and x["hi"] < lo + 8 * atr or lo - 5 * atr < x["lo"] and x["hi"] < hi + 5 * atr:
                lo, hi = min(lo, x["lo"]), max(hi, x["hi"])
    zap = 0.09 * (hi - lo)
    lo, hi = lo - zap, hi + zap
    X = lambda i: L + (i - od + 0.5) / ile * (W - L - R)
    Y = lambda v: G + (hi - v) / (hi - lo) * (Hs - G - B)
    pol = (W - L - R) / ile / 2
    o, opisy = [], []
    skok = 10 ** math.floor(math.log10((hi - lo) / 3))
    skok = next(skok * m for m in (1, 2, 5, 10) if (hi - lo) / (skok * m) <= 6)
    for i in range(math.ceil(lo / skok), math.floor(hi / skok) + 1):
        y = Y(i * skok)
        o.append(f'<line class="siatka" x1="{L}" x2="{W - R}" y1="{y:.1f}" y2="{y:.1f}"/><text x="{L - 8}" y="{y + 4:.1f}" text-anchor="end">{liczba(i * skok, max(0, -math.floor(math.log10(skok) + 1e-9)))}</text>')
    for i in range(od, n, max(1, ile // 6)):
        o.append(f'<text x="{X(i):.1f}" y="{Hs - 8}" text-anchor="middle">{datetime.fromtimestamp(sw[i][0] / 1000).strftime("%d.%m %H:%M")}</text>')
    for kl, nazwa, st in (("popyt", "Popyt", popyt), ("podaz", "Podaż", podaz)):
        for x in st:
            if x["hi"] > lo and x["lo"] < hi:
                x0, y1, y2 = X(max(od, x["i"])) - pol, Y(min(hi, x["hi"])), Y(max(lo, x["lo"]))
                o.append(f'<rect class="{kl}" x="{x0:.1f}" y="{y1:.1f}" width="{W - R - x0:.1f}" height="{max(2, y2 - y1):.1f}"/>')
                opisy.append([(y1 + y2) / 2, f'{nazwa} {liczba(x["lo"], m)}–{liczba(x["hi"], m)}'])
    opisy.append([Y(cena), f"Cena {liczba(cena, m)}"])
    if widac:
        opisy.append([Y(stop_), f"Stop {liczba(stop_, m)}"])
        o.append(f'<line class="stop" x1="{L}" x2="{W - R}" y1="{Y(stop_):.1f}" y2="{Y(stop_):.1f}"/>')
    zajete = []

    def napis(x, y, t, dy):
        """Podpis przy swiecy, przesuwany w pionie, dopoki zaslania inny podpis."""
        sz = 6.6 * len(t) / 2 + 3
        x = min(max(x, L + sz), W - R - sz)
        while any(abs(x - a) < sz + b and abs(y - c) < 14 for a, c, b in zajete):
            y += dy
        zajete.append((x, y, sz))
        o.append(f'<text class="opis" x="{x:.1f}" y="{y:.1f}" text-anchor="middle">{t}</text>')

    for x in w["konsolidacje"]:
        a, b, l_, h_, typ = x[:5]
        if b >= od:
            a, l_, h_ = max(a, od), max(l_, lo), min(h_, hi)
            o.append(f'<rect class="kons" x="{X(a) - pol:.1f}" y="{Y(h_):.1f}" width="{X(b) - X(a) + 2 * pol:.1f}" height="{Y(l_) - Y(h_):.1f}"/>')
            napis((X(a) + X(b)) / 2, Y(h_) - 6, typ, -14)
    for i in range(od, n):
        _, op, h_, l_, c = sw[i]
        kl = "sw-g" if c >= op else "sw-d"
        o.append(f'<line class="{kl}" x1="{X(i):.1f}" x2="{X(i):.1f}" y1="{Y(h_):.1f}" y2="{Y(l_):.1f}"/>'
                 f'<rect class="{kl}" x="{X(i) - pol * .7:.1f}" y="{Y(max(op, c)):.1f}" width="{pol * 1.4:.1f}" height="{max(1, abs(Y(op) - Y(c))):.1f}"/>')
    zn = [(i, i, t, k, None) for i, t, k in w["formacje"]] + [(i, p, "fałszywe wybicie", k, poz) for i, p, poz, k in w["falszywe"]]
    for i, p, t, k, poz in sorted(zn, key=lambda x: x[0]):
        if p < od:
            continue
        if poz is not None:
            o.append(f'<line class="poziom" x1="{X(max(od, p - 12)):.1f}" x2="{X(i) + 2 * pol:.1f}" y1="{Y(poz):.1f}" y2="{Y(poz):.1f}"/>')
        y = Y(min(x[3] for x in sw[p:i + 1])) + 5 if k > 0 else Y(max(x[2] for x in sw[p:i + 1])) - 5
        o.append(f'<path class="zn-{"g" if k > 0 else "d"}" d="M{X(p):.1f} {y:.1f}l-5 {8 * k}h10z"/>')
        napis(X(p), y + (21 if k > 0 else -12), t, 14 * k)
    opisy.sort()
    for a, b in zip(opisy, opisy[1:]):
        b[0] = max(b[0], a[0] + 15)
    o += [f'<text class="{"opis" if t.startswith(("Cena", "Stop")) else ""}" x="{W - R + 8}" y="{y + 4:.1f}">{t}</text>' for y, t in opisy]
    o.append(f'<line class="kursor" x1="{L}" x2="{W - R}" y1="{Y(cena):.1f}" y2="{Y(cena):.1f}"/>')
    return f'<svg viewBox="0 0 {W} {Hs}" role="img" aria-label="Świece z formacjami i strefami">{"".join(o)}</svg>', popyt, podaz


def sekcja_swiece(sw, bar, tf, nazwa, ile, gdzie="BTC", stop_=None):
    w = wzorce.wykryj(sw)
    svg, popyt, podaz = rysuj_swiece(sw, w, ile, stop_)
    m = miejsca(sw[-1][4])
    od, testy = len(sw) - ile, {}
    if (TU / "wyniki_wzorce.csv").exists():
        with (TU / "wyniki_wzorce.csv").open(newline="", encoding="utf-8") as f:
            testy = {x["nazwa"]: x for x in csv.DictReader(f) if x["tf"] == tf and x["horyzont"] == "24"}

    def test(n):
        x = testy.get(n)
        return f'{100 * float(x["trafnosc"]):.0f}% (zwykle {100 * float(x["zwykle"]):.0f}%)' if x else "–"

    kiedy = lambda i: datetime.fromtimestamp((sw[i][0] + bar) / 1000).strftime("%d.%m, %H:%M")
    zd = [(i, t, "wzrost" if k > 0 else "spadek", liczba(sw[i][4], m), t) for i, t, k in w["formacje"]]
    zd += [(i, "fałszywe wybicie " + ("dołem" if k > 0 else "górą"), "wzrost" if k > 0 else "spadek", liczba(poz, m),
            "fałszywe wybicie w dół" if k > 0 else "fałszywe wybicie w górę") for i, _, poz, k in w["falszywe"]]
    zd += [(x[6], x[4] + (" (trwa)" if x[7] else ""), {1: "wzrost", -1: "spadek", 0: "bez kierunku"}[x[5]], f"{liczba(x[2], m)}–{liczba(x[3], m)}", x[4])
           for x in w["konsolidacje"] if x[1] >= od]
    zd = sorted((x for x in zd if x[0] >= od or "(trwa)" in x[1]), key=lambda x: -x[0])
    wier = "".join(f"<tr><td>{kiedy(i)}</td><td>{t}</td><td>{k}</td><td>{p}</td><td>{test(kl)}</td></tr>" for i, t, k, p, kl in zd)
    tab = (f'<div class="przewin"><table><tr><th>Kiedy</th><th>Co widać</th><th>Klasyczny odczyt</th><th>Poziom</th><th>Sprawdzało się</th></tr>{wier}</table></div>'
           if zd else "<p>Na tym odcinku nie ma żadnej formacji ani konsolidacji.</p>")
    wst = "".join(f'<tr><td>{n}</td><td>{liczba(x["lo"], m)}–{liczba(x["hi"], m)}</td><td>{kiedy(x["i"])}</td><td>{x["testy"]}</td></tr>'
                  for n, st in (("podaż", podaz[::-1]), ("popyt", popyt)) for x in st)
    tabs = (f'<details><summary>Najbliższe strefy popytu i podaży</summary><div class="przewin"><table><tr><th>Strefa</th><th>Ceny</th><th>Powstała</th><th>Powroty ceny</th></tr>{wst}</table></div></details>'
            if wst else "")
    return (f'<h3 class="odstep">Formacje i strefy, świece {nazwa}</h3><div class="wykres-sw">{svg}</div>'
            f'<div class="legenda"><span><i class="k-gora"></i>Świeca wzrostowa</span><span><i class="k-dol"></i>Świeca spadkowa</span>'
            f'<span><i class="k-popyt"></i>Strefa popytu</span><span><i class="k-podaz"></i>Strefa podaży</span><span><i class="k-kons"></i>Konsolidacja</span></div>'
            f'{tab}<p class="uwaga"><b>Podgląd, nie sygnał.</b> „Sprawdzało się” to odsetek trafień kierunku po 24 świecach na historii {gdzie} od 2018 roku. '
            f'Różnice wobec zwykłego odsetka są małe i w większości nie pokrywają kosztów.</p>{tabs}')


def sekcja_plan(p):
    stan = (f'<div class="kafle"><div><span>BTC na BingX</span><b>{liczba(p["cena"], 0)}</b></div>'
            f'<div><span>Od otwarcia tygodnia ({liczba(p["otwarcie"], 0)})</span><b>{proc(p["dyst"], True)}</b></div>'
            f'<div><span>Mnożnik zmienności</span><b>{liczba(p["w"], 2)}</b></div></div>')
    if p["stan"] == "niezdecydowana":
        o = p["otwarcie"]
        return stan, "Brak setupu: tygodniówka niezdecydowana", (f'<p>BTC jest bliżej niż 1% od otwarcia tygodnia. Analiza ma sens powyżej <b>{liczba(o * 1.01, 0)}</b> '
                                                                f'(longi) albo poniżej <b>{liczba(o * 0.99, 0)}</b> (shorty).</p>')
    skad = lambda x: f'{"wykres" if x["z_wykresu"] else "BTC, remis" if x["gora"] + x["dol"] >= 20 else "BTC, za mało podobnych"} ({x["gora"]} / {x["dol"]})'
    w = ""
    for x in p["pary"]:
        dzw = x["wartosc"] / (KONTO / 3)
        likw = x["wejscie"] * (1 - x["kier"] / dzw) if dzw > 1 else None
        blisko = likw is not None and x["kier"] * (x["stop"] - likw) < 0.2 * abs(x["wejscie"] - x["stop"])
        w += (f'<tr><td><b>{html.escape(x["para"])}</b></td><td><b>{"long" if x["kier"] > 0 else "short"}</b></td><td>{skad(x)}</td><td>{proc(x["zmiana"], True)}</td><td>{liczba(x["wejscie"])}</td><td>{liczba(x["stop"])}</td>'
              f'<td>{proc(x["proc"])}</td><td>{liczba(x["wartosc"], 0)} USDT</td><td>{liczba(x["ilosc"])}</td>'
              f'<td>{"brak" if likw is None else "ok. " + liczba(likw)}{" ⚠ za blisko stopa" if blisko else ""}</td></tr>')
    top = "".join(f"<li>{html.escape(s)} ({liczba(r, 2)}){' – w planie' if i < 3 else ''}</li>" for i, (r, s) in enumerate(p["top"]))
    wyk = f'<p class="maly">Pominięte, bo były w poprzedniej analizie: {", ".join(map(html.escape, p["wykluczone"]))}.</p>' if p["wykluczone"] else ""
    return stan, ", ".join(f'{x["para"].removesuffix("-USDT")} {"long" if x["kier"] > 0 else "short"}' for x in p["pary"]), (
        f'<p>Kierunek każdej pary bierze się z większości podobnych wykresów. Tygodniówka BTC ({"long" if p["kier"] > 0 else "short"}) decyduje przy remisie albo gdy podobnych jest mniej niż 20.</p>'
        f'<p>Wejście po bieżącej cenie, ważne około godziny albo do ruchu o 0,5 ATR H1. Bez celu. <b>Zamknięcie: {czas(p["pary"][0]["do"])}</b>.</p>'
        f'<div class="przewin"><table><tr><th>Para</th><th>Kierunek</th><th>Decyduje (w górę / w dół)</th><th>Zmiana 24 h</th><th>Wejście</th><th>Stop</th><th>Stop %</th><th>Pozycja</th><th>Ilość</th><th>Likwidacja</th></tr>{w}</table></div>'
        f'<p class="maly">Pozycja jest przykładem dla konta {KONTO} USDT przy ryzyku 2% × mnożnik, po równo na 3 pary. Wzór: 0,02 × {liczba(p["w"], 2)} ÷ 3 × konto ÷ stop%. '
        f'Likwidacja jest orientacyjna, dla marży równej 1/3 konta na parę. Opłaty i poślizg zwiększają stratę.</p>'
        f'<details><summary>Top 5 z {p["ile"]} par</summary><ol>{top}</ol></details>{wyk}')


CSS = """
:root{color-scheme:light;--tlo:#f9f9f9;--karta:#fff;--tusz:#191919;--szary:#666;--siatka:#e7e7e7;--dawne:#c2c2c2;--gora:#257de0;--dol:#ec4647}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--tlo:#0b0b0b;--karta:#191919;--tusz:#efefef;--szary:#9c9c9c;--siatka:#303030;--dawne:#5a5a5a;--gora:#338ced;--dol:#eb6263}}
a{color:var(--gora)}*{box-sizing:border-box}body{margin:0;background:var(--tlo);color:var(--tusz);font:16px/1.5 system-ui,"Segoe UI",sans-serif}
main{max-width:1040px;margin:0 auto;padding:28px 16px 48px}h1{font-size:26px;margin:0 0 20px}h2{font-size:20px;margin:0 0 12px}h3{font-size:18px;margin:0 0 4px}
section{background:var(--karta);border:1px solid var(--siatka);border-radius:12px;padding:20px;margin-bottom:20px}p{margin:8px 0}
.maly,.legenda,details{color:var(--szary);font-size:14px}.uwaga{border-left:3px solid var(--szary);padding-left:12px;font-size:15px}
.kafle{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:16px;margin-bottom:16px}.kafle span{display:block;color:var(--szary);font-size:14px}.kafle b{font-size:24px;font-weight:600}
.przewin{overflow-x:auto}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;color:var(--tusz)}th,td{text-align:left;padding:8px 14px 8px 0;border-bottom:1px solid var(--siatka);white-space:nowrap}th{color:var(--szary);font-weight:500;font-size:14px}
.zakladki{display:flex;gap:8px;margin-bottom:16px;flex-wrap:wrap}.zakladki button{font:inherit;padding:6px 14px;border-radius:8px;border:1px solid var(--dawne);background:none;color:var(--tusz);cursor:pointer}.zakladki button[aria-pressed=true]{background:var(--tusz);color:var(--karta)}
.wykres{position:relative}.wykres svg{width:100%;display:block}svg text{fill:var(--szary);font-size:12px}polyline{fill:none;stroke-linejoin:round}
.siatka{stroke:var(--siatka)}.dawne{stroke:var(--dawne);opacity:.55}.gora{stroke:var(--gora);opacity:.5;stroke-width:1.2}.dol{stroke:var(--dol);opacity:.5;stroke-width:1.2}.malo{stroke:var(--szary);opacity:.6;stroke-dasharray:4 3}.obecny{stroke:var(--tusz);stroke-width:2.4}.teraz,.kursor{stroke:var(--szary)}.kursor{stroke-dasharray:3 3}
.dymek{position:absolute;top:8px;pointer-events:none;background:var(--karta);border:1px solid var(--dawne);border-radius:8px;padding:6px 10px;font-size:14px;width:max-content;max-width:100%}
.legenda{display:flex;gap:18px;flex-wrap:wrap;margin:8px 0 12px}.legenda i{display:inline-block;width:18px;height:3px;border-radius:2px;margin-right:6px;vertical-align:middle}
.k-obecny{background:var(--tusz)}.k-dawne{background:var(--dawne)}.k-gora{background:var(--gora)}.k-dol{background:var(--dol)}.k-malo{background:var(--szary)}
.odstep{margin-top:32px;padding-top:20px;border-top:1px solid var(--siatka)}.wykres-sw svg{width:100%;display:block}
line.sw-g{stroke:var(--gora)}line.sw-d{stroke:var(--dol)}rect.sw-g{fill:var(--gora)}rect.sw-d{fill:var(--dol)}.zn-g{fill:var(--gora)}.zn-d{fill:var(--dol)}
rect.popyt,.legenda .k-popyt{fill:var(--gora);background:var(--gora);opacity:.18}rect.podaz,.legenda .k-podaz{fill:var(--dol);background:var(--dol);opacity:.18}.legenda .k-popyt,.legenda .k-podaz{height:12px;opacity:.35}
rect.kons{fill:none;stroke:var(--szary);stroke-width:1.5;stroke-dasharray:5 3}.legenda .k-kons{height:12px;border:1.5px dashed var(--szary)}
nav{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:20px}nav a{padding:6px 14px;border-radius:8px;border:1px solid var(--dawne);color:var(--tusz);text-decoration:none}nav a[aria-current]{background:var(--tusz);color:var(--karta)}
@media(max-width:700px){main{padding:16px 10px 32px}section{padding:14px}.wykres,.wykres-sw{overflow-x:auto}.wykres svg,.wykres-sw svg{width:760px}.dymek{max-width:320px}}
.tr-g,.tr-d{font-weight:600}.tr-g{color:var(--gora)}.tr-d{color:var(--dol)}.tr-m{color:var(--szary)}
@media(max-width:700px){#trend th,#trend td{padding-right:10px}}
.stop{stroke:var(--tusz);stroke-width:1.5;stroke-dasharray:8 4}.poziom{stroke:var(--tusz);stroke-width:1.2}svg text.opis{fill:var(--tusz);font-weight:600}summary{cursor:pointer}
"""
JS = """
document.querySelectorAll('.zakladki').forEach(z=>{const b=[...z.children],p=z.parentElement.querySelectorAll('.panel');b.forEach((x,i)=>x.onclick=()=>b.forEach((y,j)=>{y.setAttribute('aria-pressed',i===j);p[j].hidden=i!==j}))});
const gm=g=>{const m=Math.round(g*60),h=Math.floor(m/60);return [h?h+' h':'',m%60?m%60+' min':''].filter(Boolean).join(' ')};
const pl=(v,z)=>Math.abs(v)<.05?'0,0%':(z&&v>0?'+':'')+v.toFixed(1).replace('.',',').replace('-','−')+'%';
document.querySelectorAll('.wykres').forEach(el=>{const d=JSON.parse(el.dataset.w),s=el.querySelector('svg'),k=el.querySelector('.kursor'),t=el.querySelector('.dymek');
s.onpointermove=e=>{const r=s.getBoundingClientRect(),sz=d.W-d.L-d.R,px=(e.clientX-r.left)/r.width*d.W;let g=d.lewo+(px-d.L)/sz*(d.h-d.lewo);
if(g<d.lewo||g>d.h){t.hidden=true;k.setAttribute('visibility','hidden');return}
g=g>0?Math.round(g):Math.round(g/d.krok)*d.krok;const x=d.L+(g-d.lewo)/(d.h-d.lewo)*sz;k.setAttribute('x1',x);k.setAttribute('x2',x);k.setAttribute('visibility','visible');
if(g>0){const [a,n,m]=d.potem[g];t.textContent=n?`Po ${gm(g*d.bh)}: ${a} z ${n} wyżej, środkowy wynik ${pl(m,1)}`:`Po ${gm(g*d.bh)}: brak podobnych`}
else t.textContent=g===0?'Teraz':`${gm(-g*d.bh)} temu: ${pl(d.teraz[(g-d.lewo)/d.krok],1)} względem teraz`;
t.hidden=false;const p=x/d.W*r.width;t.style.left=Math.max(0,Math.min(r.width-t.offsetWidth,p>r.width/2?p-t.offsetWidth-12:p+12))+'px'};
s.onpointerleave=()=>{t.hidden=true;k.setAttribute('visibility','hidden')}});
"""
# tabela trendu na zywo: publiczne ceny Binance, bez klucza; gdy sie nie uda, zostaje stan z ostatniej analizy
JS_TREND = """
(()=>{const w=[...document.querySelectorAll('#trend tr[data-i]')],st=document.getElementById('trend-czas');if(!w.length)return;
const trend=c=>{if(c.length<100)throw 0;let x=c[0],y=c[0];for(const v of c.slice(1)){x+=(v-x)*2/21;y+=(v-y)*2/51}const a=c[c.length-1]/y-1,b=x/y-1;return[a>0&&b>0?1:a<0&&b<0?-1:0,a,b]};
let ost=0,trwa=false;
async function licz(){if(trwa||document.hidden||Date.now()-ost<55e3)return;trwa=true;ost=Date.now();
try{const d=await Promise.all(w.map(async r=>{const o=await fetch('https://data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval='+r.dataset.i+'&limit=1000',{cache:'no-store',credentials:'omit'});if(!o.ok)throw 0;return trend((await o.json()).map(k=>+k[4]))}));
d.forEach(([k,a,b],i)=>{const t=w[i].cells,p=(100*a).toFixed(1);t[1].className=k>0?'tr-g':k<0?'tr-d':'tr-m';t[1].textContent=k>0?'▲ Bullish':k<0?'▼ Bearish':'● Mieszany';
t[2].textContent=(a>0?'+':'')+p.replace('.',',').replace('-','−')+'%';t[3].textContent=b>0?'nad':'pod'});
st.textContent='Na żywo, stan na '+new Date().toLocaleTimeString('pl-PL',{hour:'2-digit',minute:'2-digit'})+'. Odświeża się co minutę.'}catch(e){}trwa=false}
licz();setInterval(licz,6e4);document.addEventListener('visibilitychange',licz)})();
"""


def brak_planu(e):
    return dict(pary=[], blad=e)


def buduj(teraz, p, plik=None, menu="", test=False):
    """Zapisuje strone z analiza; zwraca (tytul planu, lista bledow)."""
    bledy = list(p.get("bledy", []))
    if "blad" in p:  # jedna gielda moze nie dzialac, a druga czesc nadal ma sens
        stan, tytul, tresc = "", "Nie udało się policzyć planu", f"<p>{html.escape(str(p['blad']))}</p><p>Sprawdź internet i uruchom jeszcze raz.</p>"
        bledy.append(p["blad"])
    else:
        stan, tytul, tresc = sekcja_plan(p)
    pary = ""
    for nr, x in enumerate(p["pary"]):
        try:
            n = p["wykresy"][x["para"]]
            if n is None:
                raise RuntimeError("Brak historii cen tej pary.")
            sw = [k for k in swiece(x["para"], "15m", 1000) if k[0] + M15 <= teraz]
            pary += sekcja_wykres(n, nr, OPIS_ALT, sekcja_swiece(sw, M15, "alty 15m", "15 min", 96, "6 dużych altów", x["stop"]), x["para"], x)
        except Exception as e:
            pary += f'<div class="panel"{" hidden" if nr else ""}><h3>{x["para"]}: nie udało się narysować wykresu</h3><p>{html.escape(str(e))}</p></div>'
            bledy.append(e)
    if pary:
        guziki = "".join(f'<button aria-pressed="{"false" if i else "true"}">{x["para"]}</button>' for i, x in enumerate(p["pary"]))
        pary = f'<section><h2>Wykresy wybranych par</h2><div class="zakladki">{guziki}</div>{pary}</section>'
    trendy, b = sekcja_trend(teraz)
    bledy += b
    print("Szukam podobnych wykresów BTC...")
    try:
        widoki, przyciski = "", ""
        for nr, (interwal, bar, nazwa, przycisk, krok, okno, h, opis) in enumerate(WIDOKI):
            n = nakladka(*historia_btc(interwal, bar), krok, okno, h, bar=bar) | dict(nazwa=nazwa)
            minuty = {"15 min": "15m"}.get(nazwa, nazwa)
            czas_sw = bar * krok
            swiecowy = sekcja_swiece(swiece_btc(minuty, czas_sw), czas_sw, minuty, nazwa, 96)
            widoki += sekcja_wykres(n, nr, opis, swiecowy)
            przyciski += f'<button aria-pressed="{"false" if nr else "true"}">{przycisk}</button>'
        wyk = f'<div class="zakladki">{przyciski}</div>{widoki}'
    except Exception as e:
        wyk = f"<h3>Nie udało się nałożyć wykresu</h3><p>{html.escape(str(e))}</p>"
        bledy.append(e)
    proba = "<p class='uwaga'><b>Tryb testowy:</b> pominięto zasadę 1% od otwarcia. To nie jest wynik planu.</p>" if test else ""
    (plik or STRONA).write_text(f"""<!DOCTYPE html><html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Analiza {czas(teraz, False)}</title><style>{CSS}</style></head><body><main>{menu}<h1>Analiza: {czas(teraz)}</h1>{proba}
{trendy}<section><h2>Plan na alty: {tytul}</h2>{stan}{tresc}</section>{pary}<section><h2>BTC: podobne wykresy z przeszłości</h2>{wyk}</section>
<p class="maly">Analiza informacyjna, nie porada inwestycyjna. Alty mają cienką płynność, luki cenowe i nagłe zmiany fundingu. Program nie składa zleceń.</p>
</main><script>{JS}{JS_TREND}</script></body></html>""", "utf-8")
    return tytul, bledy


def main():
    teraz = int(time.time() * 1000)
    test = "--test-planu" in sys.argv
    print("Pobieram ceny...")
    try:
        p = plan(teraz, zapis=not test and "--bez-zapisu" not in sys.argv, zawsze=test, te_same="--te-same" in sys.argv)
    except Exception as e:
        p = brak_planu(e)
    menu = '<p><a href="dziennik.html">Dziennik analiz co 4 godziny</a></p>' if (TU / "dziennik.html").exists() else ""
    tytul, bledy = buduj(teraz, p, menu=menu, test=test)
    print(f"Plan: {tytul}\nGotowe: {STRONA.name}")
    if "--bez-okna" not in sys.argv:
        webbrowser.open(STRONA.as_uri())
    if bledy:
        raise SystemExit(f"Błąd: {bledy[0]}")


if __name__ == "__main__":
    main()
