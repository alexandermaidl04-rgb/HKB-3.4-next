import csv, os, sys, tempfile, unittest, sqlite3
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from hbk.db import DB, seed_demo
from hbk.calc import berechne, berechne_leistung, rechenweg, evaluate, FormelFehler
from hbk.pdf import erzeuge_pdf
from hbk import auth, importer, export
from hbk.util import parse_zeit, fmt_zeit


sys.path.insert(0, os.path.dirname(__file__))
import rechnung_muster as M


class Core(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["APPDATA"] = os.path.join(self.tmp, "appdata")
        self.db = DB(os.path.join(self.tmp, "t.db"))
        seed_demo(self.db)
        self.pid = self.db.one("SELECT id FROM projekte")["id"]

    def test_berechnung_unabhaengig_nachgerechnet(self):
        r = berechne(self.db, self.pid)           # Stichtag 15.10.2025; Standardaufschlag 8 %, Zellulose 6 % (Artikel)
        kvh_ek = round(0.045 * 120 * 1.08 * 695, 2)
        kvh_vk = round(0.045 * 120 * 1.08 * 695 * 1.08, 2)
        zel_vk = round(0.16 * 40 * 120 * 1.03 * 0.92 * 1.06, 2)
        sch_vk = round(25 * 120 * 0.12 * 1.08, 2)
        lohn1 = round(120 * 1.8 * 55, 2)
        p1 = r["positionen"][0]
        self.assertAlmostEqual(p1["material_summe"], round(kvh_vk + zel_vk + sch_vk, 2), 1)
        self.assertAlmostEqual(p1["lohn"], lohn1, 2)
        self.assertAlmostEqual(p1["stunden"], 216, 6)
        hf_vk = round(85 * 1.05 * 19.9 * 1.08, 2)
        self.assertAlmostEqual(r["positionen"][1]["material_summe"], hf_vk, 1)
        netto = round(p1["material_summe"] + lohn1 + hf_vk + round(85 * .6 * 55, 2) + round(16 * 55, 2), 2)
        self.assertAlmostEqual(r["summen"]["netto"], netto, 1)       # Gemeinkosten/Gewinn = 0 %
        self.assertAlmostEqual(r["summen"]["brutto"], round(netto * 1.19, 2), 1)
        self.assertAlmostEqual(r["summen"]["stunden"], 216 + 51 + 16, 6)
        self.assertEqual(r["warnungen"], [])
        self.assertAlmostEqual(r["summen"]["aufschlag"], r["summen"]["material"] - r["summen"]["material_ek"], 2)

    def test_projekt_aufschlag_ueberschreibt(self):
        a = berechne(self.db, self.pid)["summen"]["material"]
        self.db.x("UPDATE projekte SET aufschlag_override=20 WHERE id=?", (self.pid,))
        r = berechne(self.db, self.pid)
        self.assertGreater(r["summen"]["material"], a)
        self.assertAlmostEqual(r["summen"]["material"], round(r["summen"]["material_ek"] * 1.2, 0), -1)
        self.assertIn("Projekt", "\n".join(rechenweg(r)))

    def test_lohn_fix_und_satzhierarchie(self):
        lid = self.db.x("INSERT INTO leistungen(nr,bezeichnung,einheit) VALUES('L-T','Test','m²')")
        self.db.x("INSERT INTO leistung_lohn(leistung_id,bezeichnung,zeit_h,einheit,menge,satz,menge_fix) VALUES(?,?,?,?,?,?,1)",
                  (lid, "Einrichten", 2.0, "Psch", "1", 60))
        self.db.x("INSERT INTO leistung_lohn(leistung_id,bezeichnung,zeit_h,einheit,menge) VALUES(?,?,?,?,?)",
                  (lid, "Arbeit", 0.5, "m²", "2"))      # kein Satz -> Standard 50 €/h
        z = berechne_leistung(self.db, lid, 10)
        self.assertAlmostEqual(z["lohn"][0]["stunden"], 2.0); self.assertAlmostEqual(z["lohn"][0]["summe"], 120.0)
        self.assertAlmostEqual(z["lohn"][1]["stunden"], 0.5 * 2 * 10); self.assertAlmostEqual(z["lohn"][1]["summe"], 500.0)
        self.assertAlmostEqual(z["stunden"], 12.0)
        la = self.db.one("SELECT id FROM lohnarten WHERE nr='LA-1'")["id"]
        self.db.x("UPDATE leistung_lohn SET lohnart_id=? WHERE bezeichnung='Arbeit'", (la,))
        self.assertAlmostEqual(berechne_leistung(self.db, lid, 10)["lohn"][1]["summe"], 550.0)   # Zimmerer 55 €/h

    def test_historisierung_reproduzierbar(self):
        r_alt = berechne(self.db, self.pid)
        sid = self.db.snapshot_speichern(self.pid, "Stand Okt", r_alt)
        aid = self.db.one("SELECT id FROM artikel WHERE nr='A-001'")["id"]
        self.db.preis_setzen(aid, "2025-10-10", 900.0)
        self.assertGreater(berechne(self.db, self.pid)["summen"]["brutto"], r_alt["summen"]["brutto"])
        self.assertEqual(self.db.snapshot_laden(sid)["summen"], r_alt["summen"])
        self.db.x("UPDATE projekte SET stichtag='2025-04-01' WHERE id=?", (self.pid,))
        self.assertLess(berechne(self.db, self.pid)["summen"]["brutto"], r_alt["summen"]["brutto"])

    def test_fehlender_preis_warnt(self):
        self.db.x("UPDATE projekte SET stichtag='2024-01-01' WHERE id=?", (self.pid,))
        self.assertTrue(berechne(self.db, self.pid)["warnungen"])

    def test_rechenweg_und_pdf(self):
        r = berechne(self.db, self.pid)
        txt = "\n".join(rechenweg(r))
        for s in ("Mengenaufschlag", "Preisaufschlag", "BRUTTO", "Lohn Abbund"):
            self.assertIn(s, txt)
        pfad = erzeuge_pdf(r, os.path.join(self.tmp, "t.pdf"), "Test GmbH", "Musterstr. 1")
        self.assertGreater(os.path.getsize(pfad), 3000)

    def test_formeln_sicher(self):
        for bad in ['__import__("os")', "(1).__class__", "2**999", "1/0", "x"]:
            with self.assertRaises(FormelFehler):
                evaluate(bad, {})
        self.assertAlmostEqual(evaluate("round(2,5*3;1)+max(1;2)"), 9.5)

    def test_ordner_loeschschutz_backup(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.x("DELETE FROM leistungen WHERE nr='L-001'")
        holz = self.db.ordner_id_per_pfad("artikel", "Holz")
        sub = self.db.ordner_anlegen("artikel", "Konstruktionsholz", holz)
        self.assertIn("Holz / Konstruktionsholz", dict((p, i) for i, p in self.db.ordner_pfade("artikel")))
        aid = self.db.one("SELECT id FROM artikel WHERE nr='A-001'")["id"]
        self.db.verschieben("artikel", aid, sub)
        self.db.ordner_loeschen(holz)                      # Unterordner mit weg, Artikel bleibt erhalten
        self.assertIsNone(self.db.one("SELECT ordner_id FROM artikel WHERE id=?", (aid,))["ordner_id"])
        self.assertEqual(self.db.one("SELECT COUNT(*) c FROM ordner WHERE name IN ('Holz','Konstruktionsholz')")["c"], 0)
        ziel = os.path.join(self.tmp, "b.db"); self.db.backup(ziel)
        self.assertEqual(DB(ziel).one("SELECT COUNT(*) c FROM artikel")["c"], 4)

    def test_passwort(self):
        self.assertFalse(auth.has_password(self.db))
        with self.assertRaises(ValueError): auth.set_password(self.db, "abc")
        auth.set_password(self.db, "Holz2026!")
        self.assertTrue(auth.has_password(self.db))
        self.assertTrue(auth.check_password(self.db, "Holz2026!"))
        self.assertFalse(auth.check_password(self.db, "falsch"))
        self.assertNotIn("Holz2026", str(self.db.q("SELECT * FROM settings")[0:] and [tuple(r) for r in self.db.q("SELECT * FROM settings")]))
        self.assertNotIn("pw_hash", self.db.settings())

    def test_masterkey_reset(self):
        auth.set_password(self.db, "alt123")
        self.assertTrue(auth.check_master("maidl")); self.assertTrue(auth.check_master("  Maidl ")); self.assertFalse(auth.check_master("maidl1"))
        self.assertFalse(auth.check_master(""))
        with self.assertRaises(ValueError): auth.reset_password(self.db, "falsch", "neu456")
        self.assertTrue(auth.check_password(self.db, "alt123"))                         # Fehlversuch ändert nichts
        with self.assertRaises(ValueError): auth.reset_password(self.db, "maidl", "abc")   # zu kurz
        auth.reset_password(self.db, "maidl", "neu456")
        self.assertTrue(auth.check_password(self.db, "neu456")); self.assertFalse(auth.check_password(self.db, "alt123"))
        self.assertEqual(self.db.one("SELECT COUNT(*) c FROM artikel")["c"], 4)          # Daten unverändert

    def test_assets_vorhanden(self):
        from hbk.assets import asset_pfad
        for n in ("logo.png", "logo_header.png", "logo_login.png", "icon.png", "HBK.ico"):
            self.assertTrue(os.path.getsize(asset_pfad(n)) > 1000, n)

    def _plan_pdf(self, zeilen, name="plan.pdf"):
        from reportlab.pdfgen import canvas
        from hbk.pdf import _fonts
        F, _, _ = _fonts()
        p = os.path.join(self.tmp, name); c = canvas.Canvas(p); c.setFont(F, 11); y = 800
        for z in zeilen:
            c.drawString(60, y, z); y -= 18
        c.save(); return p

    def test_plan_import(self):
        from hbk import planimport
        p = self._plan_pdf(["Eingabeplan EFH M 1:100", "Dachneigung: 38°", "Dachfläche gesamt 135,40 m²", "Firstlänge 12,00 m", "Gebäudelänge 12,00 m",
                            "Gebäudebreite 9,50 m", "Dachüberstand Traufe 0,60 m", "Ortgangüberstand 0,50 m", "Sparrenabstand 80 cm", "bebaute Fläche 118,75 m²",
                            "Wohnfläche EG: 98,2 m²", "Terrasse 24,50 m²", "Traufhöhe 5,80 m", "Pultdach DN 12°", "Maßstab 1:100"])
        f = planimport.analysiere_pdf(p)
        w = {x["name"]: x for x in f if x["name"] and x["use"]}
        soll = {"Dachneigung": 38, "Dachfläche": 135.4, "Firstlänge": 12, "Gebäudelänge": 12, "Gebäudebreite": 9.5, "Überstand_Traufe": 0.6,
                "Überstand_Ortgang": 0.5, "Sparrenabstand": 0.8, "Grundfläche": 118.75, "Wohnfläche": 98.2, "Traufhöhe": 5.8}
        for k, v in soll.items(): self.assertAlmostEqual(w[k]["wert"], v, 3, k)
        zweite = [x for x in f if x["name"] == "Dachneigung" and not x["use"]]
        self.assertEqual(len(zweite), 1); self.assertEqual(zweite[0]["wert"], 12.0)        # zweiter Fund nicht automatisch gewählt
        self.assertTrue(any(x["name"] == "" and x["wert"] == 24.5 for x in f))             # Terrasse: Kandidat ohne Zuordnung
        self.assertIn("Dachneigung: 38°", w["Dachneigung"]["stelle"])
        # Übernahme ins Projekt; vorhandene Formel (Vorschlag) wird durch den Planwert ersetzt, danach manuell änderbar
        from hbk import parameter
        pid = self.db.create_projekt("P-PLAN", "Plan"); parameter.einfuegen(self.db, pid, parameter.vorlage_namen()[1])
        neu, akt = planimport.uebernehmen(self.db, pid, f, "plan.pdf")
        self.assertGreater(neu, 3); self.assertGreaterEqual(akt, 3)
        r = self.db.one("SELECT wert,einheit,hinweis FROM parameter WHERE projekt_id=? AND name='Firstlänge'", (pid,))
        self.assertEqual((r["wert"], r["einheit"]), ("12", "m")); self.assertIn("plan.pdf", r["hinweis"])
        self.assertEqual(self.db.one("SELECT wert FROM parameter WHERE projekt_id=? AND name='Dachfläche'", (pid,))["wert"], "135,4")
        self.assertEqual(self.db.one("SELECT wert FROM parameter WHERE projekt_id=? AND name='Sparrenlänge'", (pid,))["wert"], "Dachfläche/(2*Firstlänge)")  # Formel bleibt
        res = berechne(self.db, pid); self.assertEqual(res["warnungen"], [])
        wv = {x["name"]: x["wert"] for x in res["parameter"]}
        self.assertAlmostEqual(wv["Sparrenlänge"], 135.4 / 24, 4)                           # rechnet mit den Planwerten weiter
        self.db.x("UPDATE parameter SET wert='13' WHERE projekt_id=? AND name='Firstlänge'", (pid,))   # manuell geändert
        self.assertAlmostEqual({x["name"]: x["wert"] for x in berechne(self.db, pid)["parameter"]}["Firstlänge"], 13)

    def test_plan_import_sonderfaelle(self):
        from hbk import planimport
        f = planimport.analysiere_text("Dachneigung 70 %\nSparrenabstand 80\nDachüberstand 0,5 m\nFirstlänge 1200 cm\nDachfläche 99,5")
        w = {x["name"]: x for x in f if x["name"]}
        self.assertAlmostEqual(w["Dachneigung"]["wert"], 34.99, 1); self.assertIn("%", w["Dachneigung"]["stelle"] or "%")
        self.assertAlmostEqual(w["Sparrenabstand"]["wert"], 0.8); self.assertIn("cm angenommen", w["Sparrenabstand"]["stelle"])
        self.assertIn("allgemeiner Dachüberstand", w["Überstand_Traufe"]["stelle"])
        self.assertAlmostEqual(w["Firstlänge"]["wert"], 12.0); self.assertIn("m² angenommen", w["Dachfläche"]["stelle"])
        # Plan ohne Text (gescannt) -> verständliche Meldung
        from reportlab.pdfgen import canvas
        p = os.path.join(self.tmp, "leer.pdf"); c = canvas.Canvas(p); c.rect(50, 50, 100, 100); c.save()
        with self.assertRaises(ValueError) as cm: planimport.analysiere_pdf(p)
        self.assertIn("gescannt", str(cm.exception))

    def test_import_csv(self):
        p = os.path.join(self.tmp, "shop.csv")
        with open(p, "w", encoding="cp1252", newline="") as f:
            f.write("Artikelnr;Artikelbezeichnung;ME;Preis netto;Hersteller\n"
                    "S-1;Lattung 30x50 ;lfm;1.234,50 €;Sägewerk A\nS-2;Dachlatte;lfm;0,95;\nA-004;Schrauben;Stk;0,15;\n;;;;\nS-3;Defekt;Stk;abc;\n")
        kopf, zeilen = importiere_lesen = importer.lese_tabelle(p)
        m = importer.vorschlag(kopf)
        self.assertEqual(m["nr"], 0); self.assertEqual(m["bezeichnung"], 1); self.assertEqual(m["preis"], 3); self.assertEqual(m["einheit"], 2)
        o = self.db.ordner_id_per_pfad("artikel", "Holz / Latten")
        res = importer.importiere(self.db, zeilen, m, ordner_id=o, gueltig_ab="2025-11-01", lieferant="Shop")
        self.assertEqual((res["neu"], res["aktualisiert"]), (2, 1)); self.assertEqual(len(res["fehler"]), 1)
        a = self.db.one("SELECT * FROM artikel WHERE nr='S-1'")
        self.assertEqual(a["ordner_id"], o); self.assertEqual(a["quelle"], "Import")
        self.assertAlmostEqual(self.db.preis_at(a["id"], "2025-12-01")[0], 1234.5)
        a4 = self.db.one("SELECT id FROM artikel WHERE nr='A-004'")["id"]
        self.assertEqual(self.db.preis_at(a4, "2025-10-31")[0], 0.12)       # alter Stand bleibt erhalten
        self.assertEqual(self.db.preis_at(a4, "2025-11-01")[0], 0.15)

    def test_kwp_export(self):
        lids = [r["id"] for r in self.db.q("SELECT id FROM leistungen ORDER BY nr")]
        pfad = os.path.join(self.tmp, "l.csv")
        d = export.export_leistungen(self.db, lids, pfad, stichtag="2025-10-15")
        self.assertEqual(len(d), 2)
        rows = list(csv.reader(open(pfad, encoding="cp1252"), delimiter=";"))
        self.assertEqual(rows[0], export.KOPF); self.assertEqual(len(rows), 4)
        r1 = dict(zip(rows[0], rows[1]))
        self.assertEqual(r1["Leistungsnr"], "L-001"); self.assertEqual(r1["Ordner"], "Wand")
        self.assertEqual(r1["Zeit_hhmm"], "01:48"); self.assertEqual(r1["Zeit_Minuten"], "108")
        z = berechne_leistung(self.db, lids[0], 1.0, "2025-10-15")
        self.assertEqual(r1["EP_VK"], f"{z['summe']:.2f}".replace(".", ","))
        self.assertGreater(len(list(csv.reader(open(d[1], encoding="cp1252"), delimiter=";"))), 5)

    def test_datanorm_lesen_und_import(self):
        from hbk import datanorm
        zeilen = ["V;250101;001;Muster Holzhandel;EUR",
                  "A;N;KVH-6012;1;Konstruktionsvollholz 60x120;Fichte C24 NSi;1;2;M;1250;R1;05;0",       # 12,50 je 100 m
                  "A;N;4711;1;Schraube 4x40 Edelstahl;;2;0;1250;ST;R2;07;0",                           # andere Feldreihenfolge, 12,50 je Stück
                  "A;L;9999;1;Gelöschter Artikel;;1;0;100;ST;;;0",
                  "A;N;D-100;1;Dämmplatte Größe 10 cm;;1;1;M2;5990;R3;09;0",                            # 59,90 je 10 m²
                  "T;N;1;Langtext wird ignoriert"]
        p = os.path.join(self.tmp, "DATANORM.001")
        with open(p, "wb") as f: f.write(("\r\n".join(zeilen) + "\r\n").encode("cp850"))
        with open(p, "rb") as f: self.assertTrue(datanorm.ist_datanorm(f.read()))
        kopf, rows = importer.lese_tabelle(p)                    # Erkennung läuft automatisch über lese_tabelle
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0][:4], ["KVH-6012", "Konstruktionsvollholz 60x120 Fichte C24 NSi", "M", "0,1250"])
        self.assertEqual(rows[1][:4], ["4711", "Schraube 4x40 Edelstahl", "ST", "12,5000"])
        self.assertEqual(rows[2][1], "Dämmplatte Größe 10 cm"); self.assertEqual(rows[2][3], "5,9900"); self.assertEqual(rows[0][4], "Brutto (Listenpreis)")
        m = importer.vorschlag(kopf)
        self.assertEqual((m["nr"], m["bezeichnung"], m["einheit"], m["preis"], m["kategorie"]), (0, 1, 2, 3, 6))
        res = importer.importiere(self.db, rows, m, None, "2025-11-01", "Muster", rabatt=30.0)
        self.assertEqual(res["neu"], 3, res)
        a = self.db.one("SELECT id,kategorie,lieferant FROM artikel WHERE nr='4711'")
        self.assertAlmostEqual(self.db.preis_at(a["id"], "2025-11-02")[0], 12.5 * 0.7, 4)           # 30 % Rabatt
        self.assertEqual((a["kategorie"], a["lieferant"]), ("07", "Muster"))
        csvp = os.path.join(self.tmp, "x.csv"); open(csvp, "w").write("A;N;B\n1;2;3\n")
        self.assertEqual(importer.lese_tabelle.__name__, "lese_tabelle")
        with open(csvp, "rb") as f: self.assertFalse(datanorm.ist_datanorm(f.read()))

    def test_datanorm4_vorlaufsatz_und_artikelsatz_nach_spezifikation(self):
        from hbk import datanorm
        self.db.set_setting("firma", "Maidl Zimmerei GmbH")
        lids = [r["id"] for r in self.db.q("SELECT id FROM leistungen ORDER BY nr")]
        p = os.path.join(self.tmp, "DATANORM.001"); datanorm.schreibe_datanorm(self.db, lids, p, "2025-10-15")
        raw = open(p, "rb").read(); self.assertTrue(raw.endswith(b"\r\n")); zeilen = raw.decode("cp850").split("\r\n")[:-1]
        v = zeilen[0]
        self.assertEqual(len(v), 128); self.assertNotIn(";", v)                                   # fest 128 Zeichen, keine Semikolons
        self.assertEqual((v[0], v[1]), ("V", " ")); self.assertRegex(v[2:8], r"^\d{6}$")             # Satzart, frei, Datum TTMMJJ
        self.assertEqual(v[8:48].strip(), "Maidl Zimmerei GmbH"); self.assertEqual(v[48:88].strip(), "HBK Leistungen"); self.assertEqual(v[88:123].strip(), "")
        self.assertEqual((v[123:125], v[125:128]), ("04", "EUR"))                                   # Versionskennzeichen und Währung an Stelle 124-128
        a = [z for z in zeilen if z.startswith("A;")]; self.assertEqual(len(a), 3)
        f = a[0].split(";")                                                                          # 13 Felder + abschließendes ';'
        self.assertEqual(len(f), 14); self.assertEqual(f[13], "")
        self.assertEqual(f[:4], ["A", "N", "L-001", "40"]); self.assertEqual(f[4], "Holzrahmenwand")      # Textkennzeichen 4: Kurztext 1+2 und Langtext
        z = berechne_leistung(self.db, lids[0], 1.0, "2025-10-15")
        self.assertEqual(f[5], "Materialanteil " + f"{z['material_vk']:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " EUR je m2")   # Kurztext 2 = Materialanteil
        self.assertNotIn("Zeit", f[5]); self.assertLessEqual(len(f[5]), 40)                         # Lohn/Zeit nicht im Kurztext 2
        self.assertEqual((f[6], f[7], f[8]), ("2", "0", "m2"))
        self.assertEqual(int(f[9]), int(round(z["summe"] * 100)))                                     # Gesamt-EP in Cent
        self.assertEqual(f[10:12], ["", ""]); self.assertEqual(f[12], f"{lids[0]:08d}")              # Langtextschlüssel verweist auf den T-Satz
        t = [x for x in zeilen if x.startswith("T;")]
        self.assertEqual(t[0], f"T;N;{lids[0]:08d};;1;;Wandelement inkl. Dämmung;")                    # Langtext = Beschreibung, nicht im Kurztext 2
        self.assertLess(zeilen.index(t[0]), zeilen.index(a[0]))                                       # T-Satz steht vor dem Artikel
        f3 = a[2].split(";"); self.assertEqual((f3[3], f3[5], f3[12]), ("00", "", ""))               # ohne Beschreibung und ohne Material: Textkennzeichen 0, nichts im Kurztext 2
        # Nur-Material-Modus: Lohn wird nicht doppelt gerechnet, wenn er über Montage-Zeit kommt
        datanorm.schreibe_datanorm(self.db, lids, p, "2025-10-15", preis_modus="material")
        fm = [x for x in open(p, "rb").read().decode("cp850").split("\r\n") if x.startswith("A;")][0].split(";")
        self.assertEqual(int(fm[9]), int(round(z["material_vk"] * 100))); self.assertLess(int(fm[9]), int(f[9]))
        datanorm.schreibe_datanorm(self.db, lids, p, "2025-10-15")
        # Umlaute im DOS-Zeichensatz (CP850)
        l = self.db.x("INSERT INTO leistungen(nr,bezeichnung,einheit) VALUES('L-Ü','Dämmung Größe','m³')")
        datanorm.schreibe_datanorm(self.db, [l], p); self.assertIn("Dämmung Größe".encode("cp850"), open(p, "rb").read())
        self.assertIn(";m3;", open(p, "rb").read().decode("cp850"))
        # langer Langtext: Umbruch an Wortgrenzen (max. 40 Zeichen), je T-Satz zwei durchnummerierte Zeilen
        lang = "Holzrahmenwand 160 mm, beidseitig beplankt; Dämmung aus Zellulose eingeblasen,\nDampfbremse luftdicht verklebt. Montage nach Plan inklusive Befestigung."
        self.db.x("UPDATE leistungen SET beschreibung=? WHERE id=?", (lang, lids[0])); datanorm.schreibe_datanorm(self.db, lids[:1], p)
        zl = open(p, "rb").read().decode("cp850").split("\r\n")[:-1]; ts = [x for x in zl if x.startswith("T;")]
        self.assertGreaterEqual(len(ts), 2); nummern = []
        for x in ts:
            g = x.split(";"); self.assertEqual(g[:4], ["T", "N", f"{lids[0]:08d}", ""]); self.assertEqual(g[-1], "")
            nummern += [int(n) for n in g[4::3][:2] if n.isdigit()]
            for text in (g[6], g[9] if len(g) > 9 else ""): self.assertLessEqual(len(text), 40)
        self.assertEqual(nummern, list(range(1, len(nummern) + 1)))
        self.assertEqual(datanorm.langtext_zeilen("a;b"), ["a,b"]); self.assertEqual(datanorm.t_saetze("00000007", ["eins", "zwei", "drei"]),
                         ["T;N;00000007;;1;;eins;2;;zwei;", "T;N;00000007;;3;;drei;"])
        self.assertEqual(datanorm.vorlaufsatz("x" * 80, "y" * 80, "z" * 80, "010125")[8:48], "x" * 40)   # zu lange Texte werden gekürzt, Länge bleibt 128
        self.assertEqual(len(datanorm.vorlaufsatz("x" * 80, "y" * 80, "z" * 80)), 128)

    def test_datanorm_schreiben_roundtrip(self):
        from hbk import datanorm
        lids = [r["id"] for r in self.db.q("SELECT id FROM leistungen ORDER BY nr")]
        p = os.path.join(self.tmp, "out.001")
        datanorm.schreibe_datanorm(self.db, lids, p, "2025-10-15")
        txt = open(p, "rb").read().decode("cp850").splitlines()
        self.assertTrue(txt[0].startswith("V ")); self.assertEqual(len([t for t in txt if t.startswith("A;")]), 3)
        kopf, rows = importer.lese_tabelle(p)                    # vom eigenen Leser wieder lesbar
        ep = berechne_leistung(self.db, lids[0], 1.0, "2025-10-15")["summe"]
        self.assertEqual((rows[0][0], rows[0][2]), ("L-001", "m2")); self.assertTrue(rows[0][1].startswith("Holzrahmenwand"))
        self.assertAlmostEqual(float(rows[0][3].replace(",", ".")), round(ep, 2), 2)
        self.assertEqual(rows[2][2], "h")

    def test_material_menge_fix(self):
        lid = self.db.x("INSERT INTO leistungen(nr,bezeichnung,einheit) VALUES('L-F','Fix','m²')")
        a = self.db.one("SELECT id FROM artikel WHERE nr='A-004'")["id"]          # Schrauben 0,12 €, Standardaufschlag 8 %
        self.db.x("INSERT INTO leistung_material(leistung_id,artikel_id,menge,verschnitt,menge_fix) VALUES(?,?,'100',10,1)", (lid, a))
        self.db.x("INSERT INTO leistung_material(leistung_id,artikel_id,menge,verschnitt,menge_fix) VALUES(?,?,'100',10,0)", (lid, a))
        z = berechne_leistung(self.db, lid, 5, "2025-10-15")
        self.assertAlmostEqual(z["material"][0]["menge_gesamt"], 100 * 1.1)         # fix: unabhängig von der Menge 5
        self.assertAlmostEqual(z["material"][1]["menge_gesamt"], 100 * 5 * 1.1)
        self.assertAlmostEqual(z["material"][0]["summe"], round(110 * 0.12 * 1.08, 2))
        self.db.x("UPDATE projekte SET stichtag='2025-10-15'")
        pid = self.pid; self.db.x("INSERT INTO positionen(projekt_id,leistung_id,menge,sort) VALUES(?,?,'5',9)", (pid, lid))
        self.assertIn("Menge fix", "\n".join(rechenweg(berechne(self.db, pid))))

    def test_parameter_vorlagen_und_ueberschreiben(self):
        from hbk import parameter
        pid = self.db.create_projekt("P-V", "Dach")
        for v in parameter.vorlage_namen():
            n = self.db.x("DELETE FROM parameter WHERE projekt_id=? AND name NOT IN ('MwSt','Gemeinkosten','Gewinnaufschlag')", (pid,))
            self.assertGreater(parameter.einfuegen(self.db, pid, v), 10)
            r = berechne(self.db, pid); self.assertEqual(r["warnungen"], [])             # alle Formeln rechnen fehlerfrei
        w = {p["name"]: p["wert"] for p in r["parameter"]}                               # zuletzt: Vorlage "aus gegebener Dachfläche"
        self.assertAlmostEqual(w["Dachfläche"], 160); self.assertAlmostEqual(w["Firstlänge"], 12.8, 1); self.assertAlmostEqual(w["Sparrenlänge"], 6.25, 1)
        self.assertAlmostEqual(w["Ortganglänge"], 4 * w["Sparrenlänge"]); self.assertAlmostEqual(w["Traufenlänge"], 2 * w["Firstlänge"])
        self.db.x("UPDATE parameter SET wert='14' WHERE projekt_id=? AND name='Firstlänge'", (pid,))   # gemessenen Wert eintragen
        w2 = {p["name"]: p["wert"] for p in berechne(self.db, pid)["parameter"]}
        self.assertAlmostEqual(w2["Firstlänge"], 14); self.assertAlmostEqual(w2["Sparrenlänge"], 160 / 28)
        self.assertEqual(parameter.einfuegen(self.db, pid, parameter.vorlage_namen()[1]), 0)   # keine Duplikate
        a = parameter.beispielwerte(parameter.vorlage_namen()[0])
        self.assertAlmostEqual(a["Dachfläche"], 2 * a["Sparrenlänge"] * a["Firstlänge"]); self.assertAlmostEqual(a["Sparrenlänge"], 4.5 / 0.819152, 3)
        self.assertAlmostEqual(evaluate("cos(60)"), 0.5); self.assertAlmostEqual(evaluate("wurzel(16)+tan(45)"), 5.0)
        self.assertAlmostEqual(evaluate("atan(1)"), 45.0)

    def test_mengenrechner(self):
        from hbk import mengenrechner as mr, parameter
        M = list(mr.MODI)
        f = mr.formel_bauen(M[0], {"anzahl": "2", "quer": "8/16", "laenge": "5"})
        self.assertAlmostEqual(evaluate(f), 2 * 0.08 * 0.16 * 5)                       # 2 Sparren 8/16 à 5 m = 0,128 m³
        f = mr.formel_bauen(M[0], {"anzahl": "2", "quer": "8x16", "laenge": "Sparrenlänge"})
        self.assertEqual(f, "2*0,08*0,16*(Sparrenlänge)")
        self.assertAlmostEqual(mr.vorschau(f, parameter.beispielwerte())[0], 2 * 0.08 * 0.16 * parameter.beispielwerte()["Sparrenlänge"])
        self.assertAlmostEqual(evaluate(mr.formel_bauen(M[1], {"anzahl": "3", "breite": "1,25", "laenge": "2,4"})), 9.0)
        self.assertAlmostEqual(evaluate(mr.formel_bauen(M[2], {"anzahl": "4", "laenge": "2,5"})), 10.0)
        self.assertEqual(mr.formel_bauen(M[3], {"frei": "2*0,08*Firstlänge"}), "2*0,08*Firstlänge")
        for bad in ({"anzahl": "", "quer": "8/16", "laenge": "5"}, {"anzahl": "2", "quer": "8", "laenge": "5"}):
            with self.assertRaises(ValueError): mr.formel_bauen(M[0], bad)
        # als Material-Menge in einer Leistung: Formel rechnet im Projekt mit den Parametern
        lid = self.db.x("INSERT INTO leistungen(nr,bezeichnung,einheit) VALUES('L-S','Sparren','m²')")
        a = self.db.one("SELECT id FROM artikel WHERE nr='A-001'")["id"]
        self.db.x("INSERT INTO leistung_material(leistung_id,artikel_id,menge) VALUES(?,?,?)", (lid, a, f))
        pid = self.db.create_projekt("P-M", "Dach", stichtag="2025-10-15")
        parameter.einfuegen(self.db, pid, parameter.vorlage_namen()[0])
        self.db.x("INSERT INTO positionen(projekt_id,leistung_id,menge) VALUES(?,?,'1')", (pid, lid))
        r = berechne(self.db, pid); sl = r["positionen"][0]["material"][0]["menge_gesamt"]
        self.assertAlmostEqual(sl, 2 * 0.08 * 0.16 * 5.4936, 3); self.assertEqual(r["warnungen"], [])

    def test_archivieren_statt_komplikation(self):
        try:
            from hbk.ui_stamm import artikel_items            # braucht Tkinter (auf Windows immer vorhanden)
        except ImportError:
            artikel_items = None
        vor = berechne(self.db, self.pid)["summen"]["brutto"]
        kvh = self.db.one("SELECT id FROM artikel WHERE nr='A-001'")["id"]
        self.assertEqual(self.db.artikel_verwendung(kvh), 1)
        self.assertEqual(self.db.artikel_loeschen(kvh), "archiviert")               # verwendet -> archiviert, kein Fehler
        self.assertEqual(self.db.leistung_verwendung(self.db.one("SELECT id FROM leistungen WHERE nr='L-001'")["id"]), 1)
        self.assertEqual(berechne(self.db, self.pid)["summen"]["brutto"], vor)         # Projekt rechnet unverändert weiter
        if artikel_items:
            self.assertFalse(any("KVH" in i[2] for i in artikel_items(self.db, "")))        # ausgeblendet
            self.assertTrue(any("KVH" in i[2] and "archiviert" in i[2] for i in artikel_items(self.db, "", True, True)))
        self.db.wiederherstellen("artikel", kvh)
        if artikel_items:
            self.assertTrue(any("KVH" in i[2] for i in artikel_items(self.db, "")))
        lid = self.db.one("SELECT id FROM leistungen WHERE nr='L-002'")["id"]
        self.assertEqual(self.db.leistung_loeschen(lid), "archiviert"); self.assertEqual(berechne(self.db, self.pid)["summen"]["brutto"], vor)
        neu = self.db.artikel_anlegen("", "Ungenutzt"); self.assertEqual(self.db.artikel_loeschen(neu), "geloescht")
        l2 = self.db.x("INSERT INTO leistungen(nr,bezeichnung) VALUES('L-X','leer')"); self.assertEqual(self.db.leistung_loeschen(l2), "geloescht")
        # Lagerbuchungen überleben das Löschen eines Artikels
        a = self.db.artikel_anlegen("", "Kurzlebig", "Stk"); from hbk import lager
        bid = lager.buchen(self.db, self.pid, a, 3)
        self.db.artikel_loeschen(a)
        b = self.db.one("SELECT * FROM lagerbuchungen WHERE id=?", (bid,)); self.assertIsNone(b["artikel_id"]); self.assertEqual(b["artikel_bez"], "Kurzlebig")

    def test_lager_buchen_storno_soll_ist(self):
        from hbk import lager
        kvh = self.db.one("SELECT id FROM artikel WHERE nr='A-001'")["id"]
        sol = {z["nr"]: z for z in lager.soll_ist(self.db, self.pid)}
        self.assertAlmostEqual(sol["A-001"]["soll"], 0.045 * 120 * 1.08, 6); self.assertEqual(sol["A-001"]["ist"], 0)
        b1 = lager.buchen(self.db, self.pid, kvh, 4.0, "2025-10-16", "Hans")
        lager.buchen(self.db, self.pid, kvh, 2.0, "2025-10-17", "Hans")
        z = {z["nr"]: z for z in lager.soll_ist(self.db, self.pid)}["A-001"]
        self.assertAlmostEqual(z["ist"], 6.0); self.assertAlmostEqual(z["ist_ek"], 6.0 * 695)         # Preis zum Buchungsdatum
        self.assertAlmostEqual(z["diff"], 6.0 - 5.832, 6); self.assertGreater(z["abw"], 0)
        lager.stornieren(self.db, b1)
        self.assertAlmostEqual({z["nr"]: z for z in lager.soll_ist(self.db, self.pid)}["A-001"]["ist"], 2.0)
        with self.assertRaises(ValueError): lager.stornieren(self.db, b1)                              # nicht doppelt stornierbar
        with self.assertRaises(ValueError): lager.buchen(self.db, self.pid, kvh, 0)
        # Entnahme eines Artikels, der nicht kalkuliert war, taucht mit Soll 0 auf
        zim = self.db.artikel_anlegen("", "Extra", "Stk", preis=1.0, gueltig_ab="2025-01-01"); lager.buchen(self.db, self.pid, zim, 5, "2025-10-16")
        self.assertEqual({z["bez"]: z for z in lager.soll_ist(self.db, self.pid)}["Extra"]["soll"], 0)
        self.assertEqual(len(lager.liste(self.db, self.pid, "kvh")), 3)

    def test_lager_pc_austausch_ohne_preise(self):
        import json
        from hbk import lager, lager_core
        shared = os.path.join(self.tmp, "austausch"); os.makedirs(shared)
        self.db.set_setting("lager_ordner", shared)
        self.db.x("UPDATE artikel SET barcode='4006381333931' WHERE nr='A-004'")
        txt, r = lager.abgleich(self.db)
        roh = open(os.path.join(shared, "lager_stamm.json"), encoding="utf-8").read()
        d = json.loads(roh)
        self.assertEqual(len(d["artikel"]), 4); self.assertEqual(len(d["projekte"]), 1)
        self.assertEqual({tuple(sorted(a)) for a in d["artikel"]}, {("barcode", "bez", "einheit", "nr", "ordner")})   # nur diese Felder – keine Preise
        self.assertEqual({tuple(sorted(p)) for p in d["projekte"]}, {("bez", "kunde", "nr", "ort")})
        for zahlwert in ("695", "0.92", "19.9", "0.12", "720"):
            self.assertNotIn(zahlwert, roh, zahlwert)                                                    # keine Preiswerte im Lager-Paket
        ld = lager_core.LagerDaten(shared, "LAGER1"); self.assertEqual(ld.laden(), (4, 1))
        self.assertEqual(ld.finde_artikel("a-001")["bez"], "KVH C24 60x120"); self.assertEqual(ld.finde_artikel("4006381333931")["nr"], "A-004")
        self.assertEqual(ld.finde_projekt("p-demo-001")["nr"], "P-DEMO-001"); self.assertIsNone(ld.finde_artikel("gibtsnicht"))
        self.assertEqual([a["nr"] for a in ld.suche("dämm platte")], ["A-003"]); self.assertEqual(len(ld.suche("a")), 4)
        a = ld.finde_artikel("A-001")
        b1 = ld.buchen("P-DEMO-001", a, 2.5, "Hans"); b2 = ld.buchen("P-DEMO-001", ld.finde_artikel("A-004"), 100, "Hans")
        with self.assertRaises(ValueError): ld.buchen("P-DEMO-001", a, 0, "Hans")
        self.assertEqual(len(ld.heute()), 2)
        ld.storno(b2, "Hans"); self.assertEqual([x["artikel_nr"] for x in ld.heute()], ["A-001"])        # storniert verschwindet aus 'heute'
        with open(os.path.join(shared, "buchungen", "KAPUTT.jsonl"), "w") as f: f.write("kein json\n{\"uid\": \"x\"}\n")
        ld2 = lager_core.LagerDaten(shared, "LAGER2"); ld2.laden(); ld2.buchen("P-DEMO-001", ld2.finde_artikel("A-002"), 7, "Anna")
        ld2._schreibe({"uid": "u9", "ts": "2025-10-16 08:00:00", "projekt_nr": "P-NIX", "artikel_nr": "ZZZ", "artikel_bez": "Fremd", "menge": 1.0, "mitarbeiter": "?"})
        txt, r = lager.abgleich(self.db)
        self.assertEqual(r["neu"], 5); self.assertEqual(r["fehler"], 2); self.assertEqual(len(r["unbekannt"]), 1)       # 3 + 1 + Fremd
        self.assertIn("unbekannt", txt)
        self.assertEqual(lager.abgleich(self.db)[1]["neu"], 0)                                      # keine Doppelübernahme
        z = {x["nr"]: x for x in lager.soll_ist(self.db, self.pid)}
        self.assertAlmostEqual(z["A-001"]["ist"], 2.5); self.assertAlmostEqual(z["A-004"]["ist"], 0.0); self.assertAlmostEqual(z["A-002"]["ist"], 7.0)
        self.assertEqual(self.db.one("SELECT quelle FROM lagerbuchungen WHERE artikel_nr='A-001'")["quelle"], "Lager-PC LAGER1")
        # Stammdaten bleiben unverändert, Archivierte erscheinen nicht mehr im Lager-Paket
        self.db.artikel_loeschen(self.db.one("SELECT id FROM artikel WHERE nr='A-001'")["id"]); lager.export_stamm(self.db, shared)
        self.assertNotIn("A-001", [x["nr"] for x in json.loads(open(os.path.join(shared, "lager_stamm.json"), encoding="utf-8").read())["artikel"]])

    def test_lager_pc_programm_ist_getrennt(self):
        import subprocess
        code = "import sys; sys.path.insert(0, r'%s'); import hbk.lager_core, hbk.util; bad=[m for m in ('hbk.db','hbk.calc','hbk.lager','hbk.pdf') if m in sys.modules]; print(bad)" % os.path.join(os.path.dirname(__file__), "..")
        self.assertEqual(subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip(), "[]")   # kein Zugriff auf DB/Preise

    def test_etiketten(self):
        from hbk import etiketten
        p = os.path.join(self.tmp, "e.pdf"); self.assertEqual(etiketten.artikel_etiketten(self.db, p), 4); self.assertGreater(os.path.getsize(p), 2000)
        o = self.db.ordner_id_per_pfad("artikel", "Holz"); self.assertEqual(etiketten.artikel_etiketten(self.db, p, o), 1)
        self.assertEqual(etiketten.projekt_zettel(self.db, p), 1)
        self.db.x("UPDATE projekte SET status='Abgeschlossen'")
        with self.assertRaises(ValueError): etiketten.projekt_zettel(self.db, p)

    # ---------- IDS-Katalog für KWP --------------------------------------------------------
    def _post(self, srv, pfad, felder, multipart=True):
        import urllib.request, urllib.error, uuid
        url = f"http://127.0.0.1:{srv.port}{pfad}"
        if multipart:                                                           # so ruft KWP auf: multipart/form-data
            b = uuid.uuid4().hex; body = b""
            for k, v in felder:
                body += (f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n').encode("utf-8")
            body += f"--{b}--\r\n".encode(); ct = f"multipart/form-data; boundary={b}"
        else:
            from urllib.parse import urlencode
            body = urlencode(felder).encode(); ct = "application/x-www-form-urlencoded"
        req = urllib.request.Request(url, data=body, headers={"Content-Type": ct})
        try:
            with urllib.request.urlopen(req) as r: return r.status, r.read().decode("utf-8"), r.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8"), e.headers

    def test_ids_parser_und_einheiten(self):
        from hbk import ids
        b = "XYZ"; body = ('--XYZ\r\nContent-Disposition: form-data; name="hookurl"\r\n\r\nhttp://kwp/hook?x=1\r\n--XYZ\r\nContent-Disposition: form-data; name="name_kunde"\r\n\r\nMüller ä\r\n'
                           '--XYZ\r\nContent-Disposition: form-data; name="sel"\r\n\r\n1\r\n--XYZ\r\nContent-Disposition: form-data; name="sel"\r\n\r\n3\r\n--XYZ--\r\n').encode("utf-8")
        p = ids.parse_formdaten("multipart/form-data; boundary=XYZ", body, "action=WKE&version=2.5")
        self.assertEqual((ids.erster(p, "hookurl"), ids.erster(p, "name_kunde"), p["sel"], ids.erster(p, "action")), ("http://kwp/hook?x=1", "Müller ä", ["1", "3"], "WKE"))
        self.assertEqual(ids.parse_formdaten("application/x-www-form-urlencoded", b"a=1&a=2&b=%C3%A4")["b"], ["ä"])
        self.assertEqual([ids.mengeneinheit(e) for e in ("m²", "m³", "lfm", "Stk", "kg", "h", "Psch", "SATZ")], ["MTK", "MTQ", "MTR", "PCE", "KGM", "PCE", "PCE", "SET"])

    def test_ids_server_ablauf_wie_kwp(self):
        import html as H, re, xml.etree.ElementTree as ET
        from hbk import ids
        self.db.x("UPDATE leistungen SET beschreibung='Wandelement inkl. Dämmung' WHERE nr='L-001'")
        srv = ids.IdsServer(self.db.path, 0).start()
        try:
            code, t, h = self._post(srv, "/ids", [("action", "SV")]); self.assertEqual(code, 200); self.assertIn("text/xml", h["Content-Type"])
            self.assertEqual(ET.fromstring(t).findall("Version")[-1].text, "2.5")
            code, t, _ = self._post(srv, "/ids", [("action", "LI")]); r = ET.fromstring(t)
            self.assertEqual((r.find("Kundennummer_erforderlich").text, r.find("Passwort_erforderlich").text), ("false", "false"))
            # KWP öffnet den Katalog (Aktion WKE): Seite mit Leistungen, UTF-8, Aufrufparameter bleiben erhalten
            hook = "http://127.0.0.1:5555/kwphook"
            code, t, h = self._post(srv, "/ids", [("kndnr", "1"), ("name_kunde", "u"), ("pw_kunde", ""), ("action", "WKE"), ("hookurl", hook), ("version", "2.5"), ("target", "TOP")])
            self.assertEqual(code, 200); self.assertIn("charset=utf-8", h["Content-Type"].lower())
            for s in ("L-001", "Holzrahmenwand", "L-002", "Dachdämmung", "Wand", f'name="hookurl" value="{hook}"'): self.assertIn(s, t)
            self.assertNotIn("archiviert", t)
            code, t, _ = self._post(srv, "/ids", [("action", "AS"), ("searchterm", "dach"), ("hookurl", hook)])              # Artikelsuche
            self.assertIn('value="dach"', t)
            ids_ = {l["nr"]: l for l in ids.leistungen_fuer_katalog(self.db)}
            l1, l3 = ids_["L-001"], ids_["L-003"]
            # Auswahl -> Rückgabeformular an HOOK-URL mit XML
            code, t, _ = self._post(srv, "/ids/uebergabe", [("hookurl", hook), ("target", "TOP"), ("version", "2.5"), ("sel", l1["id"]), ("sel", l3["id"]),
                                                            (f"menge_{l1['id']}", "2,5"), (f"menge_{l3['id']}", "1")])
            self.assertEqual(code, 200)
            self.assertRegex(t, rf'<form id="r" method="post" action="{re.escape(hook)}" enctype="multipart/form-data" target="_top"')
            xml = H.unescape(re.search(r'<textarea name="warenkorb"[^>]*>(.*?)</textarea>', t, re.S).group(1))
            root = ET.fromstring(xml)
            self.assertEqual(root.tag, "Warenkorb"); self.assertEqual([c.tag for c in root], ["WarenkorbInfo", "Order"])
            self.assertEqual(root.find("WarenkorbInfo/Version").text, "2.5"); self.assertEqual(root.find("WarenkorbInfo/RueckgabeKZ").text, "Warenkorbrückgabe")
            self.assertEqual(root.find("Order/OrderInfo/ModeOfShipment").text, "Abholung")
            pos = root.findall("Order/OrderItem"); self.assertEqual(len(pos), 2)
            a = pos[0]
            self.assertEqual([c.tag for c in a][:9], ["ItemChara", "RefItems", "ArtNo", "Qty", "QU", "Kurztext", "Langtext", "OfferPrice", "NetPrice"])
            self.assertEqual((a.find("ArtNo").text, a.find("Qty").text, a.find("QU").text, a.find("Kurztext").text, a.find("PriceBasis").text, a.find("VAT").text),
                             ("L-001", "2.50", "MTK", "Holzrahmenwand", "1.00", "19.00"))
            self.assertAlmostEqual(float(a.find("OfferPrice").text), l1["vk"], 3); self.assertAlmostEqual(float(a.find("NetPrice").text), l1["vk"] * 2.5, 3)
            self.assertIn("Zeitansatz: 01 h 48 min je m²", a.find("Langtext").text); self.assertIn("Wandelement inkl. Dämmung", a.find("Langtext").text)
            self.assertEqual(pos[1].find("QU").text, "PCE"); self.assertIn("Einheit: h", pos[1].find("Langtext").text)           # h gibt es in der Codeliste nicht
            # Preisart EK
            self.db.set_setting("ids_preis", "ek")
            code, t, _ = self._post(srv, "/ids/uebergabe", [("hookurl", hook), ("sel", l1["id"]), (f"menge_{l1['id']}", "1")], multipart=False)
            xml = H.unescape(re.search(r'<textarea name="warenkorb"[^>]*>(.*?)</textarea>', t, re.S).group(1))
            self.assertAlmostEqual(float(ET.fromstring(xml).find("Order/OrderItem/OfferPrice").text), l1["ek"], 3); self.assertLess(l1["ek"], l1["vk"])
            self.assertIn('target="_top"', t)
            code, t, _ = self._post(srv, "/ids/uebergabe", [("hookurl", hook), ("target", "Rahmen1"), ("sel", l1["id"])]); self.assertIn('target="Rahmen1"', t)
            # Fehlerfälle
            self.assertEqual(self._post(srv, "/ids/uebergabe", [("sel", l1["id"])])[0], 400)                                       # ohne HOOK-URL
            code, t, _ = self._post(srv, "/ids/uebergabe", [("hookurl", hook)]); self.assertEqual(code, 200); self.assertIn("mindestens eine Leistung", t)
            self.assertEqual(self._post(srv, "/gibtsnicht", [])[0], 404)
            code, t, _ = self._post(srv, "/ids", [("action", "WKS"), ("hookurl", hook)]); self.assertIn("keine Bestellungen", t)
            # Testempfänger zeigt das XML
            code, t, _ = self._post(srv, "/ids/test-hook", [("warenkorb", "<Warenkorb><x>ä</x></Warenkorb>")]); self.assertIn("&lt;Warenkorb&gt;", t)
            # Archivierte Leistungen und Passwort
            self.db.leistung_loeschen(self.db.one("SELECT id FROM leistungen WHERE nr='L-002'")["id"])
            self.assertNotIn("L-002", self._post(srv, "/ids", [("action", "WKE"), ("hookurl", hook)])[1])
            self.db.set_setting("pw_ids", "geheim")
            self.assertEqual(ET.fromstring(self._post(srv, "/ids", [("action", "LI")])[1]).find("Passwort_erforderlich").text, "true")
            self.assertEqual(self._post(srv, "/ids", [("action", "WKE"), ("hookurl", hook)])[0], 401)
            self.assertEqual(self._post(srv, "/ids", [("action", "WKE"), ("hookurl", hook), ("pw_kunde", "falsch")])[0], 401)
            self.assertEqual(self._post(srv, "/ids", [("action", "WKE"), ("hookurl", hook), ("pw_kunde", "geheim")])[0], 200)
            self.assertEqual(self._post(srv, "/ids", [("action", "SV")])[0], 200)                                               # Versionsabfrage braucht kein Passwort
        finally:
            srv.stop()
        self.assertFalse(srv.laeuft)

    # ---------- Eingangsrechnungen -------------------------------------------------------------
    def test_rechnung_text_pdf_analyse(self):
        from hbk import rechnungen as R
        a = os.path.join(self.tmp, "A.pdf"); M.layout_a(a)
        d = R.analysiere_datei(a, "Maidl Zimmerei")
        self.assertEqual((d["lieferant"], d["ustid"], d["nr"], d["datum"]), ("Holzhandel Müller GmbH", "DE123456789", "RE-2026-04711", "2026-11-12"))
        self.assertEqual((d["netto"], d["ust"], d["brutto"]), (2192.10, 416.50, 2608.60)); self.assertEqual(d["ust_zeilen"], [{"satz": 19.0, "netto": 2192.1, "ust": 416.5}])
        self.assertEqual(d["warnungen"], [])
        p = d["positionen"]; self.assertEqual(len(p), 4)
        self.assertEqual((p[0]["artikelnr"], p[0]["bez"], p[0]["menge"], p[0]["einheit"], p[0]["ep"], p[0]["summe"]), ("KVH6012", "KVH C24 NSi 60x120 mm", 2.5, "m³", 695.0, 1737.5))   # „60x120 mm“ ist keine Menge
        self.assertEqual((p[1]["artikelnr"], p[1]["menge"], p[1]["einheit"], p[1]["rabatt"], p[1]["ep_eff"]), ("DAEM-ZEL", 400.0, "kg", 5.0, 0.874))                      # Rabatt wird nicht als Preis gelesen
        self.assertEqual((p[2]["einheit"], p[2]["menge"]), ("Stk", 500.0)); self.assertEqual((p[3]["bez"], p[3]["einheit"], p[3]["summe"]), ("Fracht", "Psch", 45.0))
        b = os.path.join(self.tmp, "B.pdf"); M.layout_b(b)
        d = R.analysiere_datei(b, "Maidl Zimmerei")
        self.assertEqual((d["lieferant"], d["nr"], d["datum"], d["netto"], d["brutto"]), ("Baustoffe Huber KG", "884412", "2026-11-03", 1009.5, 1201.31))
        self.assertEqual([(x["artikelnr"], x["menge"], x["einheit"]) for x in d["positionen"]], [("4711-2", 120.0, "lfm"), ("BH-99", 3.0, "Sack"), ("GL24H", 1.2, "m³")])   # „GL24h“ ist keine Stundenangabe
        self.assertEqual(d["warnungen"], [])

    def test_rechnung_nicht_lesbar(self):
        from hbk import rechnungen as R
        from reportlab.pdfgen import canvas
        p = os.path.join(self.tmp, "scan.pdf"); c = canvas.Canvas(p); c.rect(50, 50, 200, 200); c.save()
        with self.assertRaises(ValueError) as cm: R.analysiere_datei(p)
        self.assertIn("Manuell erfassen", str(cm.exception))
        foto = os.path.join(self.tmp, "foto.jpg"); open(foto, "wb").write(b"\xff\xd8")
        with self.assertRaises(ValueError) as cm: R.analysiere_datei(foto)
        self.assertIn("Foto", str(cm.exception))
        with self.assertRaises(ValueError): R.analysiere_datei(os.path.join(self.tmp, "x.xml")) if False else __import__("hbk.erechnung", fromlist=["x"]).parse_xml(b"<kaputt")

    def test_erechnung_cii_ubl_zugferd_gutschrift(self):
        from hbk import erechnung as E, rechnungen as R
        d = E.parse_xml((M.CII % {"typ": "380"}).encode())
        self.assertEqual((d["lieferant"], d["ustid"], d["nr"], d["datum"], d["netto"], d["ust"], d["brutto"], d["quelle"]),
                         ("Holzhandel Müller GmbH", "DE123456789", "RE-2026-0815", "2026-11-05", 1797.5, 341.62, 2139.12, "E-Rechnung"))
        self.assertEqual(d["warnungen"], [])
        p = d["positionen"]; self.assertEqual((p[0]["artikelnr"], p[0]["menge"], p[0]["einheit"], p[0]["ep"]), ("KVH6012", 2.5, "m³", 695.0))
        self.assertAlmostEqual(p[1]["ep"], 0.12); self.assertEqual(p[1]["einheit"], "Stk")                                       # Preis je 100 Stück -> je Stück
        g = E.parse_xml((M.CII % {"typ": "381"}).encode()); self.assertEqual((g["netto"], g["ust"], g["brutto"]), (-1797.5, -341.62, -2139.12))   # Gutschrift negativ
        u = E.parse_xml(M.UBL.encode()); self.assertEqual((u["lieferant"], u["ustid"], u["nr"], u["datum"], u["brutto"]), ("Huber IT GmbH", "DE987654321", "R26318", "2026-11-02", 1071.0))
        self.assertEqual((u["positionen"][0]["menge"], u["positionen"][0]["einheit"], u["positionen"][0]["artikelnr"]), (1.0, "Stk", "01.001"))
        from pypdf import PdfWriter
        a = os.path.join(self.tmp, "A.pdf"); M.layout_a(a); w = PdfWriter(clone_from=a); w.add_attachment("factur-x.xml", (M.CII % {"typ": "380"}).encode())
        z = os.path.join(self.tmp, "Z.pdf"); w.write(z)
        dz = R.analysiere_datei(z); self.assertEqual((dz["quelle"], dz["nr"], len(dz["positionen"])), ("E-Rechnung", "RE-2026-0815", 2))       # XML hat Vorrang vor dem Text
        x = os.path.join(self.tmp, "r.xml"); open(x, "wb").write(M.UBL.encode()); self.assertEqual(R.analysiere_datei(x)["nr"], "R26318")
        with self.assertRaises(ValueError): E.parse_xml(b"<Unbekannt/>")

    def test_rechnung_zuordnen_speichern_preise(self):
        from hbk import rechnungen as R
        a = os.path.join(self.tmp, "A.pdf"); M.layout_a(a)
        self.db.x("UPDATE artikel SET lief_nr='KVH6012', lieferant='Holzhandel Müller' WHERE nr='A-001'")
        d = R.vorschlaege(self.db, R.analysiere_datei(a, "Maidl Zimmerei"))
        z = {p["artikelnr"] or p["bez"]: p for p in d["positionen"]}
        self.assertEqual((z["KVH6012"]["zuordnung"], z["KVH6012"]["aktion"], z["KVH6012"]["alt"]), ("sicher", "preis", 695.0))      # über Lieferanten-Artikelnummer
        self.assertEqual((z["DAEM-ZEL"]["zuordnung"], z["DAEM-ZEL"]["aktion"]), ("ähnlich", "preis"))                              # über Bezeichnung
        self.assertEqual((z["SCHR4040"]["zuordnung"], z["SCHR4040"]["aktion"]), ("", "neu"))
        z["Fracht"]["use"] = False
        o = self.db.ordner_id_per_pfad("artikel", "Holz / Zukauf")
        res = R.speichern(self.db, {k: d[k] for k in ("lieferant", "ustid", "nr", "datum", "netto", "ust", "brutto", "ust_zeilen", "quelle")}, d["positionen"], a, None, o)
        self.assertEqual((res["angepasst"], res["neu"], res["ignoriert"]), (2, 1, 1))
        kvh = self.db.one("SELECT id FROM artikel WHERE nr='A-001'")["id"]
        self.assertEqual(self.db.preis_at(kvh, "2026-11-12"), (695.0, "2026-11-12")); self.assertEqual(self.db.preis_at(kvh, "2026-11-11")[0], 695.0)
        zel = self.db.one("SELECT * FROM artikel WHERE nr='A-002'"); self.assertAlmostEqual(self.db.preis_at(zel["id"], "2026-11-12")[0], 0.874)
        self.assertEqual(zel["lief_nr"], "DAEM-ZEL"); self.assertAlmostEqual(self.db.preis_at(zel["id"], "2026-06-01")[0], 0.92)     # frühere Preisstände bleiben
        neu = self.db.one("SELECT * FROM artikel WHERE lief_nr='SCHR4040'")
        self.assertEqual((neu["bezeichnung"], neu["lieferant"], neu["quelle"], neu["ordner_id"], neu["einheit"], neu["stamm"]), ("Schrauben 4x40 Edelstahl", "Holzhandel Müller GmbH", "Rechnung", o, "Stk", 1))
        self.assertAlmostEqual(self.db.preis_at(neu["id"], "2026-11-12")[0], 0.12)
        r = self.db.one("SELECT * FROM rechnungen"); self.assertEqual((r["richtung"], r["nr"], r["netto"], r["ust"], r["brutto"], r["partner"]), ("E", "RE-2026-04711", 2192.1, 416.5, 2608.6, "Holzhandel Müller GmbH"))
        self.assertTrue(os.path.exists(r["datei"]) and r["datei"].endswith(".pdf"))
        self.assertEqual([x["aktion"] for x in self.db.q("SELECT aktion FROM rechnungspositionen ORDER BY pos")], ["preis", "preis", "neu", "ignorieren"])
        self.assertEqual(self.db.one("SELECT COUNT(*) c FROM lieferanten")["c"], 1)
        with self.assertRaises(ValueError) as cm: R.speichern(self.db, {k: d[k] for k in ("lieferant", "nr", "datum", "netto", "ust", "brutto")}, [], None)    # nicht doppelt
        self.assertIn("bereits importiert", str(cm.exception))
        self.assertEqual(self.db.lieferant_finden("Holzhandel Müller")["name"], "Holzhandel Müller GmbH"); self.assertEqual(self.db.lieferant_finden("x", "DE123456789")["name"], "Holzhandel Müller GmbH")
        with self.assertRaises(ValueError): R.speichern(self.db, {"lieferant": "X", "nr": "1", "datum": "", "netto": 1, "ust": 0, "brutto": 1}, [], None)

    def test_uebersicht_lexware_und_steuer(self):
        from hbk import rechnungen as R, steuer, importer
        p = os.path.join(self.tmp, "lexware.csv")
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write("Belegtyp;Belegdatum;Belegnummer;Lieferant;Gesamtbetrag;Steuer\n"
                    "Ausgabe;02.11.2026;R26318;Huberit;1.071,00 €;19 % Vorsteuer\n"
                    "Ausgabenminderung;28.10.2026;21272487;Zillinger Bauzentrum;35,70 €;19 % Vorsteuer\n"
                    "Ausgabe;15.11.2026;lx2026110247463;Haufe Service Center GmbH;26,06;7 % Vorsteuer\n"
                    "Einnahme;01.11.2026;E1;Kunde X;119,00;19 % Umsatzsteuer\n"
                    "Ausgabe;03.11.2026;X9;Ohne Satz;50,00;\n"
                    "Ausgabe;02.11.2026;R26318;Huberit;1.071,00 €;19 % Vorsteuer\n")
        kopf, zeilen = importer.lese_tabelle(p); m = R.vorschlag_spalten(kopf)
        self.assertEqual((m["typ"], m["datum"], m["nr"], m["partner"], m["brutto"], m["satz"]), (0, 1, 2, 3, 4, 5))
        res = R.import_uebersicht(self.db, zeilen, m, "E")
        self.assertEqual((res["neu"], res["vorhanden"], len(res["fehler"])), (4, 1, 1)); self.assertIn("Steuersatz", res["fehler"][0])
        z = {r["nr"]: r for r in self.db.q("SELECT * FROM rechnungen")}
        self.assertEqual((z["R26318"]["netto"], z["R26318"]["ust"], z["R26318"]["brutto"]), (900.0, 171.0, 1071.0))
        self.assertEqual((z["21272487"]["netto"], z["21272487"]["ust"], z["21272487"]["brutto"]), (-30.0, -5.7, -35.7))          # Ausgabenminderung = negativ
        self.assertEqual((z["lx2026110247463"]["netto"], z["lx2026110247463"]["ust"]), (24.36, 1.7)); self.assertEqual(z["E1"]["richtung"], "A")   # Einnahme = Umsatz
        res = R.import_uebersicht(self.db, zeilen[4:5], m, "E", True, 19.0); self.assertEqual(res["neu"], 1)                       # Standardsteuersatz
        # --- Auswertung
        self.assertEqual(steuer.zeitraum(2026, "Quartal", 4), ("2026-10-01", "2026-12-31")); self.assertEqual(steuer.zeitraum(2026, "Monat", 2), ("2026-02-01", "2026-02-28"))
        von, bis = steuer.zeitraum(2026, "Quartal", 4)
        e = steuer.summen(self.db, "E", von, bis)
        self.assertAlmostEqual(e["netto"], 900 - 30 + 24.36 + 42.02, 2); self.assertAlmostEqual(e["ust"], 171 - 5.7 + 1.7 + 7.98, 2)
        zl = steuer.zahllast(self.db, von, bis)
        self.assertAlmostEqual(zl["umsatzsteuer"], 19.0, 2); self.assertAlmostEqual(zl["vorsteuer"], 171 - 5.7 + 1.7 + 7.98, 2); self.assertAlmostEqual(zl["zahllast"], 19.0 - (171 - 5.7 + 1.7 + 7.98), 2)   # negativ = Erstattung
        s = {x["satz"]: x for x in steuer.nach_steuersatz(self.db, "E", von, bis)}; self.assertAlmostEqual(s[19.0]["ust"], 171 - 5.7 + 7.98, 2); self.assertAlmostEqual(s[7.0]["ust"], 1.7, 2)
        self.assertEqual(steuer.zahllast(self.db, *steuer.zeitraum(2026, "Monat", 10))["vorsteuer"], -5.7)
        lief = steuer.je_lieferant(self.db, von, bis); self.assertEqual(lief[0]["partner"], "Huberit")
        monate = steuer.je_monat(self.db, 2026); self.assertEqual(len(monate), 12); self.assertAlmostEqual(monate[10]["umsatzsteuer"], 19.0, 2)
        pid = self.pid; self.db.x("UPDATE rechnungen SET projekt_id=? WHERE nr='R26318'", (pid,))
        pj = {x["projekt"]: x["netto"] for x in steuer.je_projekt(self.db, von, bis)}; self.assertEqual(pj["P-DEMO-001 – Einfamilienhaus Beispiel"], 900.0); self.assertIn("(ohne Projekt)", pj)
        self.assertIn(2026, steuer.jahre(self.db))
        with self.assertRaises(ValueError): R.import_uebersicht(self.db, zeilen, {"datum": 1}, "E")

    def test_migration_v1(self):
        p = os.path.join(self.tmp, "v1.db")
        con = sqlite3.connect(p)
        con.executescript("""CREATE TABLE artikel(id INTEGER PRIMARY KEY AUTOINCREMENT,nr TEXT UNIQUE NOT NULL,bezeichnung TEXT NOT NULL,
          einheit TEXT NOT NULL DEFAULT 'Stk',lieferant TEXT DEFAULT '',kategorie TEXT DEFAULT '',gewicht REAL,volumen REAL,lager TEXT DEFAULT '');
          CREATE TABLE leistungen(id INTEGER PRIMARY KEY AUTOINCREMENT,nr TEXT UNIQUE NOT NULL,bezeichnung TEXT NOT NULL,
          einheit TEXT NOT NULL DEFAULT 'm²',zeit_h REAL NOT NULL DEFAULT 0,beschreibung TEXT DEFAULT '');
          CREATE TABLE projekte(id INTEGER PRIMARY KEY AUTOINCREMENT,nr TEXT UNIQUE NOT NULL,bezeichnung TEXT NOT NULL,kunde TEXT DEFAULT '',
          status TEXT DEFAULT 'Entwurf',ort TEXT DEFAULT '',datum TEXT,stichtag TEXT,geaendert TEXT);
          INSERT INTO artikel(nr,bezeichnung) VALUES('X','alt'); INSERT INTO leistungen(nr,bezeichnung,zeit_h) VALUES('L-1','alt',1.5);""")
        con.commit(); con.close()
        d = DB(p)
        o = d.one("SELECT * FROM leistung_lohn"); self.assertEqual(o["zeit_h"], 1.5)
        self.assertEqual(d.one("SELECT stamm FROM artikel")["stamm"], 1)

    def test_zeit(self):
        for t, v in (("01 h 30 min", 1.5), ("1:30", 1.5), ("90 min", 1.5), ("1,5", 1.5), ("2h", 2.0)):
            self.assertAlmostEqual(parse_zeit(t), v)
        self.assertEqual(fmt_zeit(11.5), "11 h 30 min")


if __name__ == "__main__":
    unittest.main()
