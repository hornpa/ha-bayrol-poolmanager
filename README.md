# BAYROL PoolManager für Home Assistant

Lokale Home-Assistant-Integration für den BAYROL PoolManager PM5. Die
Kommunikation erfolgt direkt über Modbus TCP und die lokale Weboberfläche des
PoolManagers. Ein Zugang zur BAYROL-Cloud ist nicht erforderlich.

> [!WARNING]
> Dies ist ein unabhängiges Gemeinschaftsprojekt und steht in keiner Verbindung
> zu BAYROL. Es wird nicht von BAYROL unterstützt. Die Steuerfunktionen können
> reale Pooltechnik schalten und sind deshalb standardmäßig deaktiviert.

## So kann es aussehen

Die Bilder zeigen ein Beispiel-Dashboard aus dem laufenden Betrieb. Alle Werte
kommen aus den Entitäten und Aktionen dieser Integration; Karten, Formulare
und der Frostwächter sind mit Home-Assistant-Bordmitteln (Vorlagen, Helfer,
Skripte) darum herum gebaut und gehören nicht zum Lieferumfang.

**Auf einen Blick: Zustand, Filterpumpe und Zeitschaltuhr**

![Übersicht mit Alarmstatus, Filterpumpe, Zeitschaltuhr und Frostwächter](docs/images/uebersicht.png)

Pumpenbetrieb, Durchfluss und die aktiven Zeitintervalle liest die Integration
lokal aus dem PoolManager. Mit dem Durchfluss-Sensor lässt sich zum Beispiel
ein Frostwächter bauen, der warnt, wenn es friert und die Pumpe steht.

**Zeitschaltuhren ändern, ohne zum Gerät zu gehen**

![Formulare für die Zeitintervalle der Filterpumpe und die Rückspülung](docs/images/zeitschaltuhr-rueckspuelung.png)

Die Aktionen `set_filter_schedule`, `get_backwash_schedule` und
`set_backwash_schedule` setzen die Zeitintervalle der Filterpumpe und den
Rhythmus der automatischen Rückspülung. Jeder Wert wird einmal geschrieben und
am Gerät zurückgelesen. So lässt sich die Rückspülung etwa im Winter
automatisch auf alle zwei Wochen stellen.

**Wasserwerte und Chemievorrat**

![pH, Chlor, Wassertemperatur und Kanisterstände](docs/images/wasser-vorrat.png)

**Meldungen mit konkreter Ursache**

![Alarmübersicht mit Einzelmeldungen](docs/images/meldungen.png)

Der Alarmstatus liefert die aktiven Alarmnummern als Attribut. Daraus lassen
sich Einzelmeldungen und Benachrichtigungen mit Klartext bauen.

## Funktionen

- pH-Wert, freies Chlor, optional Redox und Wassertemperatur
- Sollwerte für pH, freies Chlor und optional Redox
- Filterpumpen-, Durchfluss-, Betriebs- und Rückspülstatus
- Alarmstatus, Chemikalienvorräte und Spannung der Pufferbatterie
- Filterpumpen-Zeitprogramm
- Verlauf über die Standard-Historie von Home Assistant
- optional abgesicherte Auswahl des Filterpumpenmodus
- optionales Programmieren der sechs Zeitintervalle der
  Filterpumpen-Zeitschaltuhr
- optionales Lesen und Programmieren der Zeitschaltuhr der automatischen
  Rückspülung (Zyklus, Wochentage, Startzeit)
- optionaler Start des bereits im PoolManager konfigurierten
  Rückspülprogramms
- Diagnoseinformationen ohne gespeicherte Zugangsdaten

Die Integration verändert keine Chemie-Sollwerte, Dosierparameter,
Kalibrierwerte, Rückspüldauer oder das Rückspülprogramm.

## Grenzen

- Die Bediensprache des PoolManagers muss **Deutsch** sein. Pumpenbetrieb und
  Zeitintervalle werden aus den Texten der Weboberfläche gelesen; bei anderer
  Sprache bleiben diese Werte „unbekannt".
- Aktive Zeitintervalle müssen innerhalb eines Tages liegen (Ende nach
  Beginn). Intervalle über Mitternacht setzt die Integration nicht.
- Der eingebaute Webserver ist langsam. Eine Aktion kann beim ersten Aufruf
  bis zu einer Minute dauern; währenddessen behalten Pumpen- und
  Zeitschaltuhr-Anzeige ihren letzten Stand.
- Fallen Alarm- oder Weboberflächen-Abruf dreimal in Folge aus, zeigen die
  davon abhängigen Entitäten „unbekannt" statt des letzten Standes.

## Voraussetzungen

- Home Assistant 2026.7.3 oder neuer
- kompatibler BAYROL PoolManager PM5 im lokalen Netzwerk
- TCP-Port 502 für Modbus TCP
- TCP-Port 80 für die lokale Weboberfläche
- lokale Zugangsdaten der PoolManager-Weboberfläche

## Installation über HACS

1. In Home Assistant **HACS → Integrationen** öffnen.
2. Das Menü oben rechts öffnen und **Benutzerdefinierte Repositories** wählen.
3. Als Repository
   `https://github.com/hornpa/ha-bayrol-poolmanager` eintragen.
4. Als Kategorie **Integration** auswählen und das Repository hinzufügen.
5. **BAYROL PoolManager** öffnen und herunterladen.
6. Home Assistant neu starten.
7. Unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** nach
   **BAYROL PoolManager** suchen.

Nach einer Aktualisierung über HACS ist ebenfalls ein Neustart von Home
Assistant erforderlich.

## Manuelle Installation

1. Im gewünschten GitHub-Release das Archiv
   `bayrol_poolmanager-VERSION.tar.gz` herunterladen.
2. Das Archiv im Verzeichnis `/config/custom_components` entpacken. Dadurch
   entsteht der Ordner `/config/custom_components/bayrol_poolmanager`.
3. Home Assistant neu starten.
4. Unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** nach
   **BAYROL PoolManager** suchen.

Die Verzeichnisstruktur muss anschließend so aussehen:

```text
/config/custom_components/bayrol_poolmanager/
├── __init__.py
├── manifest.json
├── config_flow.py
└── ...
```

## Einrichtung

Für die Einrichtung werden folgende Angaben benötigt:

- Hostname oder IP-Adresse des PoolManagers
- Modbus-Port, standardmäßig `502`
- Modbus-Geräteadresse, standardmäßig `1`
- Benutzername und Passwort der lokalen Weboberfläche

Die Integration prüft beim Einrichten sowohl die Modbus-Verbindung als auch
den Zugriff auf die lokale Weboberfläche. Das normale Abfrageintervall beträgt
75 Sekunden und kann in den Integrationsoptionen angepasst werden.

Adresse oder Zugangsdaten lassen sich später über **Neu konfigurieren** am
Integrationseintrag ändern; Entitäten und Verlauf bleiben erhalten.

Die Redox-Sensoren können deaktiviert werden, wenn keine Redox-Sonde
angeschlossen ist.

## Pumpensteuerung

Die Filterpumpensteuerung ist standardmäßig deaktiviert. Nach ihrer bewussten
Aktivierung stellt Home Assistant eine Auswahl für die vom PoolManager
unterstützten Pumpenmodi bereit. Jeder Schreibvorgang wird genau einmal
gesendet und anschließend durch erneutes Lesen des Gerätezustands geprüft.

Vor der ersten Verwendung müssen die örtliche Hydraulik, die
PoolManager-Konfiguration und sämtliche Sicherheitseinrichtungen geprüft
werden. Der erste Schaltvorgang sollte direkt an der Anlage beaufsichtigt
werden.

## Zeitschaltuhr der Filterpumpe

Das Programmieren der Zeitschaltuhr ist standardmäßig deaktiviert und wird in
den Integrationsoptionen getrennt von der Pumpensteuerung freigegeben. Es
nutzt denselben Freigabecode der Pumpenseite.

Danach steht die Aktion `bayrol_poolmanager.set_filter_schedule` bereit. Sie
setzt genau eines der sechs Zeitintervalle:

```yaml
action: bayrol_poolmanager.set_filter_schedule
data:
  interval: 2
  weekdays: [mon, tue, wed, thu, fri, sat, sun]
  start: "10:00:00"
  end: "14:00:00"
  operation: normal
```

- `operation` kennt `off`, `normal`, `eco` und `high`.
- Eine leere Liste bei `weekdays` schaltet das Intervall aus.
- Es werden nur Felder geschrieben, die vom Gerätestand abweichen. Jedes Feld
  wird genau einmal gesendet und danach am PoolManager zurückgelesen. Stimmt
  ein Wert nicht, bricht die Aktion ohne Wiederholung mit einem Fehler ab.
- Ein Intervall wird nur im ausgeschalteten Zustand umprogrammiert: Ändern
  sich Zeiten oder Betriebsart, werden zuerst die Wochentage gelöscht und
  zuletzt die gewünschten Tage gesetzt. Ein halb geschriebenes Intervall ist
  dadurch nie aktiv; ein gerade laufendes Intervall ist währenddessen kurz
  aus.

Die Zeitschaltuhr wirkt nur, wenn die Betriebsart der Filterpumpe am
PoolManager auf Zeitschaltuhr steht. Ob sich Intervalle überschneiden oder
Lücken lassen, prüft die Integration nicht.

## Zeitschaltuhr der Rückspülung

Dieselbe Freigabe wie bei der Filterpumpen-Zeitschaltuhr schaltet zwei weitere
Aktionen frei:

- `bayrol_poolmanager.get_backwash_schedule` liest Zyklus, Wochentage und
  Startzeit der automatischen Rückspülung sowie das Datum der letzten und der
  nächsten Rückspülung. Sie ändert nichts und liefert ihr Ergebnis nur als
  Antwort (`response_variable` in Skripten und Automationen).
- `bayrol_poolmanager.set_backwash_schedule` setzt diese drei Werte:

```yaml
action: bayrol_poolmanager.set_backwash_schedule
data:
  cycle: every_2_weeks
  weekdays: [thu]
  start: "15:00:00"
```

`cycle` kennt `weekly`, `every_2_weeks` und `every_3_weeks`. Es werden nur
abweichende Felder geschrieben, jedes genau einmal und mit Rücklesen. Dauer,
Betriebsart und das Rückspülprogramm selbst bleiben unberührt.

## Rückspülung

Der Start einer Rückspülung muss unabhängig von der Pumpensteuerung in den
Integrationsoptionen aktiviert werden. Die Schaltfläche startet ausschließlich
das bereits vollständig im PoolManager konfigurierte Rückspülprogramm.

Sie ist nur verfügbar, wenn die Integration folgende Zustände erkennt:

- Rückspülmodus steht auf Automatik,
- Filterpumpe läuft im normalen Betrieb,
- Durchfluss ist vorhanden,
- kein kritischer Alarm ist aktiv,
- es läuft noch keine Rückspülung.

Der Startbefehl wird genau einmal und ohne Wiederholung gesendet. Ausführung,
Dauer und Ende der Rückspülung werden weiterhin ausschließlich vom
PoolManager gesteuert. Home Assistant ersetzt keine geräteseitige
Sicherheitsfunktion.

## Historische Daten

Home Assistant zeichnet die bereitgestellten Sensoren und Binärsensoren über
die Standardkomponente Recorder auf. Damit stehen unter anderem Verläufe für
pH, freies Chlor, Temperatur, Pumpenbetrieb, Durchfluss, Alarme und
Rückspülungen zur Verfügung.

Aufbewahrungsdauer und Langzeitstatistiken richten sich nach der jeweiligen
Recorder-Konfiguration von Home Assistant.

## Fehler melden

Fehler und nachvollziehbare Verbesserungsvorschläge können über
[GitHub Issues](https://github.com/hornpa/ha-bayrol-poolmanager/issues)
gemeldet werden. Hilfreich sind dabei:

- Version der Integration und von Home Assistant,
- verwendetes PoolManager-Modell und dessen Softwarestand,
- genaue Fehlerbeschreibung und Zeitpunkt,
- relevante Home-Assistant-Protokolle,
- Diagnoseinformationen der Integration.

Diagnosen und Protokolle sollten vor dem Veröffentlichen trotzdem auf
personenbezogene oder vertrauliche Angaben geprüft werden.

Sicherheitsprobleme bitte entsprechend der
[Sicherheitsrichtlinie](SECURITY.md) vertraulich melden.

## Lizenz

Veröffentlicht unter der MIT-Lizenz. Siehe [LICENSE](LICENSE).
