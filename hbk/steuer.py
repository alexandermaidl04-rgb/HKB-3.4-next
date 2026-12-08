"""Ausgaben-Überblick und Umsatzsteuer-Zahllast (Umsatzsteuer aus Ausgangsrechnungen minus Vorsteuer aus Eingangsrechnungen)."""
import calendar
from datetime import date


def zeitraum(jahr, art="Jahr", nr=1):
    """-> (von, bis) als ISO-Datum. art: 'Monat' | 'Quartal' | 'Jahr'"""
    if art == "Monat":
        m1 = m2 = nr
    elif art == "Quartal":
        m1, m2 = (nr - 1) * 3 + 1, (nr - 1) * 3 + 3
    else:
        m1, m2 = 1, 12
    return date(jahr, m1, 1).isoformat(), date(jahr, m2, calendar.monthrange(jahr, m2)[1]).isoformat()


def summen(db, richtung, von, bis):
    r = db.one("SELECT COALESCE(SUM(netto),0) n, COALESCE(SUM(ust),0) u, COALESCE(SUM(brutto),0) b, COUNT(*) c FROM rechnungen "
               "WHERE richtung=? AND datum BETWEEN ? AND ?", (richtung, von, bis))
    return {"netto": round(r["n"], 2), "ust": round(r["u"], 2), "brutto": round(r["b"], 2), "anzahl": r["c"]}


def nach_steuersatz(db, richtung, von, bis):
    return [{"satz": r["satz"], "netto": round(r["n"], 2), "ust": round(r["u"], 2)} for r in db.q(
        "SELECT s.satz, SUM(s.netto) n, SUM(s.ust) u FROM rechnungs_ust s JOIN rechnungen r ON r.id=s.rechnung_id "
        "WHERE r.richtung=? AND r.datum BETWEEN ? AND ? GROUP BY s.satz ORDER BY s.satz DESC", (richtung, von, bis))]


def zahllast(db, von, bis):
    """Umsatzsteuer (Ausgang) − Vorsteuer (Eingang). Positiv = Zahllast ans Finanzamt, negativ = Erstattung.
    Berechnung nach Rechnungsdatum (Soll-Versteuerung); ersetzt keine Steuerberatung."""
    a, e = summen(db, "A", von, bis), summen(db, "E", von, bis)
    return {"umsatz_netto": a["netto"], "umsatzsteuer": a["ust"], "ausgaben_netto": e["netto"], "vorsteuer": e["ust"],
            "zahllast": round(a["ust"] - e["ust"], 2)}


def je_lieferant(db, von, bis):
    return [dict(r) for r in db.q(
        "SELECT partner, COUNT(*) anzahl, SUM(netto) netto, SUM(ust) ust, SUM(brutto) brutto FROM rechnungen WHERE richtung='E' "
        "AND datum BETWEEN ? AND ? GROUP BY partner ORDER BY netto DESC", (von, bis))]


def je_monat(db, jahr):
    out = []
    for m in range(1, 13):
        von, bis = zeitraum(jahr, "Monat", m)
        e, a = summen(db, "E", von, bis), summen(db, "A", von, bis)
        out.append({"monat": m, "ausgaben_netto": e["netto"], "vorsteuer": e["ust"], "umsatz_netto": a["netto"], "umsatzsteuer": a["ust"],
                    "zahllast": round(a["ust"] - e["ust"], 2)})
    return out


def je_projekt(db, von, bis):
    return [dict(r) for r in db.q(
        "SELECT COALESCE(p.nr || ' – ' || p.bezeichnung, '(ohne Projekt)') projekt, COUNT(*) anzahl, SUM(r.netto) netto FROM rechnungen r "
        "LEFT JOIN projekte p ON p.id=r.projekt_id WHERE r.richtung='E' AND r.datum BETWEEN ? AND ? GROUP BY r.projekt_id ORDER BY netto DESC", (von, bis))]


def jahre(db):
    return sorted({int(r["j"]) for r in db.q("SELECT DISTINCT substr(datum,1,4) j FROM rechnungen WHERE datum<>''")} | {date.today().year}, reverse=True)
