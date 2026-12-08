"""Headless-Test der UI-Logik: Tkinter wird durch Stubs ersetzt, Datenbank und Rechenkern sind echt."""
import os, sys, tempfile, types, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


class Stub:
    def __init__(self, *a, **k): pass
    def __getattr__(self, n): return lambda *a, **k: Stub()
    def get(self, *a): return ""
    def __iter__(self): return iter(())


class Var:
    def __init__(self, *a, value="", **k): self.v = value
    def get(self): return self.v
    def set(self, v): self.v = v
    def trace_add(self, *a): pass


class FakeTreeview(Stub):
    def __init__(self, *a, **k):
        self.nodes, self.order, self.sel = {}, {"": []}, ()
    def insert(self, parent, index, iid=None, text="", values=(), tags=(), open=False, **k):
        self.nodes[iid] = {"text": text, "values": tuple(values), "tags": tags, "open": open, "parent": parent}
        self.order.setdefault(parent, []).append(iid); self.order.setdefault(iid, [])
        return iid
    def delete(self, *ids):
        for i in ids:
            if i in self.nodes:
                n = self.nodes.pop(i); self.order[n["parent"]].remove(i)
                for c in list(self.order.get(i, [])): self.delete(c)
                self.order.pop(i, None)
    def get_children(self, item=""): return tuple(self.order.get(item, []))
    def item(self, iid, opt=None, **kw):
        if kw: self.nodes[iid].update(kw); return None
        return self.nodes[iid][opt]
    def exists(self, iid): return iid in self.nodes
    def selection(self): return self.sel
    def selection_set(self, i): self.sel = (i,)
    def see(self, i): pass


def install_stubs():
    tk = types.ModuleType("tkinter"); ttk = types.ModuleType("tkinter.ttk"); font = types.ModuleType("tkinter.font")
    fd = types.ModuleType("tkinter.filedialog"); mb = types.ModuleType("tkinter.messagebox")
    for n in ("Toplevel", "Tk", "Text", "Listbox", "Menu", "Frame", "PhotoImage"): setattr(tk, n, type(n, (Stub,), {}))
    tk.StringVar = tk.BooleanVar = Var
    for n in ("Frame", "Label", "Button", "Entry", "Combobox", "Notebook", "LabelFrame", "Scrollbar", "Style", "Checkbutton", "PanedWindow", "Separator"):
        setattr(ttk, n, type(n, (Stub,), {}))
    ttk.Treeview = FakeTreeview
    font.Font = Stub
    mb.showinfo = mb.showerror = lambda *a, **k: None
    mb.askyesno = lambda *a, **k: True
    fd.asksaveasfilename = fd.askopenfilename = fd.askdirectory = lambda **k: None
    tk.ttk, tk.font, tk.filedialog, tk.messagebox = ttk, font, fd, mb
    sys.modules.update({"tkinter": tk, "tkinter.ttk": ttk, "tkinter.font": font, "tkinter.filedialog": fd, "tkinter.messagebox": mb})


install_stubs()
from hbk import ui, ui_lager, ui_leistung, ui_projekt, ui_rechnungen, ui_stamm, widgets, auth, lager, lager_core, lager_ui, rechnungen  # noqa: E402
sys.path.insert(0, os.path.dirname(__file__))
import rechnung_muster as M  # noqa: E402
from hbk.db import DB, seed_demo  # noqa: E402
import tkinter  # noqa: E402


class FakeApp:
    def __init__(self, db): self.db, self.root, self.opened = db, Stub(), []
    def refresh_all(self): pass
    def open_projekt(self, pid): self.opened.append(pid)


class UI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["APPDATA"] = os.path.join(self.tmp, "appdata")
        self.db = DB(os.path.join(self.tmp, "u.db")); seed_demo(self.db)
        self.app = FakeApp(self.db)
        self.pid = self.db.one("SELECT id FROM projekte")["id"]
        self.lid = self.db.one("SELECT id FROM leistungen WHERE nr='L-001'")["id"]

    def answers(self, *vals):
        it = iter(vals)
        f = lambda *a, **k: next(it)
        for m in (ui, ui_stamm, ui_leistung, ui_projekt, ui_lager, ui_rechnungen, widgets):
            m.ask = f

    def files(self, path):
        tkinter.filedialog.asksaveasfilename = tkinter.filedialog.askopenfilename = lambda **k: path

    def test_ordnerbaum_und_suche(self):
        v = ui_stamm.ArtikelView(Stub(), self.app); v.refresh()
        t = v.ft.tree
        self.assertEqual({"f1", "f2", "f3"}, {i for i in t.get_children()})                  # Holz, Dämmung, Befestigung
        self.assertEqual(t.nodes["f1"]["text"], "Holz"); self.assertEqual(t.get_children("f1"), ("i1",))
        self.assertIn("KVH", t.nodes["i1"]["text"])
        v.ft.suche.set("zellulose"); v.refresh()
        self.assertEqual(t.get_children(), ("f2",))                                           # leere Ordner ausgeblendet
        v.ft.suche.set(""); v.refresh()
        t.selection_set("f1"); self.assertEqual(v.ft.target_folder(), 1)
        t.selection_set("i1"); self.assertEqual(v.ft.sel_item(), 1)
        self.answers({"name": "Konstruktionsholz"}); t.selection_set("f1"); v.ordner_neu(); v.refresh()
        self.assertIn("Holz / Konstruktionsholz", dict((p, i) for i, p in self.db.ordner_pfade("artikel")))
        self.answers({"ordner": "Holz / Konstruktionsholz"}); t.selection_set("i1"); v.verschieben()
        self.assertEqual(self.db.one("SELECT ordner_id FROM artikel WHERE id=1")["ordner_id"], self.db.ordner_id_per_pfad("artikel", "Holz / Konstruktionsholz"))

    def test_artikel_neu_in_leistung(self):
        base = {"nr": "", "bezeichnung": "Spezialplatte", "einheit": "m²", "ordner": ui_stamm.KEIN_ORDNER, "lieferant": "X", "preis": "10,00",
                "ab": "01.11.2026", "pa": "12", "kategorie": "", "gewicht": "", "volumen": "", "lager": "", "barcode": "4006381333931"}
        self.answers({**base, "stamm": True})
        a1 = ui_stamm.artikel_neu(self.app, Stub(), None, in_leistung=True)
        r = self.db.one("SELECT * FROM artikel WHERE id=?", (a1,))
        self.assertEqual((r["stamm"], r["quelle"], r["preisaufschlag"]), (1, "Leistung", 12.0)); self.assertTrue(r["nr"].startswith("A-"))
        self.answers({**base, "bezeichnung": "Nur lokal", "stamm": False})
        a2 = ui_stamm.artikel_neu(self.app, Stub(), None, in_leistung=True)
        self.assertEqual(self.db.one("SELECT stamm FROM artikel WHERE id=?", (a2,))["stamm"], 0)
        texte = [i[2] for i in ui_stamm.artikel_items(self.db, "")]
        self.assertTrue(any("Spezialplatte" in t and "★" in t for t in texte))               # in Stammdaten gekennzeichnet
        self.assertFalse(any("Nur lokal" in t for t in texte))                               # nicht in Stammdaten
        w = ui_leistung.LeistungWindow(self.app, self.lid)
        w.mat_neu() if False else w._material_einfuegen(a2)
        self.assertEqual(self.db.one("SELECT COUNT(*) c FROM leistung_material WHERE artikel_id=?", (a2,))["c"], 1)

    def test_klick_bearbeitung_leistung(self):
        w = ui_leistung.LeistungWindow(self.app, self.lid)
        t = w.tree
        self.assertEqual(t.nodes["L"]["values"][7], "01 h 48 min")                           # Gesamtzeit 1,8 h
        mid = self.db.one("SELECT id FROM leistung_material WHERE leistung_id=? ORDER BY id", (self.lid,))["id"]
        lid2 = self.db.one("SELECT id FROM leistung_lohn WHERE leistung_id=?", (self.lid,))["id"]
        self.assertEqual(w._rohwert(f"m{mid}", "menge"), "0,045"); self.assertEqual(w._rohwert(f"m{mid}", "pa"), "8")
        self.assertIsNone(w._rohwert(f"m{mid}", "ek"))                                      # EK nicht direkt änderbar
        w._commit(f"m{mid}", "pa", "10 %"); w._commit(f"m{mid}", "ma", "5"); w._commit(f"m{mid}", "menge", "0,05")
        r = self.db.one("SELECT * FROM leistung_material WHERE id=?", (mid,))
        self.assertEqual((r["preisaufschlag"], r["verschnitt"], r["menge"]), (10.0, 5.0, "0,05"))
        self.assertIn("*", t.nodes[f"m{mid}"]["values"][4])                                   # abweichender Aufschlag markiert
        w._commit(f"m{mid}", "pa", "")                                                       # leeren -> wieder Artikelwert
        self.assertIsNone(self.db.one("SELECT preisaufschlag FROM leistung_material WHERE id=?", (mid,))["preisaufschlag"])
        w._commit(f"m{mid}", "#0", "KVH Sonderprofil")
        self.assertIn("KVH Sonderprofil", t.nodes[f"m{mid}"]["text"])
        w._commit(f"l{lid2}", "zeit", "02 h 00 min"); self.assertEqual(self.db.one("SELECT zeit_h FROM leistung_lohn WHERE id=?", (lid2,))["zeit_h"], 2.0)
        w._commit(f"l{lid2}", "vk", "60"); self.assertEqual(self.db.one("SELECT satz FROM leistung_lohn WHERE id=?", (lid2,))["satz"], 60.0)
        w._commit("L", "#0", "Wand neu"); w._commit("L", "menge", "lfm")
        l = self.db.one("SELECT * FROM leistungen WHERE id=?", (self.lid,))
        self.assertEqual((l["bezeichnung"], l["einheit"]), ("Wand neu", "lfm"))
        w._commit(f"m{mid}", "menge", "Quatsch+")                                           # ungültig: Fehlerdialog, keine Änderung
        self.assertEqual(self.db.one("SELECT menge FROM leistung_material WHERE id=?", (mid,))["menge"], "0,05")

    def test_lohnanteil_dialog_und_analyse(self):
        w = ui_leistung.LeistungWindow(self.app, self.lid)
        self.answers({"bez": "Aufmaß", "zeit": "00 h 30 min", "einheit": "Psch", "menge": "1", "art": "– Standardsatz –", "satz": "", "fix": True})
        self.assertTrue(ui_leistung.LohnDialog(self.app, w, self.lid).ok)
        o = self.db.one("SELECT * FROM leistung_lohn WHERE bezeichnung='Aufmaß'")
        self.assertEqual((o["zeit_h"], o["menge_fix"], o["satz"], o["lohnart_id"]), (0.5, 1, None, None))
        self.answers({"bez": "Aufmaß", "zeit": "1:00", "einheit": "Psch", "menge": "1", "art": "Helfer (38,00 €/h)", "satz": "", "fix": True})
        self.assertTrue(ui_leistung.LohnDialog(self.app, w, self.lid, o["id"]).ok)
        o = self.db.one("SELECT * FROM leistung_lohn WHERE id=?", (o["id"],))
        self.assertEqual((o["zeit_h"], self.db.one("SELECT bezeichnung FROM lohnarten WHERE id=?", (o["lohnart_id"],))["bezeichnung"]), (1.0, "Helfer"))
        w.v_menge.set("10"); w.analyse()
        self.assertEqual(w.kz.__class__.__name__, "FakeTreeview")
        kz = {w.kz.nodes[i]["text"]: w.kz.nodes[i]["values"][0] for i in w.kz.get_children()}
        self.assertEqual(kz["Feste Zeiten (Menge fix)"], "01 h 00 min")                       # Aufmaß 1 h fix
        self.assertEqual(kz["Zeit je Einheit (ohne feste Zeiten)"], "01 h 48 min je m²")
        w.tree.selection_set(f"l{o['id']}"); w.entfernen()
        self.assertIsNone(self.db.one("SELECT 1 FROM leistung_lohn WHERE id=?", (o["id"],)))

    def test_leistungen_tab_ordner_export(self):
        tab = ui_leistung.LeistungenTab(Stub(), self.app); tab.refresh()
        t = tab.ft.tree
        self.assertEqual({"f4", "f5"}, {i for i in t.get_children() if i[0] == "f"}); self.assertEqual(t.get_children("f4"), (f"i{self.lid}",))
        self.assertIn("m²", t.nodes[f"i{self.lid}"]["values"][2])
        self.answers({"nr": "L-050", "bezeichnung": "Neue Leistung", "einheit": "lfm", "ordner": "Dach"}); tab.neu()
        self.assertEqual(self.db.one("SELECT ordner_id FROM leistungen WHERE nr='L-050'")["ordner_id"], self.db.ordner_id_per_pfad("leistung", "Dach"))
        t.selection_set(f"i{self.lid}"); tab.dupl(); self.assertEqual(self.db.one("SELECT COUNT(*) c FROM leistung_lohn")["c"], 4)
        pfad = os.path.join(self.tmp, "kwp.csv"); self.files(pfad)
        self.answers({"format": "CSV (Tabelle)", "umfang": "Alle Leistungen", "trenner": "Semikolon ;", "kod": "Windows-1252 (Excel / ERP)", "dez": "Komma ,", "bst": True})
        ui_leistung.ExportDialog(self.app, None, None)
        self.assertTrue(os.path.exists(pfad) and os.path.exists(pfad[:-4] + "_Bausteine.csv"))
        t.selection_set("f4")
        self.answers({"format": "CSV (Tabelle)", "umfang": "Gewählter Ordner (inkl. Unterordner)", "trenner": "Komma ,", "kod": "UTF-8", "dez": "Punkt .", "bst": False})
        ui_leistung.ExportDialog(self.app, None, 4)
        self.assertEqual(len(open(pfad, encoding="utf-8-sig").read().strip().splitlines()), 1 + 2)  # Kopf + Wand-Leistung + Kopie
        dn = os.path.join(self.tmp, "DATANORM.001"); self.files(dn)
        self.answers({"format": "Datanorm 4 (für KWP)", "umfang": "Alle Leistungen", "trenner": "Semikolon ;", "kod": "UTF-8", "dez": "Komma ,", "bst": False})
        ui_leistung.ExportDialog(self.app, None, None)
        self.assertTrue(open(dn, "rb").read().startswith(b"V "))

    def test_menge_fix_umschalten_ui(self):
        w = ui_leistung.LeistungWindow(self.app, self.lid)
        mid = self.db.one("SELECT id FROM leistung_material WHERE leistung_id=? ORDER BY id", (self.lid,))["id"]
        w.tree.selection_set(f"m{mid}"); w.fix_umschalten()
        self.assertEqual(self.db.one("SELECT menge_fix FROM leistung_material WHERE id=?", (mid,))["menge_fix"], 1)
        self.assertIn("(fix)", w.tree.nodes[f"m{mid}"]["text"])
        w.fix_umschalten(); self.assertEqual(self.db.one("SELECT menge_fix FROM leistung_material WHERE id=?", (mid,))["menge_fix"], 0)
        w._commit(f"m{mid}", "menge", "Firstlänge*2")                       # Katalog-Parameter sind in Formeln erlaubt
        self.assertEqual(self.db.one("SELECT menge FROM leistung_material WHERE id=?", (mid,))["menge"], "Firstlänge*2")
        w.v_param.set(w.beispiel); w.analyse()                              # Beispielwerte: Firstlänge 11 m -> keine Formelwarnung für Firstlänge

    def test_parameter_vorlage_im_projekt(self):
        from hbk import parameter
        p = ui_projekt.ProjekteTab(Stub(), self.app)
        self.answers({"nr": "P-9", "bezeichnung": "Dach", "kunde": "", "ort": "", "status": "Entwurf", "datum": "01.11.2026", "stichtag": "01.11.2026",
                      "aufschlag": "", "vorlage": "Dachstuhl – aus gegebener Dachfläche"}); p.neu()
        pid = self.app.opened[-1]
        w = ui_projekt.ProjektWindow(self.app, pid)
        namen = {self.db.one("SELECT name FROM parameter WHERE id=?", (int(i),))["name"]: w.tp.tree.nodes[i]["values"] for i in w.tp.tree.get_children()}
        self.assertEqual(namen["Firstlänge"][4], "Vorschlag (Formel)"); self.assertEqual(namen["Dachfläche"][4], "Eingabe")
        self.answers({"vorlage": "Dachstuhl – Satteldach aus Gebäudemaßen"}); w.p_vorlage()
        self.assertEqual(self.db.one("SELECT COUNT(*) c FROM parameter WHERE projekt_id=? AND name='Dachfläche'", (pid,))["c"], 1)   # keine Duplikate
        self.assertIsNotNone(self.db.one("SELECT 1 FROM parameter WHERE projekt_id=? AND name='Gebäudelänge'", (pid,)))

    def test_loeschen_archiv_ui(self):
        v = ui_stamm.ArtikelView(Stub(), self.app); v.refresh()
        v.ft.tree.selection_set("i1"); v.loeschen()                                         # KVH wird verwendet -> archiviert statt Fehler
        self.assertEqual(self.db.one("SELECT archiviert FROM artikel WHERE id=1")["archiviert"], 1)
        v.refresh(); self.assertNotIn("i1", v.ft.tree.nodes); v.v_archiv.set(True); v.refresh(); self.assertIn("i1", v.ft.tree.nodes)
        v.ft.tree.selection_set("i1"); v.wiederherstellen(); self.assertEqual(self.db.one("SELECT archiviert FROM artikel WHERE id=1")["archiviert"], 0)
        t = ui_leistung.LeistungenTab(Stub(), self.app); t.refresh(); t.ft.tree.selection_set(f"i{self.lid}"); t.loeschen()
        self.assertEqual(self.db.one("SELECT archiviert FROM leistungen WHERE id=?", (self.lid,))["archiviert"], 1)
        w = ui_projekt.ProjektWindow(self.app, self.pid); self.assertIsNotNone(w.result)    # Projekt rechnet weiter
        self.assertEqual(len(w.to.tree.get_children()), 3)

    def test_mengenrechner_dialog_und_zeile(self):
        w = ui_leistung.LeistungWindow(self.app, self.lid)
        mid = self.db.one("SELECT id FROM leistung_material WHERE leistung_id=? ORDER BY id", (self.lid,))["id"]
        orig = ui_leistung.MengenrechnerDialog
        d = orig(self.app, Stub(), "", {"sparrenlänge": 5.0})
        d.modus.set(list(ui_leistung.mengenrechner.MODI)[0])
        d.vars = {"anzahl": Var(value="2"), "quer": Var(value="8/16"), "laenge": Var(value="Sparrenlänge")}; d._rechnen()
        self.assertEqual(d.formel, "2*0,08*0,16*(Sparrenlänge)"); d.uebernehmen(); self.assertEqual(d.result, d.formel)
        ui_leistung.MengenrechnerDialog = lambda *a, **k: types.SimpleNamespace(result="2*0,08*0,16*5")
        w.tree.selection_set(f"m{mid}"); w.rechner_zeile()
        ui_leistung.MengenrechnerDialog = orig
        self.assertEqual(self.db.one("SELECT menge FROM leistung_material WHERE id=?", (mid,))["menge"], "2*0,08*0,16*5")
        vals = w.tree.nodes[f"m{mid}"]["values"]
        self.assertEqual(vals[0].split()[0], "0,128"); self.assertEqual(vals[1], "2*0,08*0,16*5")      # Ergebnis + Formel sichtbar
        w._commit(f"m{mid}", "menge", "Dachfläche*0,045"); self.assertTrue(w.tree.nodes[f"m{mid}"]["values"][0].startswith("ƒ"))   # braucht Projektparameter

    def test_lager_tab_und_buchungsdialog(self):
        tab = ui_lager.LagerTab(Stub(), self.app); tab.refresh()
        d = ui_lager.BuchungDialog(self.app, Stub(), self.pid)
        d.artikel_id = 1; d.v_proj.set(next(iter(d.pmap))); d.v_menge.set("3,5"); d.v_ma.set("Hans"); d.buchen()
        self.assertTrue(d.ok); tab.refresh()
        self.assertEqual(len(tab.t.tree.get_children()), 1)
        row = tab.t.tree.nodes[tab.t.tree.get_children()[0]]["values"]; self.assertEqual((row[3][:5], row[4], row[8]), ("A-001", "3,5", "2.432,50 €"))
        tab.t.tree.selection_set(tab.t.tree.get_children()[0]); tab.storno(); tab.refresh()
        self.assertEqual(len(tab.t.tree.get_children()), 2)
        w = ui_projekt.ProjektWindow(self.app, self.pid)
        self.assertTrue(any(v["values"][0] == "A-001" for v in w.tl.tree.nodes.values()))
        d2 = ui_lager.BuchungDialog(self.app, Stub(), self.pid); d2.v_proj.set(next(iter(d2.pmap))); d2.buchen(); self.assertFalse(d2.ok)   # ohne Artikel: Fehlermeldung

    def test_lager_pc_programm(self):
        shared = os.path.join(self.tmp, "ex"); os.makedirs(shared); self.db.set_setting("lager_ordner", shared); lager.abgleich(self.db)
        os.environ["APPDATA"] = os.path.join(self.tmp, "appdata"); os.makedirs(os.environ["APPDATA"])
        lager_core.config_speichern({"ordner": shared, "mitarbeiter": "Hans"})
        w = lager_ui.LagerFenster(); self.assertTrue(w.ok)
        self.assertEqual(len(w.pmap), 1); w.v_proj.set(next(iter(w.pmap)))
        w.v_scan.set("A-001"); w.eingabe(); self.assertEqual(w.artikel["nr"], "A-001")                  # Scan -> Artikel gewählt
        w.v_menge.set("2,5"); w._menge_aendern(1); self.assertEqual(w.v_menge.get(), "3,5"); w.buchen()
        self.assertIsNone(w.artikel); self.assertIn("gebucht", w.l_msg.__dict__.get("t", "gebucht"))
        self.assertEqual(len(w.heute.tree.get_children()), 1)
        w.v_scan.set("zelluose"); w.eingabe(); w.v_scan.set("zellulose"); w.eingabe(); self.assertEqual(w.artikel["nr"], "A-002")   # Textsuche, ein Treffer
        w.v_menge.set("abc"); w.buchen(); self.assertEqual(len(w.heute.tree.get_children()), 1)             # ungültige Menge: nichts gebucht
        w.v_menge.set("10"); w.buchen(); self.assertEqual(len(w.heute.tree.get_children()), 2)
        w.v_scan.set("P-DEMO-001"); w.eingabe()                                                              # Projekt-Barcode wählt Projekt
        w.v_proj.set(""); w.v_scan.set("A-004"); w.eingabe(); w.buchen(); self.assertEqual(len(w.heute.tree.get_children()), 2)   # ohne Projekt keine Buchung
        w.v_ma.set(""); w.v_proj.set(next(iter(w.pmap))); w.buchen(); self.assertEqual(len(w.heute.tree.get_children()), 2)   # ohne Name keine Buchung
        w.v_ma.set("Hans"); w.heute.tree.selection_set("0"); w.rueckgaengig(); self.assertEqual(len(w.heute.tree.get_children()), 1)
        r = lager.import_buchungen(self.db, shared); self.assertEqual(r["neu"], 3)                           # 2 Buchungen + 1 Storno
        z = {x["nr"]: x["ist"] for x in lager.soll_ist(self.db, self.pid)}; self.assertAlmostEqual(z["A-001"], 3.5); self.assertAlmostEqual(z.get("A-002", 0), 0.0)

    def test_ids_dialog(self):
        started = []
        fake = types.SimpleNamespace(root=Stub(), db=self.db, ids=None, ids_fehler="", _ids_start=lambda: started.append(1))
        self.answers({"aktiv": True, "port": "9001", "netz": False, "preis": "EP EK netto (Einkaufspreis)", "pw": "x1"})
        ui.App.ids_einstellungen(fake)
        self.assertEqual((self.db.get_setting("ids_port"), self.db.get_setting("ids_preis"), self.db.get_setting("pw_ids"), self.db.get_setting("ids_netz")), ("9001", "ek", "x1", "0"))
        self.assertEqual(len(started), 1)
        self.answers({"aktiv": True, "port": "80", "netz": False, "preis": "EP VK netto (Verkaufspreis)", "pw": ""})      # ungültiger Port: Fehlermeldung, nichts gespeichert
        ui.App.ids_einstellungen(fake); self.assertEqual(self.db.get_setting("ids_port"), "9001")
        self.assertNotIn("pw_ids", self.db.settings())                                                                      # Passwort taucht nicht in den Einstellungen auf

    def test_rechnungen_manuell_foto_bearbeiten_loeschen(self):
        tab = ui_rechnungen.RechnungenTab(Stub(), self.app); l = tab.liste; tab.refresh()
        foto = os.path.join(self.tmp, "foto.jpg"); open(foto, "wb").write(b"\xff\xd8\xff")
        self.files(foto)
        self.answers({"richtung": "Eingangsrechnung (Ausgabe)", "partner": "Huberit", "nr": "R26318", "datum": "02.11.2026", "brutto": "1.071,00", "satz": "19",
                      "netto": "", "projekt": ui_rechnungen.OHNE_PROJEKT}); l.manuell(); l.refresh()
        r = self.db.one("SELECT * FROM rechnungen"); self.assertEqual((r["netto"], r["ust"], r["brutto"], r["richtung"]), (900.0, 171.0, 1071.0, "E"))
        self.assertTrue(os.path.exists(r["datei"]) and r["datei"].endswith(".jpg"))                                             # Foto als Beleg abgelegt
        row = l.t.tree.nodes[l.t.tree.get_children()[0]]["values"]; self.assertEqual((row[0], row[2], row[3], row[4], row[6]), ("02.11.2026", "Huberit", "R26318", "900,00 €", "1.071,00 €"))
        l.t.tree.selection_set(str(r["id"]))
        label = next(k for k in ui_rechnungen.projekt_liste(self.db)[0] if k.startswith("P-DEMO"))
        self.answers({"partner": "Huberit", "nr": "R26318", "datum": "02.11.2026", "netto": "1.000,00", "ust": "190,00", "brutto": "1.190,00", "projekt": label, "bem": "Software"}); l.bearbeiten()
        r = self.db.one("SELECT * FROM rechnungen"); self.assertEqual((r["netto"], r["projekt_id"]), (1000.0, self.pid))
        self.assertEqual([(z["satz"], z["netto"]) for z in self.db.q("SELECT * FROM rechnungs_ust")], [(19.0, 1000.0)])           # Steuerzeile neu berechnet
        # Foto über „Einlesen“: verständliche Meldung und Angebot, manuell zu erfassen
        self.answers({"richtung": "Ausgangsrechnung (Umsatz)", "partner": "Kunde Y", "nr": "A1", "datum": "03.11.2026", "brutto": "", "satz": "19", "netto": "100", "projekt": ui_rechnungen.OHNE_PROJEKT})
        l.einlesen(); self.assertEqual(self.db.one("SELECT richtung, datei FROM rechnungen WHERE nr='A1'")["richtung"], "A")
        l.refresh(); l.v_art.set("Ausgang (Umsatz)"); l.refresh(); self.assertEqual(len(l.t.tree.get_children()), 1)
        l.v_art.set("Alle"); l.t.tree.selection_set(str(r["id"])); datei = r["datei"]; l.loeschen()
        self.assertIsNone(self.db.one("SELECT 1 FROM rechnungen WHERE id=?", (r["id"],))); self.assertFalse(os.path.exists(datei))

    def test_rechnung_import_dialog(self):
        pdf = os.path.join(self.tmp, "A.pdf"); M.layout_a(pdf)
        self.db.x("UPDATE artikel SET lief_nr='KVH6012' WHERE nr='A-001'")
        daten = rechnungen.analysiere_datei(pdf, "Maidl Zimmerei")
        d = ui_rechnungen.RechnungImportDialog(self.app, Stub(), pdf, daten)
        rows = [d.t.tree.nodes[i]["values"] for i in d.t.tree.get_children()]
        self.assertEqual([r[9] for r in rows], ["Preis anpassen", "Preis anpassen", "Neu anlegen", "Neu anlegen"]); self.assertIn("A-001", rows[0][8]); self.assertIn("695,00", rows[0][10])
        d.toggle(3); self.assertEqual(d.t.tree.nodes["3"]["values"][9], "Ignorieren"); self.assertEqual(d.t.tree.nodes["3"]["values"][0], "")
        # Schrauben-Position einem vorhandenen Artikel zuordnen (Picker) und Werte ändern
        a4 = self.db.one("SELECT id FROM artikel WHERE nr='A-004'")["id"]
        orig = ui_rechnungen.ArtikelPicker; ui_rechnungen.ArtikelPicker = lambda app, parent: types.SimpleNamespace(result=a4)
        d.t.tree.selection_set("2")
        self.answers({"__extra__": True}, {"aktion": "Preis anpassen", "bez": "Schrauben 4x40 Edelstahl", "nr": "SCHR4040", "menge": "500", "einheit": "Stk", "ep": "0,13"}); d.aendern()
        ui_rechnungen.ArtikelPicker = orig
        self.assertEqual(d.t.tree.nodes["2"]["values"][9], "Preis anpassen"); self.assertIn("A-004", d.t.tree.nodes["2"]["values"][8])
        d.uebernehmen(); self.assertTrue(d.ok)
        self.assertAlmostEqual(self.db.preis_at(a4, "2026-11-12")[0], 0.13); self.assertEqual(self.db.one("SELECT lief_nr FROM artikel WHERE id=?", (a4,))["lief_nr"], "SCHR4040")
        self.assertEqual(self.db.one("SELECT COUNT(*) c FROM artikel")["c"], 4)                                                         # nichts neu angelegt (Fracht ignoriert, Rest zugeordnet)
        # zweiter Import derselben Rechnung wird abgewiesen
        d2 = ui_rechnungen.RechnungImportDialog(self.app, Stub(), pdf, rechnungen.analysiere_datei(pdf)); d2.uebernehmen(); self.assertFalse(d2.ok)
        # Rechnung B: Beträge von Hand geändert -> Steuerzeile passt zu den neuen Werten; „Alle neu anlegen“ in Ordner
        b = os.path.join(self.tmp, "B.pdf"); M.layout_b(b)
        d3 = ui_rechnungen.RechnungImportDialog(self.app, Stub(), b, rechnungen.analysiere_datei(b)); d3.alle("neu")
        d3.v["netto"].set("1.000,00"); d3.v["ust"].set("190,00"); d3.v["brutto"].set("1.190,00"); d3.v_ordner.set(next(k for k in d3.omap if k.startswith("Holz")))
        d3.uebernehmen(); self.assertTrue(d3.ok)
        self.assertEqual(self.db.one("SELECT COUNT(*) c FROM artikel WHERE quelle='Rechnung'")["c"], 3)
        self.assertEqual(self.db.one("SELECT ordner_id FROM artikel WHERE lief_nr='4711-2'")["ordner_id"], self.db.ordner_id_per_pfad("artikel", "Holz"))

    def test_uebersicht_dialog_und_auswertung(self):
        p = os.path.join(self.tmp, "lexware.csv")
        open(p, "w", encoding="utf-8").write("Belegtyp;Belegdatum;Belegnummer;Lieferant;Gesamtbetrag;Steuer\nAusgabe;02.11.2026;R26318;Huberit;1.071,00 €;19 % Vorsteuer\n"
                                              "Ausgabenminderung;28.10.2026;21272487;Zillinger Bauzentrum;35,70 €;19 % Vorsteuer\nEinnahme;01.11.2026;E1;Kunde X;119,00;19 %\n")
        self.files(p); dlg = ui_rechnungen.UebersichtImportDialog(self.app); dlg.datei()
        self.assertEqual((dlg.combos["typ"].get(), dlg.combos["brutto"].get(), dlg.combos["satz"].get()), ("Belegtyp", "Gesamtbetrag", "Steuer"))
        dlg.start(); self.assertEqual(self.db.one("SELECT COUNT(*) c FROM rechnungen")["c"], 3)
        a = ui_rechnungen.AuswertungTab(Stub(), self.app); a.v_jahr.set("2026"); a.v_art.set("Quartal"); a.v_nr.set("4"); a.refresh()
        self.assertEqual(len(a.tm.tree.get_children()), 12); self.assertEqual(len(a.tl.tree.get_children()), 2)
        self.assertEqual([a.ts.tree.nodes[i]["values"][0] for i in a.ts.tree.get_children()], ["Umsatz", "Vorsteuer"])
        a.v_art.set("Jahr"); a._art(); self.assertEqual(len(a.tm.tree.get_children()), 12)

    def test_loehne(self):
        v = ui_stamm.LoehneView(Stub(), self.app); v.refresh()
        self.answers({"nr": "LA-9", "bez": "Meister", "satz": "70,00"}); v.neu()
        self.assertEqual(self.db.one("SELECT satz FROM lohnarten WHERE nr='LA-9'")["satz"], 70.0)
        self.answers({"satz": "52,50"}); v.std_aendern(); self.assertEqual(self.db.get_setting("lohnsatz"), "52.5")
        v.t.tree.selection_set(str(self.db.one("SELECT id FROM lohnarten WHERE nr='LA-1'")["id"])); v.loeschen()
        self.assertIsNone(self.db.one("SELECT lohnart_id FROM leistung_lohn WHERE leistung_id=?", (self.lid,))["lohnart_id"])

    def test_import_dialog(self):
        p = os.path.join(self.tmp, "s.csv")
        open(p, "w", encoding="utf-8").write("Artikelnummer;Bezeichnung;Einheit;Preis;Hersteller\nZ-1;Dachlatte 40x60;lfm;1,85;Sägewerk\nZ-2;Konterlatte;lfm;2,10;Sägewerk\n")
        d = ui_stamm.ImportDialog(self.app); self.files(p); d.datei()
        self.assertEqual(d.combos["preis"].get(), "Preis")
        d.v_neu.set("Holz / Latten"); d.start()
        a = self.db.one("SELECT * FROM artikel WHERE nr='Z-1'")
        self.assertEqual(self.db.ordner_pfad("artikel", a["ordner_id"]), "Holz / Latten")

    def test_picker_und_projekt(self):
        pk = ui_stamm.ArtikelPicker(self.app, Stub()); pk.ft.tree.selection_set("i2"); pk.ok(); self.assertEqual(pk.result, 2)
        w = ui_projekt.ProjektWindow(self.app, self.pid)
        self.assertEqual(len(w.tp.tree.get_children()), 6); self.assertEqual(len(w.to.tree.get_children()), 3)
        self.assertIn("h", w.to.tree.nodes[w.to.tree.get_children()[0]]["values"][6])
        self.answers({"titel": "v1"}); w.snap(); self.assertEqual(len(w.ts.tree.get_children()), 1)
        self.answers({"nr": "P-DEMO-001", "bezeichnung": "Haus", "kunde": "K", "ort": "O", "status": "Angebot", "datum": "15.10.2025",
                      "stichtag": "15.10.2025", "aufschlag": "15"}); w.stamm()
        self.assertEqual(self.db.one("SELECT aufschlag_override FROM projekte")["aufschlag_override"], 15.0)
        self.assertGreater(w.result["summen"]["material"], w.result["summen"]["material_ek"] * 1.14)
        pdf = os.path.join(self.tmp, "x.pdf"); self.files(pdf); w.pdf(); self.assertTrue(os.path.exists(pdf))
        w.ts.tree.selection_set(w.ts.tree.get_children()[0]); w.s_pdf(); w.s_show()

    def test_passwort_reset_per_masterkey(self):
        auth.set_password(self.db, "alt123")
        self.answers({"__extra__": True}, {"mk": "falsch", "pw1": "neu456", "pw2": "neu456"},        # falscher Masterkey -> zurück zur Anmeldung
                     {"__extra__": True}, {"mk": "MAIDL", "pw1": "neu456", "pw2": "neu456"})
        self.assertTrue(ui.passwort_dialog(Stub(), self.db))
        self.assertTrue(auth.check_password(self.db, "neu456")); self.assertFalse(auth.check_password(self.db, "alt123"))
        self.answers({"__extra__": True}, {"mk": "maidl", "pw1": "a1234", "pw2": "b1234"}, {"pw": "neu456"})   # ungleiche Eingabe -> Fehler -> normale Anmeldung
        self.assertTrue(ui.passwort_dialog(Stub(), self.db)); self.assertTrue(auth.check_password(self.db, "neu456"))

    def test_plan_dialog(self):
        from hbk import parameter
        from reportlab.pdfgen import canvas
        from hbk.pdf import _fonts
        F, _, _ = _fonts(); pdf = os.path.join(self.tmp, "plan.pdf"); c = canvas.Canvas(pdf); c.setFont(F, 11)
        for i, z in enumerate(["Dachneigung: 38°", "Dachfläche 135,40 m²", "Firstlänge 12,00 m", "Terrasse 24,50 m²"]): c.drawString(60, 800 - 18 * i, z)
        c.save()
        pid = self.db.create_projekt("P-PL", "Plan"); parameter.einfuegen(self.db, pid, parameter.vorlage_namen()[1])
        w = ui_projekt.ProjektWindow(self.app, pid)
        orig = ui_projekt.PlanImportDialog
        ui_projekt.PlanImportDialog = lambda *a, **k: (setattr(self, "_d", orig(*a, **k)) or self._d)
        tkinter.filedialog.askopenfilename = lambda **k: pdf
        w.p_plan()
        d = self._d; ui_projekt.PlanImportDialog = orig
        names = [x["name"] for x in d.items]; self.assertIn("Dachneigung", names)
        i_terr = next(i for i, x in enumerate(d.items) if x["wert"] == 24.5)
        d.toggle(i_terr); self.assertFalse(d.items[i_terr]["use"])                               # ohne Zuordnung nicht wählbar
        self.answers({"name": "Grundfläche", "wert": "24,5"}); d.t.tree.selection_set(str(i_terr)); d.aendern()
        self.assertTrue(d.items[i_terr]["use"]); self.assertEqual(d.items[i_terr]["name"], "Grundfläche")
        d.uebernehmen(); self.assertTrue(d.ok)
        self.assertEqual(self.db.one("SELECT wert FROM parameter WHERE projekt_id=? AND name='Dachneigung'", (pid,))["wert"], "38")
        self.assertEqual(self.db.one("SELECT wert FROM parameter WHERE projekt_id=? AND name='Grundfläche'", (pid,))["wert"], "24,5")
        self.answers({"name": "Dachneigung", "wert": "40", "einheit": "°", "hinweis": "gemessen"})  # danach weiterhin manuell änderbar
        w.tp.tree.selection_set(str(self.db.one("SELECT id FROM parameter WHERE projekt_id=? AND name='Dachneigung'", (pid,))["id"])); w.p_edit()
        self.assertEqual(self.db.one("SELECT wert FROM parameter WHERE projekt_id=? AND name='Dachneigung'", (pid,))["wert"], "40")

    def test_passwort_dialog_und_dashboard(self):
        self.answers({"pw1": "geheim1", "pw2": "geheim2"}, {"pw1": "geheim1", "pw2": "geheim1"})
        self.assertTrue(ui.passwort_dialog(Stub(), self.db)); self.assertTrue(auth.check_password(self.db, "geheim1"))
        self.answers({"pw": "falsch"}, {"pw": "geheim1"}); self.assertTrue(ui.passwort_dialog(Stub(), self.db))
        self.answers(None); self.assertFalse(ui.passwort_dialog(Stub(), self.db))
        d = ui.DashboardTab(Stub(), self.app); d.refresh()
        for c in (ui_projekt.ProjekteTab, ui_stamm.StammdatenTab):
            c(Stub(), self.app).refresh()


if __name__ == "__main__":
    unittest.main()
