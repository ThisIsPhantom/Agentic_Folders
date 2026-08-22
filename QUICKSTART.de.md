# Agentic Folders: Schnellstart

Agentic Folders organisiert Projekte und wiederverwendbare Skills mit kleinem, selektiv geladenem Kontext. Die ausführlichen kanonischen Dokumente sind auf Englisch: [README](README.md), [Installation und Migration](IMPLEMENT_WITH_AI.md), [täglicher Betrieb](OPERATE_WITH_AI.md) und [Skill Library](docs/skill-library.md).

## Installieren oder migrieren

1. Repository herunterladen oder lokal klonen und vollständig bereitstellen.
2. Dem Agenten [IMPLEMENT_WITH_AI.md](IMPLEMENT_WITH_AI.md) geben und zuerst nur lesend inventarisieren lassen.
3. Vorschlag, Ziele, Projektarten, Ausschlüsse, bestehende Daten und die fünf lokalen Root-Zuordnungen prüfen.
4. Nur die beabsichtigten Schreibzugriffe und externen Schritte mit genauem Umfang freigeben.
5. Nach der Umsetzung im Repository-Root ausführen:

   ```text
   python -m unittest discover -s tests -v
   python -m validator
   ```

6. Abschlussbericht, Prüfresultate, erhaltene Daten und offene Freigaben kontrollieren.

## Täglich arbeiten

Für jede inhaltliche Aufgabe [OPERATE_WITH_AI.md](OPERATE_WITH_AI.md) verwenden. Der Agent löst genau ein bestehendes Projekt auf oder schlägt ein neues vor. Nicht-Code-Arbeit bleibt bei Eignung synchronisiert; Code-Arbeit nutzt einen lokalen Task-Branch und ein separates Worktree. Push, Pull Request oder Merge erfolgen erst nach der konkreten Review-Freigabe.

## Wichtig

- Policy, Registry, Router, geeignete Nicht-Code-Daten und kanonische Skill-Revisionen gehören in die synchronisierte Kontrollebene.
- Aktive Repositories, Task-Status, Caches und generierte native Skill-Installationen gehören in die lokale Git- und Skill-Datenebene. Niemals ein aktives `.git`-Verzeichnis synchronisieren.
- Nicht-Code-Projekte benötigen standardmässig kein Git.
- Eine aktive Skill-Revision ergänzt den Projektkontext, wechselt aber nicht das Projekt. Aktivierung und Script-Ausführung brauchen getrennte Freigaben.
- Zugriff ist keine Autorisierung. Veröffentlichung, Push, Integration, Deployment, Löschung und Force-Operationen benötigen eine ausdrückliche Freigabe.
- Bei unklarer Identität, Eigentümerschaft, Sensitivität, Zielangabe oder Autorisierung stoppen.

Weitere Details: [Architektur](docs/architecture.md), [Implementierungsleitfaden](docs/implementation-guide.md), [Sicherheitsgrenzen](docs/security-boundaries.md) und [Fehlerbehebung](docs/troubleshooting.md).
