# Änderungsprotokoll

Alle wichtigen Änderungen dieses Projekts werden in dieser Datei dokumentiert.

## 0.8.2 – 2026-12-08

### Neu

- Adresse und lokale Zugangsdaten lassen sich über „Neu konfigurieren"
  ändern. Entitäten und ihr Verlauf bleiben dabei erhalten.

### Behoben

- Fällt nur Modbus aus, bleiben Alarme, Kanister, Pumpenstatus und
  Zeitschaltuhr aktuell. Die Messwerte werden kurz überbrückt und danach
  „unbekannt".
- Wassertemperatur und Redox werden als vorzeichenbehaftete Werte gelesen.

## 0.8.1 – 2026-12-08

Ergebnis einer Qualitätsprüfung der Schreibpfade, der Sitzungsverwaltung und
der Home-Assistant-Schicht.

### Behoben

- Eine still abgelaufene Sitzung der Weboberfläche wird erkannt: Mit jedem
  Abruf wird die Geräteuhr gelesen; bleibt sie nach einer Minute aus, wird
  die Sitzung erneuert, statt alte Werte weiterzuzeigen.
- Fallen Alarm- oder Weboberflächen-Abruf dreimal in Folge aus, werden
  Durchfluss, Einzelalarme, Pumpenstatus und Zeitschaltuhr „unbekannt" statt
  auf dem letzten Stand stehen zu bleiben.
- pH-Wert und pH-Sollwert nutzen die einheitenlose pH-Geräteklasse; Kanister
  und Sollwerte sind für die Langzeitstatistik gekennzeichnet; die
  Pumpenlaufzeit zählt den täglichen Neubeginn korrekt.
- Pumpenlaufzeit und Rückspüldauer rechnen lange Lücken ohne Beobachtung
  (Neustart, Ausfall) nicht mehr als Laufzeit an.
- Rückspülstart: Eine Pumpe, die schon vorher mit erhöhter Leistung lief,
  gilt nicht mehr als Bestätigung des Starts.
- Bricht das Umprogrammieren eines aktiven Zeitintervalls ab, sagt die
  Fehlermeldung, dass das Intervall ausgeschaltet zurückbleibt. Fehlertexte
  der Aktionen nennen die Ursache.
- Zeitschaltuhr-Aktionen verlängern nur noch die Wartezeit der Weboberfläche,
  nicht die von Modbus- und Alarmabruf; ein Abruf wartet nicht mehr hinter
  einer laufenden Aktion.
- Wird nur der Freigabecode geändert, lädt die Integration neu.
- Unbehandelte Fehler in den Rückspül-Aktionen abgefangen.

### Geändert

- Aktive Zeitintervalle müssen innerhalb eines Tages liegen (Ende nach
  Beginn); „Pumpe aus" mit gesetzten Wochentagen wird abgelehnt.
- Die Diagnose enthält die Geräteadresse nicht mehr.
- Beschreibungstexte der Einrichtung und der Optionen aktualisiert, Grenzen
  in der Beschreibung dokumentiert.

## 0.8.0 – 2026-12-08

### Neu

- Zeitschaltuhr der automatischen Rückspülung lesen
  (`bayrol_poolmanager.get_backwash_schedule`) und programmieren
  (`bayrol_poolmanager.set_backwash_schedule`): Zyklus (jede Woche, alle
  2 Wochen, alle 3 Wochen), Wochentage und Startzeit. Gleiche Freigabe und
  gleiche Absicherung wie bei der Filterpumpen-Zeitschaltuhr.

## 0.7.2 – 2026-12-08

### Behoben

- Die Integration meldete sich bei jedem Abruf neu an der lokalen
  Weboberfläche an, weil sie unveränderte (und deshalb nicht erneut
  gemeldete) Werte für eine abgelaufene Sitzung hielt. Das belastete den
  eingebauten Webserver und verdrängte andere Sitzungen, auch die des
  Browsers. Eine Sitzung wird jetzt wiederverwendet und nach 15 Minuten
  erneuert.

## 0.7.1 – 2026-12-08

### Behoben

- Die Aktion `set_filter_schedule` scheiterte häufig mit „nicht bestätigt":
  Der PoolManager meldet einen Wert je Seite nur einmal und danach nur bei
  Änderung. Die Intervallfelder werden jetzt nach erneutem Laden der
  Pumpenseite gelesen, ohne neue Anmeldung.
- Der Sitzungsaufbau vor dem Schreiben verträgt Aussetzer des eingebauten
  Webservers (mehrere Anläufe, solange noch nichts geschrieben wurde).

## 0.7.0 – 2026-12-08

### Neu

- optional aktivierbares Programmieren der sechs Zeitintervalle der
  Filterpumpen-Zeitschaltuhr über die Aktion
  `bayrol_poolmanager.set_filter_schedule` (Wochentage, Ein- und
  Ausschaltzeit, Betriebsart)
- eigene Sicherheitsfreigabe für die Zeitschaltuhr; jedes Feld wird einmal
  geschrieben und durch Rücklesen bestätigt

## 0.6.3 – 2026-08-10

Erste öffentliche Version.

### Enthalten

- lokale Mess-, Soll-, Alarm- und Betriebsdaten des PoolManager PM5
- strukturierte Anzeige des Filterpumpen-Zeitprogramms
- historische Pumpenlaufzeit und Rückspüldaten über Home Assistant Recorder
- optional aktivierbare Filterpumpensteuerung mit Zustandsbestätigung
- optional aktivierbarer, einmaliger Start des konfigurierten
  Rückspülprogramms
- getrennte Sicherheitsfreigaben für beide Steuerfunktionen
- Diagnoseausgabe ohne Zugangsdaten
