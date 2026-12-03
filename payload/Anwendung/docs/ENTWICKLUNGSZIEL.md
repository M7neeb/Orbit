# ORBIT – verbindlicher Entwicklungsauftrag

## Oberstes Ziel
ORBIT soll schrittweise zu einem eigenständigen lokalen Personal-AI-System werden. Es soll langfristige Aufgaben planen, durchführen, dokumentieren, testen, unterbrechen und nach einem Neustart fortsetzen können. Es darf sich kontinuierlich verbessern, bis die vereinbarten Fähigkeiten umgesetzt und überprüfbar sind.

## Bereits festgelegte Anforderungen

1. **Windows 11 als Zielplattform.** Installation in einem vom Nutzer gewählten Ordner auf der vorgesehenen SSD.
2. **Lokale Inferenz über Ollama als erste Laufzeit.** Das Standardmodell wird anhand der tatsächlich installierten Modellnamen erkannt und ausgewählt. Modellnamen niemals erraten.
3. **Strikte Ein-Modell-Regel.** Maximal ein geladenes Modell und maximal ein Inferenzauftrag gleichzeitig innerhalb von ORBIT. Alle Agenten müssen denselben zentralen Inferenz-Gateway benutzen.
4. **Gemma als Standardmodell.** Ein stärkeres Zusatzmodell darf später optional konfiguriert werden. Ein Wechsel darf erst nach bestätigtem Entladen des vorherigen Modells erfolgen. Bis ein geprüfter Modellwechsel implementiert ist, kein automatisches Umschalten.
5. **Langzeitgedächtnis.** Chats, Nachrichten, Aufgaben, Entscheidungen, Projekte, Entwicklungszyklen, Tests, Fehler und Checkpoints lokal speichern. SQLite zuerst; Volltextsuche vor Vektorsuche.
6. **Projektorganisation.** Aktive und unterbrochene Vorhaben nach `Zwischenspeicher`, vollständig geprüfte Projekte nach `Projekte_Fertig`. Fortschritt mit Statusdateien und Checkpoints sichern.
7. **Gemeinsame Agentenarchitektur.** Hauptagent, Coding-, Recherche-, Aufgaben- und PC-Agent benutzen dieselbe Warteschlange und denselben Modellmanager. Keine unabhängigen Modellinstanzen.
8. **Dashboard.** Die mitgelieferte Datei `ORBIT_Originalvorlage.html` ist die verbindliche visuelle Ausgangsbasis. Das aktive Dashboard muss echte Backend-Funktionen anbinden; bloße Mockups dürfen nicht als fertig bezeichnet werden.
9. **Autonome Selbstentwicklung.** ORBIT darf innerhalb seiner ausdrücklich freigegebenen eigenen Anwendungsdateien selbstständig planen, kleine Änderungen erstellen, diese in Staging testen, sichern, übernehmen und bei Fehlern zurückrollen. Die Selbstentwicklungssteuerung und ihre Sicherheitsregeln bleiben geschützt.
10. **Testen statt behaupten.** Nur tatsächlich ausgeführte Prüfungen protokollieren. Ein grüner Syntaxcheck ist kein Beweis, dass eine Funktion fachlich vollständig ist.
11. **Sicherheit.** Kein freier Windows- oder Administratorzugriff, keine beliebigen Shell-Befehle, keine Bearbeitung fremder Dateien, keine Modelllöschung oder -verschiebung. Kritische Systemaktionen benötigen eine spätere, gesonderte Berechtigungsfunktion.
12. **Eigene Softwarebasis.** Eine eigenständige ORBIT-App ist das Ziel. Ein eigener Inferenz-Laufzeitkern ist ein späteres Forschungs-/Migrationsziel; App, Laufzeit und Modellgewichte sind getrennte Komponenten.

## Entwicklungsreihenfolge

- Phase A: verlässliche lokale Basis, Chat, Datenbank, Modellstatus und Dashboard-Anbindung.
- Phase B: Gedächtnis, Projekt-Checkpoints, Aufgabenverwaltung und strukturierte Agenten.
- Phase C: sichere Tool-Schnittstellen, Recherche und PC-Aktionen mit engen Berechtigungen.
- Phase D: autonomer Coding-Agent mit Staging, automatischen Tests, Backups, Rollback und nachvollziehbaren Freigaben.
- Phase E: Sprach-Ein-/Ausgabe und robuste Desktop-App.
- Phase F: eigenständige Laufzeit und schrittweise Ablösung der Ollama-Abhängigkeit, nur nach Migrationstests.

## Regeln für jeden Entwicklungszyklus

1. Bestehenden Code und offene Ziele prüfen.
2. Genau einen kleinen, überprüfbaren Entwicklungsschritt planen.
3. Ausschließlich erlaubte ORBIT-Anwendungsdateien in einer Staging-Kopie ändern.
4. Syntax- und Sicherheitstests ausführen.
5. Vor Übernahme eine Sicherungskopie erstellen.
6. Nur bei bestandenen Prüfungen atomar übernehmen.
7. Fehler, Änderungen, Testergebnisse und nächsten Schritt dauerhaft protokollieren.
8. Bei drei aufeinanderfolgenden abgelehnten Änderungen pausieren.
9. Bei einem Backend-Neustart den letzten protokollierten Stand wiederherstellen und denselben Lauf automatisch fortsetzen; bei explizitem Stopp pausieren.
10. Das Gesamtziel nicht als erreicht melden, nur weil ein einzelner Test bestanden wurde.

## Ehrliche Statusdefinition

- `accepted`: Änderung hat die eingebauten statischen Prüfungen bestanden und wurde gesichert übernommen.
- `rejected`: Änderung wurde verworfen; Produktionsdateien bleiben unverändert.
- `paused_cycle_limit`: sicher pausiert; mit „Weiterentwickeln“ fortsetzen.
- `model_reported_done`: das Modell meldet Fertigstellung. Das ist noch keine unabhängige fachliche Abnahme.
- `verified_complete`: darf erst später von einer unabhängigen Akzeptanztestsuite gesetzt werden, wenn sämtliche Anforderungen nachweislich geprüft sind.
