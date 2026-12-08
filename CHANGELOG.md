# Änderungsprotokoll

Alle wichtigen Änderungen dieses Projekts werden in dieser Datei dokumentiert.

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
