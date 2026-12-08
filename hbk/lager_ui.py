"""HBK Lager – Programm für den Lager-PC (Warenausgang). Bewusst einfach: 3 Schritte, große Schrift.
Zeigt keine Preise und kann keine Stammdaten ändern."""
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import APP_NAME, __version__, assets, lager_core, theme
from .util import parse_zahl, zahl_kurz
from .widgets import TreeList

GROSS, MITTEL = ("Segoe UI", 20), ("Segoe UI", 14)
GRUEN, GRUEN_D, ROT = "#2E9E4D", "#237A3B", "#B00020"


class LagerFenster:
    def __init__(self):
        self.cfg = lager_core.config_laden()
        self.root = tk.Tk()
        self.root.title(f"HBK Lager – Warenausgang {__version__}")
        self.root.geometry("1180x760")
        st = theme.setup(self.root)
        st.configure("Gross.TButton", font=("Segoe UI", 16, "bold"), padding=(18, 12))
        st.configure("Gruen.TButton", font=("Segoe UI", 20, "bold"), padding=(20, 16), background=GRUEN, foreground="white")
        st.map("Gruen.TButton", background=[("active", GRUEN_D), ("pressed", GRUEN_D)])
        st.configure("Schritt.TLabel", font=("Segoe UI", 13, "bold"), foreground=theme.ORANGE_D)
        st.configure("Name.TLabel", font=("Segoe UI", 22, "bold"))
        self.root.option_add("*TCombobox*Listbox.font", MITTEL)
        try:
            self._icon = assets.photo("icon.png")
            if self._icon is not None:
                self.root.iconphoto(True, self._icon)
        except Exception:
            pass
        self.daten, self.artikel, self.pmap, self._treffer = None, None, {}, []
        self.v_scan, self.v_menge = tk.StringVar(), tk.StringVar(value="1")
        self.v_proj, self.v_ma = tk.StringVar(), tk.StringVar(value=self.cfg.get("mitarbeiter", ""))
        self._bauen()
        if self._ordner_sicherstellen():
            self.root.after(20000, self._auto)
            self.scan.focus_set()
        else:
            self.ok = False
            return
        self.ok = True

    # --- Aufbau ----------------------------------------------------------------------------
    def _bauen(self):
        r = self.root
        banner = ttk.Frame(r, style="Banner.TFrame", padding=(16, 8))
        banner.pack(fill="x")
        self._logo = assets.photo("logo_header.png")
        if self._logo is not None:
            ttk.Label(banner, image=self._logo, style="Logo.TLabel").pack(side="left")
        ttk.Label(banner, text="   Lager – Warenausgang", style="Banner.TLabel").pack(side="left")
        ttk.Entry(banner, textvariable=self.v_ma, width=18, font=MITTEL).pack(side="right")
        ttk.Label(banner, text="Dein Name:  ", style="BannerSub.TLabel", font=MITTEL).pack(side="right")
        tk.Frame(r, height=4, bg=theme.ORANGE).pack(fill="x")
        body = ttk.Frame(r, padding=14)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(0, weight=1)
        links = ttk.Frame(body)
        links.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        ttk.Label(links, text="①  Projekt wählen  (oder Projekt-Zettel scannen)", style="Schritt.TLabel").pack(anchor="w")
        self.cb = ttk.Combobox(links, textvariable=self.v_proj, state="readonly", font=MITTEL)
        self.cb.pack(fill="x", pady=(4, 14), ipady=6)
        ttk.Label(links, text="②  Artikel scannen oder Namen tippen – dann Enter", style="Schritt.TLabel").pack(anchor="w")
        self.scan = ttk.Entry(links, textvariable=self.v_scan, font=GROSS)
        self.scan.pack(fill="x", pady=(4, 6), ipady=6)
        self.scan.bind("<Return>", lambda e: self.eingabe())
        self.v_scan.trace_add("write", lambda *a: self._tippen())
        self.liste = TreeList(links, [("nr", "Nr.", 90, "w"), ("bez", "Artikel", 360, "w"), ("ein", "Einheit", 70, "w")], height=5)
        self.liste.pack(fill="x", pady=(0, 10))
        self.liste.tree.bind("<ButtonRelease-1>", lambda e: self._aus_liste())
        self.liste.tree.bind("<Return>", lambda e: self._aus_liste())
        self.l_art = ttk.Label(links, text="Noch kein Artikel gewählt", style="Name.TLabel", wraplength=640, foreground=theme.GREY)
        self.l_art.pack(anchor="w", pady=(2, 8))
        ttk.Label(links, text="③  Menge", style="Schritt.TLabel").pack(anchor="w")
        m = ttk.Frame(links)
        m.pack(anchor="w", pady=(4, 10))
        ttk.Button(m, text="–", style="Gross.TButton", width=3, command=lambda: self._menge_aendern(-1)).pack(side="left")
        self.menge = ttk.Entry(m, textvariable=self.v_menge, font=GROSS, width=8, justify="center")
        self.menge.pack(side="left", padx=10, ipady=6)
        ttk.Button(m, text="+", style="Gross.TButton", width=3, command=lambda: self._menge_aendern(1)).pack(side="left")
        self.l_ein = ttk.Label(m, text="", style="Name.TLabel")
        self.l_ein.pack(side="left", padx=14)
        self.menge.bind("<Return>", lambda e: self.buchen())
        ttk.Button(links, text="✓   BUCHEN", style="Gruen.TButton", command=self.buchen).pack(fill="x", pady=(4, 8))
        self.l_msg = ttk.Label(links, text="", font=("Segoe UI", 15, "bold"), wraplength=640)
        self.l_msg.pack(anchor="w")
        rechts = ttk.LabelFrame(body, text="Heute von diesem PC gebucht", padding=10)
        rechts.grid(row=0, column=1, sticky="nsew")
        self.heute = TreeList(rechts, [("zeit", "Uhr", 55, "w"), ("art", "Artikel", 190, "w"), ("menge", "Menge", 70, "e"), ("proj", "Projekt", 100, "w")], height=14)
        self.heute.pack(fill="both", expand=True)
        ttk.Button(rechts, text="Ausgewählte Buchung rückgängig", style="Gross.TButton", command=self.rueckgaengig).pack(fill="x", pady=(10, 0))
        fuss = ttk.Frame(r, padding=(14, 0, 14, 8))
        fuss.pack(fill="x")
        self.l_stand = ttk.Label(fuss, style="Sub.TLabel")
        self.l_stand.pack(side="left")
        ttk.Button(fuss, text="Ordner ändern …", command=lambda: self._ordner_sicherstellen(neu=True)).pack(side="right")
        ttk.Button(fuss, text="Artikelliste neu laden", command=self.neu_laden).pack(side="right", padx=8)

    # --- Daten ---------------------------------------------------------------------------
    def _ordner_sicherstellen(self, neu=False):
        while True:
            ordner = None if neu else self.cfg.get("ordner")
            if not ordner:
                messagebox.showinfo("Einrichtung", "Bitte den Austauschordner wählen, den dir das Büro genannt hat\n(z. B. das Netzlaufwerk „HBK-Lager“).", parent=self.root)
                ordner = filedialog.askdirectory(parent=self.root, title="Austauschordner wählen")
                if not ordner:
                    return False if not self.daten else True
            try:
                d = lager_core.LagerDaten(ordner)
                d.laden()
            except Exception as e:
                messagebox.showerror("Hinweis", f"Der Ordner kann nicht verwendet werden:\n\n{e}", parent=self.root)
                self.cfg.pop("ordner", None)
                neu = True
                continue
            self.daten = d
            self.cfg["ordner"] = ordner
            lager_core.config_speichern(self.cfg)
            self._daten_anzeigen()
            return True

    def _daten_anzeigen(self):
        d = self.daten
        labels = [f"{p['nr']} – {p['bez']}" + (f"  ({p['ort']})" if p.get("ort") else "") for p in d.projekte]
        self.pmap = {l: p["nr"] for l, p in zip(labels, d.projekte)}
        self.cb.config(values=labels)
        if self.v_proj.get() not in self.pmap:
            self.v_proj.set(next((l for l, n in self.pmap.items() if n == self.cfg.get("projekt")), ""))
        self.l_stand.config(text=f"Artikelliste vom {d.stand[:16].replace('T', ' ')}  ·  {len(d.artikel)} Artikel, {len(d.projekte)} Projekte  ·  PC: {d.pc}")
        self._heute_fuellen()

    def neu_laden(self):
        try:
            self.daten.laden()
            self._daten_anzeigen()
            self._meldung("Artikelliste wurde neu geladen.", GRUEN)
        except Exception as e:
            self._meldung(str(e), ROT)

    def _auto(self):
        try:
            if self.daten.geaendert():
                self.daten.laden()
                self._daten_anzeigen()
        except Exception:
            pass
        self.root.after(20000, self._auto)

    # --- Bedienung ---------------------------------------------------------------------
    def _meldung(self, text, farbe):
        self.l_msg.config(text=text, foreground=farbe)

    def _tippen(self):
        t = self.v_scan.get().strip()
        self._treffer = self.daten.suche(t) if len(t) >= 2 else []
        self.liste.fill([(i, (a["nr"], a["bez"], a.get("einheit", ""))) for i, a in enumerate(self._treffer)])

    def eingabe(self):
        """Enter im Scanfeld: Projekt-Barcode, Artikel-Barcode/-Nummer oder Textsuche."""
        t = self.v_scan.get().strip()
        if not t:
            return
        p = self.daten.finde_projekt(t)
        if p:
            self.v_proj.set(next((l for l, n in self.pmap.items() if n == p["nr"]), ""))
            self.v_scan.set("")
            return self._meldung(f"Projekt gewählt: {p['nr']} – {p['bez']}", GRUEN)
        a = self.daten.finde_artikel(t)
        if a:
            return self.waehle(a)
        self._tippen()
        if len(self._treffer) == 1:
            return self.waehle(self._treffer[0])
        if self._treffer:
            return self._meldung("Mehrere Artikel gefunden – bitte in der Liste anklicken.", theme.ORANGE_D)
        self._meldung(f"Nichts gefunden zu „{t}“. Bitte nochmal scannen oder anders eintippen.", ROT)
        self.scan.select_range(0, "end")

    def _aus_liste(self):
        i = self.liste.selected()
        if i is not None and i < len(self._treffer):
            self.waehle(self._treffer[i])

    def waehle(self, a):
        self.artikel = a
        self.v_scan.set("")
        self.liste.fill([])
        self.l_art.config(text=a["bez"], foreground=theme.FG)
        self.l_ein.config(text=a.get("einheit", ""))
        self.v_menge.set("1")
        self._meldung("", GRUEN)
        self.menge.focus_set()
        self.menge.select_range(0, "end")

    def _menge_aendern(self, d):
        try:
            m = parse_zahl(self.v_menge.get())
        except ValueError:
            m = 0
        self.v_menge.set(zahl_kurz(max(0, m + d), 4))

    def buchen(self):
        if not self.v_proj.get():
            return self._meldung("Bitte zuerst oben das Projekt wählen.", ROT)
        if not self.artikel:
            return self._meldung("Bitte zuerst einen Artikel scannen oder eintippen.", ROT)
        ma = self.v_ma.get().strip()
        if not ma:
            return self._meldung("Bitte oben rechts deinen Namen eintragen.", ROT)
        try:
            menge = parse_zahl(self.v_menge.get())
            b = self.daten.buchen(self.pmap[self.v_proj.get()], self.artikel, menge, ma)
        except ValueError as e:
            return self._meldung(f"Menge bitte als Zahl eingeben ({e}).", ROT)
        except Exception as e:
            return self._meldung(f"Das Buchen hat nicht geklappt: {e}", ROT)
        self.cfg.update(mitarbeiter=ma, projekt=self.pmap[self.v_proj.get()])
        lager_core.config_speichern(self.cfg)
        self._meldung(f"✓  {zahl_kurz(b['menge'], 4)} {b['einheit']}  {b['artikel_bez']}  gebucht", GRUEN)
        self.artikel = None
        self.l_art.config(text="Noch kein Artikel gewählt", foreground=theme.GREY)
        self.l_ein.config(text="")
        self.v_menge.set("1")
        self._heute_fuellen()
        self.scan.focus_set()

    def _heute_fuellen(self):
        self._heute = self.daten.heute()
        self.heute.fill([(i, (b["ts"][11:16], b["artikel_bez"], zahl_kurz(b["menge"], 4) + " " + b.get("einheit", ""), b["projekt_nr"]))
                         for i, b in enumerate(self._heute)])

    def rueckgaengig(self):
        i = self.heute.selected()
        if i is None:
            return self._meldung("Bitte rechts die Buchung anklicken, die zurückgenommen werden soll.", ROT)
        b = self._heute[i]
        if not messagebox.askyesno("Rückgängig", f"Diese Buchung zurücknehmen?\n\n{zahl_kurz(b['menge'], 4)} {b.get('einheit', '')}  {b['artikel_bez']}", parent=self.root):
            return
        try:
            self.daten.storno(b, self.v_ma.get().strip() or b.get("mitarbeiter", ""))
        except Exception as e:
            return self._meldung(str(e), ROT)
        self._heute_fuellen()
        self._meldung("Buchung wurde zurückgenommen.", theme.ORANGE_D)

    def run(self):
        if self.ok:
            self.root.mainloop()


def main():
    LagerFenster().run()
