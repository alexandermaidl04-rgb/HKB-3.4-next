"""Lager-PC (Programm 'HBK Lager'): liest Artikel/Projekte (ohne Preise) und schreibt nur Buchungen.
Kein Zugriff auf die HBK-Datenbank, keine Preise, keine Möglichkeit, Stammdaten zu ändern."""
import json
import os
import re
import socket
import uuid
from datetime import datetime

STAMM = "lager_stamm.json"
BUCH = "buchungen"


def config_pfad():
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    d = os.path.join(base, "HBK-Lager")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "config.json")


def config_laden():
    try:
        with open(config_pfad(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def config_speichern(cfg):
    with open(config_pfad(), "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False)


def pc_name():
    return re.sub(r"[^A-Za-z0-9_-]", "_", socket.gethostname() or "LAGER")[:30]


class LagerDaten:
    def __init__(self, ordner, pc=None):
        self.ordner = ordner
        self.pc = pc or pc_name()
        self.artikel, self.projekte, self.stand, self._mtime = [], [], "", 0
        self._buch_datei = os.path.join(ordner, BUCH, f"{self.pc}.jsonl")

    # --- Stammdaten (nur lesen) -------------------------------------------------
    def laden(self):
        pfad = os.path.join(self.ordner, STAMM)
        if not os.path.exists(pfad):
            raise FileNotFoundError("Im Austauschordner liegt noch keine Artikelliste.\nBitte im Büro-PC „Lager-PC abgleichen“ klicken.")
        with open(pfad, encoding="utf-8") as f:
            d = json.load(f)
        self.artikel, self.projekte, self.stand = d.get("artikel", []), d.get("projekte", []), d.get("erstellt", "")
        self._mtime = os.path.getmtime(pfad)
        return len(self.artikel), len(self.projekte)

    def geaendert(self):
        try:
            return os.path.getmtime(os.path.join(self.ordner, STAMM)) > self._mtime
        except OSError:
            return False

    def finde_artikel(self, text):
        t = (text or "").strip().lower()
        if not t:
            return None
        for a in self.artikel:
            if t == a["nr"].lower() or (a.get("barcode") and t == a["barcode"].lower()):
                return a
        return None

    def finde_projekt(self, text):
        t = (text or "").strip().lower()
        return next((p for p in self.projekte if t and t == p["nr"].lower()), None)

    def suche(self, text, limit=40):
        teile = [t for t in re.split(r"\s+", (text or "").lower().strip()) if t]
        if not teile:
            return []
        out = []
        for a in self.artikel:
            hay = f"{a['nr']} {a['bez']} {a.get('ordner', '')} {a.get('barcode', '')}".lower()
            if all(t in hay for t in teile):
                out.append(a)
                if len(out) >= limit:
                    break
        return out

    # --- Buchungen (nur anhängen) --------------------------------------------------
    def _schreibe(self, b):
        os.makedirs(os.path.dirname(self._buch_datei), exist_ok=True)
        with open(self._buch_datei, "a", encoding="utf-8") as f:
            f.write(json.dumps(b, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
        return b

    def buchen(self, projekt_nr, artikel, menge, mitarbeiter):
        if menge <= 0:
            raise ValueError("Die Menge muss größer als 0 sein.")
        return self._schreibe({"uid": uuid.uuid4().hex, "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "projekt_nr": projekt_nr,
                               "artikel_nr": artikel["nr"], "artikel_bez": artikel["bez"], "einheit": artikel.get("einheit", ""),
                               "menge": float(menge), "mitarbeiter": mitarbeiter, "pc": self.pc})

    def storno(self, buchung, mitarbeiter):
        if buchung.get("storno_von") or buchung["menge"] <= 0:
            raise ValueError("Diese Buchung kann nicht rückgängig gemacht werden.")
        return self._schreibe({"uid": uuid.uuid4().hex, "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "projekt_nr": buchung["projekt_nr"],
                               "artikel_nr": buchung["artikel_nr"], "artikel_bez": buchung["artikel_bez"], "einheit": buchung.get("einheit", ""),
                               "menge": -float(buchung["menge"]), "mitarbeiter": mitarbeiter, "pc": self.pc, "storno_von": buchung["uid"]})

    def heute(self):
        """Eigene Buchungen von heute (ohne bereits rückgängig gemachte), neueste zuerst."""
        if not os.path.exists(self._buch_datei):
            return []
        heute = datetime.now().strftime("%Y-%m-%d")
        alle, storniert = [], set()
        with open(self._buch_datei, encoding="utf-8") as f:
            for z in f:
                try:
                    b = json.loads(z)
                except Exception:
                    continue
                if b.get("storno_von"):
                    storniert.add(b["storno_von"])
                alle.append(b)
        return [b for b in reversed(alle) if b["ts"].startswith(heute) and b["menge"] > 0 and b["uid"] not in storniert]
