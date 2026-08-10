# BAYROL PoolManager for Home Assistant

Native, local Home Assistant custom integration for the BAYROL PoolManager PM5.
It communicates directly with the controller over Modbus TCP and its local
HTTP/WUI interfaces; BAYROL cloud access is not required.

> [!WARNING]
> This is an independent community project and is not affiliated with or
> supported by BAYROL. Version 0.6.3 is an early release. Read-only operation
> is the safe default. Pump and backwash controls must be enabled explicitly
> and can operate real equipment.

## Features

- pH, free chlorine, Redox (optional), water temperature and setpoints
- filter-pump, flow, operating-mode and backwash status
- alarm state, chemical canister levels and buffer-battery voltage
- filter schedule and Home Assistant recorder/history support
- optional guarded filter-pump mode selection
- optional button to start the backwash program already configured on the PM5
- diagnostics with credentials redacted

The integration never writes chemical setpoints, dosing, calibration,
backwash duration or backwash configuration. A backwash start sends exactly
one command without retry; execution and completion remain under control of
the PoolManager.

## Requirements

- Home Assistant 2025.1.0 or newer
- a compatible BAYROL PoolManager PM5 reachable from Home Assistant
- TCP port 502 for Modbus and TCP port 80 for the local web interface
- local WUI credentials

## Installation über HACS

Die Integration kann bereits vor einer Aufnahme in den Standardkatalog als
benutzerdefiniertes HACS-Repository installiert werden:

1. In Home Assistant **HACS → Integrationen** öffnen.
2. Das Menü oben rechts öffnen und **Benutzerdefinierte Repositories** wählen.
3. Als Repository
   `https://github.com/hornpa/ha-bayrol-poolmanager` eintragen.
4. Als Kategorie **Integration** auswählen und das Repository hinzufügen.
5. **BAYROL PoolManager** öffnen, die gewünschte Version herunterladen und
   Home Assistant anschließend neu starten.
6. Unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** nach
   **BAYROL PoolManager** suchen.

Nach einem Update über HACS ist ebenfalls ein Neustart von Home Assistant
erforderlich. Schreibfunktionen bleiben auch nach der Installation
standardmäßig deaktiviert.

## Manuelle Installation

1. Den Ordner `custom_components/bayrol_poolmanager` aus dem gewünschten
   GitHub-Release herunterladen.
2. Den Ordner nach
   `/config/custom_components/bayrol_poolmanager` in Home Assistant kopieren.
3. Home Assistant neu starten.
4. Unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** nach
   **BAYROL PoolManager** suchen.

Die Verzeichnisstruktur muss danach beispielsweise so aussehen:

```text
/config/custom_components/bayrol_poolmanager/
├── __init__.py
├── manifest.json
├── config_flow.py
└── ...
```

## Veröffentlichung und HACS-Katalog

GitHub-Releases verwenden Tags im Format `v0.6.3`; die Versionsnummer in
`custom_components/bayrol_poolmanager/manifest.json` muss dazu passen.

Für die spätere Aufnahme in den standardmäßig durchsuchbaren HACS-Katalog
sind insbesondere erforderlich:

- öffentliches GitHub-Repository mit Beschreibung, aktivierten Issues und
  passenden Topics,
- erfolgreich laufende HACS- und Hassfest-GitHub-Actions ohne ignorierte
  Fehler,
- mindestens ein vollständiger GitHub-Release (ein Tag allein genügt nicht),
- Eintrag und Bildmaterial im Repository `home-assistant/brands`,
- anschließend ein Pull Request des Repository-Eigentümers an `hacs/default`.

Bis dieser Pull Request geprüft und aufgenommen wurde, funktioniert die oben
beschriebene Installation als benutzerdefiniertes HACS-Repository vollständig.

Eine Aufnahme direkt in Home Assistant Core ist davon getrennt. Sie erfordert
eine Anpassung an die Core-Architektur, vollständige Home-Assistant-Tests und
Dokumentation sowie mindestens die Bronze-Stufe der Integration Quality Scale.
Für die erste öffentliche Erprobung ist daher HACS der vorgesehene Weg.

## Configuration

Enter the local hostname or IP address, Modbus port, unit ID and local WUI
credentials. The default unit ID is `1` and the default polling interval is
75 seconds.

Pump control and the one-shot backwash start are separate options and are
disabled by default. Enable them only after verifying normal read-only
operation and the controller's local safety configuration. Keep physical
supervision during initial write tests.

The backwash button is available only when the integration observes automatic
backwash mode, normal pump operation, flow, no critical alarm and no active
backwash cycle. Home Assistant confirms that the controller accepted the
start; it does not replace the controller's own interlocks.

## Historical data

Home Assistant records the exposed sensor and binary-sensor states through its
standard Recorder integration. This provides history for pH, chlorine,
temperature, pump operation, flow, alarms and backwash activity. Retention and
long-term statistics depend on the Home Assistant Recorder configuration.

## Support and development

Please report problems through
[GitHub Issues](https://github.com/hornpa/ha-bayrol-poolmanager/issues).
When attaching diagnostics, review them before publishing even though the
integration redacts configured credentials.

Local checks:

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q custom_components tests
./build_release.sh
```

## License

MIT License. See [LICENSE](LICENSE).
