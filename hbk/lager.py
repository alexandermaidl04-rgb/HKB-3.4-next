"""Lagerverwaltung (Hauptprogramm): Warenausgang auf Projekte buchen, Abgleich mit dem Lager-PC, Soll/Ist.

Austausch mit dem Lager-PC über einen gemeinsamen Ordner (Netzlaufwerk, Cloud-Ordner oder USB-Stick):
  lager_stamm.json        <- schreibt HBK (Artikel OHNE Preise, laufende Projekte)
  buchungen/<PC>.jsonl    <- schreibt der Lager-PC (nur anhängen), HBK liest und übernimmt neue Buchungen."""
import glob
import json
import os
import uuid
from datetime import datetime

from .calc import berechne
from .util import now_iso, today_iso

STAMM = "lager_stamm.json"
BUCH = "buchungen"
OFFEN_NICHT = ("Abgeschlossen", "Archiviert")


def ordner(db):
    return (db.get_setting("lager_ordner", "") or "").strip()


def export_stamm(db, pfad):
    """Schreibt Artikel (ohne Preise) und laufende Projekte für den Lager-PC. -> (Artikel, Projekte)"""
    os.makedirs(os.path.join(pfad, BUCH), exist_ok=True)
    pf = dict(db.ordner_pfade("artikel"))
    art = [{"nr": r["nr"], "bez": r["bezeichnung"], "einheit": r["einheit"], "barcode": r["barcode"] or "",
            "ordner": pf.get(r["ordner_id"], "")} for r in db.q(
        "SELECT * FROM artikel WHERE stamm=1 AND archiviert=0 ORDER BY bezeichnung COLLATE NOCASE")]
    proj = [{"nr": r["nr"], "bez": r["bezeichnung"], "kunde": r["kunde"] or "", "ort": r["ort"] or ""} for r in db.q(
        "SELECT * FROM projekte WHERE status NOT IN (?,?) ORDER BY nr DESC", OFFEN_NICHT)]
    ziel = os.path.join(pfad, STAMM)
    tmp = ziel + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "erstellt": now_iso(), "artikel": art, "projekte": proj}, f, ensure_ascii=False)
    os.replace(tmp, ziel)
    return len(art), len(proj)


def import_buchungen(db, pfad):
    """Übernimmt neue Buchungen aller Lager-PCs (jede Buchung nur einmal). -> dict"""
    res = {"neu": 0, "bekannt": 0, "fehler": 0, "unbekannt": []}
    for datei in sorted(glob.glob(os.path.join(pfad, BUCH, "*.jsonl"))):
        pc = os.path.splitext(os.path.basename(datei))[0]
        with open(datei, encoding="utf-8") as f:
            for zeile in f:
                zeile = zeile.strip()
                if not zeile:
                    continue
                try:
                    b = json.loads(zeile)
                    uid, menge = str(b["uid"]), float(b["menge"])
                except Exception:
                    res["fehler"] += 1
                    continue
                if db.one("SELECT 1 FROM lagerbuchungen WHERE uid=?", (uid,)):
                    res["bekannt"] += 1
                    continue
                p = db.one("SELECT id,nr,bezeichnung FROM projekte WHERE nr=?", (b.get("projekt_nr", ""),))
                a = db.one("SELECT id,nr,bezeichnung,einheit FROM artikel WHERE nr=?", (b.get("artikel_nr", ""),))
                if not p or not a:
                    res["unbekannt"].append(f"{b.get('projekt_nr')} / {b.get('artikel_nr')}")
                ts = str(b.get("ts", now_iso()))
                db.x("INSERT INTO lagerbuchungen(uid,datum,zeit,projekt_id,projekt_nr,projekt_bez,artikel_id,artikel_nr,artikel_bez,einheit,"
                     "menge,mitarbeiter,quelle,bemerkung,storno_von) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (uid, ts[:10], ts[11:16], p["id"] if p else None, b.get("projekt_nr", ""), p["bezeichnung"] if p else "",
                      a["id"] if a else None, b.get("artikel_nr", ""), (a["bezeichnung"] if a else b.get("artikel_bez", "")),
                      a["einheit"] if a else b.get("einheit", ""), menge, b.get("mitarbeiter", ""), f"Lager-PC {pc}", "", b.get("storno_von")))
                res["neu"] += 1
    return res


def abgleich(db):
    """Stammdaten bereitstellen und neue Buchungen holen. -> Text für den Benutzer"""
    p = ordner(db)
    if not p:
        raise ValueError("Es ist noch kein Austauschordner für den Lager-PC eingestellt.")
    if not os.path.isdir(p):
        raise ValueError(f"Der Austauschordner ist nicht erreichbar:\n{p}")
    na, npj = export_stamm(db, p)
    r = import_buchungen(db, p)
    txt = f"{r['neu']} neue Buchung(en) übernommen."
    if r["unbekannt"]:
        txt += f"\nAchtung: {len(r['unbekannt'])} Buchung(en) mit unbekanntem Projekt/Artikel (z. B. {r['unbekannt'][0]})."
    if r["fehler"]:
        txt += f"\n{r['fehler']} fehlerhafte Zeile(n) übersprungen."
    return txt + f"\nFür den Lager-PC bereitgestellt: {na} Artikel, {npj} Projekte.", r


def buchen(db, projekt_id, artikel_id, menge, datum=None, mitarbeiter="", bemerkung="", quelle="Manuell"):
    p = db.one("SELECT id,nr,bezeichnung FROM projekte WHERE id=?", (projekt_id,))
    a = db.one("SELECT id,nr,bezeichnung,einheit FROM artikel WHERE id=?", (artikel_id,))
    if not p or not a:
        raise ValueError("Projekt und Artikel müssen ausgewählt sein.")
    if not menge:
        raise ValueError("Die Menge darf nicht 0 sein.")
    return db.x("INSERT INTO lagerbuchungen(uid,datum,zeit,projekt_id,projekt_nr,projekt_bez,artikel_id,artikel_nr,artikel_bez,einheit,"
                "menge,mitarbeiter,quelle,bemerkung) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (uuid.uuid4().hex, datum or today_iso(), datetime.now().strftime("%H:%M"), p["id"], p["nr"], p["bezeichnung"], a["id"],
                 a["nr"], a["bezeichnung"], a["einheit"], float(menge), mitarbeiter, quelle, bemerkung))


def stornieren(db, buchung_id, mitarbeiter=""):
    b = db.one("SELECT * FROM lagerbuchungen WHERE id=?", (buchung_id,))
    if not b or b["menge"] <= 0 or b["storno_von"]:
        raise ValueError("Diese Buchung kann nicht storniert werden.")
    if db.one("SELECT 1 FROM lagerbuchungen WHERE storno_von=?", (b["uid"],)):
        raise ValueError("Diese Buchung wurde bereits storniert.")
    return db.x("INSERT INTO lagerbuchungen(uid,datum,zeit,projekt_id,projekt_nr,projekt_bez,artikel_id,artikel_nr,artikel_bez,einheit,"
                "menge,mitarbeiter,quelle,bemerkung,storno_von) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (uuid.uuid4().hex, today_iso(), datetime.now().strftime("%H:%M"), b["projekt_id"], b["projekt_nr"], b["projekt_bez"],
                 b["artikel_id"], b["artikel_nr"], b["artikel_bez"], b["einheit"], -b["menge"], mitarbeiter, "Storno", "", b["uid"]))


def liste(db, projekt_id=None, such=""):
    s = f"%{such}%"
    sql = "SELECT * FROM lagerbuchungen WHERE (artikel_nr LIKE ? OR artikel_bez LIKE ? OR projekt_nr LIKE ? OR mitarbeiter LIKE ?)"
    args = [s, s, s, s]
    if projekt_id:
        sql += " AND projekt_id=?"
        args.append(projekt_id)
    return db.q(sql + " ORDER BY datum DESC, zeit DESC, id DESC", args)


def ek_kosten(db, b):
    """EK-Kosten einer Buchung (Preis zum Buchungsdatum) – nur im Hauptprogramm verfügbar."""
    aid = b["artikel_id"]
    if aid is None:
        r = db.one("SELECT id FROM artikel WHERE nr=?", (b["artikel_nr"],))
        aid = r["id"] if r else None
    p = db.preis_at(aid, b["datum"])[0] if aid else None
    return round(b["menge"] * p, 2) if p is not None else 0.0


def soll_ist(db, pid, ergebnis=None):
    """Material-Soll aus der Kalkulation gegen gebuchte Entnahmen. -> Liste von Dicts"""
    r = ergebnis or berechne(db, pid)
    zeilen = {}
    for pos in r["positionen"]:
        for m in pos["material"]:
            z = zeilen.setdefault(m["artikel_nr"], {"nr": m["artikel_nr"], "bez": m["bezeichnung"], "einheit": m["einheit"],
                                                    "soll": 0.0, "soll_ek": 0.0, "ist": 0.0, "ist_ek": 0.0})
            z["soll"] += m["menge_gesamt"]
            z["soll_ek"] += m["summe_ek"]
    for b in db.q("SELECT * FROM lagerbuchungen WHERE projekt_id=?", (pid,)):
        z = zeilen.setdefault(b["artikel_nr"], {"nr": b["artikel_nr"], "bez": b["artikel_bez"], "einheit": b["einheit"],
                                                "soll": 0.0, "soll_ek": 0.0, "ist": 0.0, "ist_ek": 0.0})
        z["ist"] += b["menge"]
        z["ist_ek"] += ek_kosten(db, b)
    out = []
    for z in sorted(zeilen.values(), key=lambda x: x["nr"]):
        z["diff"] = z["ist"] - z["soll"]
        z["abw"] = (z["diff"] / z["soll"] * 100) if z["soll"] else None
        out.append(z)
    return out
