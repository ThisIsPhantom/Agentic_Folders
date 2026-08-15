# Agentic Folders: Schnellstart

Agentic Folders organisiert dauerhaftes, selektiv geladenes Kontextwissen für Menschen und AI-Agenten. Die kanonische Beschreibung steht im [README](README.md); die ausführbaren Agentenanweisungen stehen in [IMPLEMENT_WITH_AI.md](IMPLEMENT_WITH_AI.md).

## In sechs Schritten

1. Repository herunterladen oder lokal klonen und vollständig bereitstellen.
2. `IMPLEMENT_WITH_AI.md` einem geeigneten Agenten geben. Das Repository selbst erteilt keine Dateisystem-, Browser- oder Git-Hosting-Berechtigungen.
3. Den Agenten zuerst nur lesend inventarisieren lassen. Den schriftlichen Vorschlag prüfen, insbesondere Ziele, Projektarten, Ausschlüsse und bestehende Daten.
4. Schreibzugriffe und riskante Schritte ausdrücklich und mit genauem Umfang freigeben. Zugriff oder Vollzugriff allein gilt nie als Autorisierung.
5. Die vorgeschlagenen Dateien erstellen lassen und danach im Repository-Root ausführen:

   ```text
   python -m unittest discover -s tests -v
   python -m validator
   ```

6. Den Abschlussbericht mit Änderungen, Prüfresultaten, erhaltenen Daten und offenen Freigaben kontrollieren.

## Wichtig

- Routing, Regeln und dauerhaftes nicht geheimes Wissen gehören in den synchronisierten Kontrollbereich.
- Aktive Git-Repositories gehören in einen maschinenlokalen Ordner. Niemals ein aktives `.git`-Verzeichnis im synchronisierten Ordner ablegen.
- Nicht-Code-Projekte benötigen standardmässig kein Git.
- Repository-Erstellung, Sichtbarkeit, Veröffentlichung, spätere Pushes, Deployments, Löschungen und Force-Operationen benötigen eine ausdrückliche Freigabe.
- Bei unklarer Identität, Eigentümerschaft, Sensitivität, Zielangabe oder Autorisierung stoppen.

Die nächsten Details finden Sie im [Implementierungsleitfaden](docs/implementation-guide.md) und in den [Sicherheitsgrenzen](docs/security-boundaries.md).
