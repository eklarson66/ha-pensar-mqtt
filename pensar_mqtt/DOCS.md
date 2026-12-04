# Home Assistant app documentation

## Network requirements

The app uses host networking. It needs TCP connectivity to the Pensar Model 300 (default port 1998) and to the MQTT broker (usually port 1883). It does not install or configure an MQTT broker.

## First start

Set `pensar_host` and `mqtt_host` in the app configuration. Add broker credentials if needed. Start the app and review logs for `Connected to Pensar` and `MQTT connected`.

## Multiple devices

Use a distinct `device_id` for each monitor and preferably a distinct `mqtt_prefix`. These values keep MQTT client IDs, discovery IDs, and state topics separate.

## Data interpretation

Grid power uses the bridge's signed convention (positive import, negative export). Estimated home consumption is derived from paired solar and grid readings. L1/L2 readings are magnitudes, not signed leg flows.

## Reporting issues

Include logs with secrets and identifying information removed. Include your Home Assistant version, app version, monitor model, and MQTT broker type.
