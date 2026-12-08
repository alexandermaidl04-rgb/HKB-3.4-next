"""Eingangsrechnungen: PDF/E-Rechnung analysieren (Lieferant, Nr., Datum, Beträge, Positionen), Artikel zuordnen, speichern, Übersichten importieren."""
import difflib
import os
import re
import shutil
import unicodedata
from datetime import datetime

from .db import data_dir
from .util import now_iso, parse_zahl, today_iso

BETRAG = r"-?\d{1,3}(?:\.\d{3})*,\d{2}(?!\d)|-?\d+,\d{2}(?!\d)"
GELD = rf"(?<![\d,.])(?:{BETRAG})(?!\s*%)"            # Betrag, aber kein Prozentwert (Rabatt „5,00 %“)
EINHEITEN = (r"Stk\.?|St\.?|Stück|m²|m2|qm|m³|m3|cbm|lfm|lfdm|lm|mm|cm|m|kg|t|l|ltr|Pkt|Pak|Pack|Pck|Rolle|Rol|VE|Sack|Paar|Satz|Std|h|Psch|"
             r"Dose|Eimer|Karton|Ktn|Bund|Bd|Pal|Plt|Fl|Tafel|Platte")
EINHEIT_NORM = {"st": "Stk", "stk": "Stk", "stück": "Stk", "qm": "m²", "m2": "m²", "m3": "m³", "cbm": "m³", "lfdm": "lfm", "lm": "lfm",
                "std": "h", "ltr": "l", "pck": "Pack", "pak": "Pack", "rol": "Rolle", "ktn": "Karton", "bd": "Bund", "plt": "Pal"}
FIRMA_WORTE = r"GmbH|mbH|\bAG\b|\bKG\b|\bOHG\b|e\.\s?K\.|\bUG\b|\bGbR\b|& ?Co|Handels|Baustoff|Holz|Zimmerei|Großhandel"
SUMMENZEILE = re.compile(r"(?i)\b(zwischensumme|nettobetrag|netto\s*summe|summe\s+netto|gesamt\s*netto|mwst|ust\b|umsatzsteuer|mehrwertsteuer|bruttobetrag|"
                         r"rechnungsbetrag|gesamtbetrag|endbetrag|zahlbetrag|übertrag|summe\b|gesamtsumme|skonto|zu zahlen)")


def parse_betrag(s):
    t = str(s).strip().replace(" ", "")
    neg = t.startswith("-") or t.endswith("-")
    v = float(t.strip("-").replace(".", "").replace(",", "."))
    return -v if neg else v


def datum_iso(s):
    s = (s or "").strip()
    for fmt in ("%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    return ""


def lese_pdf_text(pfad):
    """Text mit erhaltener Spaltenanordnung (Layout-Modus); gescannte PDFs oder Fotos ohne Text werden abgelehnt."""
    try:
        from pypdf import PdfReader
    except ImportError:
        raise ValueError("Für das Einlesen von PDF-Rechnungen wird das Paket 'pypdf' benötigt.")
    r = PdfReader(pfad)
    teile = []
    for p in r.pages:
        try:
            t = p.extract_text(extraction_mode="layout")
        except TypeError:
            t = p.extract_text()
        teile.append(t or "")
    text = unicodedata.normalize("NFC", "\n".join(teile))
    if len(text.strip()) < 40:
        raise ValueError("Die Rechnung enthält keinen auswählbaren Text (gescannt oder als Foto gespeichert). Texterkennung (OCR) ist nicht eingebaut.\n\n"
                         "Bitte „Manuell erfassen“ nutzen (das Foto/Scan lässt sich als Beleg anhängen) oder die Rechnung als E-Rechnung/PDF "
                         "direkt vom Lieferanten verwenden.")
    return text


def _finde(text, muster, flags=re.I):
    for m in muster:
        r = re.search(m, text, flags)
        if r:
            return r
    return None


def _lieferant(text, eigene_firma=""):
    zeilen = [z.strip() for z in text.split("\n")[:45] if z.strip()]
    eigen = re.sub(r"\W", "", (eigene_firma or "").lower())

    def fremd(z):
        return not (eigen and eigen in re.sub(r"\W", "", z.lower()))
    for z in zeilen[:25]:                                                  # Absenderzeile: „Firma · Straße · PLZ Ort“
        if re.search(r"\d{5}", z) and re.search(r"\s[·|\-–•]\s", z) and fremd(z):
            name = re.split(r"\s[·|\-–•]\s", z)[0].strip()
            if 3 <= len(name) <= 60 and not re.search(r"\d{5}", name):
                return name
    for z in zeilen[:15]:
        z2 = re.sub(r"\s{2,}.*$", "", z)
        if re.search(FIRMA_WORTE, z2) and fremd(z) and not re.search(r"(?i)rechnung|kunde|lieferschein", z2) and len(z2) <= 70:
            return z2.strip()
    return re.sub(r"\s{2,}.*$", "", zeilen[0]) if zeilen else ""


def analysiere_text(text, eigene_firma=""):
    text = unicodedata.normalize("NFC", text)
    warn = []
    d = {"lieferant": _lieferant(text, eigene_firma), "ustid": "", "nr": "", "datum": "", "netto": None, "ust": None, "brutto": None,
         "ust_zeilen": [], "positionen": [], "warnungen": warn, "text": text, "quelle": "PDF-Text"}
    m = _finde(text, [r"USt\.?[\s\-]*Id(?:\.?[\s\-]*Nr\.?|entnummer)?\.?\s*[:.]?\s*(DE\s?\d{9})", r"\b(DE\s?\d{9})\b"])
    if m:
        d["ustid"] = m.group(1).replace(" ", "")
    m = _finde(text, [r"(?:Rechnungs?[\s\-]*(?:nummer|nr\.?)|Rechnung\s+Nr\.?|Belegnummer|Beleg[\s\-]*Nr\.?|Invoice\s*(?:No\.?|Number)|RE[\s\-]*Nr\.?)\s*[:#.]?\s*([A-Za-z0-9][A-Za-z0-9\-/_.]{1,24})",
                      r"(?im)^\s*Rechnung\s+([A-Za-z0-9][A-Za-z0-9\-/_.]{2,24})\s*$"])
    if m:
        d["nr"] = m.group(1).strip(".")
    m = _finde(text, [r"(?:Rechnungs?[\s\-]*datum|Belegdatum|Rechnung\s+vom|Ausstellungsdatum|Datum)\s*[:.]?\s*(\d{1,2}\.\d{1,2}\.\d{2,4})"]) or \
        re.search(r"(\d{1,2}\.\d{1,2}\.\d{4})", text)
    if m:
        d["datum"] = datum_iso(m.group(1))

    def betrag_nach(muster):
        r = _finde(text, [rf"(?:{muster})[^\d\n\-]{{0,45}}({BETRAG})"])
        return parse_betrag(r.group(1)) if r else None
    d["netto"] = betrag_nach(r"Netto\s*(?:betrag|summe|gesamt)?|Summe\s+netto|Gesamt\s*netto|Nettowert|Warenwert|Zwischensumme")
    d["brutto"] = betrag_nach(r"Brutto\s*(?:betrag|summe)?|Gesamtbetrag|Rechnungsbetrag|Endbetrag|Zahlbetrag|Gesamtsumme|Summe\s+brutto|Zahlungsbetrag|zu zahlen")
    for z in text.split("\n"):
        mm = re.search(r"(?i)(?:MwSt\.?|USt\.?|Umsatzsteuer|Mehrwertsteuer)[^\d\n]{0,25}?(\d{1,2}(?:,\d{1,2})?)\s*%(.*)$", z) or \
             re.search(r"(?i)(\d{1,2}(?:,\d{1,2})?)\s*%\s*(?:MwSt\.?|USt\.?|Umsatzsteuer|Mehrwertsteuer)(.*)$", z)
        if not mm:
            continue
        satz = parse_zahl(mm.group(1))
        zahlen = [parse_betrag(x) for x in re.findall(BETRAG, mm.group(2))]
        basis = ust = None
        if len(zahlen) >= 2:
            a, b = zahlen[0], zahlen[1]
            basis, ust = (a, b) if abs(a * satz / 100 - b) <= max(0.05, abs(a) * 0.005) else ((b, a) if abs(b * satz / 100 - a) <= max(0.05, abs(b) * 0.005) else (a, b))
        elif len(zahlen) == 1:
            ust = zahlen[0]
        if ust is not None and not any(abs(x["satz"] - satz) < 0.01 for x in d["ust_zeilen"]):
            d["ust_zeilen"].append({"satz": satz, "netto": basis, "ust": ust})
    abschliessen(d)
    d["positionen"] = _positionen(text, warn)
    pruefe_positionen(d)
    return d


def abschliessen(d):
    """Fehlende Beträge ergänzen und die Rechnung auf Stimmigkeit prüfen (gemeinsam für PDF-Text und E-Rechnung)."""
    warn = d["warnungen"]
    for x in d["ust_zeilen"]:
        if x["netto"] is None and x["satz"] > 0:
            x["netto"] = round(x["ust"] * 100 / x["satz"], 2)
    ust_sum = round(sum(x["ust"] for x in d["ust_zeilen"]), 2) if d["ust_zeilen"] else None
    d["ust"] = ust_sum if ust_sum is not None else d.get("ust")
    if d["netto"] is None and d["brutto"] is not None and d["ust"] is not None:
        d["netto"] = round(d["brutto"] - d["ust"], 2)
        warn.append("Netto aus Brutto und Umsatzsteuer berechnet.")
    if d["brutto"] is None and d["netto"] is not None and d["ust"] is not None:
        d["brutto"] = round(d["netto"] + d["ust"], 2)
        warn.append("Brutto aus Netto und Umsatzsteuer berechnet.")
    if d["ust"] is None and d["netto"] is not None and d["brutto"] is not None:
        d["ust"] = round(d["brutto"] - d["netto"], 2)
    if len(d["ust_zeilen"]) == 1 and d["ust_zeilen"][0]["netto"] is None and d["netto"] is not None:
        d["ust_zeilen"][0]["netto"] = d["netto"]
    if len(d["ust_zeilen"]) == 1 and d["netto"] is not None and d["ust_zeilen"][0]["netto"] is not None \
            and abs(d["ust_zeilen"][0]["netto"] - d["netto"]) <= 0.05:
        d["ust_zeilen"][0]["netto"] = d["netto"]                               # aus dem Steuerbetrag zurückgerechnete Basis auf den echten Netto-Wert setzen
    if not d["ust_zeilen"] and d["ust"] is not None and d["netto"]:
        satz = min((0.0, 7.0, 19.0), key=lambda s: abs(d["netto"] * s / 100 - d["ust"]))
        d["ust_zeilen"] = [{"satz": satz, "netto": d["netto"], "ust": d["ust"]}]
    if None not in (d["netto"], d["ust"], d["brutto"]) and abs(d["netto"] + d["ust"] - d["brutto"]) > 0.05:
        warn.append(f"Netto + Umsatzsteuer ({d['netto'] + d['ust']:.2f}) stimmt nicht mit Brutto ({d['brutto']:.2f}) überein – bitte prüfen.")
    for f, n in (("nr", "Rechnungsnummer"), ("datum", "Rechnungsdatum"), ("netto", "Nettobetrag"), ("brutto", "Bruttobetrag")):
        if d[f] in ("", None):
            warn.append(f"{n} wurde nicht erkannt – bitte ergänzen.")


def pruefe_positionen(d):
    warn = d["warnungen"]
    if d["positionen"] and d["netto"] is not None:
        s = round(sum(p["summe"] for p in d["positionen"]), 2)
        if abs(s - d["netto"]) > 0.05:
            warn.append(f"Die Summe der erkannten Positionen ({s:.2f}) weicht vom Nettobetrag ({d['netto']:.2f}) ab – Positionen prüfen (Fracht, Rabatt, fehlende Zeilen?).")
    if not d["positionen"]:
        warn.append("Es wurden keine Positionen erkannt. Die Rechnung kann trotzdem für die Ausgaben gespeichert werden.")


def _positionen(text, warn):
    zeilen = text.split("\n")
    start = 0
    for i, z in enumerate(zeilen):
        if re.search(r"(?i)bezeichnung|beschreibung|artikel|leistung", z) and re.search(r"(?i)menge|anzahl|stück", z) and re.search(r"(?i)preis|betrag|gesamt|summe", z):
            start = i + 1
            break
    ende = len(zeilen)
    for i in range(start, len(zeilen)):
        if re.search(r"(?i)^\s*(zwischensumme|summe\s+netto|nettobetrag|netto\s*summe|gesamt\s*netto|übertrag)\b", zeilen[i]):
            ende = i
            break
    out = []
    ein = re.compile(rf"(?<![\w.,x×/-])(?P<menge>\d+(?:[.,]\d+)?)\s*(?P<einheit>{EINHEITEN})(?![A-Za-zäöüÄÖÜ0-9²³])")
    for z in zeilen[start:ende]:
        if not z.strip():
            continue
        money = list(re.finditer(GELD, z))
        if len(money) < 2 or (SUMMENZEILE.search(z) and not re.search(r"^\s*\d+\s+\S", z)):
            if out and len(money) == 0 and z.startswith("  ") and not SUMMENZEILE.search(z) and len(z.strip()) < 70 and not re.search(r"(?i)seite|iban|bic|telefon|www|@", z):
                out[-1]["bez"] = (out[-1]["bez"] + " " + z.strip())[:140]                       # Fortsetzungszeile der Bezeichnung
            continue
        summe, ep = parse_betrag(money[-1].group()), parse_betrag(money[-2].group())
        kopf = z[:money[-2].start()]
        mq = None
        for mm in ein.finditer(kopf):
            mq = mm                                                            # letztes Paar vor den Preisen = Mengenspalte
        if mq:
            menge = parse_zahl(mq.group("menge"))
            einheit = EINHEIT_NORM.get(mq.group("einheit").lower().rstrip("."), mq.group("einheit").rstrip("."))
            vorn = kopf[:mq.start()]
        else:
            mn = re.search(r"(?<![\w.,x×/-])(\d+(?:[.,]\d+)?)\s*$", kopf.rstrip())
            if not mn:
                continue
            menge, einheit, vorn = parse_zahl(mn.group(1)), "", kopf[:mn.start()]
        nr = ""
        mm = re.match(r"^\s*(?:\d{1,3}[.)]?\s+)?(?=\S*\d|[A-Z0-9\-./]{3,}\s{2})([A-Za-z0-9][A-Za-z0-9\-./]{2,19})\s{2,}(.*)$", vorn)
        if mm:
            nr, bez = mm.group(1), mm.group(2)
        else:
            bez = re.sub(r"^\s*\d{1,3}[.)]?\s+", "", vorn)
        bez = re.sub(r"\s+", " ", bez).strip(" -|")
        if not bez and not nr:
            continue
        rab = None
        mr = re.search(r"(-?\d{1,2}(?:,\d+)?)\s*%", z[money[-2].end():money[-1].start()])
        if mr:
            rab = abs(parse_zahl(mr.group(1)))
        hinweis = ""
        erwartet = round(menge * ep * (1 - (rab or 0) / 100), 2)
        if menge and abs(erwartet - summe) > max(0.02, abs(summe) * 0.01):
            if rab is None and menge * ep > 0 and 0 < summe < menge * ep:
                rab = round((1 - summe / (menge * ep)) * 100, 2)
                hinweis = f"Rabatt {rab:.2f} % aus Summe errechnet"
            else:
                hinweis = "Menge × Preis ergibt nicht die Summe – prüfen"
        out.append({"pos": len(out) + 1, "artikelnr": nr, "bez": bez, "menge": menge, "einheit": einheit, "ep": ep, "rabatt": rab,
                    "summe": summe, "ep_eff": round(summe / menge, 4) if menge else ep, "hinweis": hinweis})
    return out


def analysiere_datei(pfad, eigene_firma=""):
    """PDF (mit eingebettetem ZUGFeRD-XML oder Text) oder XML (XRechnung) -> Rechnungsdaten."""
    from . import erechnung
    ext = os.path.splitext(pfad)[1].lower()
    if ext == ".xml":
        with open(pfad, "rb") as f:
            return erechnung.parse_xml(f.read())
    if ext in (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"):
        raise ValueError("Das ist ein Bild (Foto/Scan). Texterkennung (OCR) ist nicht eingebaut.\n\nBitte „Manuell erfassen“ nutzen und das Bild als Beleg anhängen.")
    xml = erechnung.xml_aus_pdf(pfad) if ext == ".pdf" else None
    if xml:
        d = erechnung.parse_xml(xml)
        if d:
            return d
    return analysiere_text(lese_pdf_text(pfad), eigene_firma)


# --- Zuordnung zu Stammdaten ---------------------------------------------------------------------
def _norm(s):
    return re.sub(r"[^a-z0-9äöüß]+", "", (s or "").lower())


def finde_artikel(db, lieferant, pos):
    """-> (artikel_row | None, 'sicher' | 'ähnlich' | '')"""
    nr = (pos.get("artikelnr") or "").strip()
    if nr:
        for r in db.q("SELECT * FROM artikel WHERE archiviert=0 AND stamm=1 AND (lower(lief_nr)=lower(?) OR lower(nr)=lower(?) OR (barcode<>'' AND barcode=?))", (nr, nr, nr)):
            if not lieferant or not r["lieferant"] or not r["lief_nr"] or db._norm_name(r["lieferant"]) == db._norm_name(lieferant):
                return r, "sicher"
    bez = _norm(pos.get("bez"))
    if not bez:
        return None, ""
    beste, rest = None, 0.0
    for r in db.q("SELECT * FROM artikel WHERE archiviert=0 AND stamm=1"):
        q = difflib.SequenceMatcher(None, bez, _norm(r["bezeichnung"])).ratio()
        if r["lieferant"] and lieferant and db._norm_name(r["lieferant"]) == db._norm_name(lieferant):
            q += 0.05
        if q > rest:
            beste, rest = r, q
    return (beste, "ähnlich") if beste is not None and rest >= 0.82 else (None, "")


def vorschlaege(db, daten):
    """Ergänzt jede Position um Zuordnung, Aktion (preis | neu | ignorieren), aktuellen Preis und Auswahl."""
    for p in daten["positionen"]:
        a, sicher = finde_artikel(db, daten["lieferant"], p)
        p["artikel_id"], p["zuordnung"] = (a["id"], sicher) if a else (None, "")
        p["aktion"] = "preis" if a else "neu"
        p["alt"] = db.preis_at(a["id"], daten.get("datum") or today_iso())[0] if a else None
        p["use"] = True
    return daten


# --- Speichern ------------------------------------------------------------------------------------
def rechnung_vorhanden(db, partner, nr, richtung="E"):
    return bool(nr) and db.one("SELECT 1 FROM rechnungen WHERE richtung=? AND partner=? AND nr=?", (richtung, partner, nr)) is not None


def _ust_zeilen(netto, ust, zeilen=None):
    if zeilen:
        return [(float(z["satz"]), float(z["netto"] if z.get("netto") is not None else 0), float(z["ust"])) for z in zeilen]
    if netto and ust is not None:
        return [(min((0.0, 7.0, 19.0), key=lambda s: abs(netto * s / 100 - ust)), netto, ust)]
    return [(0.0, netto or 0.0, ust or 0.0)] if (netto or ust) else []


def beleg_ablegen(pfad, datum, partner, nr):
    """Kopiert die Belegdatei (PDF/Foto) in den HBK-Datenordner. -> neuer Pfad"""
    ziel_dir = os.path.join(data_dir(), "rechnungen", (datum or "0000")[:4])
    os.makedirs(ziel_dir, exist_ok=True)
    ext = os.path.splitext(pfad)[1].lower() or ".pdf"
    ziel = os.path.join(ziel_dir, re.sub(r"[^\w\-.]+", "_", f"{datum}_{partner[:30]}_{nr}") + ext)
    shutil.copyfile(pfad, ziel)
    return ziel


def speichern(db, d, positionen, pdf_pfad=None, projekt_id=None, ordner_id=None, bemerkung="", richtung="E"):
    """Speichert Rechnung + Positionen und führt je Position die gewählte Aktion in den Stammdaten aus.
    -> {'rechnung_id', 'angepasst', 'neu', 'ignoriert'}"""
    partner = (d.get("lieferant") or "").strip()
    if not partner:
        raise ValueError("Bitte den Lieferanten eintragen.")
    datum = d.get("datum") or ""
    if not datum:
        raise ValueError("Bitte das Rechnungsdatum eintragen (TT.MM.JJJJ).")
    if rechnung_vorhanden(db, partner, d.get("nr", ""), richtung):
        raise ValueError(f"Die Rechnung {d['nr']} von {partner} ist bereits importiert.")
    lid = db.lieferant_anlegen(partner, d.get("ustid", "")) if richtung == "E" else None
    datei = beleg_ablegen(pdf_pfad, datum, partner, d.get("nr", "")) if pdf_pfad and os.path.exists(pdf_pfad) else ""
    netto, ust = float(d.get("netto") or 0), float(d.get("ust") or 0)
    brutto = float(d.get("brutto") if d.get("brutto") is not None else netto + ust)
    rid = db.x("INSERT INTO rechnungen(richtung,partner_id,partner,nr,datum,netto,ust,brutto,projekt_id,datei,bemerkung,quelle,importiert) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (richtung, lid, partner, d.get("nr", ""), datum, netto, ust, brutto, projekt_id, datei, bemerkung, d.get("quelle", "Manuell") if datei or positionen else "Manuell", now_iso()))
    for satz, n, u in _ust_zeilen(netto, ust, d.get("ust_zeilen")):
        db.x("INSERT INTO rechnungs_ust(rechnung_id,satz,netto,ust) VALUES(?,?,?,?)", (rid, satz, n, u))
    res = {"rechnung_id": rid, "angepasst": 0, "neu": 0, "ignoriert": 0}
    for p in positionen:
        aktion, aid = (p.get("aktion") if p.get("use", True) else "ignorieren"), None
        preis = round(float(p.get("ep_eff") or p.get("ep") or 0), 4)
        if aktion == "preis" and p.get("artikel_id"):
            aid = p["artikel_id"]
            db.preis_setzen(aid, datum, preis)
            if p.get("artikelnr") and not db.one("SELECT lief_nr FROM artikel WHERE id=?", (aid,))["lief_nr"]:
                db.x("UPDATE artikel SET lief_nr=? WHERE id=?", (p["artikelnr"], aid))
            res["angepasst"] += 1
        elif aktion == "neu":
            aid = db.artikel_anlegen("", p.get("bez") or p.get("artikelnr") or "Artikel", p.get("einheit") or "Stk", partner, "", None, None, "",
                                     ordner_id, None, preis, datum, 1, "Rechnung", "", p.get("artikelnr", ""))
            res["neu"] += 1
        else:
            aktion = "ignorieren"
            res["ignoriert"] += 1
        db.x("INSERT INTO rechnungspositionen(rechnung_id,pos,artikelnr,bezeichnung,menge,einheit,ep_netto,rabatt,summe_netto,artikel_id,aktion) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
             (rid, p.get("pos"), p.get("artikelnr", ""), p.get("bez", ""), p.get("menge"), p.get("einheit", ""), preis, p.get("rabatt"), p.get("summe"), aid, aktion))
    return res


# --- Übersichten (CSV/Excel, z. B. Export aus Lexware) -----------------------------------------------------
FELDER = [("datum", "Rechnungs-/Belegdatum", True, ["belegdatum", "rechnungsdatum", "datum", "buchungsdatum"]),
          ("partner", "Lieferant / Kunde", True, ["lieferant", "kontakt", "kunde", "name", "firma", "empfänger", "absender", "partner"]),
          ("nr", "Rechnungs-/Belegnummer", False, ["belegnummer", "rechnungsnummer", "rechnungsnr", "beleg-nr", "belegnr", "nummer", "rechnung"]),
          ("typ", "Belegtyp (Ausgabe / …minderung / Einnahme)", False, ["belegtyp", "typ", "belegart", "art"]),
          ("netto", "Nettobetrag", False, ["nettobetrag", "netto", "gesamt netto", "summe netto"]),
          ("ust", "Umsatzsteuer (Betrag)", False, ["umsatzsteuer", "steuerbetrag", "mwst-betrag", "ust-betrag", "mehrwertsteuer", "vorsteuer"]),
          ("brutto", "Bruttobetrag (inkl. Steuer)", False, ["gesamtbetrag", "bruttobetrag", "brutto", "gesamt brutto", "betrag", "summe brutto"]),
          ("satz", "Steuersatz / Steuerart", False, ["steuersatz", "steuerart", "steuer", "mwst-satz", "ust-satz", "satz", "mwst"])]


def vorschlag_spalten(kopf):
    low = [k.lower().strip() for k in kopf]
    m, benutzt = {}, set()
    for key, _, _, hinweise in FELDER:
        for h in hinweise:
            i = next((i for i, k in enumerate(low) if k == h and i not in benutzt), None)
            if i is None:
                i = next((i for i, k in enumerate(low) if h in k and len(h) > 3 and i not in benutzt), None)
            if i is not None:
                m[key] = i
                benutzt.add(i)
                break
    return m


def _zahl(t):
    t = re.sub(r"[^\d,.\-]", "", (t or "").replace("€", ""))
    if not t or t in "-.,":
        return None
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    return float(t)


def _satz(t):
    """„19 % Vorsteuer“, „7%“, „Keine Vorsteuer“, „steuerfrei“ -> Prozent | None"""
    t = (t or "").strip()
    if not t:
        return None
    m = re.search(r"(\d{1,2}(?:[.,]\d+)?)\s*%", t)
    if m:
        return float(m.group(1).replace(",", "."))
    if re.search(r"(?i)keine|steuerfrei|befreit|0\s*$", t):
        return 0.0
    try:
        v = float(t.replace(",", "."))
        return v if 0 <= v <= 30 else None
    except ValueError:
        return None


def import_uebersicht(db, zeilen, mapping, richtung="E", absolut=True, standard_satz=None):
    """Importiert Rechnungs-Kopfdaten aus einer Tabelle (z. B. Lexware-Export). Belegtypen: „…minderung“ = Gutschrift (negativ),
    „Einnahme…“ = Umsatz (Ausgang). -> {'neu','vorhanden','fehler':[...]}"""
    if "datum" not in mapping or "partner" not in mapping or not ({"netto", "brutto"} & set(mapping)):
        raise ValueError("Bitte mindestens Datum, Lieferant/Kunde und einen Betrag (Netto oder Brutto) zuordnen.")
    res = {"neu": 0, "vorhanden": 0, "fehler": []}

    def zelle(z, k):
        i = mapping.get(k)
        return z[i].strip() if i is not None and i < len(z) else ""
    for n, z in enumerate(zeilen, 2):
        try:
            if not any(c.strip() for c in z):
                continue
            datum, partner = datum_iso(zelle(z, "datum")[:10]), zelle(z, "partner")
            if not datum or not partner:
                raise ValueError("Datum oder Name fehlt")
            typ = zelle(z, "typ").lower()
            ri = "A" if typ.startswith("einnahme") else "E" if typ.startswith("ausgabe") else richtung
            vorz = -1.0 if "minderung" in typ or "gutschrift" in typ else 1.0
            netto, ust, brutto = _zahl(zelle(z, "netto")), _zahl(zelle(z, "ust")), _zahl(zelle(z, "brutto"))
            satz = _satz(zelle(z, "satz"))
            if satz is None and standard_satz is not None and ust is None:
                satz = standard_satz
            if absolut:
                netto, ust, brutto = (abs(x) if x is not None else None for x in (netto, ust, brutto))
            if netto is None and brutto is not None and ust is not None:
                netto = round(brutto - ust, 2)
            if netto is None and brutto is not None and satz is not None:
                netto = round(brutto / (1 + satz / 100), 2)
            if brutto is None and netto is not None and ust is not None:
                brutto = round(netto + ust, 2)
            if brutto is None and netto is not None and satz is not None:
                brutto = round(netto * (1 + satz / 100), 2)
            if ust is None and netto is not None and brutto is not None:
                ust = round(brutto - netto, 2)
            if netto is None or ust is None or brutto is None:
                raise ValueError("Steuersatz/Steuerbetrag fehlt – bitte Spalte zuordnen oder Standard-Steuersatz angeben")
            netto, ust, brutto = netto * vorz, ust * vorz, brutto * vorz
            nr = zelle(z, "nr")
            if nr and rechnung_vorhanden(db, partner, nr, ri):
                res["vorhanden"] += 1
                continue
            lid = db.lieferant_anlegen(partner) if ri == "E" else None
            rid = db.x("INSERT INTO rechnungen(richtung,partner_id,partner,nr,datum,netto,ust,brutto,quelle,importiert) VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (ri, lid, partner, nr, datum, round(netto, 2), round(ust, 2), round(brutto, 2), "Übersicht", now_iso()))
            for s_, n_, u_ in ([(satz, round(netto, 2), round(ust, 2))] if satz is not None else _ust_zeilen(netto, ust)):
                db.x("INSERT INTO rechnungs_ust(rechnung_id,satz,netto,ust) VALUES(?,?,?,?)", (rid, s_, n_, u_))
            res["neu"] += 1
        except Exception as e:
            res["fehler"].append(f"Zeile {n}: {e}")
    return res
