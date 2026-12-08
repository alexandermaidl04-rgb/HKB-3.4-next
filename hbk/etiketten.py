"""Barcode-Etiketten (Code 128) für Regale/Artikel und Projekt-Zettel zum Einscannen am Lager-PC."""
from reportlab.graphics.barcode import code128
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas

from .pdf import _fonts

SPALTEN, ZEILEN = 3, 8
RAND_X, RAND_Y = 10 * mm, 12 * mm


def _seite(pfad, eintraege, titel):
    """eintraege: [(code, zeile1, zeile2, zeile3)] -> PDF mit Etikettenbogen (3 × 8). -> Anzahl"""
    F, FB, _ = _fonts()
    w = (A4[0] - 2 * RAND_X) / SPALTEN
    h = (A4[1] - 2 * RAND_Y) / ZEILEN
    c = canvas.Canvas(pfad, pagesize=A4)
    c.setTitle(titel)
    pro_seite = SPALTEN * ZEILEN
    for i, (code, z1, z2, z3) in enumerate(eintraege):
        if i and i % pro_seite == 0:
            c.showPage()
        k = i % pro_seite
        x = RAND_X + (k % SPALTEN) * w
        y = A4[1] - RAND_Y - (k // SPALTEN + 1) * h
        c.setStrokeColor(colors.Color(0.82, 0.82, 0.82))
        c.setLineWidth(0.3)
        c.rect(x + 1, y + 1, w - 2, h - 2)
        maxb = w - 8 * mm
        for bw in (0.42, 0.36, 0.30, 0.25, 0.20):
            bc = code128.Code128(str(code), barHeight=12 * mm, barWidth=bw * mm, humanReadable=False)
            if bc.width <= maxb:
                break
        bc.drawOn(c, x + (w - bc.width) / 2, y + h - 17 * mm)
        c.setFillColor(colors.black)
        c.setFont(FB, 9)
        c.drawCentredString(x + w / 2, y + h - 21.5 * mm, str(z1)[:30])
        c.setFont(F, 7.5)
        ty = y + h - 25.5 * mm
        for zeile in simpleSplit(str(z2), F, 7.5, w - 6 * mm)[:2]:
            c.drawCentredString(x + w / 2, ty, zeile)
            ty -= 3.2 * mm
        if z3:
            c.setFillColor(colors.Color(0.45, 0.45, 0.45))
            c.drawCentredString(x + w / 2, y + 2.5 * mm, str(z3)[:40])
    c.save()
    return len(eintraege)


def artikel_etiketten(db, pfad, ordner_id=None):
    """Etiketten für alle Artikel der Stammdaten (optional nur ein Ordner inkl. Unterordner)."""
    args, sql = [], "SELECT * FROM artikel WHERE stamm=1 AND archiviert=0"
    if ordner_id:
        ids = db.ordner_unterbaum(ordner_id)
        sql += f" AND ordner_id IN ({','.join('?' * len(ids))})"
        args = ids
    rows = db.q(sql + " ORDER BY bezeichnung COLLATE NOCASE", args)
    if not rows:
        raise ValueError("Es gibt keine Artikel für Etiketten.")
    return _seite(pfad, [((r["barcode"] or r["nr"]), r["nr"], r["bezeichnung"], f"Einheit: {r['einheit']}") for r in rows], "Artikel-Etiketten")


def projekt_zettel(db, pfad):
    """Zettel mit Projekt-Barcode (Projekt scannen = Projekt am Lager-PC auswählen)."""
    rows = db.q("SELECT * FROM projekte WHERE status NOT IN ('Abgeschlossen','Archiviert') ORDER BY nr DESC")
    if not rows:
        raise ValueError("Es gibt keine laufenden Projekte.")
    return _seite(pfad, [(r["nr"], r["nr"], r["bezeichnung"], r["kunde"] or "") for r in rows], "Projekt-Zettel")
