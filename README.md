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

## Installation with HACS

Until the repository is included in the default HACS catalogue:

1. In HACS, open **Integrations**.
2. Open the menu and choose **Custom repositories**.
3. Add `https://github.com/hornpa/ha-bayrol-poolmanager` as category
   **Integration**.
4. Install **BAYROL PoolManager** and restart Home Assistant.
5. Open **Settings → Devices & services → Add integration** and search for
   **BAYROL PoolManager**.

For manual installation, copy
`custom_components/bayrol_poolmanager` into Home Assistant's
`custom_components` directory and restart Home Assistant.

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
