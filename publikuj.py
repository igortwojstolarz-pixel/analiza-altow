"""Buduje strone w folderze public/ i dopisuje analize do dziennik.json. Uruchamia to GitHub Actions."""
import json
import os
import time

import analiza_teraz as a
import dziennik as d


STYL = "#stan{border-left:3px solid var(--gora);padding:10px 14px;margin:0 0 20px;background:var(--karta)}#stan ol{margin:6px 0;padding-left:22px}"
# strona sama sprawdza, czy jest nowsza wersja: GitHub Pages pozwala przegladarce trzymac stara do 10 minut
SKRYPT = """
const W=__WERSJA__,REPO='__REPO__',st=document.getElementById('stan'),gz=document.getElementById('teraz');
let od=+sessionStorage.getItem('czekam')||0,ost=0;
const pokaz=h=>{st.hidden=false;st.innerHTML=h};
async function nowa(){try{const r=await fetch('wersja.json?t='+Date.now(),{cache:'no-store'}),v=(await r.json()).wersja;
const u=new URL(location);
if(v>W&&!(u.searchParams.get('v')==v&&performance.now()<2e4)){sessionStorage.removeItem('czekam');u.searchParams.set('v',v);location.replace(u);return true}}catch(e){}return false}
const KROKI='<b>Otworzy\u0142em GitHub w nowej karcie.</b><ol><li>Kliknij tam <b>Run workflow</b>, a potem zielony przycisk <b>Run workflow</b>.</li><li>Wr\u00f3\u0107 tutaj. Strona od\u015bwie\u017cy si\u0119 sama po oko\u0142o minucie.</li></ol>Nie wida\u0107 przycisku? Zaloguj si\u0119 na GitHubie na konto w\u0142a\u015bciciela strony.';
async function krok(){if(await nowa()||!od)return;
if(Date.now()-od>15*6e4){od=0;sessionStorage.removeItem('czekam');pokaz('Nie widz\u0119 nowej analizy. Kliknij przycisk jeszcze raz.');return}
if(Date.now()-ost<18e3)return;ost=Date.now();
try{const r=await fetch('https://api.github.com/repos/'+REPO+'/actions/runs?per_page=1',{cache:'no-store'});if(!r.ok)return;const b=(await r.json()).workflow_runs[0];
if(!b||Date.parse(b.created_at)<od-5e3)pokaz(KROKI);
else if(b.status!=='completed')pokaz('<b>Analiza si\u0119 liczy.</b> Zwykle trwa to oko\u0142o minuty, strona od\u015bwie\u017cy si\u0119 sama.');
else if(b.conclusion==='success')pokaz('<b>Gotowe.</b> Za chwil\u0119 poka\u017c\u0119 now\u0105 analiz\u0119.');
else{od=0;sessionStorage.removeItem('czekam');pokaz('<b>Analiza si\u0119 nie uda\u0142a.</b> Spr\u00f3buj ponownie za kilka minut.')}}catch(e){}}
if(gz)gz.onclick=()=>{od=Date.now();ost=0;sessionStorage.setItem('czekam',od);pokaz(KROKI)};
if(od)pokaz(KROKI);
let nr=0;krok();setInterval(()=>{nr++;if(od||!document.hidden&&nr%12===0)krok()},5e3);
document.addEventListener('visibilitychange',()=>{if(!document.hidden){ost=0;krok()}});
"""


def menu(tu, wersja):
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    poz = [("index.html", "Analiza"), ("dziennik.html", "Dziennik")]
    l = "".join(f'<a href="{p}"{" aria-current=page" if p == tu else ""}>{n}</a>' for p, n in poz)
    if repo:
        l += f'<a id="teraz" target="_blank" rel="noopener" href="https://github.com/{repo}/actions/workflows/analiza.yml">Zrób analizę teraz</a>'
    skrypt = SKRYPT.replace("__WERSJA__", str(wersja)).replace("__REPO__", repo)
    return f'<style>{STYL}</style><nav>{l}</nav><div id="stan" role="status" hidden></div><script>{skrypt}</script>'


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
    d.strona(wpisy, teraz, out / "dziennik.html", menu("dziennik.html", teraz), "liczona na serwerach GitHuba")
    tytul, b = a.buduj(teraz, p, out / "index.html", menu("index.html", teraz))
    (out / "wersja.json").write_text(json.dumps(dict(wersja=teraz)), "utf-8")  # na koncu, gdy strony sa gotowe
    print("Plan:", tytul, "| wpisow:", len(wpisy), "| bledy:", [str(x) for x in bledy + b])
    if "blad" in p:
        raise SystemExit("Nie udalo sie policzyc planu")


if __name__ == "__main__":
    main()
