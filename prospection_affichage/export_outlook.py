"""
Export a batch of prospecting emails for sending from Outlook.

Input: a JSON list of {"to", "subject", "body"} (optional "panneau", "tel").
Output, in the target folder:
  - one .eml file per email, marked "X-Unsent: 1" so that Outlook opens it
    as a ready-to-send message instead of a received one;
  - a zip of those .eml files;
  - envoi.html: a checklist page with, for each email, a button that opens
    it in the default mail app (mailto:) and buttons to copy each field.

The sender address is read from the EXPEDITEUR environment variable,
e.g. EXPEDITEUR="Prenom Nom <adresse@exemple.fr>".

Usage:
  python export_outlook.py lot.json sortie/ --titre "Lot 5"
"""

import argparse
import html
import json
import os
import re
import unicodedata
import zipfile
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formataddr, parseaddr
from pathlib import Path
from urllib.parse import quote


def _slug(texte):
    texte = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", texte).strip("-")[:50] or "email"


def ecrire_eml(mail, expediteur, chemin):
    msg = EmailMessage(policy=SMTP)
    if expediteur:
        nom, adresse = parseaddr(expediteur)
        msg["From"] = formataddr((nom, adresse)) if nom else adresse
    msg["To"] = mail["to"]
    msg["Subject"] = mail["subject"]
    msg["X-Unsent"] = "1"  # Outlook opens the file as a draft to send
    msg.set_content(mail["body"], charset="utf-8", cte="quoted-printable")
    chemin.write_bytes(msg.as_bytes())


def _mailto(mail):
    corps = mail["body"].replace("\n", "\r\n")
    return (
        f"mailto:{mail['to']}?subject={quote(mail['subject'])}" f"&body={quote(corps)}"
    )


PAGE = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{titre}</title>
<style>
:root {{
  --bg: #f7f7f5; --card: #ffffff; --text: #1d1d1b; --muted: #6b6b66;
  --line: #e2e2dc; --accent: #1f5fbf; --accent-text: #ffffff; --done: #2e7d4f;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    --bg: #161615; --card: #20201e; --text: #ececea; --muted: #a3a39d;
    --line: #34342f; --accent: #6ea2f0; --accent-text: #101010; --done: #6cc28f;
  }}
}}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--bg); color: var(--text);
  font: 15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }}
main {{ max-width: 860px; margin: 0 auto; padding: 24px 16px 64px; }}
h1 {{ font-size: 22px; margin: 0 0 4px; }}
.sub {{ color: var(--muted); margin: 0 0 20px; }}
.compteur {{ font-weight: 600; }}
.mail {{ background: var(--card); border: 1px solid var(--line);
  border-radius: 10px; padding: 14px 16px; margin: 0 0 12px; }}
.mail.fait {{ opacity: .55; }}
.tete {{ display: flex; gap: 10px; align-items: baseline; flex-wrap: wrap; }}
.num {{ color: var(--muted); font-variant-numeric: tabular-nums; }}
.nom {{ font-weight: 600; }}
.meta {{ color: var(--muted); font-size: 13px; overflow-wrap: anywhere; }}
.objet {{ margin: 6px 0; }}
details pre {{ white-space: pre-wrap; font: inherit; margin: 8px 0 0;
  padding: 10px; background: var(--bg); border-radius: 8px; }}
.actions {{ display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; }}
button, a.btn {{ font: inherit; font-size: 14px; border-radius: 8px;
  padding: 6px 12px; border: 1px solid var(--line); background: var(--card);
  color: var(--text); cursor: pointer; text-decoration: none; }}
a.btn.principal {{ background: var(--accent); color: var(--accent-text);
  border-color: var(--accent); }}
label.envoye {{ margin-left: auto; display: flex; gap: 6px; align-items: center;
  color: var(--done); font-weight: 600; }}
</style>
</head>
<body>
<main>
<h1>{titre}</h1>
<p class="sub">{sous_titre} <span class="compteur" id="compteur"></span></p>
{cartes}
</main>
<script>
const CLE = {cle};
function lire() {{ try {{ return JSON.parse(localStorage.getItem(CLE) || "{{}}"); }}
  catch (e) {{ return {{}}; }} }}
function ecrire(v) {{ try {{ localStorage.setItem(CLE, JSON.stringify(v)); }} catch (e) {{}} }}
function maj() {{
  const etat = lire(); let n = 0;
  document.querySelectorAll(".mail").forEach(c => {{
    const ok = !!etat[c.dataset.id]; c.classList.toggle("fait", ok);
    c.querySelector("input").checked = ok; if (ok) n++;
  }});
  document.getElementById("compteur").textContent =
    n + " / " + document.querySelectorAll(".mail").length + " envoyés";
}}
document.addEventListener("change", e => {{
  if (!e.target.matches("input[type=checkbox]")) return;
  const etat = lire(); etat[e.target.closest(".mail").dataset.id] = e.target.checked;
  ecrire(etat); maj();
}});
document.addEventListener("click", async e => {{
  const b = e.target.closest("button[data-copie]"); if (!b) return;
  const t = b.closest(".mail").querySelector("[data-champ=" + b.dataset.copie + "]");
  try {{ await navigator.clipboard.writeText(t.textContent); }}
  catch (err) {{ const r = document.createRange(); r.selectNodeContents(t);
    const s = getSelection(); s.removeAllRanges(); s.addRange(r);
    document.execCommand("copy"); s.removeAllRanges(); }}
  const avant = b.textContent; b.textContent = "Copié";
  setTimeout(() => b.textContent = avant, 1200);
}});
maj();
</script>
</body>
</html>
"""

CARTE = """<section class="mail" data-id="{id}">
  <div class="tete"><span class="num">{num}.</span>
    <span class="nom">{nom}</span>
    <span class="meta">{meta}</span></div>
  <div class="meta">À : <span data-champ="to">{to}</span></div>
  <div class="objet">Objet : <span data-champ="subject">{subject}</span></div>
  <details><summary>Voir le message</summary><pre data-champ="body">{body}</pre></details>
  <div class="actions">
    <a class="btn principal" href="{mailto}">Ouvrir dans Outlook</a>
    <button data-copie="to">Copier l'adresse</button>
    <button data-copie="subject">Copier l'objet</button>
    <button data-copie="body">Copier le message</button>
    <label class="envoye"><input type="checkbox"> Envoyé</label>
  </div>
</section>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("lot", help="JSON list of {to, subject, body}")
    ap.add_argument("sortie")
    ap.add_argument("--titre", default="Emails à envoyer")
    args = ap.parse_args()
    expediteur = os.environ.get("EXPEDITEUR", "")

    mails = json.loads(Path(args.lot).read_text(encoding="utf-8"))
    sortie = Path(args.sortie)
    dossier_eml = sortie / "eml"
    dossier_eml.mkdir(parents=True, exist_ok=True)

    fichiers, cartes = [], []
    for i, m in enumerate(mails, 1):
        nom_affiche = m.get("subject", "").split(" : ")[0] or m["to"]
        f = dossier_eml / f"{i:02d}-{_slug(nom_affiche)}.eml"
        ecrire_eml(m, expediteur, f)
        fichiers.append(f)
        meta = " · ".join(
            x
            for x in (
                f"panneau {m['panneau']}" if m.get("panneau") else "",
                m.get("tel", ""),
            )
            if x
        )
        cartes.append(
            CARTE.format(
                id=html.escape(m["to"]),
                num=i,
                nom=html.escape(nom_affiche),
                meta=html.escape(meta),
                to=html.escape(m["to"]),
                subject=html.escape(m["subject"]),
                body=html.escape(m["body"]),
                mailto=html.escape(_mailto(m)),
            )
        )

    with zipfile.ZipFile(sortie / "emails_outlook.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in fichiers:
            z.write(f, f.name)

    sous_titre = f"Expéditeur : {html.escape(expediteur)}." if expediteur else ""
    (sortie / "envoi.html").write_text(
        PAGE.format(
            titre=html.escape(args.titre),
            sous_titre=sous_titre,
            cartes="\n".join(cartes),
            cle=json.dumps("envoi-" + _slug(args.titre)),
        ),
        encoding="utf-8",
    )
    print(f"{len(fichiers)} emails -> {sortie}")


if __name__ == "__main__":
    main()
