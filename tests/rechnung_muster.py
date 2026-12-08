from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
pdfmetrics.registerFont(TTFont("DJ","/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
def pdf(pfad, kopf, tab, summen, spalten):
    c=canvas.Canvas(pfad); c.setFont("DJ",9); y=800
    for z in kopf:
        if isinstance(z,tuple): c.drawString(z[0],y,z[1])
        else: c.drawString(50,y,z)
        y-=13
    y-=10
    for zeile in tab:
        for x,t in zip(spalten,zeile): c.drawString(x,y,str(t))
        y-=14
    y-=10
    for t,v in summen: c.drawString(300,y,t); c.drawRightString(540,y,v); y-=14
    c.save()
def layout_a(p):
    pdf(p,["Holzhandel Müller GmbH · Hauptstraße 12 · 94315 Straubing","","Maidl Zimmerei","Dorfstraße 3","94330 Aiterhofen","",
      (350,"Rechnung"),(350,"Rechnungsnummer: RE-2026-04711"),(350,"Rechnungsdatum: 12.11.2026"),(350,"Kundennummer: 10234"),(350,"USt-IdNr.: DE123456789")],
     [["Pos","Art.-Nr.","Bezeichnung","Menge","Einheit","Einzelpreis","Rabatt","Gesamt"],
      ["1","KVH6012","KVH C24 NSi 60x120 mm","2,50","m³","695,00","","1.737,50"],
      ["2","DAEM-ZEL","Zellulosedämmung lose","400,00","kg","0,92","5,00 %","349,60"],
      ["3","SCHR4040","Schrauben 4x40 Edelstahl","500","Stk","0,12","","60,00"],
      ["4","","Fracht","1,00","Psch","45,00","","45,00"]],
     [("Nettobetrag","2.192,10 €"),("zzgl. 19 % MwSt auf 2.192,10 €","416,50 €"),("Rechnungsbetrag","2.608,60 €")],
     [50,85,150,300,335,380,435,500])
def layout_b(p):
    pdf(p,["Baustoffe Huber KG","Industriestr. 5, 94315 Straubing","Telefon 09421 12345","","Rechnung Nr. 884412","Datum: 03.11.2026","Kunde: Maidl Zimmerei",""],
     [["Position","Artikel","Beschreibung","Anzahl","Preis/Einh.","Betrag"],
      ["10","4711-2","Dachlatte 40x60 imprägniert","120 lfm","1,85","222,00"],
      ["20","BH-99","Bauholz Buche Brennholz","3 Sack","6,50","19,50"],
      ["30","GL24H","Brettschichtholz GL24h","1,20 m³","640,00","768,00"]],
     [("Summe netto","1.009,50"),("19,00 % USt","191,81"),("Gesamtbetrag","1.201,31")],
     [50,90,150,330,400,480])
CII='''<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100" xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100" xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
<rsm:ExchangedDocument><ram:ID>RE-2026-0815</ram:ID><ram:TypeCode>%(typ)s</ram:TypeCode><ram:IssueDateTime><udt:DateTimeString format="102">20261105</udt:DateTimeString></ram:IssueDateTime></rsm:ExchangedDocument>
<rsm:SupplyChainTradeTransaction>
<ram:IncludedSupplyChainTradeLineItem><ram:SpecifiedTradeProduct><ram:SellerAssignedID>KVH6012</ram:SellerAssignedID><ram:Name>KVH C24 60x120</ram:Name></ram:SpecifiedTradeProduct>
<ram:SpecifiedLineTradeAgreement><ram:NetPriceProductTradePrice><ram:ChargeAmount>695.00</ram:ChargeAmount></ram:NetPriceProductTradePrice></ram:SpecifiedLineTradeAgreement>
<ram:SpecifiedLineTradeDelivery><ram:BilledQuantity unitCode="MTQ">2.5</ram:BilledQuantity></ram:SpecifiedLineTradeDelivery>
<ram:SpecifiedLineTradeSettlement><ram:ApplicableTradeTax><ram:TypeCode>VAT</ram:TypeCode><ram:CategoryCode>S</ram:CategoryCode><ram:RateApplicablePercent>19</ram:RateApplicablePercent></ram:ApplicableTradeTax><ram:SpecifiedTradeSettlementLineMonetarySummation><ram:LineTotalAmount>1737.50</ram:LineTotalAmount></ram:SpecifiedTradeSettlementLineMonetarySummation></ram:SpecifiedLineTradeSettlement></ram:IncludedSupplyChainTradeLineItem>
<ram:IncludedSupplyChainTradeLineItem><ram:SpecifiedTradeProduct><ram:SellerAssignedID>SCHR40</ram:SellerAssignedID><ram:Name>Schrauben 4x40</ram:Name></ram:SpecifiedTradeProduct>
<ram:SpecifiedLineTradeAgreement><ram:NetPriceProductTradePrice><ram:ChargeAmount>12.00</ram:ChargeAmount><ram:BasisQuantity unitCode="C62">100</ram:BasisQuantity></ram:NetPriceProductTradePrice></ram:SpecifiedLineTradeAgreement>
<ram:SpecifiedLineTradeDelivery><ram:BilledQuantity unitCode="C62">500</ram:BilledQuantity></ram:SpecifiedLineTradeDelivery>
<ram:SpecifiedLineTradeSettlement><ram:ApplicableTradeTax><ram:TypeCode>VAT</ram:TypeCode><ram:RateApplicablePercent>19</ram:RateApplicablePercent></ram:ApplicableTradeTax><ram:SpecifiedTradeSettlementLineMonetarySummation><ram:LineTotalAmount>60.00</ram:LineTotalAmount></ram:SpecifiedTradeSettlementLineMonetarySummation></ram:SpecifiedLineTradeSettlement></ram:IncludedSupplyChainTradeLineItem>
<ram:ApplicableHeaderTradeAgreement><ram:SellerTradeParty><ram:Name>Holzhandel Müller GmbH</ram:Name><ram:SpecifiedTaxRegistration><ram:ID schemeID="VA">DE123456789</ram:ID></ram:SpecifiedTaxRegistration></ram:SellerTradeParty></ram:ApplicableHeaderTradeAgreement>
<ram:ApplicableHeaderTradeSettlement><ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>
<ram:ApplicableTradeTax><ram:CalculatedAmount>341.62</ram:CalculatedAmount><ram:TypeCode>VAT</ram:TypeCode><ram:BasisAmount>1797.50</ram:BasisAmount><ram:CategoryCode>S</ram:CategoryCode><ram:RateApplicablePercent>19</ram:RateApplicablePercent></ram:ApplicableTradeTax>
<ram:SpecifiedTradeSettlementHeaderMonetarySummation><ram:LineTotalAmount>1797.50</ram:LineTotalAmount><ram:TaxBasisTotalAmount>1797.50</ram:TaxBasisTotalAmount><ram:TaxTotalAmount currencyID="EUR">341.62</ram:TaxTotalAmount><ram:GrandTotalAmount>2139.12</ram:GrandTotalAmount><ram:DuePayableAmount>2139.12</ram:DuePayableAmount></ram:SpecifiedTradeSettlementHeaderMonetarySummation>
</ram:ApplicableHeaderTradeSettlement></rsm:SupplyChainTradeTransaction></rsm:CrossIndustryInvoice>'''
UBL='''<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2" xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
<cbc:ID>R26318</cbc:ID><cbc:IssueDate>2026-11-02</cbc:IssueDate><cbc:InvoiceTypeCode>380</cbc:InvoiceTypeCode>
<cac:AccountingSupplierParty><cac:Party><cac:PartyName><cbc:Name>Huberit</cbc:Name></cac:PartyName><cac:PartyTaxScheme><cbc:CompanyID>DE987654321</cbc:CompanyID><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:PartyTaxScheme><cac:PartyLegalEntity><cbc:RegistrationName>Huber IT GmbH</cbc:RegistrationName></cac:PartyLegalEntity></cac:Party></cac:AccountingSupplierParty>
<cac:TaxTotal><cbc:TaxAmount currencyID="EUR">171.00</cbc:TaxAmount><cac:TaxSubtotal><cbc:TaxableAmount currencyID="EUR">900.00</cbc:TaxableAmount><cbc:TaxAmount currencyID="EUR">171.00</cbc:TaxAmount><cac:TaxCategory><cbc:ID>S</cbc:ID><cbc:Percent>19</cbc:Percent></cac:TaxCategory></cac:TaxSubtotal></cac:TaxTotal>
<cac:LegalMonetaryTotal><cbc:LineExtensionAmount currencyID="EUR">900.00</cbc:LineExtensionAmount><cbc:TaxExclusiveAmount currencyID="EUR">900.00</cbc:TaxExclusiveAmount><cbc:TaxInclusiveAmount currencyID="EUR">1071.00</cbc:TaxInclusiveAmount><cbc:PayableAmount currencyID="EUR">1071.00</cbc:PayableAmount></cac:LegalMonetaryTotal>
<cac:InvoiceLine><cbc:ID>1</cbc:ID><cbc:InvoicedQuantity unitCode="C62">1</cbc:InvoicedQuantity><cbc:LineExtensionAmount currencyID="EUR">900.00</cbc:LineExtensionAmount><cac:Item><cbc:Name>kwp-bnWin.net Modul Regie</cbc:Name><cac:SellersItemIdentification><cbc:ID>01.001</cbc:ID></cac:SellersItemIdentification></cac:Item><cac:Price><cbc:PriceAmount currencyID="EUR">900.00</cbc:PriceAmount></cac:Price></cac:InvoiceLine>
</Invoice>'''
