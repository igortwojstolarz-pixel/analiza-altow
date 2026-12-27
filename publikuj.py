"""Buduje strone w folderze public/ i dopisuje analize do dziennik.json. Uruchamia to GitHub Actions."""
import json
import os
import time

import analiza_teraz as a
import dziennik as d


def menu(tu):
    repo = os.environ.get("GITHUB_REPOSITORY")
    poz = [("index.html", "Analiza"), ("dziennik.html", "Dziennik")]
    l = "".join(f'<a href="{p}"{" aria-current=page" if p == tu else ""}>{n}</a>' for p, n in poz)
    return "<nav>" + l + (f'<a href="https://github.com/{repo}/actions/workflows/analiza.yml">Zrób analizę teraz</a>' if repo else "") + "</nav>"


def main():
    out = a.TU / "public"
    out.mkdir(exist_ok=True)
    wpisy = json.loads(d.DZIENNIK.read_text("utf-8")) if d.DZIENNIK.exists() else []
    teraz = int(time.time() * 1000)
    bledy = d.odswiez(wpisy, teraz)
    try:
        w, b, p = d.z_ponowieniem(wpisy)
        bledy += b
        # uruchomienie w ciagu godziny odswieza strone, ale nie dopisuje drugi raz tej samej analizy
        if not wpisy or w["czas"] - wpisy[-1]["czas"] >= a.H:
            wpisy.append(w)
        teraz = w["czas"]
    except Exception as e:
        p = a.brak_planu(e)
    d.zapisz(wpisy)
    d.strona(wpisy, teraz, out / "dziennik.html", menu("dziennik.html"), "liczona na serwerach GitHuba")
    tytul, b = a.buduj(teraz, p, out / "index.html", menu("index.html"))
    print("Plan:", tytul, "| wpisow:", len(wpisy), "| bledy:", [str(x) for x in bledy + b])
    if "blad" in p:
        raise SystemExit("Nie udalo sie policzyc planu")


if __name__ == "__main__":
    main()
