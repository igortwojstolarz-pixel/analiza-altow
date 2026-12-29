"""Buduje strone w folderze public/ i dopisuje analize do dziennik.json. Uruchamia to GitHub Actions."""
import json
import os
import time

import analiza_teraz as a
import dziennik as d


STYL = "#stan{border-left:3px solid var(--gora);padding:10px 14px;margin:0 0 20px;background:var(--karta)}#stan ol{margin:6px 0;padding-left:22px}#stan input{font:inherit;width:100%;max-width:420px;padding:6px 10px;margin:6px 8px 6px 0;border:1px solid var(--dawne);border-radius:8px;background:var(--tlo);color:var(--tusz)}#stan button{font:inherit;padding:6px 14px;margin-right:8px;border-radius:8px;border:1px solid var(--dawne);background:none;color:var(--tusz);cursor:pointer}"
# klucz wlasciciela lezy w jego przegladarce, wiec strona moze laczyc sie tylko ze soba, z API GitHuba i z publicznymi cenami Binance
OCHRONA = '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; connect-src \'self\' https://api.github.com https://data-api.binance.vision; script-src \'unsafe-inline\'; style-src \'unsafe-inline\'; img-src \'self\'; base-uri \'none\'; form-action \'none\'"><meta name="referrer" content="no-referrer">'
# strona sama sprawdza, czy jest nowsza wersja: GitHub Pages pozwala przegladarce trzymac stara do 10 minut
SKRYPT = """
const W=__WERSJA__,REPO='__REPO__',st=document.getElementById('stan'),gz=document.getElementById('teraz');
let od=+sessionStorage.getItem('czekam')||0,ost=0;
const pokaz=h=>{st.hidden=false;st.innerHTML=h};
async function nowa(){try{const r=await fetch('wersja.json?t='+Date.now(),{cache:'no-store'}),v=(await r.json()).wersja;
const u=new URL(location);
if(v>W&&!(u.searchParams.get('v')==v&&performance.now()<2e4)){sessionStorage.removeItem('czekam');u.searchParams.set('v',v);location.replace(u);return true}}catch(e){}return false}
const API='https://api.github.com/repos/'+REPO+'/actions/',KLUCZ='analiza-klucz';
const klucz=()=>localStorage.getItem(KLUCZ);
const nagl=()=>klucz()?{Authorization:'Bearer '+klucz(),Accept:'application/vnd.github+json'}:{Accept:'application/vnd.github+json'};
const USTAW='<p><button data-a="ustaw">Ustaw jedno klikni\u0119cie</button></p>';
const KROKI='<b>Otworzy\u0142em GitHub w nowej karcie.</b><ol><li>Kliknij tam <b>Run workflow</b>, a potem zielony przycisk <b>Run workflow</b>.</li><li>Wr\u00f3\u0107 tutaj. Strona od\u015bwie\u017cy si\u0119 sama po oko\u0142o minucie.</li></ol>Nie wida\u0107 przycisku? Zaloguj si\u0119 na GitHubie na konto w\u0142a\u015bciciela strony.'+USTAW;
const START='<b>Analiza uruchomiona.</b> Zwykle trwa to oko\u0142o minuty, strona od\u015bwie\u017cy si\u0119 sama.';
const NOWY='https://github.com/settings/personal-access-tokens/new?name=analiza-altow&description=Przycisk+na+stronie&target_name='+REPO.split('/')[0]+'&expires_in=90&actions=write';
const FORMA='<b>Jedno klikni\u0119cie (tylko dla w\u0142a\u015bciciela strony)</b><ol><li><a target="_blank" rel="noopener" href="'+NOWY+'">Utw\u00f3rz klucz na GitHubie</a>.</li><li>W \u201eRepository access\u201d wybierz <b>Only select repositories</b> i zaznacz <b>'+REPO.split('/')[1]+'</b>.</li><li>W uprawnieniach ma by\u0107 tylko <b>Actions: Read and write</b> (Metadata doda si\u0119 samo).</li><li>Skopiuj klucz i wklej go tutaj:</li></ol><input type="password" id="pole" autocomplete="off" spellcheck="false" aria-label="Klucz GitHuba" placeholder="github_pat_..."><br><button data-a="zapisz">Zapisz i uruchom</button><button data-a="usun">Usu\u0144 klucz</button><p class="maly" id="uwaga">Klucz zostaje w tej przegl\u0105darce i trafia tylko do GitHuba. Nie wklejaj go na cudzym komputerze.</p>';
const uwaga=t=>{document.getElementById('uwaga').textContent=t};
async function uruchom(){pokaz('Uruchamiam analiz\u0119...');const t=Date.now();
try{const r=await fetch(API+'workflows/analiza.yml/dispatches',{method:'POST',headers:nagl(),body:JSON.stringify({ref:'main'})});
if(r.ok){od=t;ost=Date.now();sessionStorage.setItem('czekam',od);pokaz(START);return}
pokaz(FORMA);uwaga(r.status===401?'Klucz jest nieprawid\u0142owy albo wygas\u0142. Utw\u00f3rz nowy i wklej go tutaj.':r.status===403||r.status===404?'Klucz nie ma dost\u0119pu. Sprawd\u017a repozytorium i uprawnienie Actions: Read and write.':'GitHub odpowiedzia\u0142 b\u0142\u0119dem '+r.status+'. Spr\u00f3buj za chwil\u0119.')
}catch(e){pokaz('Brak po\u0142\u0105czenia z GitHubem. Spr\u00f3buj za chwil\u0119.')}}
st.onclick=e=>{const a=e.target.dataset.a;if(!a)return;
if(a==='ustaw'){od=0;sessionStorage.removeItem('czekam');pokaz(FORMA)}
if(a==='usun'){localStorage.removeItem(KLUCZ);document.getElementById('pole').value='';uwaga('Klucz usuni\u0119ty z tej przegl\u0105darki.')}
if(a==='zapisz'){const k=document.getElementById('pole').value.trim();
if(!/^github_pat_\\w+$/.test(k)){uwaga('To nie jest klucz typu fine-grained. Powinien zaczyna\u0107 si\u0119 od github_pat_.');return}
localStorage.setItem(KLUCZ,k);uruchom()}};
st.onkeydown=e=>{if(e.key==='Enter'&&e.target.id==='pole')st.querySelector('[data-a=zapisz]').click()};
async function krok(){if(await nowa()||!od)return;
if(Date.now()-od>15*6e4){od=0;sessionStorage.removeItem('czekam');pokaz('Nie widz\u0119 nowej analizy. Kliknij przycisk jeszcze raz.');return}
if(Date.now()-ost<18e3)return;ost=Date.now();
try{const r=await fetch(API+'runs?per_page=1',{cache:'no-store',headers:nagl()});if(!r.ok)return;const b=(await r.json()).workflow_runs[0];
if(!b||Date.parse(b.created_at)<od-5e3)pokaz(klucz()?START:KROKI);
else if(b.status!=='completed')pokaz('<b>Analiza si\u0119 liczy.</b> Zwykle trwa to oko\u0142o minuty, strona od\u015bwie\u017cy si\u0119 sama.');
else if(b.conclusion==='success')pokaz('<b>Gotowe.</b> Za chwil\u0119 poka\u017c\u0119 now\u0105 analiz\u0119.');
else{od=0;sessionStorage.removeItem('czekam');pokaz('<b>Analiza si\u0119 nie uda\u0142a.</b> Spr\u00f3buj ponownie za kilka minut.')}}catch(e){}}
if(gz){if(klucz())gz.removeAttribute('target');
gz.onclick=e=>{if(klucz()){e.preventDefault();if(!od)uruchom();return}od=Date.now();ost=0;sessionStorage.setItem('czekam',od);pokaz(KROKI)}}
if(od)pokaz(klucz()?START:KROKI);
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
    for n in ("index.html", "dziennik.html"):
        t = (out / n).read_text("utf-8")
        assert "<head>" in t
        (out / n).write_text(t.replace("<head>", "<head>" + OCHRONA, 1), "utf-8")
    (out / "wersja.json").write_text(json.dumps(dict(wersja=teraz)), "utf-8")  # na koncu, gdy strony sa gotowe
    print("Plan:", tytul, "| wpisow:", len(wpisy), "| bledy:", [str(x) for x in bledy + b])
    if "blad" in p:
        raise SystemExit("Nie udalo sie policzyc planu")


if __name__ == "__main__":
    main()
