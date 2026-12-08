"""Logo und Icons. Die Bilder sind fest im Programm eingebettet (assets_data.py) und werden bei Bedarf als Datei bereitgestellt."""
import base64
import os
import tempfile

from .assets_data import DATA


def daten(name):
    return base64.b64decode(DATA[name])


def asset_pfad(name):
    """Pfad einer Bilddatei (wird bei Bedarf in den Temp-Ordner geschrieben; z. B. für PDF und Fenster-Icon)."""
    d = os.path.join(tempfile.gettempdir(), "HBK-assets")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, name)
    if not os.path.exists(p) or os.path.getsize(p) != len(daten(name)):
        with open(p, "wb") as f:
            f.write(daten(name))
    return p


def photo(name):
    """tk.PhotoImage direkt aus den eingebetteten Daten (Referenz vom Aufrufer halten!). None bei Fehler."""
    import tkinter as tk
    if name == "HBK.ico" or name not in DATA:
        return None
    try:
        return tk.PhotoImage(data=DATA[name])
    except Exception:
        return None
