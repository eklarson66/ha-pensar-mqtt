#!/bin/sh
set -eu
OPTIONS=/data/options.json
opt() { python -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d.get(sys.argv[2], sys.argv[3]))' "$OPTIONS" "$1" "$2"; }
export PENSAR_HOST="$(opt pensar_host '')"
export PENSAR_PORT="$(opt pensar_port 1998)"
export MQTT_HOST="$(opt mqtt_host '')"
export MQTT_PORT="$(opt mqtt_port 1883)"
export MQTT_USER="$(opt mqtt_username '')"
export MQTT_PASSWORD="$(opt mqtt_password '')"
export MQTT_PREFIX="$(opt mqtt_prefix pensar/model300)"
export DEVICE_ID="$(opt device_id pensar_model300_default)"
export DEVICE_NAME="$(opt device_name 'Pensar Model 300')"
export POLL_INTERVAL="$(opt poll_interval 1)"
export PAIR_WINDOW_SECONDS="$(opt pair_window_seconds 2.0)"
export BURST_IDLE_SECONDS="$(opt burst_idle_seconds 0.4)"
export HOME_SMOOTH_SECONDS="$(opt home_smooth_seconds 15)"
export SYNC_DIAGNOSTICS="$(opt sync_diagnostics true)"
export SYNC_SKIP_LOG_INTERVAL="$(opt sync_skip_log_interval 30)"
export LOG_LEVEL="$(opt log_level INFO)"
: "${PENSAR_HOST:?Set the Pensar host in the app configuration}"
: "${MQTT_HOST:?Set the MQTT host in the app configuration}"
exec python /app/bridge.py
