ORBIT 0.14.0 – Lokaler Assistent mit kontrollierter Selbstentwicklung
====================================================================

NEU IN 0.14.0
- Skills: ORBIT lernt neue Fähigkeiten im Format, das auch Claude und Codex nutzen. Einstellungen → „Skills und Add-ons“: Skills von diesem PC übernehmen, eine Datei (.zip) oder einen GitHub-Link installieren, oder selbst einen schreiben. Vor dem Installieren steht da, was der Skill darf.
- Im Chat wählt ORBIT selbst den passenden Skill und schreibt unter die Antwort, welchen es benutzt hat. „Nutze den Skill briefe: …“ oder „/briefe …“ wählt ihn direkt.
- Ein Skill erreicht nur die Websites aus seiner Liste. Skripte laufen nur, wenn du sie am PC jedes Mal bestätigst.
- „Teilen“ speichert einen Skill als .zip, die auch in Claude und Codex funktioniert.
- WebUntis: dein Stundenplan unter Termine, ausfallende Stunden durchgestrichen, Vertretungen und Raumwechsel markiert. Im Chat: „Was habe ich morgen?“. Ändert sich etwas für heute oder morgen, kommt ein Hinweis.

NEU IN 0.13.0
- Neuer Bereich „E-Mails“ (Alt + 6): Mails von iCloud und Gmail der letzten 30 Tage in einer Liste, mit Suche. Antworten und neue Mails schreiben geht dort, und vor dem Senden zeigt ORBIT die Mail noch einmal. Erst „Senden“ schickt sie ab.
- Im Chat: „Schreib eine Mail an Lisa: Ich komme später.“ oder „Antworte auf die Mail von Lisa: Passt.“ ORBIT zeigt den Entwurf mit „Senden“, „Ändern“ und „Abbrechen“, am PC, auf dem Handy und in Telegram.
- „Was gibt es Neues in meinen Mails?“ fasst die Mails der letzten 24 Stunden zusammen. Morgens kommt die Zusammenfassung von selbst, in Telegram nur, wenn du das einschaltest.
- Deine iCloud-Kalender und Google Kalender stehen unter Termine, jeder mit seiner Farbe. Neue Termine aus ORBIT kommen in iCloud, mit Erinnerung auf dem iPhone. Verschieben geht im Chat, Löschen fragt vorher.
- Einstellungen → „E-Mail und Kalender“: Konten mit App-Passwort, welche Kalender ORBIT zeigt, wohin neue Termine kommen, Google Kalender über seine iCal-Adresse.
- Was in einer Mail steht, ist für ORBIT nur Lesestoff: Es merkt sich davon nichts und tut deswegen nichts am PC.

NEU IN 0.12.0
- ORBIT schaut selbst im Internet nach, wenn eine Frage aktuelle Fakten braucht (Nachrichten, Ergebnisse, Preise, Öffnungszeiten). Es liest die besten Seiten und nennt sie unter der Antwort als Quellen. „Such im Internet nach …“ geht immer.
- Neuer Bereich „Browser“ (Alt + W): Adresse oder Suchwörter eingeben, Seiten als ruhigen Text lesen, Links folgen, „Fass diese Seite zusammen“. „Originalseite“ öffnet die echte Seite in einem eigenen ORBIT-Fenster.
- Wetter für deinen Standort: „Wie wird das Wetter morgen?“, „Regnet es heute?“ und eine Wetterkarte unter Nützliche Tools. Statt des Standorts geht auch eine Stadt.
- Einstellungen → Internet: Suche an oder aus, Wetter für den Standort oder eine Stadt, und eine Liste der letzten Suchen.
- Was auf einer Webseite steht, ist für ORBIT nur Lesestoff: Es merkt sich davon nichts und tut deswegen nichts am PC. Adressen im eigenen Netz (Router, andere Geräte, ORBIT selbst) öffnet es nicht.

NEU IN 0.11.0
- ORBIT steuert den PC, im Chat am PC, auf dem Handy und in Telegram: „Öffne Steam“, „Öffne YouTube“, „Lauter“, „Lautstärke auf 30“, „Nächstes Lied“, „Mach einen Screenshot“, „Such die Datei Referat“ (mit „Öffnen“ bei jedem Treffer).
- Was etwas kaputt machen kann, fragt ORBIT vorher, mit „Ja, ausführen“ und „Abbrechen“: Herunterfahren, Neustart, Ruhezustand, Abmelden, Programme schließen, Installieren mit winget und Dateien außerhalb von ORBITs Laufwerk löschen, verschieben oder umbenennen. Die Frage gilt 2 Minuten und nur dort, wo du gefragt hast.
- Herunterfahren und Neustart warten 30 Sekunden. Bis dahin hält „Herunterfahren abbrechen“ den PC an.
- Gelöschte Dateien landen im Papierkorb. Windows- und Programmordner fasst ORBIT nie an.
- Einstellungen → PC-Steuerung: an oder aus, vom Handy und aus Telegram erlauben, und eine Liste von allem, was ORBIT am PC getan hat.
- Screenshots liegen im Ordner Screenshots in deinem ORBIT-Ordner.

NEU IN 0.10.0
- ORBIT auf dem Handy, zu Hause und unterwegs: Über Tailscale öffnest du ORBIT auf dem iPhone oder einem Android-Handy. Einstellungen → Handy → „Handy verbinden“ zeigt einen QR-Code und einen Code zum Koppeln. Nur gekoppelte Geräte kommen hinein; unter Einstellungen → Handy lassen sie sich wieder entfernen.
- Auf dem Handy startet ORBIT mit Chat und Aufgaben, alles andere ist einen Tipp entfernt. PC, Handy und Telegram schreiben in denselben Chat.
- Als App auf dem Home-Bildschirm meldet sich das Handy bei Erinnerungen und bei Antworten auf Fragen, die du dort gestellt hast, solange ORBIT gerade nicht offen ist.
- Jede Erinnerung kommt auf jedem Weg einmal: als Windows-Nachricht, aufs Handy und nach Telegram. „Erledigt“ an einer Stelle hakt sie überall ab.
- Telegram, freiwillig und am Anfang aus: einen eigenen Bot bei @BotFather anlegen, den Schlüssel unter Einstellungen → Telegram einfügen. Danach schreibst du ORBIT auch über Telegram, und Erinnerungen kommen mit „Erledigt“ und „In 1 Stunde“. Nachrichten laufen dabei über die Server von Telegram. Den Schlüssel bewahrt Windows in der Anmeldeinformationsverwaltung auf.
- Ist der PC aus, sagt das Handy „PC nicht erreichbar“.

NEU IN 0.9.0
- Aufgaben, Projekte, Notizen und Termine. Sag es im Chat („Neue Aufgabe: Referat bis Freitag“, „Notiz für Projekt Mathe: …“, „Termin am 12.12. um 10 Uhr Zahnarzt“), ORBIT trägt es ein.
- „Erinner mich Freitag um 15 Uhr an das Referat“: ORBIT meldet sich mit einer Windows-Nachricht, auch wenn das Fenster zu ist. Mit „Erledigt“ und „In 1 Stunde“. Termine 15 Minuten vorher, Aufgaben ohne Uhrzeit um 8 Uhr. Was verpasst wurde, kommt gesammelt in einer Nachricht.
- Im Chat abhaken, verschieben, löschen und fragen: „Referat ist erledigt“, „Verschieb den Zahnarzt auf Montag“, „Was steht diese Woche an?“.
- Neue Bereiche „Aufgaben“ (Alt + 3) und „Notizen“ (Alt + 4). Termine (Alt + 2) liegen jetzt in der ORBIT-Datenbank und sind in der täglichen Sicherung. Alte Termine aus dem Kalender werden einmal übernommen.
- Einstellungen → Erinnerungen: an oder aus, Uhrzeit für Aufgaben, Vorlauf für Termine.

NEU IN 0.8.1
- Einstellungen → Updates → „Nach Updates suchen“ lässt sich ausschalten. Dann fragt ORBIT GitHub gar nicht mehr.

NEU IN 0.8.0
- Neues Aussehen für alle Bereiche, hell und dunkel. Unter Einstellungen → Aussehen wählst du Hell, Dunkel oder „Wie Windows“.
- Einstellungen gibt es jetzt einfach oder vollständig: „Einfach“ zeigt nur das Wichtigste, „Alle“ auch Zusatzmodell, Kontextfenster, GitHub und die Technik.
- Tastenkürzel: Alt + 1 bis 7 öffnet die Bereiche, Alt + 0 die Einstellungen. Die Zahlen stehen in der Leiste links.
- Neue Erinnerungen und übernommene Änderungen tragen einen Punkt, bis du sie gesehen hast.
- „Bereiche zurücksetzen“ stellt die Startseite wieder her. Auf dem Handy rastet jeder Bereich beim Scrollen ein.

NEU IN 0.7.0
- Gedächtnis: ORBIT merkt sich aus euren Gesprächen, was wichtig bleibt (Termine, Pläne, Vorlieben, Menschen), und nutzt es später von selbst.
- Neuer Bereich „Gedächtnis“: alles ansehen, suchen, ändern und löschen, Chats einzeln löschen, Lernen aus Gesprächen abschalten.
- Im Chat: „Merk dir, …“ speichert sofort. „Vergiss, …“ löscht es wieder, und ORBIT holt es auch aus alten Chats nicht mehr hervor.
- Suche nach Bedeutung: „Prüfung“ findet auch „Klausur“. Einmal im Bereich Gedächtnis einrichten (lädt etwa 1,2 GB). Ohne sie sucht ORBIT nach genauen Wörtern.
- Tägliche Sicherung aller Chats und Erinnerungen in einen Ordner auf einem anderen Laufwerk und auf Wunsch in einen Cloud-Ordner. ORBIT behält 14 Tage.

NEU IN 0.6.2 (Fehlerbehebung)
- Oben im Dashboard stand eine leere grüne Leiste. Sie erscheint jetzt nur noch, wenn es ein Update gibt.

NEU IN 0.6.1 (Fehlerbehebung)
- Einstellungen → Updates sagt jetzt richtig, wann kleine Fehlerbehebungen von selbst kommen: wenn der PC 15 Minuten ruht.

NEU IN 0.6.0
- ORBIT ist jetzt ein eigenes Windows-Programm: Setup-Datei, eigenes Fenster und ein Symbol neben der Uhr. Python wird mitgeliefert.
- ORBIT startet mit Windows im Hintergrund (abschaltbar im Menü des Symbols) und läuft weiter, wenn das Fenster geschlossen wird.
- Updates kommen in der App: Das Dashboard zeigt, was neu ist, ein Klick installiert. Kleine Fehlerbehebungen installiert ORBIT selbst, wenn der PC ruht (abschaltbar unter Einstellungen → Updates).
- Deinstallieren entfernt nur das Programm. Chats, Gedächtnis und Einstellungen bleiben.

NEU IN 0.5.0
- Werkstatt: ORBIT entwickelt sich in einer eigenen Git-Kopie (Ordner Werkstatt) weiter. Jede Änderung muss dort ORBITs Tests und eine Startprobe bestehen (ein zweites ORBIT startet mit der Änderung). Erst dann wird sie als Commit gespeichert und übernommen, sonst verworfen.
- Startet ORBIT nach einer eigenen Änderung nicht, stellt es beim dritten Startversuch die vorherige Fassung von selbst wieder her.
- Ruhezeit: ORBIT arbeitet von selbst, wenn der PC 15 Minuten nicht benutzt wird (einstellbar), und pausiert sofort, wenn du zurück bist, schreibst oder ein Spiel im Vollbild läuft.
- Zusammenfassung der letzten 24 Stunden im Bereich Selbstentwicklung.
- Mit GitHub-Ziel (Einstellungen) lädt ORBIT seine Commits in den Zweig orbit-selbst hoch. Einmalig GitHub_Anmelden.bat ausführen.
- Git wird gebraucht; Installer und Update installieren es bei Bedarf.

NEU IN 0.4.0
- Sicherer Modellwechsel: ORBIT entlädt sein eigenes Modell selbst, bevor es ein anderes lädt. Ein Modell, das ein anderes Programm geladen hat, wird nicht angefasst; ORBIT sagt dann genau, was zu tun ist.
- Zusatzmodell für schwere Aufgaben (Einstellungen): die Selbstentwicklung nutzt es, der Chat bleibt beim Standardmodell.
- ORBIT erkennt Prozessor, Arbeitsspeicher und Grafikkarte und wählt das Kontextfenster passend ("Automatisch"). Bestehende Installationen behalten ihren Wert, bis unter Einstellungen "Automatisch" gewählt wird.
- Hinweisleiste oben im Dashboard: Ollama aus, Modell fehlt, fremdes Modell geladen oder Modell nur teilweise im Grafikspeicher, jeweils mit Lösung.
- Behoben: Ein neues Standardmodell ließ sich nicht wählen, solange das alte noch geladen war.
- Einstellungen werden sicher gespeichert (erst vollständig schreiben, dann ersetzen).

NEU IN 0.3.1 (Fehlerbehebung)
- Selbstentwicklung unter Windows: Gueltige Aenderungen wurden abgelehnt, wenn der ORBIT-Ordner ueber einen Kurznamen oder eine Verknuepfung erreicht wurde. Behoben.
- Die Selbstentwicklung schliesst ihre Datenbankverbindungen wieder; vorher blieb die Datenbank unter Windows gesperrt.
- Dashboard auf dem Handy: Der Arbeitsbereich scrollt jetzt, vorher war alles unterhalb des ersten Bildschirms abgeschnitten.
- Das Update ersetzt jetzt auch das Dashboard (frontend/index.html). Die alte Datei liegt in Backups_und_Versionen\Anwendung.
- Umlaute in den Installationsfenstern werden richtig angezeigt.

NEU IN 0.3.0 (Fehlerbehebung)
- Ollama-Aufruf mit Streaming, festem Kontext (num_ctx 16384) und Laengenbegrenzung; Fehlermeldungen nennen jetzt den genauen Fehlertyp.
- "Stopp" bricht auch eine laufende Modellanfrage sofort ab.
- Ollama-/Modellfehler pausieren die Entwicklung sofort (Status paused_model_error) statt Zyklen als "abgelehnt" zu verbrauchen.
- Nach Beenden/Absturz setzt ORBIT die Entwicklung NICHT mehr von selbst fort. Nur nach einem von ORBIT selbst ausgeloesten, geprueften Backend-Neustart.
- Genau ein Testschritt: POST /api/dev/start mit {"steps": 1} (ueber http://127.0.0.1:8765/docs).
- Selbsttest: http://127.0.0.1:8765/api/ollama/test ; Protokoll: Protokolle\orbit.log
- Nur kurze, eindeutige Chat-Befehle starten die Selbstentwicklung (nicht jeder Satz mit "weiterentwickeln").
- Der Chat meldet "Modell belegt", solange die Selbstentwicklung das Modell benutzt.

INSTALLATION
1. ZIP vollständig entpacken.
2. INSTALL-ORBIT.bat doppelklicken.
3. Installationspfad auf der ORBIT-SSD auswählen (Standard ist D:\ORBIT, falls D: vorhanden ist).
4. Python 3.10+ wird erkannt; fehlt es, versucht der Installer Python 3.12 per WinGet zu installieren. Der Installer erstellt eine eigene virtuelle Umgebung. WinGet und eine Internetverbindung sind nötig, wenn Abhängigkeiten fehlen.
5. Der Installer versucht, Python 3.12 und Ollama bei Bedarf mit WinGet zu installieren. Wenn Ollama erreichbar ist, das tatsächlich installierte Standardmodell auswählen. Ein Modell muss bereits in Ollama vorhanden sein; Modellgewichte werden nicht automatisch heruntergeladen.
6. Nach erfolgreicher Prüfung Start_ORBIT.bat starten.
7. Browser: http://127.0.0.1:8765

DER ERSTE BEFEHL
Im ORBIT-Chat genau schreiben:
    Entwickle dich selbst.

ORBIT startet dann den lokalen Selbstentwicklungs-Controller. Der Controller verwendet dasselbe konfigurierte Modell wie der Chat. Alle Inferenzanfragen teilen sich einen zentralen Lock; ORBIT lässt maximal ein Modell gleichzeitig zu.

WAS DIESE VERSION TATSÄCHLICH ENTHÄLT
- Lokales FastAPI-Backend, nur an 127.0.0.1 gebunden
- Integriertes Dashboard auf Basis deiner mitgelieferten HTML-Designvorlage
- Echter Chat mit lokaler Ollama-Anbindung
- SQLite-Chatdatenbank und einfache Volltextsuche
- Erkennung installierter / geladener Ollama-Modelle
- Ein-Modell- und Ein-Inferenzauftrag-Regel innerhalb von ORBIT
- Projektordner und Checkpoint-Grundstruktur
- Kontinuierlicher Selbstentwicklungs-Loop: 30 Zyklen sind nur ein Checkpoint; ORBIT setzt automatisch im selben Lauf fort
- Separates Staging pro Zyklus, Pfad-Allowlist, Patch-Prüfung, Python-Syntaxprüfung und Schutzprüfung
- Backup vor jeder Übernahme; abgelehnte Änderungen werden nicht übernommen
- Automatischer Backend-Neustart und Fortsetzung nach übernommenen Python-Codeänderungen (nicht nach manuellem Beenden)
- Entwicklungsprotokoll und Stop-Funktion

WICHTIGE GRENZEN
- Das ist ein funktionsfähiger Startkern, aber noch nicht die vollständig fertige ORBIT-Vision.
- Die Selbstentwicklung kann Code verbessern, sie kann aber nicht garantieren, dass ein lokales Modell jede komplexe Funktion korrekt entwickelt. Ein Syntax-/Sicherheitscheck beweist keine fachliche Vollständigkeit.
- Nach jeweils 30 Zyklen wird ein Checkpoint geschrieben und derselbe Lauf automatisch fortgesetzt. Nach drei aufeinanderfolgenden abgelehnten Änderungen pausiert ORBIT als Schutzmaßnahme; dann ist ein neuer Startbefehl nötig.
- Die Selbstentwicklung darf Anwendung/frontend, Anwendung/docs und Backend-Erweiterungen unter Anwendung/backend/extensions ändern. Der zentrale Modellmanager (main.py), der Selbstentwicklungs-Controller, Installer, Konfiguration und Modellgewichte sind gesperrt.
- Die Staging-Prüfung führt generierten Code nicht aus. Übernommene Backend-Erweiterungen werden beim Neustart im ORBIT-Prozess geladen. Die AST-Allowlist sperrt Datei-/Systemzugriffe und nicht freigegebene Imports, ist aber keine vollständige Betriebssystem-Sandbox. Fachliche Integrationstests müssen in späteren Ausbaustufen erweitert werden.
- Die Ein-Modell-Regel gilt für alle ORBIT-Aufträge. Fremde Programme, die Ollama direkt benutzen, liegen außerhalb der ORBIT-Sperre. ORBIT bricht ab, wenn es ein fremdes oder mehrere geladene Modelle erkennt.
- Ein automatischer Wechsel zu einem stärkeren Zusatzmodell ist noch nicht freigegeben. Bis dafür ein geprüfter Unload-/Load-Prozess existiert, bleibt das ausgewählte Standardmodell aktiv.
- Kalender, Mail, Wetter, Karten und PC-Steuerung aus dem Design sind noch nicht vollständig mit echten Diensten verbunden; einige Kacheln sind weiterhin Platzhalter.
- Sprachsteuerung, vollständiger PC-Agent, mehrere spezialisierte Agenten und eine eigene Inferenz-Laufzeit sind spätere Entwicklungsziele.
- Ollama und Modellgewichte bleiben zunächst externe lokale Laufzeit/Modelldateien. ORBIT löscht, verschiebt oder lädt keine Modelle automatisch herunter.

ORDNER
Anwendung\backend\main.py                 Backend und zentrale Modell-Sperre
Anwendung\backend\self_development.py     Geschützter Selbstentwicklungs-Controller
Anwendung\frontend\index.html             Aktives Dashboard
Anwendung\frontend\ORBIT_Originalvorlage.html  Unveränderte Designvorlage
Anwendung\config\settings.json            Installationskonfiguration
Chats_und_Gedaechtnis\Datenbank\orbit.db  Lokale Datenbank
Zwischenspeicher\Selbstentwicklung         Staging und Zwischenstände
Backups_und_Versionen\Selbstentwicklung   Sicherungskopien vor Übernahme
Projekte_Fertig                            Nur vollständig geprüfte Projekte

STEUERUNG
Start:      Start_ORBIT.bat
Stop:       Stop_ORBIT.bat
Diagnose:   Diagnose_ORBIT.bat
Weiter:     Im Chat „Weiterentwickeln“ schreiben
Stoppen:    Im Dashboard „Stoppen“ drücken
Rollback:   Rollback_ORBIT_LastChange.bat (setzt den letzten übernommenen Zyklus zurück)

KONFIGURATION
Ollama-URL: http://127.0.0.1:11434
ORBIT-URL:  http://127.0.0.1:8765
Konfiguration: Anwendung\config\settings.json


WICHTIG ZUR SELBSTENTWICKLUNG
Die autonome Schleife ist vorbereitet und startet mit dem Befehl „Entwickle dich selbst“. Nach einem manuellen Beenden oder Absturz muss sie mit „Entwickle dich selbst“ bzw. /api/dev/start neu gestartet werden. Die eingebauten Prüfungen sind derzeit vor allem statische Code-/Syntax- und Pfadprüfungen. Sie sind kein vollwertiger Windows-Sandbox-Schutz und kein Ersatz für fachliche Integrationstests. Deshalb dürfen keine fremden Dateien oder Systembereiche geändert werden; die Steuerungsdatei der Selbstentwicklung ist gesperrt. Verwende ORBIT zunächst nur in einem eigenen Benutzerkonto bzw. mit einer separaten Sicherung.
