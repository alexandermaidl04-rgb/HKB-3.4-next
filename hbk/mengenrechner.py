"""Mengenrechner: baut aus einfachen Eingaben eine Mengenformel (z. B. 2 Sparren 8/16 cm × Sparrenlänge -> m³)."""
from .calc import FormelFehler, evaluate
from .util import parse_zahl, zahl_kurz

QUERSCHNITTE = ["3/5", "4/6", "5/8", "6/12", "6/14", "6/16", "8/16", "8/20", "10/20", "12/24", "14/24", "16/24", "24/48"]

# Modus -> (Einheit des Ergebnisses, [(Schlüssel, Beschriftung, Vorgabe, Auswahlliste)])
MODI = {
    "Holz in m³  (Anzahl × Breite × Höhe × Länge)": ("m³", [
        ("anzahl", "Anzahl (Stück)", "2", []), ("quer", "Querschnitt Breite/Höhe in cm", "8/16", QUERSCHNITTE),
        ("laenge", "Länge in m (Zahl oder Parameter, z. B. Sparrenlänge)", "5", [])]),
    "Fläche in m²  (Anzahl × Breite × Länge)": ("m²", [
        ("anzahl", "Anzahl (Stück)", "1", []), ("breite", "Breite in m", "1", []), ("laenge", "Länge in m (Zahl oder Parameter)", "1", [])]),
    "Länge in m  (Anzahl × Länge)": ("m", [
        ("anzahl", "Anzahl (Stück)", "2", []), ("laenge", "Länge in m (Zahl oder Parameter)", "5", [])]),
    "Freie Rechnung  (Taschenrechner)": ("", [("frei", "Rechnung (z. B. 2*0,08*0,16*5 oder Firstlänge*2)", "", [])]),
}


def _faktor(text, name, durch=1):
    """Eingabe -> Formelstück. Zahlen werden normalisiert, alles andere (Parameter/Rechnung) in Klammern gesetzt."""
    t = (text or "").strip()
    if not t:
        raise ValueError(f"Bitte „{name}“ eingeben.")
    try:
        v = parse_zahl(t) / durch
        return zahl_kurz(v, 6)
    except ValueError:
        return f"({t})" + (f"/{durch}" if durch != 1 else "")


def querschnitt(text):
    t = (text or "").lower().replace("x", "/").replace("×", "/").replace(" ", "")
    teile = [p for p in t.split("/") if p]
    if len(teile) != 2:
        raise ValueError("Querschnitt bitte als Breite/Höhe in cm eingeben, z. B. 8/16.")
    return teile


def formel_bauen(modus, werte):
    if modus.startswith("Holz"):
        b, h = querschnitt(werte["quer"])
        teile = [_faktor(werte["anzahl"], "Anzahl"), _faktor(b, "Breite", 100), _faktor(h, "Höhe", 100), _faktor(werte["laenge"], "Länge")]
    elif modus.startswith("Fläche"):
        teile = [_faktor(werte["anzahl"], "Anzahl"), _faktor(werte["breite"], "Breite"), _faktor(werte["laenge"], "Länge")]
    elif modus.startswith("Länge"):
        teile = [_faktor(werte["anzahl"], "Anzahl"), _faktor(werte["laenge"], "Länge")]
    else:
        t = (werte.get("frei") or "").strip()
        if not t:
            raise ValueError("Bitte eine Rechnung eingeben.")
        return t
    return "*".join(teile)


def vorschau(formel, parameterwerte):
    """-> (Ergebnis | None, Fehlertext). Parameter werden mit den gegebenen Werten (z. B. Beispielwerten) gerechnet."""
    try:
        return evaluate(formel, parameterwerte), ""
    except FormelFehler as e:
        return None, str(e)
