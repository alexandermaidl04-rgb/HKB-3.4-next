"""E-Rechnung (XRechnung / ZUGFeRD / Factur-X): strukturierte Daten aus XML lesen – fehlerfrei, ohne Texterkennung.
Unterstützt UN/CEFACT CII (ZUGFeRD, XRechnung-CII) und UBL (XRechnung-UBL); ZUGFeRD-PDFs enthalten das XML als Anhang."""
import xml.etree.ElementTree as ET

from .rechnungen import abschliessen, pruefe_positionen

UNIT = {"C62": "Stk", "H87": "Stk", "PCE": "Stk", "NAR": "Stk", "MTR": "m", "MTK": "m²", "MTQ": "m³", "KGM": "kg", "TNE": "t", "LTR": "l",
        "HUR": "h", "SET": "Satz", "PR": "Paar", "MMT": "mm", "CMT": "cm", "LS": "Psch", "RO": "Rolle", "PK": "Pack", "BX": "Karton", "BG": "Sack",
        "GRM": "g", "DAY": "Tag", "MIN": "min"}


def _ln(el):
    return el.tag.split("}")[-1]


def _kind(el, name):
    for c in el:
        if _ln(c) == name:
            return c
    return None


def _pfad(el, *namen):
    for n in namen:
        if el is None:
            return None
        el = _kind(el, n)
    return el


def _txt(el, *namen):
    e = _pfad(el, *namen)
    return (e.text or "").strip() if e is not None and e.text else ""


def _alle(el, name):
    return [e for e in el.iter() if _ln(e) == name]


def _zahl(t, default=None):
    try:
        return float((t or "").strip())
    except ValueError:
        return default


def _datum(t):
    t = (t or "").strip()
    if len(t) == 8 and t.isdigit():
        return f"{t[:4]}-{t[4:6]}-{t[6:]}"
    return t[:10] if len(t) >= 10 and t[4] == "-" else ""


def xml_aus_pdf(pfad):
    """Eingebettetes Rechnungs-XML einer ZUGFeRD-/Factur-X-PDF (oder None)."""
    try:
        from pypdf import PdfReader
        anhaenge = PdfReader(pfad).attachments
    except Exception:
        return None
    for name, inhalte in anhaenge.items():
        if name.lower().endswith(".xml"):
            for data in inhalte:
                if b"CrossIndustryInvoice" in data[:4000] or b"<Invoice" in data[:4000] or b"<CreditNote" in data[:4000] or b"Invoice" in data[:600]:
                    return data
    return None


def parse_xml(data):
    """XML (CII oder UBL) -> Rechnungsdaten im selben Aufbau wie die PDF-Analyse. Gutschriften werden negativ."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise ValueError("Die XML-Datei ist keine gültige Rechnung (XML-Fehler).")
    typ = _ln(root)
    if typ == "CrossIndustryInvoice":
        return _cii(root)
    if typ in ("Invoice", "CreditNote"):
        return _ubl(root, typ == "CreditNote")
    raise ValueError("Die XML-Datei ist keine bekannte E-Rechnung (erwartet: XRechnung/ZUGFeRD, CII oder UBL).")


def _fertig(d):
    abschliessen(d)
    pruefe_positionen(d)
    return d


def _cii(root):
    doc = _pfad(root, "ExchangedDocument")
    tr = _pfad(root, "SupplyChainTradeTransaction")
    ag = _pfad(tr, "ApplicableHeaderTradeAgreement")
    st = _pfad(tr, "ApplicableHeaderTradeSettlement")
    seller = _pfad(ag, "SellerTradeParty")
    vorz = -1.0 if _txt(doc, "TypeCode") == "381" else 1.0
    ustid = ""
    for reg in _alle(seller, "SpecifiedTaxRegistration") if seller is not None else []:
        i = _pfad(reg, "ID")
        if i is not None and (i.get("schemeID") or "VA") == "VA":
            ustid = (i.text or "").strip()
    d = {"lieferant": _txt(seller, "Name"), "ustid": ustid, "nr": _txt(doc, "ID"),
         "datum": _datum(_txt(doc, "IssueDateTime", "DateTimeString")), "netto": None, "ust": None, "brutto": None, "ust_zeilen": [],
         "positionen": [], "warnungen": [], "text": "", "quelle": "E-Rechnung"}
    summ = _pfad(st, "SpecifiedTradeSettlementHeaderMonetarySummation")
    if summ is not None:
        n = _zahl(_txt(summ, "TaxBasisTotalAmount"), _zahl(_txt(summ, "LineTotalAmount")))
        d["netto"] = n * vorz if n is not None else None
        g = _zahl(_txt(summ, "GrandTotalAmount"))
        d["brutto"] = g * vorz if g is not None else None
        t = _zahl(_txt(summ, "TaxTotalAmount"))
        d["ust"] = t * vorz if t is not None else None
    for t in (_alle(st, "ApplicableTradeTax") if st is not None else []):
        if _kind(t, "CalculatedAmount") is None:                              # nur Steuerzeilen mit Betrag (Kopf)
            continue
        d["ust_zeilen"].append({"satz": _zahl(_txt(t, "RateApplicablePercent"), 0.0), "netto": vorz * _zahl(_txt(t, "BasisAmount"), 0.0),
                                "ust": vorz * _zahl(_txt(t, "CalculatedAmount"), 0.0)})
    for i, li in enumerate(_alle(tr, "IncludedSupplyChainTradeLineItem"), 1):
        prod = _pfad(li, "SpecifiedTradeProduct")
        preis = _pfad(li, "SpecifiedLineTradeAgreement", "NetPriceProductTradePrice")
        basis = _zahl(_txt(preis, "BasisQuantity"), 1.0) or 1.0
        ep = (_zahl(_txt(preis, "ChargeAmount"), 0.0) / basis)
        menge_el = _pfad(li, "SpecifiedLineTradeDelivery", "BilledQuantity")
        menge = _zahl(menge_el.text if menge_el is not None else "", 0.0)
        summe = _zahl(_txt(li, "SpecifiedLineTradeSettlement", "SpecifiedTradeSettlementLineMonetarySummation", "LineTotalAmount"), ep * menge)
        d["positionen"].append({"pos": i, "artikelnr": _txt(prod, "SellerAssignedID") or _txt(prod, "GlobalID"), "bez": _txt(prod, "Name"),
                                "menge": menge, "einheit": UNIT.get((menge_el.get("unitCode") if menge_el is not None else "") or "", (menge_el.get("unitCode") if menge_el is not None else "") or ""),
                                "ep": ep, "rabatt": None, "summe": summe * vorz, "ep_eff": round(summe / menge, 4) if menge else ep, "hinweis": ""})
    return _fertig(d)


def _ubl(root, gutschrift):
    vorz = -1.0 if gutschrift else 1.0
    sup = _pfad(root, "AccountingSupplierParty", "Party")
    name = _txt(sup, "PartyLegalEntity", "RegistrationName") or _txt(sup, "PartyName", "Name")
    ustid = ""
    for ts in _alle(sup, "PartyTaxScheme") if sup is not None else []:
        if _txt(ts, "TaxScheme", "ID").upper() == "VAT":
            ustid = _txt(ts, "CompanyID")
    d = {"lieferant": name, "ustid": ustid, "nr": _txt(root, "ID"), "datum": _datum(_txt(root, "IssueDate")), "netto": None, "ust": None, "brutto": None,
         "ust_zeilen": [], "positionen": [], "warnungen": [], "text": "", "quelle": "E-Rechnung"}
    mt = _pfad(root, "LegalMonetaryTotal")
    if mt is not None:
        n = _zahl(_txt(mt, "TaxExclusiveAmount"), _zahl(_txt(mt, "LineExtensionAmount")))
        g = _zahl(_txt(mt, "TaxInclusiveAmount"), _zahl(_txt(mt, "PayableAmount")))
        d["netto"], d["brutto"] = (n * vorz if n is not None else None), (g * vorz if g is not None else None)
    tt = _kind(root, "TaxTotal")
    if tt is not None:
        t = _zahl(_txt(tt, "TaxAmount"))
        d["ust"] = t * vorz if t is not None else None
        for sub in _alle(tt, "TaxSubtotal"):
            d["ust_zeilen"].append({"satz": _zahl(_txt(sub, "TaxCategory", "Percent"), 0.0), "netto": vorz * _zahl(_txt(sub, "TaxableAmount"), 0.0),
                                    "ust": vorz * _zahl(_txt(sub, "TaxAmount"), 0.0)})
    for i, ln in enumerate([e for e in root if _ln(e) in ("InvoiceLine", "CreditNoteLine")], 1):
        mq = _kind(ln, "InvoicedQuantity")
        if mq is None:                                                          # (leere XML-Elemente sind „falsch“ – deshalb nicht mit „or“)
            mq = _kind(ln, "CreditedQuantity")
        menge = _zahl(mq.text if mq is not None else "", 0.0)
        item = _kind(ln, "Item")
        preis = _pfad(ln, "Price")
        basis = _zahl(_txt(preis, "BaseQuantity"), 1.0) or 1.0
        ep = _zahl(_txt(preis, "PriceAmount"), 0.0) / basis
        summe = _zahl(_txt(ln, "LineExtensionAmount"), ep * menge)
        unit = (mq.get("unitCode") if mq is not None else "") or ""
        d["positionen"].append({"pos": i, "artikelnr": _txt(item, "SellersItemIdentification", "ID") or _txt(item, "StandardItemIdentification", "ID"),
                                "bez": _txt(item, "Name"), "menge": menge, "einheit": UNIT.get(unit, unit), "ep": ep, "rabatt": None, "summe": summe * vorz,
                                "ep_eff": round(summe / menge, 4) if menge else ep, "hinweis": ""})
    return _fertig(d)
