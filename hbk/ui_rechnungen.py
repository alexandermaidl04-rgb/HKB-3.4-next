"""Rechnungen: Eingangsrechnungen einlesen (PDF / E-Rechnung), Artikel in den Stammdaten anpassen, Ausgaben- und Umsatzsteuer-Auswertung."""
import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import importer, rechnungen, steuer, theme
from .ui_stamm import ArtikelPicker, EINHEITEN, KEIN_ORDNER, ordner_auswahl
from .util import eur, parse_zahl, preis_fmt, to_de, today_iso, zahl, zahl_kurz
from .widgets import TreeList, ask, buttons, fehler, zentrieren

AKTION = {"preis": "Preis anpassen", "neu": "Neu anlegen", "ignorieren": "Ignorieren"}
AKTION_UMG = {v: k for k, v in AKTION.items()}
ARTEN = ["Alle", "Eingang (Ausgaben)", "Ausgang (Umsatz)"]
RICHTUNG = {"Eingangsrechnung (Ausgabe)": "E", "Ausgangsrechnung (Umsatz)": "A"}
OHNE_PROJEKT = "– kein Projekt –"


def datei_oeffnen(pfad):
    try:
        if pfad and os.path.exists(pfad) and sys.platform.startswith("win"):
            os.startfile(pfad)  # noqa
    except Exception:
        pass


def projekt_liste(db):
    rows = db.q("SELECT id,nr,bezeichnung FROM projekte ORDER BY nr DESC")
    m = {OHNE_PROJEKT: None}
    m.update({f"{r['nr']} – {r['bezeichnung']}": r["id"] for r in rows})
    return list(m), m


def _betrag(text, name, pflicht=True):
    t = (text or "").strip()
    if not t:
        if pflicht:
            raise ValueError(f"Bitte „{name}“ eintragen.")
        return None
    return parse_zahl(t)


# --- Einlese-Dialog: Rechnung prüfen, Lieferant und Artikel wählen --------------------------------
class RechnungImportDialog(tk.Toplevel):
    def __init__(self, app, parent, pfad, daten):
        super().__init__(parent)
        self.app, self.pfad, self.ok = app, pfad, False
        db = app.db
        self.d = rechnungen.vorschlaege(db, daten)
        self.title(f"Rechnung einlesen – {os.path.basename(pfad)}")
        self.geometry("1380x780")
        self.configure(bg=theme.BG)
        self.transient(parent)
        lf = db.lieferant_finden(self.d["lieferant"], self.d.get("ustid", ""))
        if lf:
            self.d["lieferant"] = lf["name"]
        pw = ttk.PanedWindow(self, orient="horizontal")
        pw.pack(fill="both", expand=True)
        links, rechts = ttk.Frame(pw, padding=12), ttk.Frame(pw, padding=12)
        pw.add(links, weight=2)
        pw.add(rechts, weight=5)
        # ---- links: Rechnungskopf
        ttk.Label(links, text="Rechnung", font=("Segoe UI", 12, "bold"), foreground=theme.ORANGE_D).pack(anchor="w")
        form = ttk.Frame(links)
        form.pack(fill="x", pady=6)
        d = self.d
        self.v = {k: tk.StringVar(value=x) for k, x in (
            ("lief", d["lieferant"]), ("ustid", d.get("ustid", "")), ("nr", d["nr"]), ("datum", to_de(d["datum"])),
            ("netto", "" if d["netto"] is None else zahl(d["netto"])), ("ust", "" if d["ust"] is None else zahl(d["ust"])),
            ("brutto", "" if d["brutto"] is None else zahl(d["brutto"])), ("bem", ""))}
        labels, self.pmap = projekt_liste(db)
        self.v["proj"] = tk.StringVar(value=OHNE_PROJEKT)
        lieferanten = [r["name"] for r in db.q("SELECT name FROM lieferanten ORDER BY name COLLATE NOCASE")]
        for i, (k, lab, opts) in enumerate((("lief", "Lieferant", lieferanten), ("ustid", "USt-IdNr.", None), ("nr", "Rechnungsnummer", None),
                                            ("datum", "Rechnungsdatum", None), ("netto", "Nettobetrag €", None), ("ust", "Umsatzsteuer €", None),
                                            ("brutto", "Bruttobetrag €", None), ("proj", "Projekt (optional)", labels), ("bem", "Bemerkung", None))):
            ttk.Label(form, text=lab).grid(row=i, column=0, sticky="w", pady=3, padx=(0, 8))
            w = (ttk.Combobox(form, textvariable=self.v[k], values=opts, width=34, state="readonly" if k == "proj" else "normal") if opts is not None
                 else ttk.Entry(form, textvariable=self.v[k], width=36))
            w.grid(row=i, column=1, sticky="ew", pady=3)
        self.l_lief = ttk.Label(links, style="Sub.TLabel", wraplength=420)
        self.l_lief.pack(anchor="w")
        self.v["lief"].trace_add("write", lambda *a: self._lieferant_status())
        self.l_ust = ttk.Label(links, style="Sub.TLabel", wraplength=420, justify="left")
        self.l_ust.pack(anchor="w", pady=(6, 0))
        warn = list(d["warnungen"])
        if rechnungen.rechnung_vorhanden(db, d["lieferant"], d["nr"]):
            warn.insert(0, "ACHTUNG: Diese Rechnung wurde bereits importiert.")
        ttk.Label(links, text="\n".join(f"• {w}" for w in warn), foreground="#B00020", wraplength=420, justify="left").pack(anchor="w", pady=(8, 0))
        if d.get("text"):
            ttk.Button(links, text="Erkannten Text anzeigen", command=self.text_zeigen).pack(anchor="w", pady=(10, 0))
        else:
            ttk.Label(links, text="Quelle: E-Rechnung (strukturierte Daten, keine Texterkennung nötig)", style="Sub.TLabel").pack(anchor="w", pady=(10, 0))
        # ---- rechts: Lieferant und Artikel
        box = ttk.LabelFrame(rechts, text="Lieferant und Artikel", padding=10)
        box.pack(fill="both", expand=True)
        self.l_kopf = ttk.Label(box, font=("Segoe UI", 11, "bold"))
        self.l_kopf.pack(anchor="w")
        zeile = ttk.Frame(box)
        zeile.pack(fill="x", pady=(6, 6))
        namen, self.omap = ordner_auswahl(db, "artikel")
        ttk.Label(zeile, text="Neue Artikel in Ordner:").pack(side="left")
        self.v_ordner = tk.StringVar(value=KEIN_ORDNER)
        ttk.Combobox(zeile, textvariable=self.v_ordner, values=namen, state="readonly", width=30).pack(side="left", padx=(6, 18))
        buttons(zeile, [("Vorschlag: bekannte anpassen, neue anlegen", self.vorschlag), ("Alle neu anlegen", lambda: self.alle("neu")),
                        ("Alle ignorieren", lambda: self.alle("ignorieren"))]).pack(side="left")
        self.t = TreeList(box, [("use", "✓", 36, "center"), ("pos", "Pos", 40, "e"), ("nr", "Art.-Nr.", 90, "w"), ("bez", "Bezeichnung", 230, "w"),
                                ("menge", "Menge", 70, "e"), ("ein", "Einheit", 55, "w"), ("ep", "EP netto", 85, "e"), ("sum", "Summe netto", 90, "e"),
                                ("zuo", "Zuordnung in den Stammdaten", 220, "w"), ("akt", "Aktion", 110, "w"), ("preis", "Preis alt → neu", 150, "e")], height=16)
        self.t.pack(fill="both", expand=True)
        self.t.tree.bind("<ButtonRelease-1>", self._klick)
        self.t.on_double(self.aendern)
        buttons(box, [(f"{theme.S_EDIT} Position bearbeiten", self.aendern), ("Artikel zuordnen …", self.zuordnen)]).pack(anchor="w", pady=(8, 0))
        ttk.Label(box, text="Klick auf ✓ wählt eine Position ab. Aktion „Preis anpassen“ trägt den Netto-Preis (nach Rabatt) mit dem Rechnungsdatum als neuen Preisstand ein; "
                            "„Neu anlegen“ legt den Artikel in den Stammdaten an (mit Lieferant, Lieferanten-Artikelnr. und Preis).", style="Sub.TLabel", wraplength=900).pack(anchor="w", pady=(6, 0))
        bar = ttk.Frame(self, padding=(12, 6))
        bar.pack(fill="x")
        ttk.Button(bar, text="Abbrechen", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(bar, text=f"{theme.S_OK} Rechnung speichern und Stammdaten aktualisieren", style="Accent.TButton", command=self.uebernehmen).pack(side="right")
        self._lieferant_status()
        self._ust_text()
        self.refresh()
        zentrieren(self, parent)
        try:
            self.wait_visibility()
            self.grab_set()
        except Exception:
            pass
        self.wait_window(self)

    def _lieferant_status(self):
        name = self.v["lief"].get().strip()
        lf = self.app.db.lieferant_finden(name, self.v["ustid"].get())
        self.l_lief.config(text=("Vorhandener Lieferant – wird zugeordnet." if lf else "Neuer Lieferant – wird beim Speichern angelegt.") if name else "Bitte Lieferant eintragen.")
        self.l_kopf.config(text=f"Lieferant: {name or '–'}   ·   {len(self.d['positionen'])} Position(en)")

    def _ust_text(self):
        z = self.d["ust_zeilen"]
        self.l_ust.config(text="Umsatzsteuer: " + (";  ".join(f"{zahl_kurz(x['satz'])} %: Netto {zahl(x['netto'] or 0)} €, USt {zahl(x['ust'])} €" for x in z) if z else "nicht erkannt"))

    def text_zeigen(self):
        w = tk.Toplevel(self)
        w.title("Erkannter Text")
        w.geometry("900x640")
        t = tk.Text(w, font=("Consolas", 9), wrap="none")
        t.pack(fill="both", expand=True)
        t.insert("1.0", self.d["text"])
        t.config(state="disabled")

    def refresh(self):
        rows = []
        for i, p in enumerate(self.d["positionen"]):
            use = p["use"]
            if p["artikel_id"]:
                a = self.app.db.one("SELECT nr,bezeichnung FROM artikel WHERE id=?", (p["artikel_id"],))
                zuo = f"{a['nr']} – {a['bezeichnung']} ({p['zuordnung']})"
            else:
                zuo = "– kein Treffer"
            if p["aktion"] == "preis" and p["alt"] is not None and p["ep_eff"]:
                preis = f"{preis_fmt(p['alt'])} → {preis_fmt(p['ep_eff'])}  ({(p['ep_eff'] / p['alt'] - 1) * 100:+.1f} %)".replace(".", ",") if p["alt"] else f"neu {preis_fmt(p['ep_eff'])}"
            else:
                preis = f"neu {preis_fmt(p['ep_eff'])}" if p["aktion"] == "neu" else ""
            rows.append((i, ("✓" if use else "", p["pos"], p["artikelnr"], p["bez"], zahl_kurz(p["menge"]), p["einheit"], preis_fmt(p["ep_eff"]),
                             zahl(p["summe"]), zuo, AKTION[p["aktion"]] if use else AKTION["ignorieren"], preis)))
        self.t.fill(rows)

    def _klick(self, ev):
        t = self.t.tree
        if t.identify_region(ev.x, ev.y) == "cell" and t.identify_column(ev.x) == "#1":
            i = self.t.selected()
            if i is not None:
                self.toggle(i)

    def toggle(self, i):
        self.d["positionen"][i]["use"] = not self.d["positionen"][i]["use"]
        self.refresh()

    def vorschlag(self):
        for p in self.d["positionen"]:
            p["use"], p["aktion"] = True, ("preis" if p["artikel_id"] else "neu")
        self.refresh()

    def alle(self, aktion):
        for p in self.d["positionen"]:
            p["use"] = aktion != "ignorieren"
            p["aktion"] = aktion if (aktion != "preis" or p["artikel_id"]) else "neu"
        self.refresh()

    def aendern(self):
        i = self.t.selected()
        if i is None:
            return
        p = self.d["positionen"][i]
        while True:
            v = ask(self, "Position bearbeiten", [("aktion", "Aktion", "choice", list(AKTION.values())), ("bez", "Bezeichnung"), ("nr", "Artikelnummer des Lieferanten"),
                                                  ("menge", "Menge"), ("einheit", "Einheit", "combo", EINHEITEN), ("ep", "Preis netto je Einheit (nach Rabatt) €")],
                    {"aktion": AKTION[p["aktion"]], "bez": p["bez"], "nr": p["artikelnr"], "menge": zahl_kurz(p["menge"]), "einheit": p["einheit"], "ep": zahl_kurz(p["ep_eff"], 4)},
                    "„Artikel zuordnen …“ verknüpft die Position mit einem vorhandenen Artikel der Stammdaten.", extra="Artikel zuordnen …")
            if v and v.get("__extra__"):
                self._zuordnen_index(i)
                continue
            break
        if not v:
            return
        try:
            p["bez"], p["artikelnr"], p["einheit"] = v["bez"], v["nr"], v["einheit"]
            p["menge"], p["ep_eff"] = parse_zahl(v["menge"] or "0"), parse_zahl(v["ep"] or "0")
            p["summe"] = round(p["menge"] * p["ep_eff"], 2)
            p["aktion"] = AKTION_UMG[v["aktion"]]
            p["use"] = p["aktion"] != "ignorieren"
            if p["aktion"] == "preis" and not p["artikel_id"]:
                p["aktion"] = "neu"
        except Exception as e:
            return fehler(self, e)
        self.refresh()

    def _zuordnen_index(self, i):
        aid = ArtikelPicker(self.app, self).result
        if aid:
            p = self.d["positionen"][i]
            p["artikel_id"], p["zuordnung"], p["aktion"], p["use"] = aid, "gewählt", "preis", True
            p["alt"] = self.app.db.preis_at(aid, self.d.get("datum") or today_iso())[0]
            self.refresh()

    def zuordnen(self):
        i = self.t.selected()
        if i is not None:
            self._zuordnen_index(i)

    def uebernehmen(self):
        try:
            db = self.app.db
            netto, ust, brutto = _betrag(self.v["netto"].get(), "Nettobetrag"), _betrag(self.v["ust"].get(), "Umsatzsteuer"), _betrag(self.v["brutto"].get(), "Bruttobetrag")
            datum = rechnungen.datum_iso(self.v["datum"].get())
            z = self.d["ust_zeilen"]
            if z and (abs(sum(x["ust"] for x in z) - ust) > 0.01 or abs(sum((x["netto"] or 0) for x in z) - netto) > 0.01):
                z = None                                                       # Beträge wurden von Hand geändert -> eine Steuerzeile aus den neuen Werten
            kopf = {"lieferant": self.v["lief"].get().strip(), "ustid": self.v["ustid"].get().strip(), "nr": self.v["nr"].get().strip(), "datum": datum,
                    "netto": netto, "ust": ust, "brutto": brutto, "ust_zeilen": z, "quelle": self.d.get("quelle", "PDF")}
            res = rechnungen.speichern(db, kopf, self.d["positionen"], self.pfad, self.pmap.get(self.v["proj"].get()), self.omap.get(self.v_ordner.get()), self.v["bem"].get().strip())
        except Exception as e:
            return fehler(self, e)
        self.ok = True
        messagebox.showinfo("Rechnung gespeichert", f"Rechnung gespeichert.\n\nPreise angepasst: {res['angepasst']}\nNeue Artikel angelegt: {res['neu']}\nNicht übernommen: {res['ignoriert']}", parent=self)
        self.destroy()


# --- Übersicht (Lexware-Export o. ä.) importieren ----------------------------------------------------
class UebersichtImportDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app, self.kopf, self.zeilen, self.combos = app, [], [], {}
        self.title("Rechnungsübersicht importieren (z. B. Export aus Lexware)")
        self.geometry("900x640")
        self.configure(bg=theme.BG)
        self.transient(app.root)
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="1. Datei wählen (CSV oder Excel)", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=6)
        ttk.Button(row, text=f"{theme.S_IMPORT} Datei öffnen …", style="Accent.TButton", command=self.datei).pack(side="left")
        self.dname = ttk.Label(row, text="  noch keine Datei", style="Sub.TLabel")
        self.dname.pack(side="left")
        ttk.Label(f, text="2. Spalten zuordnen", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(8, 0))
        self.map_frame = ttk.Frame(f)
        self.map_frame.pack(fill="x", pady=4)
        self.vorschau = ttk.Frame(f)
        self.vorschau.pack(fill="both", expand=True, pady=6)
        ttk.Label(f, text="3. Optionen", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        o = ttk.Frame(f)
        o.pack(fill="x", pady=4)
        self.v_ri, self.v_satz, self.v_abs = tk.StringVar(value="Eingangsrechnungen (Ausgaben)"), tk.StringVar(), tk.BooleanVar(value=True)
        ttk.Label(o, text="Die Datei enthält").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Combobox(o, textvariable=self.v_ri, values=["Eingangsrechnungen (Ausgaben)", "Ausgangsrechnungen (Umsatz)"], state="readonly", width=34).grid(row=0, column=1, sticky="w", padx=8)
        ttk.Label(o, text="Steuersatz %, falls die Datei keinen enthält").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Entry(o, textvariable=self.v_satz, width=8).grid(row=1, column=1, sticky="w", padx=8)
        ttk.Checkbutton(o, text="Beträge ohne Vorzeichen lesen („…minderung“ und Gutschriften werden negativ)", variable=self.v_abs).grid(row=2, column=0, columnspan=2, sticky="w", pady=4)
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(8, 0))
        ttk.Button(bar, text="Schließen", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(bar, text="Import starten", style="Accent.TButton", command=self.start).pack(side="right")
        zentrieren(self, app.root)

    def datei(self):
        p = filedialog.askopenfilename(parent=self, filetypes=[("Tabellen", "*.csv *.txt *.xlsx *.xlsm"), ("Alle Dateien", "*.*")])
        if not p:
            return
        try:
            self.kopf, self.zeilen = importer.lese_tabelle(p)
        except Exception as e:
            return fehler(self, e)
        self.dname.config(text=f"  {p}  ({len(self.zeilen)} Zeilen)")
        for w in self.map_frame.winfo_children():
            w.destroy()
        vor = rechnungen.vorschlag_spalten(self.kopf)
        opts = ["– nicht importieren –"] + self.kopf
        self.combos = {}
        for i, (key, label, pflicht, _) in enumerate(rechnungen.FELDER):
            ttk.Label(self.map_frame, text=label + (" *" if pflicht else "")).grid(row=i // 2, column=(i % 2) * 2, sticky="w", padx=(0, 8), pady=2)
            var = tk.StringVar(value=self.kopf[vor[key]] if key in vor else opts[0])
            ttk.Combobox(self.map_frame, textvariable=var, values=opts, state="readonly", width=26).grid(row=i // 2, column=(i % 2) * 2 + 1, sticky="w", padx=(0, 18), pady=2)
            self.combos[key] = var
        for w in self.vorschau.winfo_children():
            w.destroy()
        t = TreeList(self.vorschau, [(f"c{i}", k, 110, "w") for i, k in enumerate(self.kopf[:8])], height=5)
        t.pack(fill="both", expand=True)
        for n, z in enumerate(self.zeilen[:6]):
            t.tree.insert("", "end", iid=str(n), values=[c for c in z[:8]])

    def start(self):
        if not self.zeilen:
            return messagebox.showinfo("Hinweis", "Bitte zuerst eine Datei öffnen.", parent=self)
        mapping = {k: self.kopf.index(v.get()) for k, v in self.combos.items() if v.get() in self.kopf}
        try:
            satz = float(self.v_satz.get().replace(",", ".")) if self.v_satz.get().strip() else None
            res = rechnungen.import_uebersicht(self.app.db, self.zeilen, mapping, "E" if self.v_ri.get().startswith("Eingang") else "A", self.v_abs.get(), satz)
        except Exception as e:
            return fehler(self, e)
        self.app.refresh_all()
        txt = f"Neu importiert: {res['neu']}\nBereits vorhanden (übersprungen): {res['vorhanden']}\nFehlerhafte Zeilen: {len(res['fehler'])}"
        if res["fehler"]:
            txt += "\n\n" + "\n".join(res["fehler"][:8])
        messagebox.showinfo("Import abgeschlossen", txt, parent=self)


class PositionenFenster(tk.Toplevel):
    def __init__(self, app, rid):
        super().__init__(app.root)
        r = app.db.one("SELECT partner,nr FROM rechnungen WHERE id=?", (rid,))
        self.title(f"Positionen – {r['partner']} {r['nr']}")
        self.geometry("1000x420")
        self.configure(bg=theme.BG)
        t = TreeList(self, [("pos", "Pos", 40, "e"), ("nr", "Art.-Nr.", 90, "w"), ("bez", "Bezeichnung", 300, "w"), ("menge", "Menge", 70, "e"), ("ein", "Einheit", 55, "w"),
                            ("ep", "EP netto", 90, "e"), ("sum", "Summe netto", 100, "e"), ("akt", "Aktion", 110, "w"), ("art", "Artikel in den Stammdaten", 220, "w")])
        t.pack(fill="both", expand=True, padx=10, pady=10)
        t.fill([(p["id"], (p["pos"], p["artikelnr"], p["bezeichnung"], zahl_kurz(p["menge"] or 0), p["einheit"], preis_fmt(p["ep_netto"] or 0), zahl(p["summe_netto"] or 0),
                           AKTION.get(p["aktion"], p["aktion"]), (f"{p['anr']} – {p['abez']}" if p["anr"] else ""))) for p in app.db.q(
            "SELECT p.*, a.nr anr, a.bezeichnung abez FROM rechnungspositionen p LEFT JOIN artikel a ON a.id=p.artikel_id WHERE p.rechnung_id=? ORDER BY p.pos, p.id", (rid,))])


# --- Reiter ----------------------------------------------------------------------------------
class RechnungenListe(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=10)
        self.app = app
        buttons(self, [(f"{theme.S_IMPORT} Rechnung einlesen (PDF / XML)", self.einlesen, True), (f"{theme.S_NEU} Manuell erfassen", self.manuell),
                       ("Übersicht importieren (Lexware) …", self.uebersicht), (f"{theme.S_EDIT} Bearbeiten", self.bearbeiten), ("Positionen", self.positionen),
                       ("Beleg öffnen", self.oeffnen), (f"{theme.S_DEL} Löschen", self.loeschen)]).pack(anchor="w", pady=(0, 8))
        flt = ttk.Frame(self)
        flt.pack(fill="x", pady=(0, 6))
        self.v_jahr, self.v_art, self.v_such = tk.StringVar(value="Alle"), tk.StringVar(value=ARTEN[0]), tk.StringVar()
        ttk.Label(flt, text="Jahr:").pack(side="left")
        self.cb = ttk.Combobox(flt, textvariable=self.v_jahr, state="readonly", width=8)
        self.cb.pack(side="left", padx=(6, 14))
        ttk.Label(flt, text="Art:").pack(side="left")
        ca = ttk.Combobox(flt, textvariable=self.v_art, values=ARTEN, state="readonly", width=20)
        ca.pack(side="left", padx=(6, 14))
        ttk.Label(flt, text="Suche:").pack(side="left")
        ttk.Entry(flt, textvariable=self.v_such, width=26).pack(side="left", padx=6)
        for w in (self.cb, ca):
            w.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        self.v_such.trace_add("write", lambda *a: self.refresh())
        self.t = TreeList(self, [("datum", "Datum", 85, "w"), ("art", "Art", 70, "w"), ("partner", "Lieferant / Kunde", 240, "w"), ("nr", "Rechnungsnr.", 130, "w"),
                                 ("netto", "Netto", 100, "e"), ("ust", "USt / Vorsteuer", 100, "e"), ("brutto", "Brutto", 100, "e"), ("proj", "Projekt", 100, "w"),
                                 ("pos", "Pos.", 45, "e"), ("quelle", "Quelle", 80, "w")])
        self.t.pack(fill="both", expand=True)
        self.t.on_double(self.bearbeiten)
        self.summe = ttk.Label(self, font=("Segoe UI", 10, "bold"))
        self.summe.pack(anchor="e", pady=(6, 0))

    def refresh(self):
        db = self.app.db
        jahre = ["Alle"] + [str(j) for j in steuer.jahre(db)]
        self.cb.config(values=jahre)
        sql = ("SELECT r.*, p.nr pnr, (SELECT COUNT(*) FROM rechnungspositionen x WHERE x.rechnung_id=r.id) npos FROM rechnungen r "
               "LEFT JOIN projekte p ON p.id=r.projekt_id WHERE 1=1")
        args = []
        if self.v_jahr.get() != "Alle":
            sql += " AND substr(r.datum,1,4)=?"
            args.append(self.v_jahr.get())
        if self.v_art.get() != ARTEN[0]:
            sql += " AND r.richtung=?"
            args.append("E" if self.v_art.get().startswith("Eingang") else "A")
        if self.v_such.get().strip():
            sql += " AND (r.partner LIKE ? OR r.nr LIKE ?)"
            args += [f"%{self.v_such.get().strip()}%"] * 2
        rows = db.q(sql + " ORDER BY r.datum DESC, r.id DESC", args)
        self.t.fill([(r["id"], (to_de(r["datum"]), "Ausgabe" if r["richtung"] == "E" else "Umsatz", r["partner"], r["nr"], eur(r["netto"]), eur(r["ust"]), eur(r["brutto"]),
                                r["pnr"] or "", r["npos"] or "", r["quelle"])) for r in rows])
        e = [r for r in rows if r["richtung"] == "E"]
        a = [r for r in rows if r["richtung"] == "A"]
        self.summe.config(text=f"Ausgaben: Netto {eur(sum(r['netto'] for r in e))} · Vorsteuer {eur(sum(r['ust'] for r in e))} · Brutto {eur(sum(r['brutto'] for r in e))}"
                               + (f"      Umsatz: Netto {eur(sum(r['netto'] for r in a))} · USt {eur(sum(r['ust'] for r in a))}" if a else ""))

    def einlesen(self):
        pfad = filedialog.askopenfilename(parent=self.app.root, title="Rechnung wählen", filetypes=[("Rechnung (PDF, XML)", "*.pdf *.xml"), ("Foto/Bild", "*.jpg *.jpeg *.png"), ("Alle Dateien", "*.*")])
        if not pfad:
            return
        try:
            daten = rechnungen.analysiere_datei(pfad, self.app.db.get_setting("firma", ""))
        except Exception as e:
            fehler(self.app.root, e)
            if messagebox.askyesno("Manuell erfassen", "Möchtest du die Rechnung jetzt manuell erfassen und diese Datei als Beleg anhängen?", parent=self.app.root):
                self.manuell(pfad)
            return
        if RechnungImportDialog(self.app, self.app.root, pfad, daten).ok:
            self.app.refresh_all()

    def manuell(self, pfad=None):
        db = self.app.db
        labels, pmap = projekt_liste(db)
        v = ask(self.app.root, "Rechnung manuell erfassen", [
            ("richtung", "Art", "choice", list(RICHTUNG)), ("partner", "Lieferant / Kunde"), ("nr", "Rechnungsnummer"), ("datum", "Rechnungsdatum (TT.MM.JJJJ)"),
            ("brutto", "Bruttobetrag € (inkl. Steuer)"), ("satz", "Steuersatz %", "combo", ["19", "7", "0"]), ("netto", "… oder Nettobetrag € (wenn Brutto leer)"),
            ("projekt", "Projekt", "choice", labels)], {"richtung": "Eingangsrechnung (Ausgabe)", "datum": to_de(today_iso()), "satz": "19", "projekt": OHNE_PROJEKT},
            "Für Fotos und Scans: Betrag und Steuersatz von Hand eintragen. Im nächsten Schritt kann die Datei als Beleg angehängt werden.")
        if not v:
            return
        try:
            satz = parse_zahl(v["satz"] or "0")
            if v["brutto"]:
                brutto = parse_zahl(v["brutto"])
                netto = round(brutto / (1 + satz / 100), 2)
            else:
                netto = parse_zahl(v["netto"] or "")
                brutto = round(netto * (1 + satz / 100), 2)
            ust = round(brutto - netto, 2)
            if pfad is None and messagebox.askyesno("Beleg anhängen", "Foto oder PDF der Rechnung als Beleg anhängen?", parent=self.app.root):
                pfad = filedialog.askopenfilename(parent=self.app.root, title="Beleg wählen", filetypes=[("Beleg", "*.pdf *.jpg *.jpeg *.png"), ("Alle Dateien", "*.*")]) or None
            d = {"lieferant": v["partner"], "nr": v["nr"].strip(), "datum": rechnungen.datum_iso(v["datum"]), "netto": netto, "ust": ust, "brutto": brutto,
                 "ust_zeilen": [{"satz": satz, "netto": netto, "ust": ust}], "quelle": "Manuell"}
            rechnungen.speichern(db, d, [], pfad, pmap.get(v["projekt"]), None, "", RICHTUNG[v["richtung"]])
        except Exception as e:
            return fehler(self.app.root, e)
        self.app.refresh_all()

    def uebersicht(self):
        UebersichtImportDialog(self.app)

    def bearbeiten(self):
        rid = self.t.selected()
        if not rid:
            return
        db = self.app.db
        r = db.one("SELECT * FROM rechnungen WHERE id=?", (rid,))
        labels, pmap = projekt_liste(db)
        akt = next((l for l, i in pmap.items() if i == r["projekt_id"]), OHNE_PROJEKT)
        v = ask(self.app.root, "Rechnung bearbeiten", [("partner", "Lieferant / Kunde"), ("nr", "Rechnungsnummer"), ("datum", "Rechnungsdatum (TT.MM.JJJJ)"), ("netto", "Netto €"),
                                                       ("ust", "Umsatzsteuer €"), ("brutto", "Brutto €"), ("projekt", "Projekt", "choice", labels), ("bem", "Bemerkung")],
                {"partner": r["partner"], "nr": r["nr"], "datum": to_de(r["datum"]), "netto": zahl(r["netto"]), "ust": zahl(r["ust"]), "brutto": zahl(r["brutto"]), "projekt": akt, "bem": r["bemerkung"]})
        if not v:
            return
        try:
            netto, ust, brutto = parse_zahl(v["netto"]), parse_zahl(v["ust"]), parse_zahl(v["brutto"])
            db.x("UPDATE rechnungen SET partner=?,nr=?,datum=?,netto=?,ust=?,brutto=?,projekt_id=?,bemerkung=? WHERE id=?",
                 (v["partner"].strip(), v["nr"].strip(), rechnungen.datum_iso(v["datum"]) or r["datum"], netto, ust, brutto, pmap.get(v["projekt"]), v["bem"], rid))
            if abs(netto - r["netto"]) > 0.005 or abs(ust - r["ust"]) > 0.005:                  # Beträge geändert -> Steuerzeile neu berechnen
                db.x("DELETE FROM rechnungs_ust WHERE rechnung_id=?", (rid,))
                for s_, n_, u_ in rechnungen._ust_zeilen(netto, ust):
                    db.x("INSERT INTO rechnungs_ust(rechnung_id,satz,netto,ust) VALUES(?,?,?,?)", (rid, s_, n_, u_))
        except Exception as e:
            return fehler(self.app.root, e)
        self.app.refresh_all()

    def positionen(self):
        rid = self.t.selected()
        if rid:
            PositionenFenster(self.app, rid)

    def oeffnen(self):
        rid = self.t.selected()
        if rid:
            r = self.app.db.one("SELECT datei FROM rechnungen WHERE id=?", (rid,))
            if r["datei"]:
                datei_oeffnen(r["datei"])
            else:
                messagebox.showinfo("Beleg", "Zu dieser Rechnung ist keine Datei hinterlegt.", parent=self.app.root)

    def loeschen(self):
        rid = self.t.selected()
        if rid and messagebox.askyesno("Rechnung löschen", "Rechnung und Beleg-Kopie löschen?\n\nArtikel und Preise, die daraus in den Stammdaten angelegt oder angepasst wurden, bleiben bestehen.", parent=self.app.root):
            r = self.app.db.one("SELECT datei FROM rechnungen WHERE id=?", (rid,))
            self.app.db.x("DELETE FROM rechnungen WHERE id=?", (rid,))
            try:
                if r and r["datei"] and os.path.exists(r["datei"]):
                    os.remove(r["datei"])
            except OSError:
                pass
            self.app.refresh_all()


class AuswertungTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=10)
        self.app = app
        from datetime import date
        top = ttk.Frame(self)
        top.pack(fill="x", pady=(0, 8))
        self.v_jahr, self.v_art, self.v_nr = tk.StringVar(value=str(date.today().year)), tk.StringVar(value="Quartal"), tk.StringVar(value=str((date.today().month - 1) // 3 + 1))
        ttk.Label(top, text="Zeitraum:").pack(side="left")
        self.cj = ttk.Combobox(top, textvariable=self.v_jahr, state="readonly", width=7)
        self.cj.pack(side="left", padx=6)
        ca = ttk.Combobox(top, textvariable=self.v_art, values=["Monat", "Quartal", "Jahr"], state="readonly", width=9)
        ca.pack(side="left", padx=6)
        self.cn = ttk.Combobox(top, textvariable=self.v_nr, state="readonly", width=5)
        self.cn.pack(side="left", padx=6)
        self.l_zeit = ttk.Label(top, style="Sub.TLabel")
        self.l_zeit.pack(side="left", padx=12)
        ca.bind("<<ComboboxSelected>>", lambda e: self._art())
        for c in (self.cj, self.cn):
            c.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        grid = ttk.Frame(self)
        grid.pack(fill="both", expand=True)
        grid.columnconfigure((0, 1), weight=1)
        grid.rowconfigure((0, 1), weight=1)
        z = ttk.LabelFrame(grid, text="Umsatzsteuer-Zahllast", padding=10)
        z.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)
        self.l_u, self.l_v = ttk.Label(z), ttk.Label(z)
        self.l_u.pack(anchor="w")
        self.l_v.pack(anchor="w")
        self.l_z = ttk.Label(z, style="Big.TLabel")
        self.l_z.pack(anchor="w", pady=(6, 4))
        self.ts = TreeList(z, [("art", "", 70, "w"), ("satz", "Satz", 55, "e"), ("netto", "Netto", 95, "e"), ("ust", "Steuer", 90, "e")], height=4)
        self.ts.pack(fill="both", expand=True)
        self.tl = self._box(grid, 0, 1, "Ausgaben je Lieferant", [("p", "Lieferant", 200, "w"), ("n", "Rechn.", 50, "e"), ("netto", "Netto", 95, "e"), ("ust", "Vorsteuer", 90, "e")])
        self.tm = self._box(grid, 1, 0, "Übersicht je Monat (Jahr)", [("m", "Monat", 60, "w"), ("a", "Ausgaben netto", 100, "e"), ("v", "Vorsteuer", 85, "e"), ("u", "Umsatz netto", 100, "e"), ("us", "USt", 85, "e"), ("z", "Zahllast", 90, "e")])
        self.tp = self._box(grid, 1, 1, "Ausgaben je Projekt", [("p", "Projekt", 230, "w"), ("n", "Rechn.", 50, "e"), ("netto", "Netto", 100, "e")])
        ttk.Label(self, text="Zahllast = Umsatzsteuer aus Ausgangsrechnungen − Vorsteuer aus Eingangsrechnungen, nach Rechnungsdatum. Die Umsatzsteuer erscheint, sobald Ausgangsrechnungen "
                             "importiert („Übersicht importieren“ → Ausgangsrechnungen) oder manuell erfasst sind. Diese Auswertung ersetzt keine Steuerberatung.",
                  style="Sub.TLabel", wraplength=1100).pack(anchor="w", pady=(6, 0))
        self._art(refresh=False)

    def _box(self, grid, r, c, titel, cols):
        lf = ttk.LabelFrame(grid, text=titel, padding=6)
        lf.grid(row=r, column=c, sticky="nsew", padx=4, pady=4)
        t = TreeList(lf, cols, height=6)
        t.pack(fill="both", expand=True)
        return t

    def _art(self, refresh=True):
        art = self.v_art.get()
        werte = [str(i) for i in range(1, 13)] if art == "Monat" else ["1", "2", "3", "4"] if art == "Quartal" else []
        self.cn.config(values=werte, state="readonly" if werte else "disabled")
        if werte and self.v_nr.get() not in werte:
            self.v_nr.set(werte[0])
        if refresh:
            self.refresh()

    def refresh(self):
        db = self.app.db
        self.cj.config(values=[str(j) for j in steuer.jahre(db)])
        try:
            jahr, nr = int(self.v_jahr.get()), int(self.v_nr.get() or 1)
        except ValueError:
            return
        art = self.v_art.get()
        von, bis = steuer.zeitraum(jahr, art, nr)
        self.l_zeit.config(text=f"{to_de(von)} – {to_de(bis)}")
        z = steuer.zahllast(db, von, bis)
        self.l_u.config(text=f"Umsatzsteuer aus Ausgangsrechnungen:   {eur(z['umsatzsteuer'])}   (Umsatz netto {eur(z['umsatz_netto'])})")
        self.l_v.config(text=f"abzüglich Vorsteuer aus Eingangsrechnungen:   {eur(z['vorsteuer'])}   (Ausgaben netto {eur(z['ausgaben_netto'])})")
        self.l_z.config(text=(f"Zahllast: {eur(z['zahllast'])}" if z["zahllast"] >= 0 else f"Erstattung: {eur(-z['zahllast'])}"))
        rows, i = [], 0
        for richt, name in (("A", "Umsatz"), ("E", "Vorsteuer")):
            for s in steuer.nach_steuersatz(db, richt, von, bis):
                rows.append((i, (name, f"{zahl_kurz(s['satz'])} %", eur(s["netto"]), eur(s["ust"]))))
                i += 1
        self.ts.fill(rows)
        self.tl.fill([(i, (r["partner"], r["anzahl"], eur(r["netto"]), eur(r["ust"]))) for i, r in enumerate(steuer.je_lieferant(db, von, bis))])
        self.tm.fill([(r["monat"], (f"{r['monat']:02d}/{jahr}", eur(r["ausgaben_netto"]), eur(r["vorsteuer"]), eur(r["umsatz_netto"]), eur(r["umsatzsteuer"]), eur(r["zahllast"]))) for r in steuer.je_monat(db, jahr)])
        self.tp.fill([(i, (r["projekt"], r["anzahl"], eur(r["netto"]))) for i, r in enumerate(steuer.je_projekt(db, von, bis))])


class RechnungenTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=6)
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True)
        self.liste = RechnungenListe(nb, app)
        self.auswertung = AuswertungTab(nb, app)
        nb.add(self.liste, text="Rechnungen")
        nb.add(self.auswertung, text="Auswertung & Umsatzsteuer")

    def refresh(self):
        self.liste.refresh()
        self.auswertung.refresh()
