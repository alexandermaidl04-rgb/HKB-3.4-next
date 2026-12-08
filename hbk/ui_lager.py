"""Lager im Hauptprogramm: Entnahmen auf Projekte buchen, Lager-PC abgleichen, Etiketten drucken."""
import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import etiketten, lager, theme
from .ui_stamm import ArtikelPicker, ordner_auswahl
from .util import eur, parse_zahl, to_de, to_iso, today_iso, zahl, zahl_kurz
from .widgets import TreeList, ask, buttons, fehler, zentrieren

ALLE = "– alle Projekte –"


def projekt_auswahl(db, nur_laufende=True):
    sql = "SELECT id,nr,bezeichnung FROM projekte" + (" WHERE status NOT IN ('Abgeschlossen','Archiviert')" if nur_laufende else "") + " ORDER BY nr DESC"
    rows = db.q(sql)
    labels = [f"{r['nr']} – {r['bezeichnung']}" for r in rows]
    return labels, {l: r["id"] for l, r in zip(labels, rows)}


class BuchungDialog(tk.Toplevel):
    """Warenausgang von Hand buchen (Projekt, Artikel, Menge)."""

    def __init__(self, app, parent, projekt_id=None):
        super().__init__(parent)
        self.app, self.artikel_id, self.ok = app, None, False
        self.title("Entnahme buchen")
        self.configure(bg=theme.BG)
        self.resizable(False, False)
        labels, self.pmap = projekt_auswahl(app.db)
        f = ttk.Frame(self, padding=14)
        f.pack(fill="both", expand=True)
        self.v_proj = tk.StringVar(value=next((l for l, i in self.pmap.items() if i == projekt_id), ""))
        self.v_art = tk.StringVar(value="– noch kein Artikel gewählt –")
        self.v_menge, self.v_datum = tk.StringVar(value="1"), tk.StringVar(value=to_de(today_iso()))
        self.v_ma, self.v_bem = tk.StringVar(), tk.StringVar()
        ttk.Label(f, text="Projekt").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Combobox(f, textvariable=self.v_proj, values=labels, state="readonly", width=52).grid(row=0, column=1, columnspan=2, sticky="w", pady=4)
        ttk.Label(f, text="Artikel").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Label(f, textvariable=self.v_art, font=("Segoe UI", 10, "bold")).grid(row=1, column=1, sticky="w")
        ttk.Button(f, text="Artikel wählen …", style="Accent.TButton", command=self.artikel_waehlen).grid(row=1, column=2, sticky="e", padx=(8, 0))
        for i, (lab, var) in enumerate((("Menge", self.v_menge), ("Datum (TT.MM.JJJJ)", self.v_datum), ("Mitarbeiter", self.v_ma), ("Bemerkung", self.v_bem)), 2):
            ttk.Label(f, text=lab).grid(row=i, column=0, sticky="w", pady=4)
            ttk.Entry(f, textvariable=var, width=30 if i < 4 else 54).grid(row=i, column=1, columnspan=2 if i >= 4 else 1, sticky="w", pady=4)
        bar = ttk.Frame(f)
        bar.grid(row=6, column=0, columnspan=3, sticky="e", pady=(12, 0))
        ttk.Button(bar, text="Abbrechen", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(bar, text=f"{theme.S_OK} Buchen", style="Accent.TButton", command=self.buchen).pack(side="right")
        zentrieren(self, parent)
        try:
            self.wait_visibility()
            self.grab_set()
        except Exception:
            pass
        self.wait_window(self)

    def artikel_waehlen(self):
        aid = ArtikelPicker(self.app, self).result
        if aid:
            a = self.app.db.one("SELECT nr,bezeichnung,einheit FROM artikel WHERE id=?", (aid,))
            self.artikel_id = aid
            self.v_art.set(f"{a['nr']} – {a['bezeichnung']} ({a['einheit']})")

    def buchen(self):
        try:
            pid = self.pmap.get(self.v_proj.get())
            lager.buchen(self.app.db, pid, self.artikel_id, parse_zahl(self.v_menge.get()), to_iso(self.v_datum.get()) or today_iso(),
                         self.v_ma.get().strip(), self.v_bem.get().strip(), "Manuell")
        except Exception as e:
            return fehler(self, e)
        self.ok = True
        self.destroy()


class LagerTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=10)
        self.app = app
        buttons(self, [(f"{theme.S_NEU} Entnahme buchen", self.buchen, True), ("Storno", self.storno),
                       (f"{theme.S_REFRESH} Lager-PC abgleichen", self.abgleichen, True), ("Austauschordner …", self.ordner_waehlen),
                       ("Etiketten / Zettel drucken …", self.drucken)]).pack(anchor="w", pady=(0, 8))
        self.info = ttk.Label(self, style="Sub.TLabel")
        self.info.pack(anchor="w", pady=(0, 6))
        flt = ttk.Frame(self)
        flt.pack(fill="x", pady=(0, 6))
        ttk.Label(flt, text="Projekt:").pack(side="left")
        self.v_proj = tk.StringVar(value=ALLE)
        self.cb = ttk.Combobox(flt, textvariable=self.v_proj, state="readonly", width=48)
        self.cb.pack(side="left", padx=(6, 18))
        self.cb.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        ttk.Label(flt, text="Suche:").pack(side="left")
        self.v_such = tk.StringVar()
        self.v_such.trace_add("write", lambda *a: self.refresh())
        ttk.Entry(flt, textvariable=self.v_such, width=24).pack(side="left", padx=6)
        self.t = TreeList(self, [("datum", "Datum", 85, "w"), ("zeit", "Zeit", 50, "w"), ("proj", "Projekt", 260, "w"), ("art", "Artikel", 280, "w"),
                                 ("menge", "Menge", 80, "e"), ("ein", "Einheit", 55, "w"), ("ma", "Mitarbeiter", 100, "w"),
                                 ("quelle", "Quelle", 100, "w"), ("ek", "Kosten (EK)", 100, "e")])
        self.t.pack(fill="both", expand=True)
        self.t.tree.tag_configure("storno", foreground="#B00020")
        self.summe = ttk.Label(self, font=("Segoe UI", 10, "bold"))
        self.summe.pack(anchor="e", pady=(6, 0))

    def refresh(self):
        db = self.app.db
        labels, self.pmap = projekt_auswahl(db, False)
        self.cb.config(values=[ALLE] + labels)
        if self.v_proj.get() not in [ALLE] + labels:
            self.v_proj.set(ALLE)
        o = lager.ordner(db)
        self.info.config(text=(f"Austauschordner für den Lager-PC: {o}" if o else "Noch kein Austauschordner eingestellt – ohne ihn kann der Lager-PC nicht arbeiten (Knopf „Austauschordner …“)."))
        rows, total, n = [], 0.0, 0
        for b in lager.liste(db, self.pmap.get(self.v_proj.get()), self.v_such.get().strip()):
            ek = lager.ek_kosten(db, b)
            total += ek
            n += 1
            rows.append((b["id"], (to_de(b["datum"]), b["zeit"], f"{b['projekt_nr']} – {b['projekt_bez']}".strip(" –"), f"{b['artikel_nr']} – {b['artikel_bez']}",
                                   zahl_kurz(b["menge"], 4), b["einheit"], b["mitarbeiter"], b["quelle"], eur(ek))))
        self.t.fill(rows)
        for iid, vals in rows:
            neg = vals[4].startswith("-")
            self.t.tree.item(str(iid), tags=("storno",) if neg else ())
        self.summe.config(text=f"{n} Buchung(en)   ·   Materialkosten (EK): {eur(total)}")

    def buchen(self):
        if BuchungDialog(self.app, self.app.root, self.pmap.get(self.v_proj.get())).ok:
            self.app.refresh_all()

    def storno(self):
        i = self.t.selected()
        if not i:
            return messagebox.showinfo("Hinweis", "Bitte zuerst eine Buchung auswählen.", parent=self.app.root)
        if messagebox.askyesno("Storno", "Diese Buchung stornieren? (Es wird eine Gegenbuchung angelegt.)", parent=self.app.root):
            try:
                lager.stornieren(self.app.db, i)
            except Exception as e:
                return fehler(self.app.root, e)
            self.app.refresh_all()

    def abgleichen(self):
        try:
            txt, _ = lager.abgleich(self.app.db)
        except Exception as e:
            return fehler(self.app.root, e)
        self.app.refresh_all()
        messagebox.showinfo("Lager-PC abgleichen", txt, parent=self.app.root)

    def ordner_waehlen(self):
        p = filedialog.askdirectory(parent=self.app.root, title="Austauschordner für den Lager-PC wählen",
                                    initialdir=lager.ordner(self.app.db) or None)
        if p:
            self.app.db.set_setting("lager_ordner", p)
            self.abgleichen()

    def drucken(self):
        db = self.app.db
        namen, mp = ordner_auswahl(db, "artikel")
        v = ask(self.app.root, "Etiketten / Zettel drucken", [
            ("art", "Was soll gedruckt werden?", "choice", ["Artikel-Etiketten", "Projekt-Zettel (laufende Projekte)"]),
            ("ordner", "Nur Artikel aus Ordner", "choice", namen)], {"art": "Artikel-Etiketten", "ordner": namen[0]},
            "Die Barcodes am Regal bzw. am Projekt-Zettel scannt der Lager-PC. Etiketten ausdrucken (A4, 3 × 8) und aufkleben.")
        if not v:
            return
        pfad = filedialog.asksaveasfilename(parent=self.app.root, defaultextension=".pdf", filetypes=[("PDF", "*.pdf")],
                                            initialfile="Projekt-Zettel.pdf" if v["art"].startswith("Projekt") else "Artikel-Etiketten.pdf")
        if not pfad:
            return
        try:
            n = etiketten.projekt_zettel(db, pfad) if v["art"].startswith("Projekt") else etiketten.artikel_etiketten(db, pfad, mp.get(v["ordner"]))
        except Exception as e:
            return fehler(self.app.root, e)
        try:
            if sys.platform.startswith("win"):
                os.startfile(pfad)  # noqa
        except Exception:
            pass
        messagebox.showinfo("Fertig", f"{n} Etikett(en) erstellt.", parent=self.app.root)
