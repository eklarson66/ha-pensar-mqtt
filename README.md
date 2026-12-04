# Pensar Model 300 MQTT Bridge

Home Assistant app that polls a Pensar Model 300 energy monitor over TCP and publishes measurements to MQTT using Home Assistant MQTT Discovery.

## Install

1. Ensure an MQTT broker is running and the Home Assistant MQTT integration is configured.
2. In Home Assistant, open **Settings → Apps → Install app → Repositories** (menu wording may vary).
3. Add this repository: https://github.com/eklarson66/ha-pensar-mqtt
4. Install **Pensar Model 300 MQTT Bridge**.
5. Configure the Pensar host, MQTT host, and broker credentials.
6. Start the app and review its logs. MQTT Discovery should create the entities automatically.

## Features

- Reads the Model 300 TCP interface (default port 1998).
- Publishes solar, signed grid power, estimated home consumption, import/export, demand, L1/L2 readings, PF, frequency, temperature, auxiliary circuit values, and relay states where present.
- Pairs solar and grid readings before calculating estimated home consumption.
- Optional synchronization and L1/L2/grid diagnostic logging.
- AMD64 and ARM64 container images.

## Configuration

| Option | Description | Default |
|---|---|---|
| pensar_host | Pensar Model 300 IP/hostname | required |
| pensar_port | Pensar TCP port | 1998 |
| mqtt_host | MQTT broker IP/hostname | required |
| mqtt_port | MQTT port | 1883 |
| mqtt_username / mqtt_password | Optional broker credentials | empty |
| mqtt_prefix | MQTT state topic prefix | pensar/model300 |
| device_id | Unique ID per monitor | pensar_model300_default |
| device_name | Home Assistant device name | Pensar Model 300 |
| poll_interval | Poll interval in seconds | 1 |
| pair_window_seconds | Maximum solar/grid update time difference | 2.0 |
| burst_idle_seconds | Quiet time before deriving home usage | 0.4 |
| home_smooth_seconds | Time-weighted smoothing window | 15 |
| sync_diagnostics | Log accepted/skipped pairs | true |
| sync_skip_log_interval | Repeated missing-reading log interval | 30 |
| log_level | DEBUG, INFO, WARNING, ERROR | INFO |

For multiple monitors, set a unique `device_id` and preferably a unique `mqtt_prefix` for each.

## Sensor semantics

- Grid power is signed: positive indicates import and negative indicates export in the bridge's current convention.
- Estimated home consumption is `max(0, solar_power + grid_power)` after the solar and grid readings pass the pairing-window check.
- L1/L2 values are published as reported magnitudes; the bridge does not infer individual leg direction.
- Aggregate power factor outside -1 to 1 is rejected.
- Solar readings from 0 to 0.12 kW are filtered to zero to suppress the observed nighttime offset.

These are monitor readings and bridge calculations, not utility-grade billing data.

## Troubleshooting

- No Pensar connection: verify the monitor address, TCP port, and LAN reachability from the Home Assistant host.
- No MQTT connection: verify broker address, port, credentials, and ACL permissions.
- Missing entities: verify MQTT integration connectivity and that MQTT Discovery is enabled.
- SYNC SKIP messages: solar and grid packets may arrive separately; the bridge skips a pair if one is missing or outside the configured time window.

Remove credentials, public IPs, serial numbers, and other private details from logs before opening an issue.

## Safety

Do not use this software as the sole source for electrical protection, safety-critical control, or utility billing. Independently verify readings before using them in high-power automations.

## License

MIT. See [LICENSE](LICENSE).
