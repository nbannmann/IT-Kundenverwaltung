# IT-Kundenverwaltung & Rechnungserstellung

Desktop-Anwendung für IT-Dienstleister: Kundenverwaltung, Stundenerfassung,
Rechnungserstellung (ZUGFeRD/Factur-X) und Versand über Outlook (MAPI).

**Version 1.0.0**

## Tech-Stack

- Python 3.12+
- GUI: PySide6
- DB: SQLite + SQLAlchemy 2.x
- PDF: ReportLab + factur-x (EN 16931)
- E-Mail: Windows MAPI (`win32com` / Outlook)

## Projektstruktur

```
it-kundenverwaltung/
├── main.py
├── requirements.txt
├── build_exe.ps1
├── it-kundenverwaltung.spec
├── app/
│   ├── config.py
│   ├── logging_setup.py
│   ├── db/
│   ├── models/
│   ├── services/     # Kunden, Rechnungen, CSV, Settings, E-Mail, Übersicht
│   ├── ui/           # PySide6
│   └── reports/      # PDF + Factur-X
└── data/             # SQLite, Logs, Uploads, Exports, CSV-Vorlagen
```

## Setup (Entwicklung)

```powershell
cd "$env:USERPROFILE\Documents\it-kundenverwaltung"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

Die SQLite-Datenbank wird beim ersten Start unter `data/app.db` angelegt.

## Funktionen

1. **Kunden** – Stammdaten, Rechnungsanschrift, 2 Stundensätze, Ansprechpartner, Ordner, zugehörige Rechnungen  
2. **Rechnungen** – Nummer `YYYYMM###`, CSV-Import Stunden/Material, manuelle Positionen  
3. **PDF / ZUGFeRD** – Factur-X EN 16931 nach `data/exports/`  
4. **E-Mail** – Outlook per MAPI, Vorlagen in den Einstellungen  
5. **Übersichten** – Umsatz pro Jahr (Netto/Brutto), Umsatz je Kunde, Rechnungen je Kunde  
6. **Einstellungen** – Firmendaten, Logo, Farben, Beispiel-Rechnung, E-Mail-Texte  

### CSV-Vorlagen

Unter `data/templates/`:

- `stunden_beispiel.csv` – `datum;beschreibung;stunden;typ` (`normal` / `after_hours`)
- `material_beispiel.csv` – `typ;beschreibung;menge;einzelpreis;lieferdatum;einheit`

### PDF / ZUGFeRD

1. Unter **Einstellungen** Firmendaten speichern  
2. Rechnung → **PDF / ZUGFeRD**  
3. Ausgabe: `data/exports/Rechnung_<Nummer>_FacturX.pdf`

### E-Mail (Outlook / MAPI)

Voraussetzung: Microsoft Outlook installiert und eingerichtet.

1. Kunden-E-Mail hinterlegen  
2. **E-Mail (Outlook)** → Entwurf prüfen → optional als versendet markieren  

## Standalone-.exe (PyInstaller)

```powershell
.\build_exe.ps1
```

Ergebnis: `dist\IT-Kundenverwaltung.exe`  
Zur Laufzeit legt die EXE den Ordner `data\` neben sich an (DB, Logs, Exports).

## Status

- [x] Schritt 1 – Projektstruktur & Datenbankmodelle  
- [x] Schritt 2 – Kundenverwaltung (GUI)  
- [x] Schritt 3 – Rechnungslogik & CSV-Import  
- [x] Schritt 4 – PDF / ZUGFeRD (Factur-X EN 16931)  
- [x] Schritt 5 – MAPI-E-Mail (Outlook)  
- [x] Schritt 6 – Übersichten & Feinschliff  
