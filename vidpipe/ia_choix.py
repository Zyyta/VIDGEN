"""Page locale de choix des images et des prises du moteur ia (ouverte par ``vidpipe.film … --choisir``).

Écoute sur 127.0.0.1 seulement. Ne sert que des fichiers de out/<video>/ia, et n'écrit que choix.json.
Elle n'utilise jamais la carte graphique : R met une graine de plus en file, calculée au prochain lancement du film.
"""
from __future__ import annotations

import json
import re
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import ia

TYPES = {".png": "image/png", ".mp4": "video/mp4", ".wav": "audio/wav"}
CORPS_MAX = 10_000


def exporter_sons(tl: dict, d: Path) -> None:
    """Son du film pendant chaque plan, rangé dans ia/<plan>/son.wav : la page ne lit rien hors de ce dossier."""
    import io

    import soundfile as sf
    mix = Path(d) / "mix.wav"
    if not mix.exists():
        return
    with sf.SoundFile(mix) as f:
        for p in tl["shots"]:
            f.seek(min(f.frames, round(p["start"] * f.samplerate)))
            x = f.read(round((p["end"] - p["start"]) * f.samplerate))
            tampon = io.BytesIO()
            sf.write(tampon, x, f.samplerate, format="WAV", subtype="PCM_16")
            ia.ecrire(Path(d) / "ia" / p["id"] / "son.wav", tampon.getvalue())


def lister(tl: dict, d: Path) -> list[dict]:
    """Ce qu'il y a à choisir, dans l'ordre du film : d'abord toutes les images, puis toutes les prises."""
    dossier = Path(d) / "ia"
    ch, out = ia.lire_choix(dossier), []
    for sorte in ia.SORTES:
        for p in tl["shots"]:
            etat = ia.lire_json(dossier / p["id"] / "etat.json")
            if sorte == "prises" and p["gen"]["mode"] == "hold" or not (base := etat.get(sorte)):
                continue
            cands = ia.candidats(dossier, p["id"], sorte, base)
            q = ch["en_file"][sorte].get(p["id"]) or {}
            faits = {c["indice"] for c in cands}
            if cands or q:
                out.append({"plan": p["id"], "sorte": sorte, "duree": etat["duree"], "accelerable": not etat["parle"], "decalable": not etat["synchro"],
                            "texte": " / ".join(tl["lines"][i]["text"] for i in p["line_indices"]) or p["gen"]["image"], "son": (dossier / p["id"] / "son.wav").exists(),
                            "choix": ch[sorte].get(p["id"]), "en_file": len([i for i in q.get("indices", []) if i not in faits]) if q.get("base") == base else 0,
                            "candidats": [{"cle": c["cle"], "fichier": c["fichier"], "numero": c["indice"] + 1, "rejete": c["cle"] in ch["rejets"],
                                           "marge": round(max(0.0, (c["images"] - 1) / c["ips"] - etat["duree"]), 4) if sorte == "prises" else 0} for c in cands]})
    return out


class Serveur(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False          # sous Windows, vrai laisserait deux programmes prendre le même port

    def __init__(self, tl: dict, d: Path, port: int = 0):
        super().__init__(("127.0.0.1", port), _Demande)
        self.tl, self.d, self.ia = tl, Path(d), (Path(d) / "ia").resolve()
        self.plans = {p["id"] for p in tl["shots"]}
        self.hotes = {f"127.0.0.1:{self.server_port}", f"localhost:{self.server_port}"}
        self.url = f"http://127.0.0.1:{self.server_port}/"

    def handle_error(self, request, client_address) -> None:
        if not isinstance(sys.exception(), ConnectionError):               # le navigateur coupe souvent une vidéo en route : normal
            super().handle_error(request, client_address)


class Refus(Exception):
    def __init__(self, code: int, texte: str):
        super().__init__(texte)
        self.code = code


class _Demande(BaseHTTPRequestHandler):
    server: Serveur
    protocol_version = "HTTP/1.1"

    def log_message(self, *a) -> None:
        pass

    def _rendre(self, code: int, corps: bytes, mime: str, **entetes: str) -> None:
        self.send_response(code)
        for k, v in {"Content-Type": mime, "Content-Length": str(len(corps)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                     "Cross-Origin-Resource-Policy": "same-origin", "Referrer-Policy": "no-referrer",
                     "Content-Security-Policy": "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'",
                     **{k.replace("_", "-"): v for k, v in entetes.items()}}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corps)

    def _json(self, x, code: int = 200) -> None:
        self._rendre(code, json.dumps(x, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _traiter(self, f) -> None:
        try:
            if self.headers.get("Host") not in self.server.hotes:         # un site ouvert ailleurs ne peut pas se faire passer pour cette page
                raise Refus(403, "hôte refusé")
            f()
        except Refus as e:
            self.close_connection = True                                  # le corps n'a peut-être pas été lu
            self._json({"erreur": str(e)}, e.code)
        except (ia.IaErreur, OSError) as e:
            if not isinstance(e, ConnectionError):
                self.close_connection = True
                self._json({"erreur": str(e)}, 500)

    def do_GET(self) -> None:
        self._traiter(self._get)

    def do_POST(self) -> None:
        self._traiter(self._post)

    def _get(self) -> None:
        chemin = unquote(urlsplit(self.path).path)
        if chemin == "/":
            return self._rendre(200, PAGE.encode(), "text/html; charset=utf-8")
        if chemin == "/api/etat":
            return self._json({"video": self.server.tl["title"], "travaux": lister(self.server.tl, self.server.d)})
        m = re.fullmatch(r"/media/([\w-]+)/([\w-]+(\.png|\.mp4|\.wav))", chemin)
        f = self.server.ia / m[1] / m[2] if m else None
        if f is None or m[1] not in self.server.plans or not f.is_file() or not f.resolve().is_relative_to(self.server.ia):
            raise Refus(404, "inconnu")
        self._fichier(f, TYPES[m[3]])

    def _fichier(self, f: Path, mime: str) -> None:
        brut = f.read_bytes()
        plage = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if not plage or not (plage[1] or plage[2]):
            return self._rendre(200, brut, mime, Accept_Ranges="bytes")
        a = int(plage[1]) if plage[1] else max(0, len(brut) - int(plage[2]))
        b = min(len(brut) - 1, int(plage[2])) if plage[1] and plage[2] else len(brut) - 1
        if a > b:
            return self._rendre(416, b"", mime, Content_Range=f"bytes */{len(brut)}")
        self._rendre(206, brut[a:b + 1], mime, Accept_Ranges="bytes", Content_Range=f"bytes {a}-{b}/{len(brut)}")

    def _post(self) -> None:
        taille = self.headers.get("Content-Length") or "0"
        n = int(taille) if taille.isdecimal() else 0
        corps = self.rfile.read(n) if n <= CORPS_MAX else b""         # lu avant tout refus : sinon Windows coupe la connexion et la réponse se perd
        if (self.headers.get("Origin") or "").removeprefix("http://") not in self.server.hotes:
            raise Refus(403, "origine refusée")
        if (self.headers.get("Content-Type") or "").split(";")[0] != "application/json":
            raise Refus(415, "JSON attendu")
        try:
            if not 0 < n <= CORPS_MAX:
                raise Refus(413, "demande trop grande ou vide")
            q = json.loads(corps)
            plan, sorte, cle = q["plan"], q["sorte"], q["cle"]
            decalage, vitesse = float(q.get("decalage") or 0), float(q.get("vitesse") or 1)
        except (ValueError, KeyError, TypeError, AttributeError):
            raise Refus(400, "demande illisible") from None
        if plan not in self.server.plans or sorte not in ia.SORTES or not isinstance(cle, str):
            raise Refus(400, "plan ou sorte inconnus")
        dossier = self.server.ia
        etat = ia.lire_json(dossier / plan / "etat.json")
        with ia.verrou_choix(dossier):
            info = next((c for c in ia.candidats(dossier, plan, sorte, etat.get(sorte), ia.lire_choix(dossier)["rejets"]) if c["cle"] == cle), None)
            if info is None:
                raise Refus(409, "ce résultat n'est plus proposé (déjà rejeté, ou scénario modifié)")
            chemin = urlsplit(self.path).path
            if chemin == "/api/choisir":
                if sorte == "prises":
                    if not (abs(decalage) < 1e3 and abs(vitesse) < 1e3):   # écarte aussi NaN
                        raise Refus(400, "réglage impossible")
                    decalage, vitesse = ia.borner(decalage, vitesse, etat["duree"], info, parle=etat["parle"], synchro=etat["synchro"])
                ia.choisir(dossier, plan, sorte, cle, decalage=decalage, vitesse=vitesse)
            elif chemin == "/api/rejeter":
                ia.rejeter(dossier, plan, sorte, cle, etat[sorte])
            else:
                raise Refus(404, "inconnu")
        self._json({"ok": True})


def servir(tl: dict, d: Path, port: int = 8765, ouvrir: bool = True) -> None:
    """Sert la page jusqu'à Ctrl+C."""
    exporter_sons(tl, d)
    try:
        s = Serveur(tl, d, port)
    except (OSError, OverflowError) as e:
        raise ia.IaErreur(f"port {port} indisponible ({e}) : en donner un autre avec --port") from None
    with s:
        print(f"[choix] page ouverte sur {s.url} (Ctrl+C ici pour finir ; chaque choix est enregistré aussitôt)", flush=True)
        if ouvrir:
            threading.Timer(.3, webbrowser.open, (s.url,)).start()
        try:
            s.serve_forever(poll_interval=.2)
        except KeyboardInterrupt:
            pass


PAGE = """<!doctype html><html lang="fr"><meta charset="utf-8"><title>Choix des prises</title>
<style>
:root{color-scheme:dark}
body{margin:0;background:#15171c;color:#e8e6e1;font:16px/1.45 system-ui,sans-serif;display:grid;grid-template-columns:190px 1fr;height:100vh}
nav{overflow:auto;background:#1c1f26;padding:10px 0}
nav h2{font-size:13px;margin:12px 14px 4px;color:#a5a8b0;font-weight:600}
nav button{display:flex;justify-content:space-between;width:100%;border:0;background:none;color:inherit;font:inherit;padding:5px 14px;cursor:pointer;text-align:left}
nav button[aria-current=true]{background:#33405a}
nav small{color:#a5a8b0}nav .ok small{color:#8fd18f}nav .prov small{color:#f0c05a}
main{overflow:auto;padding:18px 22px}
h1{font-size:20px;margin:0 0 2px}p{margin:4px 0 14px;color:#c3c5cb}
#c{display:flex;flex-wrap:wrap;gap:14px}
figure{margin:0;flex:1 1 260px;max-width:480px;border:3px solid #2b2f38;border-radius:6px;overflow:hidden;cursor:pointer;background:#1c1f26}
figure.vise{border-color:#7f9bd1}figure.pris{border-color:#8fd18f}figure.pris.prov{border-color:#f0c05a}figure.non{opacity:.35;cursor:default}
figure img,figure video{display:block;width:100%;aspect-ratio:1;object-fit:contain;background:#000}
figcaption{padding:6px 10px;font-size:14px}
#r{margin:16px 0;display:flex;gap:22px;align-items:center;flex-wrap:wrap}
#r[hidden],#r label[hidden]{display:none}input[type=range]{width:220px;vertical-align:middle}
kbd{background:#2b2f38;border-radius:4px;padding:1px 6px;font:13px ui-monospace,monospace}
#e{color:#ff9b8a;min-height:1.4em}
</style>
<nav id="n" aria-label="Plans"></nav>
<main><h1 id="t">Chargement</h1><p id="x"></p><div id="c"></div>
<div id="r"><label id="ld">Début dans la prise <input id="d" type="range" min="0" step="0.0625"> <output id="do"></output></label>
<label id="lv">Vitesse <select id="v"><option value="1">normale</option><option value="1.25">1,25 fois</option><option value="1.5">1,5 fois</option></select></label></div>
<div id="e" role="status"></div>
<p><kbd>1</kbd> <kbd>2</kbd> <kbd>3</kbd> choisir, <kbd>V</kbd> valider le choix provisoire et passer au suivant, <kbd>Entrée</kbd> plan suivant sans rien valider, <kbd>Retour arrière</kbd> plan précédent, <kbd>Espace</kbd> rejouer avec le son,
<kbd>←</kbd> <kbd>→</kbd> viser, <kbd>+</kbd> <kbd>-</kbd> décaler, <kbd>R</kbd> rejeter le résultat visé (une autre graine sera calculée au prochain lancement)</p></main>
<audio id="a"></audio>
<script>
const $=i=>document.getElementById(i);let T=[],k=0,vise=0,fin=0;const son=$('a');
const el=(n,t,c)=>{const e=document.createElement(n);if(t!=null)e.textContent=t;if(c)e.className=c;return e};
const dit=m=>{$('e').textContent=m||''};
const vifs=()=>T[k]?T[k].candidats.filter(c=>!c.rejete):[];
async function charger(){const r=await fetch('/api/etat');const j=await r.json();if(!r.ok){dit(j.erreur);return}
 T=j.travaux;document.title=j.video+' : choix';k=Math.min(k,Math.max(0,T.length-1));dessiner()}
async function poster(action,corps){const r=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(corps)});
 const j=await r.json();dit(r.ok?'':j.erreur);await charger();return r.ok}
function menu(){const n=$('n');n.replaceChildren();let s='';T.forEach((t,i)=>{if(t.sorte!==s){s=t.sorte;n.append(el('h2',s==='images'?'Images':'Prises'))}
 const c=t.choix,b=el('button',t.plan,c?(c.provisoire?'prov':'ok'):'');b.append(el('small',c?(c.provisoire?'provisoire':'choisi'):t.en_file?'en file':'à choisir'));
 b.setAttribute('aria-current',i===k);b.onclick=()=>aller(i);n.append(b)})}
function dessiner(){menu();const t=T[k],z=$('c');z.replaceChildren();$('r').hidden=!t||t.sorte==='images';
 if(!t){$('t').textContent='Rien à choisir pour le moment';return}
 $('t').textContent=t.plan+(t.sorte==='images'?', image fixe':', prise');$('x').textContent=t.texte+(t.en_file?'  ('+t.en_file+' graine(s) en file)':'');
 const v=vifs();const p=v.findIndex(c=>t.choix&&c.cle===t.choix.cle);vise=Math.min(vise,Math.max(0,v.length-1));let q=0;
 t.candidats.forEach(c=>{const i=c.rejete?-1:q++;const f=el('figure',null,(c.rejete?'non ':'')+(i>=0&&i===p?'pris ':'')+(i>=0&&i===p&&t.choix.provisoire?'prov ':'')+(i>=0&&i===vise&&i!==p?'vise':''));
  const m=el(t.sorte==='images'?'img':'video');m.src='/media/'+c.fichier;if(t.sorte==='prises'){m.muted=true;m.preload='auto';m.playsInline=true}else m.alt='image '+c.numero;
  f.append(m,el('figcaption',c.rejete?'rejetée':(i+1)+(i===p?(t.choix.provisoire?', choix provisoire de la machine':', choisie'):'')+(i===vise?', visée':'')));
  if(i>=0)f.onclick=()=>{vise=i;dessiner()};z.append(f)});
 if(t.sorte==='prises'){const ch=p>=0?t.choix:null,c=v[p>=0?p:vise];$('ld').hidden=!t.decalable;$('lv').hidden=!t.accelerable;$('d').max=c?c.marge:0;$('d').value=ch?ch.decalage:0;
  $('v').value=[1.5,1.25].find(x=>ch&&ch.vitesse>=x-.01)||1;montrer();jouer()}else{clearTimeout(fin);son.pause()}}
const montrer=()=>{$('do').textContent=Number($('d').value).toFixed(2).replace('.',',')+' s'};
function jouer(){clearTimeout(fin);const t=T[k];if(!t||t.sorte!=='prises')return;
 document.querySelectorAll('figure:not(.non) video').forEach(v=>{const go=()=>{v.currentTime=Number($('d').value);v.playbackRate=Number($('v').value);v.play().catch(()=>{})};v.readyState?go():v.onloadedmetadata=go});
 if(t.son){const u='/media/'+t.plan+'/son.wav';if(!son.src.endsWith(u))son.src=u;son.currentTime=0;son.play().catch(()=>dit('Appuyer sur Espace pour entendre le son.'))}
 fin=setTimeout(()=>{document.querySelectorAll('video').forEach(v=>v.pause());son.pause();fin=setTimeout(jouer,600)},t.duree*1000)}
function aller(i){if(i<0||i>=T.length)return;k=i;vise=0;dit('');dessiner()}
function prendre(i){const c=vifs()[i],t=T[k];if(!c)return;vise=i;const meme=t.choix&&t.choix.cle===c.cle;
 poster('choisir',{plan:t.plan,sorte:t.sorte,cle:c.cle,decalage:meme?Number($('d').value):0,vitesse:meme?Number($('v').value):1})}
async function valider(){const t=T[k],c=t.choix,avant=k;if(!c||!vifs().some(x=>x.cle===c.cle)){dit('Rien à valider : choisir avec 1, 2 ou 3.');return}
 // réglage enregistré, pas celui du curseur, qui l'arrondit
 if(await poster('choisir',{plan:t.plan,sorte:t.sorte,cle:c.cle,decalage:c.decalage||0,vitesse:c.vitesse||1})&&k===avant)aller(k+1)}
function regler(){const t=T[k],i=vifs().findIndex(c=>t.choix&&c.cle===t.choix.cle);if(i<0){dit('Choisir une prise avant de la régler.');jouer();return}prendre(i)}
$('d').oninput=montrer;$('d').onchange=regler;$('v').onchange=regler;
addEventListener('keydown',e=>{if(e.ctrlKey||e.altKey||e.metaKey||!T[k])return;const x=e.key;
 if(/^[1-9]$/.test(x))prendre(+x-1);else if(x==='v'||x==='V'){if(!e.repeat)valider()}else if(x==='Enter')aller(k+1);else if(x==='Backspace')aller(k-1);else if(x===' ')jouer();
 else if(x==='ArrowLeft'){vise=Math.max(0,vise-1);dessiner()}else if(x==='ArrowRight'){vise=Math.min(vifs().length-1,vise+1);dessiner()}
 else if((x==='+'||x==='=')&&T[k].decalable){$('d').stepUp();regler()}else if(x==='-'&&T[k].decalable){$('d').stepDown();regler()}
 else if(x==='r'||x==='R'){const c=vifs()[vise];if(c)poster('rejeter',{plan:T[k].plan,sorte:T[k].sorte,cle:c.cle})}else return;e.preventDefault()});
charger();
</script></html>"""
