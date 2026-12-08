"""DATANORM 4.0 (Semikolon-Format): Lesen für den Artikelimport, Schreiben für den Leistungs-Export.

Lesen: Satzart A (Artikelsatz). Preis in Cent (2 Nachkommastellen), Preiseinheit 0/1/2/3 = je 1/10/100/1000.
Die Erkennung der Felder nach dem Kurztext ist bewusst tolerant (Preiskennzeichen, Preiseinheit und Preis sind
die ersten drei reinen Zahlenfelder; die Mengeneinheit das erste Textfeld), damit unterschiedliche Feldreihenfolgen
verschiedener Lieferanten funktionieren.
Schreiben: DATANORM 4.0. Vorlaufsatz = feste Zeile mit 128 Zeichen (V, frei, Datum TTMMJJ, Infotext 1/2/3 mit 40/40/35 Zeichen,
Versionskennzeichen "04", Währung "EUR"); ohne "04" hält die Gegenstelle die Datei für Version 3. Artikelsatz A (Semikolon-getrennt):
A;N;Artikelnr;Textkennzeichen;Kurztext1;Kurztext2;Preiskennzeichen;Preiseinheit;Mengeneinheit;Preis(Cent);Rabattgruppe;Hauptwarengruppe;Langtextschlüssel;
Langtext: Textsätze T vor dem Artikel (je Satz 2 Zeilen à max. 40 Zeichen):
T;N;Langtextnummer;;1;;Zeile 1;2;;Zeile 2;   – der Artikelsatz verweist im Feld 13 (Langtextschlüssel) darauf, Textkennzeichen 4 = Kurztext 1+2 und Langtext.
NICHT enthalten: Montage-Zeit (Leistungssatz C) – dessen Satzaufbau ist nur in den geschützten Datanorm-Büchern beschrieben.
Quellen: öffentliche Beschreibungen des Datanorm-4.0-Satzaufbaus (u. a. comtech/Lexware-Dokumentation, Beispielzeilen).
"""
import textwrap
from datetime import date

from .calc import berechne_leistung
from .util import zahl

FAKTOR = {"0": 1, "1": 10, "2": 100, "3": 1000}
KOPF = ["Artikelnummer", "Bezeichnung", "Einheit", "Preis", "Preiskennzeichen", "Rabattgruppe", "Warengruppe"]
PREISKZ = {"1": "Brutto (Listenpreis)", "2": "Netto"}


def ist_datanorm(raw):
    """Erkennt Datanorm-Dateien am Aufbau der A-Sätze (A;N;Artikelnr;...)."""
    n = 0
    for zeile in raw.split(b"\n")[:600]:
        z = zeile.strip()
        if z[:1] == b"A" and z[1:2] == b";" and z[2:3] in (b"N", b"A", b"L", b"X") and z[3:4] == b";" and z.count(b";") >= 8:
            n += 1
            if n >= 2:
                return True
    return n >= 1


def dekodieren(raw):
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp850", errors="replace")      # DOS-Zeichensatz, üblich bei Datanorm


def lese_datanorm(pfad):
    with open(pfad, "rb") as fh:
        raw = fh.read()
    zeilen = []
    for line in dekodieren(raw).splitlines():
        f = line.strip().split(";")
        if len(f) < 9 or f[0] != "A" or f[1] in ("L", "X"):          # L/X = Löschsatz
            continue
        nr, kt1, kt2 = f[2].strip(), f[4].strip(), f[5].strip()
        rest = [t.strip() for t in f[6:] if t.strip() != ""]
        zahlen, nach, idx = [], [], None
        for i, t in enumerate(rest):
            if t.isdigit() and len(zahlen) < 3:
                zahlen.append(t)
                if len(zahlen) == 3:
                    idx = i
        if len(zahlen) < 3 or not nr:
            continue
        pkz, pe, preis = zahlen
        me = next((t for t in rest if not t.isdigit()), "")
        nach = list(rest[idx + 1:])
        if me in nach:                      # Mengeneinheit steht bei manchen Lieferanten hinter dem Preis
            nach.remove(me)
        wert = int(preis) / 100 / FAKTOR.get(pe, 1)
        zeilen.append([nr, (kt1 + " " + kt2).strip(), me, f"{wert:.4f}".replace(".", ","), PREISKZ.get(pkz, pkz),
                       nach[0] if len(nach) > 0 else "", nach[1] if len(nach) > 1 else ""])
    if not zeilen:
        raise ValueError("In der Datanorm-Datei wurden keine Artikelsätze (Satzart A) gefunden.")
    return list(KOPF), zeilen


def _t(s, n):
    return (s or "").replace(";", ",").replace("\r", " ").replace("\n", " ").strip()[:n]


def _me(e):
    return _t((e or "").replace("²", "2").replace("³", "3"), 4)


def langtext_zeilen(text, breite=40, maxzeilen=99):
    """Text -> Zeilen mit höchstens 40 Zeichen (Umbruch an Wortgrenzen, Absätze bleiben erhalten)."""
    out = []
    for absatz in (text or "").replace("\r", "").split("\n"):
        out += textwrap.wrap(absatz.replace(";", ","), width=breite, break_long_words=True) or [""]
    while out and not out[-1].strip():
        out.pop()
    return out[:maxzeilen]


def t_saetze(nummer, zeilen):
    """Langtextsätze T (zwei Textzeilen je Satz)."""
    out = []
    for i in range(0, len(zeilen), 2):
        teile = ["T", "N", nummer, "", str(i + 1), "", zeilen[i]]
        if i + 1 < len(zeilen):
            teile += [str(i + 2), "", zeilen[i + 1]]
        out.append(";".join(teile) + ";")
    return out


def vorlaufsatz(infotext1="", infotext2="HBK Leistungen", infotext3="", datum=None):
    """Vorlaufsatz V: feste Länge 128 Zeichen, KEINE Semikolons."""
    datum = datum or date.today().strftime("%d%m%y")
    z = ("V" + " " + datum + _t(infotext1, 40).ljust(40) + _t(infotext2, 40).ljust(40) + _t(infotext3, 35).ljust(35) + "04" + "EUR")
    assert len(z) == 128
    return z


def schreibe_datanorm(db, lids, pfad, stichtag=None, preiskz="2", kodierung="cp850", preis_modus="gesamt"):
    """Schreibt Leistungen als Datanorm-4.0-Artikel.
    Kurztext 1 = Bezeichnung, Kurztext 2 = Materialanteil, Langtext (T-Sätze) = Beschreibung der Leistung.
    preis_modus: 'gesamt' = Einheitspreis netto (Material + Lohn) | 'material' = nur Materialanteil (Lohn dann über Montage-Zeit)."""
    zeilen = [vorlaufsatz(db.get_setting("firma", ""), "HBK Leistungen")]
    for lid in lids:
        r = berechne_leistung(db, lid, 1.0, stichtag)
        l = r["leistung"]
        material = r["material_vk"]
        lt = langtext_zeilen(l["beschreibung"])
        nummer = f"{lid:08d}" if lt else ""
        if lt:
            zeilen += t_saetze(nummer, [_t(z, 40) for z in lt])
        kt2 = _t(f"Materialanteil {zahl(material)} EUR je {_me(l['einheit'])}", 40) if material else ""
        cent = int(round((material if preis_modus == "material" else r["summe"]) * 100))
        zeilen.append(";".join(["A", "N", _t(l["nr"], 15), "40" if lt else "00", _t(l["bezeichnung"], 40), kt2, preiskz, "0",
                                _me(l["einheit"]), str(cent), "", "", nummer]) + ";")
    with open(pfad, "w", newline="", encoding=kodierung, errors="replace") as f:
        f.write("\r\n".join(zeilen) + "\r\n")
    return [pfad]
