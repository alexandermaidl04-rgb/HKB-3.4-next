"""IDS-Connect (Version 2.5, ITEK): HBK als „Shop“ für KWP. KWP öffnet die Adresse im Browserfenster (Aktion WKE bzw. AS),
der Benutzer wählt Leistungen, HBK schickt den Warenkorb als XML per Formular an die HOOK-URL von KWP zurück.
Quelle: IDS-Schnittstelle 2.5 (itek.de). Die Positionen entsprechen den Leistungen aus HBK."""
import base64
import html
import re
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import escape as xesc

from . import assets
from .calc import berechne_leistung
from .db import DB
from .util import fmt_zeit, now_iso, parse_zahl, zahl

VERSIONEN = ["2.0", "2.1", "2.2", "2.3", "2.5"]
# HBK-Einheit -> Code der IDS-Codeliste „Mengeneinheiten“ (nicht abbildbare Einheiten -> PCE = Stück)
QU = {"m²": "MTK", "m2": "MTK", "qm": "MTK", "m³": "MTQ", "m3": "MTQ", "cbm": "MTQ", "m": "MTR", "lfm": "MTR", "stk": "PCE", "st": "PCE",
      "kg": "KGM", "t": "TNE", "l": "LTR", "satz": "SET", "paar": "PR", "cm": "CMT", "mm": "MMT", "g": "GRM"}


def mengeneinheit(einheit):
    return QU.get((einheit or "").strip().lower(), "PCE")


def _d(x, n=2):
    return f"{float(x):.{n}f}"


# --- Formulardaten ------------------------------------------------------------------
def parse_formdaten(content_type, body, query=""):
    """multipart/form-data (so ruft KWP auf), urlencoded und Query -> {name: [werte]}"""
    out = {}
    for k, v in parse_qs(query, keep_blank_values=True).items():
        out.setdefault(k, []).extend(v)
    ct = content_type or ""
    if ct.lower().startswith("multipart/form-data"):
        m = re.search(r'boundary="?([^";]+)"?', ct, re.I)
        if m:
            grenze = ("--" + m.group(1)).encode()
            for teil in body.split(grenze):
                teil = teil.lstrip(b"\r\n")
                if not teil or teil.startswith(b"--"):
                    continue
                kopf, _, wert = teil.partition(b"\r\n\r\n")
                n = re.search(rb'name="([^"]*)"', kopf)
                if n:
                    if wert.endswith(b"\r\n"):
                        wert = wert[:-2]
                    try:
                        text = wert.decode("utf-8")
                    except UnicodeDecodeError:
                        text = wert.decode("cp1252", errors="replace")
                    out.setdefault(n.group(1).decode("utf-8", "replace"), []).append(text)
    elif body:
        try:
            text = body.decode("utf-8")
        except UnicodeDecodeError:
            text = body.decode("cp1252", errors="replace")
        for k, v in parse_qs(text, keep_blank_values=True).items():
            out.setdefault(k, []).extend(v)
    return out


def erster(d, name, default=""):
    v = d.get(name)
    return v[0] if v else default


# --- Warenkorb-XML --------------------------------------------------------------------
def leistungen_fuer_katalog(db, filter_text="", nr_exakt=""):
    """-> Liste von Leistungen mit Preisen für Katalog/Warenkorb (nur nicht archivierte)."""
    out = []
    for l in db.q("SELECT l.*, o.name ordner FROM leistungen l LEFT JOIN ordner o ON o.id=l.ordner_id WHERE l.archiviert=0 "
                  "ORDER BY o.name COLLATE NOCASE, l.bezeichnung COLLATE NOCASE"):
        hay = f"{l['nr']} {l['bezeichnung']} {l['ordner'] or ''}".lower()
        if nr_exakt and l["nr"].lower() != nr_exakt.lower():
            continue
        if filter_text and not all(t in hay for t in filter_text.lower().split()):
            continue
        z = berechne_leistung(db, l["id"], 1.0)
        mat = ", ".join(m["bezeichnung"] for m in z["material"])
        out.append({"id": l["id"], "nr": l["nr"], "bez": l["bezeichnung"], "einheit": l["einheit"], "ordner": l["ordner"] or "",
                    "vk": z["summe"], "ek": z["summe_ek"], "stunden": z["stunden"], "beschreibung": l["beschreibung"] or "",
                    "material": mat, "warnung": bool(z["warnungen"])})
    return out


def langtext(it):
    teile = [it["beschreibung"].strip()] if it["beschreibung"].strip() else []
    if it["stunden"]:
        teile.append(f"Zeitansatz: {fmt_zeit(it['stunden'])} je {it['einheit']}")
    if it["material"]:
        teile.append(f"Material: {it['material']}")
    return "\n".join(teile)


def warenkorb_xml(positionen, version="2.5", firma="", mwst=19.0, preisart="vk"):
    """positionen: [(leistung_dict, menge)] -> XML-Text (Struktur Warenkorb/WarenkorbInfo/Order/OrderItem nach IDS 2.5)."""
    jetzt = now_iso()
    x = ['<?xml version="1.0" encoding="UTF-8"?>', "<Warenkorb>", "<WarenkorbInfo>", f"<Date>{jetzt[:10]}</Date>", f"<Time>{jetzt[11:19]}</Time>",
         "<RueckgabeKZ>Warenkorbrückgabe</RueckgabeKZ>", f"<Version>{xesc(version)}</Version>", "</WarenkorbInfo>", "<Order>",
         "<OrderInfo>", "<ModeOfShipment>Abholung</ModeOfShipment>", "<Cur>EUR</Cur>", "</OrderInfo>"]
    if firma:
        x += ["<SupplierInfo>", "<Address>", f"<Name1>{xesc(firma[:40])}</Name1>", "</Address>", "</SupplierInfo>"]
    for it, menge in positionen:
        ep = it["ek"] if preisart == "ek" else it["vk"]
        x += ["<OrderItem>", "<ItemChara>normal</ItemChara>", f"<RefItems><Supplier>{it['id']}</Supplier></RefItems>",
              f"<ArtNo>{xesc(it['nr'][:15])}</ArtNo>", f"<Qty>{_d(menge, 2)}</Qty>", f"<QU>{mengeneinheit(it['einheit'])}</QU>",
              f"<Kurztext>{xesc(it['bez'][:100])}</Kurztext>"]
        lt = langtext(it) + ("" if mengeneinheit(it["einheit"]) != "PCE" or it["einheit"].lower() in ("stk", "st") else f"\nEinheit: {it['einheit']}")
        if lt.strip():
            x.append(f"<Langtext>{xesc(lt.strip())}</Langtext>")
        x += [f"<OfferPrice>{_d(ep, 4)}</OfferPrice>", f"<NetPrice>{_d(ep * menge, 4)}</NetPrice>", "<PriceBasis>1.00</PriceBasis>",
              f"<VAT>{_d(mwst, 2)}</VAT>", "<Divers>false</Divers>", "</OrderItem>"]
    x += ["</Order>", "</Warenkorb>"]
    return "\n".join(x)


def login_xml(pw_noetig):
    return ("<Logininformationen><Kundennummer_erforderlich>false</Kundennummer_erforderlich><Benutzername_erforderlich>false</Benutzername_erforderlich>"
            f"<Passwort_erforderlich>{'true' if pw_noetig else 'false'}</Passwort_erforderlich></Logininformationen>")


def versionen_xml():
    return "<Schnittstellenversionen>" + "".join(f"<Version>{v}</Version>" for v in VERSIONEN) + "</Schnittstellenversionen>"


# --- HTML ------------------------------------------------------------------------------------
CSS = ("body{font-family:Segoe UI,Arial,sans-serif;margin:0;background:#fbf8f4;color:#2b2b2b}header{background:#fff;border-bottom:4px solid #e8731a;padding:10px 18px;"
       "display:flex;align-items:center;gap:16px}header h1{font-size:20px;margin:0}main{padding:16px 18px}table{border-collapse:collapse;width:100%;background:#fff}"
       "th{background:#f1e9e0;text-align:left;padding:6px 8px;font-size:13px}td{padding:6px 8px;border-top:1px solid #eee;font-size:14px}tr.ordner td{background:#fdebd9;"
       "color:#c25a0c;font-weight:bold}input[type=number]{width:70px}input[type=search]{width:320px;padding:6px;font-size:15px}.r{text-align:right}"
       "button{background:#e8731a;color:#fff;border:0;padding:10px 18px;font-size:15px;font-weight:bold;border-radius:4px;cursor:pointer}button.s{background:#999}"
       ".hint{color:#777;font-size:13px;margin:8px 0}.warn{color:#b00020}")


def _seite(titel, inhalt):
    logo = base64.b64encode(assets.daten("logo_header.png")).decode()
    return (f'<!DOCTYPE html><html lang="de"><head><meta charset="utf-8"><title>{html.escape(titel)}</title><style>{CSS}</style></head><body>'
            f'<header><img src="data:image/png;base64,{logo}" height="48" alt="Logo"><h1>{html.escape(titel)}</h1></header><main>{inhalt}</main></body></html>')


def katalog_html(items, p, preisart, fehler=""):
    hid = "".join(f'<input type="hidden" name="{k}" value="{html.escape(p.get(k, ""), True)}">' for k in ("hookurl", "target", "version", "pw_kunde", "action"))
    zeilen, ordner = [], None
    for it in items:
        if it["ordner"] != ordner:
            ordner = it["ordner"]
            zeilen.append(f'<tr class="ordner"><td colspan="7">{html.escape(ordner or "Ohne Ordner")}</td></tr>')
        ep = it["ek"] if preisart == "ek" else it["vk"]
        w = ' <span class="warn" title="Die Mengen enthalten Projektparameter – der Preis ist hier unvollständig">⚠</span>' if it["warnung"] else ""
        zeilen.append(f'<tr class="pos" data-t="{html.escape((it["nr"] + " " + it["bez"] + " " + it["ordner"]).lower(), True)}">'
                      f'<td><input type="checkbox" name="sel" value="{it["id"]}"></td><td>{html.escape(it["nr"])}</td><td>{html.escape(it["bez"])}{w}</td>'
                      f'<td>{html.escape(it["einheit"])}</td><td class="r">{zahl(ep)} €</td><td class="r">{fmt_zeit(it["stunden"])}</td>'
                      f'<td><input type="number" name="menge_{it["id"]}" value="1" min="0.01" step="any"></td></tr>')
    art = "EK netto" if preisart == "ek" else "VK netto"
    if not zeilen:
        zeilen.append('<tr><td colspan="7">Keine Leistungen gefunden.</td></tr>')
    inh = (f'{"<p class=warn>" + html.escape(fehler) + "</p>" if fehler else ""}<form method="post" action="/ids/uebergabe" accept-charset="utf-8">{hid}'
           f'<p><input type="search" id="q" placeholder="Leistung suchen …" value="{html.escape(p.get("searchterm", ""), True)}" onkeyup="f()"> '
           f'<button type="submit">✓ Ausgewählte in KWP übernehmen</button> <button type="button" class="s" onclick="window.close()">Abbrechen</button></p>'
           f'<p class="hint">Preis je Einheit: EP {art}. Menge 1 empfohlen – die Menge stellst du in KWP ein. Der Zeitansatz steht im Langtext.</p>'
           f'<table><tr><th></th><th>Nr.</th><th>Leistung</th><th>Einheit</th><th class="r">EP ({art})</th><th class="r">Zeit je Einheit</th><th>Menge</th></tr>{"".join(zeilen)}</table></form>'
           '<script>function f(){var q=document.getElementById("q").value.toLowerCase().split(" ");document.querySelectorAll("tr.pos").forEach(function(r){var t=r.dataset.t;'
           'r.style.display=q.every(function(w){return t.indexOf(w)>=0})?"":"none"})}f();</script>')
    return _seite("HBK Leistungskatalog", inh)


def uebergabe_html(xml, hookurl, target):
    ziel = "_top" if not target or target.upper() == "TOP" else target
    return _seite("Übergabe an KWP", f'<p>Die Leistungen werden an KWP übergeben …</p><form id="r" method="post" action="{html.escape(hookurl, True)}" '
                  f'enctype="multipart/form-data" target="{html.escape(ziel, True)}" accept-charset="utf-8"><textarea name="warenkorb" style="display:none">{html.escape(xml)}</textarea>'
                  '<button type="submit">Jetzt an KWP übergeben</button></form><script>document.getElementById("r").submit();</script>')


# --- Server -----------------------------------------------------------------------------------
def _handler(db_path):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, *a):
            pass

        def _senden(self, text, typ="text/html", code=200):
            b = text.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", f"{typ}; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def _verarbeite(self, methode):
            teile = urlsplit(self.path)
            laenge = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(laenge) if laenge else b""
            p = parse_formdaten(self.headers.get("Content-Type"), body, teile.query)
            db = DB(db_path)
            try:
                if teile.path in ("", "/"):
                    return self._senden(_seite("HBK IDS-Katalog", "<p>Der IDS-Katalog von HBK läuft. Adresse für KWP: <b>/ids</b></p>"))
                if teile.path == "/ids/test-hook":                          # Testempfänger (statt KWP)
                    xml = erster(p, "warenkorb")
                    return self._senden(_seite("Testempfänger – Warenkorb empfangen", f'<p>Folgender Warenkorb wäre an KWP übergeben worden:</p><pre style="background:#fff;padding:10px;'
                                              f'overflow:auto">{html.escape(xml or "(leer)")}</pre><p class="hint">Dieses Fenster kann geschlossen werden.</p>'))
                if teile.path not in ("/ids", "/ids/", "/ids/uebergabe"):
                    return self._senden(_seite("Nicht gefunden", "<p>Diese Seite gibt es nicht.</p>"), code=404)
                pw = db.get_setting("pw_ids", "")
                aktion = erster(p, "action").upper()
                if aktion == "SV":
                    return self._senden(versionen_xml(), "text/xml")
                if aktion == "LI":
                    return self._senden(login_xml(bool(pw)), "text/xml")
                if pw and erster(p, "pw_kunde") != pw:
                    return self._senden(_seite("Anmeldung", '<p class="warn">Anmeldung fehlgeschlagen: Das Passwort stimmt nicht.</p>'), code=401)
                preisart = db.get_setting("ids_preis", "vk")
                version = erster(p, "version") if erster(p, "version") in VERSIONEN else "2.5"
                pp = {k: erster(p, k) for k in ("hookurl", "target", "pw_kunde", "action", "searchterm")}
                pp["version"] = version
                if teile.path == "/ids/uebergabe":
                    if not pp["hookurl"]:
                        return self._senden(_seite("Fehler", '<p class="warn">Es wurde keine Rücksprungadresse (HOOK-URL) von KWP übergeben.</p>'), code=400)
                    auswahl = []
                    alle = {it["id"]: it for it in leistungen_fuer_katalog(db)}
                    for sid in p.get("sel", []):
                        if sid.isdigit() and int(sid) in alle:
                            try:
                                m = parse_zahl(erster(p, f"menge_{sid}", "1"))
                            except ValueError:
                                m = 1.0
                            auswahl.append((alle[int(sid)], m if m > 0 else 1.0))
                    if not auswahl:
                        return self._senden(katalog_html(list(alle.values()), pp, preisart, "Bitte mindestens eine Leistung ankreuzen."))
                    xml = warenkorb_xml(auswahl, version, db.get_setting("firma", ""), parse_zahl(db.get_setting("mwst", "19")), preisart)
                    return self._senden(uebergabe_html(xml, pp["hookurl"], pp["target"]))
                if aktion in ("WKS", "HLS"):
                    return self._senden(_seite("Nicht unterstützt", "<p>HBK ist ein Leistungskatalog und nimmt keine Bestellungen/Warenkörbe entgegen.</p>"))
                items = leistungen_fuer_katalog(db, erster(p, "searchterm"), erster(p, "ghnummer") if aktion == "ADL" else "")
                return self._senden(katalog_html(items, pp, preisart))
            except Exception as e:                                           # Fehler im Browserfenster anzeigen (laut Spezifikation)
                return self._senden(_seite("Fehler", f'<p class="warn">Fehler im HBK-Katalog: {html.escape(str(e))}</p>'), code=500)
            finally:
                db.close()

        def do_GET(self):
            self._verarbeite("GET")

        def do_POST(self):
            self._verarbeite("POST")
    return H


class IdsServer:
    def __init__(self, db_path, port=8765, netzwerk=False):
        self.db_path, self.port, self.netzwerk, self.httpd, self.thread = db_path, int(port), bool(netzwerk), None, None

    def start(self):
        self.httpd = ThreadingHTTPServer(("0.0.0.0" if self.netzwerk else "127.0.0.1", self.port), _handler(self.db_path))
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None

    @property
    def laeuft(self):
        return self.httpd is not None

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}/ids"

    def test_url(self):
        return f"{self.url}?action=WKE&version=2.5&hookurl=http://127.0.0.1:{self.port}/ids/test-hook&target=TOP"

    def browser_test(self):
        webbrowser.open(self.test_url())
