# HBK – Holzbau Kalkulation (Version 3.4)

Lokale Windows-Anwendung (Python/Tkinter + SQLite + ReportLab). Keine Cloud, kein Server.

## Neu in Version 3.4: Eingangsrechnungen und Umsatzsteuer
Reiter **Rechnungen** mit zwei Unterreitern: *Rechnungen* (Liste, Filter, Summen) und *Auswertung & Umsatzsteuer*.
- **Rechnung einlesen** (PDF oder XML): Bevorzugt werden **E-Rechnungen** (XRechnung, ZUGFeRD/Factur-X, auch als PDF mit eingebettetem XML) strukturiert gelesen – fehlerfrei.
  Normale Text-PDFs werden per Mustererkennung analysiert (Lieferant, Rechnungsnr., Datum, Netto/USt/Brutto, Positionen mit Menge, Einheit, Preis, Rabatt).
- **Prüf-Dialog**: links der Rechnungskopf (alles änderbar), rechts „Lieferant und Artikel“: je Position *Preis anpassen* (neuer Preisstand mit Rechnungsdatum, Netto nach Rabatt),
  *Neu anlegen* (Artikel mit Lieferant, Lieferanten-Artikelnr., Preis, Zielordner) oder *Ignorieren*; Zuordnung zu Stammdaten über Lieferanten-Artikelnr./Artikelnr./Bezeichnung, manuell änderbar.
- **Manuell erfassen** (für Fotos/Scans): Betrag + Steuersatz eintragen, Foto/PDF als Beleg anhängen. Texterkennung (OCR) ist nicht eingebaut.
- **Übersicht importieren** (CSV/Excel, z. B. Export aus Lexware): Belegtyp „Ausgabe“/„Ausgabenminderung“ (= Gutschrift, negativ)/„Einnahme“ (= Umsatz), Steuer als Text („19 % Vorsteuer“), Gesamtbetrag brutto.
- **Auswertung**: Ausgaben je Lieferant, je Monat, je Projekt; **Umsatzsteuer-Zahllast** = Umsatzsteuer (Ausgangsrechnungen) − Vorsteuer (Eingangsrechnungen) für Monat/Quartal/Jahr, nach Rechnungsdatum. Keine Steuerberatung.

## Neu in Version 3.3: Datanorm-Export optimiert
- **Kurztext 1** = Bezeichnung, **Kurztext 2** = Materialanteil (z. B. „Materialanteil 55,57 EUR je m2“), **Langtext** = Beschreibung der Leistung
  (als Textsätze `T`, max. 40 Zeichen je Zeile, Textkennzeichen 4, Verweis über den Langtextschlüssel im Artikelsatz).
- Auswahl „Preis im Artikelsatz“: Gesamt-EP (Material + Lohn) oder nur Materialanteil (wenn der Lohn über die Montage-Zeit nach KWP kommt).
- **Montage-Zeit** (Leistungssatz C) ist noch NICHT enthalten: Der Satzaufbau steht nur in den urheberrechtlich geschützten Datanorm-Büchern.
  Minuten je Leistung stehen im CSV-Export (`Zeit_Minuten`). Für den C-Satz wird eine echte Beispieldatei mit Montagezeiten benötigt.

## Neu in Version 3.2: Datanorm-4-Export korrigiert
Ursache für „DATANORM Version 3“ in KWP: Der Vorlaufsatz hatte kein Versionskennzeichen. Datanorm 4 verlangt dort eine feste Zeile mit 128 Zeichen
(V, frei, Datum TTMMJJ, Infotext 1/2/3 = 40/40/35 Zeichen, „04“, „EUR“). Der Export schreibt das jetzt so (DOS-Zeichensatz CP850, A-Sätze mit
Textkennzeichen 00, Preis netto in Cent, Einheit z. B. m2/m3/Stk). Keine B-/T-Sätze (optional). Bei Problemen: in KWP „Auswertung“ ansehen.

## Neu in Version 3.1: KWP-Katalog (IDS-Connect)
HBK verhält sich gegenüber KWP wie der Online-Shop eines Lieferanten (IDS-Schnittstelle 2.5, itek.de). In KWP öffnest du den „Shop“ HBK,
wählst Leistungen, und sie kommen als Positionen (Artikelnr., Kurztext, Langtext, Einheit, Preis) per Warenkorb nach KWP.
- Einrichten: *Datei → KWP-Katalog (IDS) …*. HBK startet dazu einen kleinen lokalen Webserver (Standard: `http://127.0.0.1:8765/ids`, nur auf diesem PC erreichbar).
  Diese Adresse in KWP bei einem Lieferanten „HBK“ als IDS-Adresse eintragen (Kundennr./Benutzer/Passwort leer, außer du setzt in HBK ein Passwort).
- Test ohne KWP: Knopf „Testseite öffnen“ – zeigt den Katalog und danach das XML, das an KWP gehen würde.
- Preis: wahlweise EP VK netto (Standard) oder EP EK netto. KWP rechnet ggf. mit „Faktor Mat./Lohn“ nochmal auf – dann dort Faktor 1,00 für diese Artikel/Kostenart wählen.
- Der Zeitansatz steht im Langtext (IDS kennt kein Minutenfeld). Leistungen, deren Mengen Projektparameter enthalten, sind mit ⚠ markiert (Preis unvollständig).
- Einheiten: m²→MTK, m³→MTQ, m/lfm→MTR, Stk→PCE, kg→KGM, t→TNE, l→LTR, Satz→SET; alles andere (z. B. h) wird als PCE übergeben, die Einheit steht im Langtext.

## Neu in Version 3.0
- **Mengenrechner** bei Material und Lohn: Beim Ändern einer Menge erscheint neben dem Feld der Knopf „Rechner“ (auch Knopf „Mengenrechner …“).
  Beispiel: 2 Sparren, Querschnitt 8/16 cm, Länge = Parameter Sparrenlänge → m³-Formel mit Live-Ergebnis.
  In der Zeile stehen Ergebnis und Formel („Formel / Rechnung“) nebeneinander.
- **Lagerverwaltung** (nur Warenausgang, kein Wareneingang): Reiter *Lager* – Entnahmen auf Projekte buchen, Storno, Kosten (EK) je Buchung;
  im Projekt der Reiter *Material Soll / Ist* (Kalkulation gegen tatsächliche Entnahmen).
- **HBK Lager** (eigenes Programm für den Lager-PC): Projekt wählen (oder Projekt-Zettel scannen) → Artikel scannen oder tippen → Menge → Buchen.
  Der Lager-PC sieht keine Preise und kann keine Stammdaten ändern: Er liest nur `lager_stamm.json` (Artikel ohne Preise, laufende Projekte)
  und schreibt nur Buchungen nach `buchungen/<PC>.jsonl` in einen gemeinsamen **Austauschordner** (Netzlaufwerk/Cloud-Ordner/USB-Stick).
  HBK gleicht den Ordner automatisch alle 60 Sekunden ab (oder per Knopf „Lager-PC abgleichen“). Die HBK-Datenbank darf NICHT in diesem Ordner liegen.
- **Barcode-Etiketten** (Code 128) für Artikel und **Projekt-Zettel** als PDF (Reiter Lager → „Etiketten / Zettel drucken“); Artikel können ein eigenes Barcode/EAN-Feld haben.
- **Löschen ohne Komplikationen**: Verwendete Artikel/Leistungen werden archiviert (ausgeblendet) statt gelöscht – Leistungen und Projekte rechnen unverändert weiter;
  „Archivierte anzeigen“ + „Wiederherstellen“. Lagerbuchungen bleiben auch nach dem Löschen von Artikel/Projekt erhalten.
- **KWP (Regie-Paket)**: Leistungen als Artikel per Datanorm-Export (Zeitansatz im Kurztext 2).
- Logo ist fest im Programm eingebettet.
- Zwei Installer: `HBK-Setup` (Büro) und `HBK-Lager-Setup` (Lager-PC).

## Neu in Version 2
- Passwortabfrage bei jedem Start (Einrichtung beim ersten Start; änderbar unter *Datei → Passwort ändern*)
- Orange Oberfläche mit schlichten Symbolen
- **Stammdaten** → *Artikel* und *Löhne*
  - Artikel in frei anlegbaren Ordnern/Unterordnern (z. B. Holz → KVH), Preishistorie, Preisaufschlag je Artikel
  - Import aus Onlineshop-/Lieferantendateien (CSV, Excel) mit Spaltenzuordnung, Zielordner und Preisstand
  - Löhne = Stundenverrechnungssätze (Lohnarten) + Standard-Stundenverrechnungssatz
- **Leistungen** in Ordnern; Editor im WGsystem-Stil: Menge, Mengenaufschlag, EK, Preisaufschlag, VK, Preis je Einheit,
  Gesamtzeit, Preis. Ein Klick auf Zahl oder Namen ändert direkt (Enter = übernehmen, Esc = abbrechen).
- Artikel direkt in der Leistung anlegen (wahlweise auch in die Stammdaten übernehmen, dort mit ★ gekennzeichnet)
- Lohnanteile (Bezeichnung, Zeit, Einheit, Stundensatz, Menge fix) – Satz folgt Lohnart bzw. Standardsatz
- Reiter **Analyse** mit Gesamtzeitaufwand und Kennzahlen
- **Parameter aus Plänen (PDF)**: Reiter Parameter → „Aus Plan (PDF) einlesen …“. Erkannt werden beschriftete Angaben
  (Dachneigung, Dachfläche, Firstlänge, Gebäudelänge/-breite, Überstände, Sparrenabstand, Grundfläche, Traufhöhe …) inkl. Umrechnung
  cm/mm → m. Vor der Übernahme prüfen/ändern; danach sind es normale Parameter und jederzeit manuell änderbar.
  Funktioniert nur bei PDFs mit auswählbarem Text (aus CAD), nicht bei gescannten Plänen.
- **Passwort vergessen**: Auf dem Anmeldebildschirm „Passwort vergessen …“ → Masterkey eingeben → neues Passwort festlegen.
- **Logo** in Kopfleiste, Anmeldefenster, Fenster-/Programm-Icon und im PDF (Dateien in `hbk/assets`).
- **Menge fix** auch bei Material (wie bei Lohnanteilen): Menge wird nicht mit der Leistungsmenge multipliziert
  (Knopf „Menge fix an/aus“ im Leistungs-Editor).
- **Parameter-Vorlagen Dachstuhl** (beim neuen Projekt oder im Reiter Parameter → „Vorlage einfügen“):
  gegebene Werte (z. B. Dachfläche, Dachneigung) eintragen, HBK schlägt Firstlänge, Sparrenlänge, Traufen-/Ortganglänge,
  Firsthöhe, Sparrenanzahl vor. Vorschläge sind Formeln und lassen sich durch einen Messwert überschreiben.
  Die Parameter stehen in den Mengenformeln der Leistungen zur Verfügung (Winkel in Grad; sin/cos/tan/atan/wurzel/pi).
- **Datanorm 4 (Semikolon-Format)** (Standardformat des Großhandels):
  - *Import:* Datanorm-Dateien von Lieferanten/Großhandel werden automatisch erkannt (Artikelsätze, Preiseinheit, DOS-Umlaute);
    optional Rabatt % auf die Dateipreise (z. B. Lieferantenrabatt auf Listenpreise).
  - *Export für KWP:* Leistungen als Datanorm-Artikel (Nr., Kurztext, Einheit, Einheitspreis VK netto). Der Export schreibt Datanorm
    Version 4. KWP muss auf Version 4 stehen; bei Version 3 (fester Satzaufbau) wird die Datei nicht gelesen. Datanorm kennt kein Feld für Zeitanteil/Langtext.
- **CSV-Export für KWP/ERP** (Beschreibung, EP, Zeitanteil, Einheit, Material/Lohn, optional Bausteine)

## Rechenmodell
- Material: Menge je Einheit (Zahl oder Formel) × Leistungsmenge × (1 + Mengenaufschlag) × EK-Preis zum Stichtag
  → + Preisaufschlag → VK. Aufschlag-Rangfolge: Projekt (falls gesetzt) → Leistung → Artikel → Standard.
- Lohn: Zeit je Einheit × Menge × (Leistungsmenge, außer „Menge fix“) × Stundensatz.
- Preis der Leistung = Material (VK) + Lohn. Projekt: + Gemeinkosten, + Gewinn (beide optional, Standard 0 %), + MwSt.
- Snapshots frieren Parameter, Formeln, Preise, Aufschläge und Zeiten ein.

## Installer bauen
Siehe `build_installer.bat` (Python 3.10+ und Inno Setup 6 nötig) oder GitHub-Workflow `.github/workflows/build-installer.yml`.
Daten: `%APPDATA%\HBK\hbk.db` (bleibt bei Deinstallation erhalten). Bestehende Version-1-Daten werden automatisch übernommen.

## Hinweis zum Passwort
Das Passwort schützt den Programmstart. Die Datenbankdatei selbst ist nicht verschlüsselt.
Ein vergessenes Passwort kann nicht wiederhergestellt werden.

## Tests
`python -m unittest discover -s tests`
