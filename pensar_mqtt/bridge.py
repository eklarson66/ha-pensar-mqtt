import os
import re
import time
import json
import socket
import logging
import math
from collections import deque
import xml.etree.ElementTree as ET
import paho.mqtt.client as mqtt

logging.basicConfig(level=os.getenv('LOG_LEVEL', 'INFO'), format='%(asctime)s %(levelname)s %(message)s')
log = logging.getLogger('pensar')
PENSAR_HOST = os.getenv('PENSAR_HOST', '')
PENSAR_PORT = int(os.getenv('PENSAR_PORT', '1998'))
MQTT_HOST = os.getenv('MQTT_HOST', '')
MQTT_PORT = int(os.getenv('MQTT_PORT', '1883'))
MQTT_USER = os.getenv('MQTT_USER', '')
MQTT_PASSWORD = os.getenv('MQTT_PASSWORD', '')
INTERVAL = max(1.0, float(os.getenv('POLL_INTERVAL', '1')))
# The controller sends solar and grid in separate XML fragments during a burst.
# Require both source readings to arrive within this interval before deriving home usage.
PAIR_WINDOW = max(0.1, float(os.getenv('PAIR_WINDOW_SECONDS', '2.0')))
# Wait for a short idle gap to finish receiving the burst before publishing derived power.
BURST_IDLE = max(0.05, float(os.getenv('BURST_IDLE_SECONDS', '0.4')))
# Diagnostic-only logging; does not change sensor publishing or pairing.
SMOOTH_WINDOW = max(1.0, float(os.getenv('HOME_SMOOTH_SECONDS', '15')))
SYNC_DIAGNOSTICS = os.getenv('SYNC_DIAGNOSTICS', '1').strip().lower() in ('1', 'true', 'yes', 'on')
SYNC_SKIP_LOG_INTERVAL = max(1.0, float(os.getenv('SYNC_SKIP_LOG_INTERVAL', '30')))
PREFIX = os.getenv('MQTT_PREFIX', 'pensar/model300').strip('/')
DISCOVERY_PREFIX = os.getenv('DISCOVERY_PREFIX', 'homeassistant').strip('/')
DEVICE_ID = re.sub(r'[^a-zA-Z0-9_-]', '_', os.getenv('DEVICE_ID', 'pensar_model300_default'))
DEVICE_NAME = os.getenv('DEVICE_NAME', 'Pensar Model 300')
AVAIL = PREFIX + '/availability'
DEVICE = {'identifiers': [DEVICE_ID], 'name': DEVICE_NAME, 'manufacturer': 'Pensar', 'model': 'Model 300'}
SENSORS = {
    'grid_power': ('Grid Power', 'kW', 'power', 'measurement'),
    'solar_power': ('Solar Production', 'kW', 'power', 'measurement'),
    'home_power': ('Estimated Home Consumption', 'kW', 'power', 'measurement'),
    'home_power_smoothed': ('Estimated Home Consumption Smoothed', 'kW', 'power', 'measurement'),
    'grid_import': ('Grid Import Power', 'kW', 'power', 'measurement'),
    'grid_export': ('Grid Export Power', 'kW', 'power', 'measurement'),
    'demand': ('Demand', 'kW', 'power', 'measurement'),
    'demand_limit': ('Demand Limit', 'kW', 'power', 'measurement'),
    'solar_current': ('Solar Current', 'A', 'current', 'measurement'),
    'l1_power': ('L1 Power', 'kW', 'power', 'measurement'),
    'l2_power': ('L2 Power', 'kW', 'power', 'measurement'),
    'l1_current': ('L1 Current', 'A', 'current', 'measurement'),
    'l2_current': ('L2 Current', 'A', 'current', 'measurement'),
    'l1_voltage': ('L1 Voltage', 'V', 'voltage', 'measurement'),
    'l2_voltage': ('L2 Voltage', 'V', 'voltage', 'measurement'),
    'power_factor': ('Power Factor', None, 'power_factor', 'measurement'),
    'frequency': ('Frequency', 'Hz', 'frequency', 'measurement'),
    'temperature': ('Controller Temperature', '°F', 'temperature', 'measurement'),
}
for name in ('downstairs_ac', 'upstairs_ac', 'water_heater', 'dryer'):
    SENSORS[name + '_kva'] = (name.replace('_', ' ').title() + ' Apparent Power', 'kVA', 'apparent_power', 'measurement')
    SENSORS[name + '_current'] = (name.replace('_', ' ').title() + ' Current', 'A', 'current', 'measurement')

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=re.sub(r'[^a-zA-Z0-9_-]', '-', DEVICE_ID)[:23], clean_session=True)
if MQTT_USER:
    client.username_pw_set(MQTT_USER, MQTT_PASSWORD)
client.will_set(AVAIL, 'offline', qos=1, retain=True)
state = {}
raw_measurements = {}
raw_measurement_times = {}
raw_measurement_intervals = {}
connected = False


def publish_discovery():
    for key, (name, unit, cls, sc) in SENSORS.items():
        cfg = {'name': name, 'unique_id': DEVICE_ID + '_' + key,
               'state_topic': PREFIX + '/' + key, 'availability_topic': AVAIL,
               'device': DEVICE, 'state_class': sc}
        if unit:
            cfg['unit_of_measurement'] = unit
        if cls:
            cfg['device_class'] = cls
        client.publish(DISCOVERY_PREFIX + '/sensor/' + DEVICE_ID + '_' + key + '/config', json.dumps(cfg), qos=1, retain=True)
    for idx, name in enumerate(('Downstairs AC', 'Upstairs AC', 'Water Heater', 'Dryer'), 1):
        key = 'relay_' + str(idx)
        cfg = {'name': name + ' Relay', 'unique_id': 'pensar_model300_' + key,
               'state_topic': PREFIX + '/' + key, 'availability_topic': AVAIL,
               'device': DEVICE, 'payload_on': 'ON', 'payload_off': 'OFF'}
        client.publish(DISCOVERY_PREFIX + '/binary_sensor/' + DEVICE_ID + '_' + key + '/config', json.dumps(cfg), qos=1, retain=True)


def on_connect(c, userdata, flags, reason_code, properties):
    global connected
    connected = reason_code == 0
    if connected:
        log.info('MQTT connected')
        publish_discovery()
        c.subscribe(DISCOVERY_PREFIX + '/status')
        # Republish the most recently observed states after broker reconnect.
        for key, v in state.items():
            c.publish(PREFIX + '/' + key, str(v), qos=1, retain=True)
    else:
        log.error('MQTT connection rejected: %s', reason_code)


def on_disconnect(c, userdata, flags, reason_code, properties):
    global connected
    connected = False
    log.warning('MQTT disconnected: %s', reason_code)


def on_message(c, userdata, msg):
    if msg.topic == DISCOVERY_PREFIX + '/status' and msg.payload == b'online':
        publish_discovery()


client.on_connect = on_connect
client.on_disconnect = on_disconnect
client.on_message = on_message


def number_first(text):
    match = re.search(r'[-+]?\d+(?:\.\d+)?', text)
    return float(match.group()) if match else None


def number_last(text):
    matches = re.findall(r'[-+]?\d+(?:\.\d+)?', text)
    return float(matches[-1]) if matches else None


def set_value(key, v):
    if v is None or isinstance(v, float) and not math.isfinite(v):
        return
    if isinstance(v, float):
        v = round(v, 4)
    if state.get(key) != v:
        state[key] = v
        client.publish(PREFIX + '/' + key, str(v), qos=1, retain=True)


# Separate timestamps track arrival of actual solar/grid readings, not cached values.
source_times = {}
source_revision = {'solar_power': 0, 'grid_power': 0}
last_derived_revision = {'solar_power': 0, 'grid_power': 0}
last_source_update = None
last_sync_skip_log = 0.0



def log_grid_diagnostic(now):
    tags = ('tx60', 'tx62', 'tx113', 'tx38', 'tx39')
    values = {tag: number_first(raw_measurements[tag]) if tag in raw_measurements else None for tag in tags}
    ages = {tag: round(now - raw_measurement_times[tag], 2) if tag in raw_measurement_times else None for tag in tags}
    intervals = {tag: round(raw_measurement_intervals[tag], 2) if tag in raw_measurement_intervals else None for tag in tags}
    l1, l2, grid = (values[tag] for tag in ('tx60', 'tx62', 'tx113'))
    legs = l1 + l2 if l1 is not None and l2 is not None else None
    difference = abs(grid) - legs if grid is not None and legs is not None else None
    grid_tags = ('tx60', 'tx62', 'tx113')
    times = [raw_measurement_times.get(tag) for tag in grid_tags]
    spread = max(times) - min(times) if all(t is not None for t in times) else None
    if difference is None:
        comparison = 'MISSING'
    elif any(ages[tag] is None or ages[tag] > 12 for tag in grid_tags):
        comparison = 'STALE'
    elif spread is not None and spread > PAIR_WINDOW:
        comparison = 'UNPAIRED'
    elif abs(difference) <= 0.15:
        comparison = 'MATCH_MAGNITUDE'
    else:
        comparison = 'MISMATCH'
    # Both leg readings are unsigned magnitudes. Compare the two possible
    # magnitude relationships without assigning a direction to either leg.
    same_direction = legs
    opposite_direction = abs(l1 - l2) if l1 is not None and l2 is not None else None
    same_error = (abs(abs(grid) - same_direction)
                  if grid is not None and same_direction is not None else None)
    opposite_error = (abs(abs(grid) - opposite_direction)
                      if grid is not None and opposite_direction is not None else None)
    tolerance = 0.15
    if same_error is None or opposite_error is None:
        direction_class = 'MISSING'
    elif comparison in ('STALE', 'UNPAIRED'):
        direction_class = comparison
    elif same_error <= tolerance and opposite_error <= tolerance:
        direction_class = 'AMBIGUOUS'
    elif same_error <= tolerance:
        direction_class = 'SAME_DIRECTION'
    elif opposite_error <= tolerance:
        direction_class = 'OPPOSITE_DIRECTION'
    else:
        direction_class = 'UNEXPLAINED'
    pf = values['tx39']
    pf_status = 'MISSING' if pf is None else 'INVALID' if not math.isfinite(pf) or abs(pf) > 1 else 'VALID'
    log.info('PENSAR GRID DIAG | PF=%s PF_status=%s | L1=%s L2=%s legs_sum=%s grid=%s solar=%s | '
             'abs_grid_minus_legs=%s kW comparison=%s | direction_class=%s '
             'same_direction_kw=%s opposite_direction_kw=%s '
             'same_error_kw=%s opposite_error_kw=%s | '
             'leg_grid_time_spread=%s s | ages_s=%s intervals_s=%s',
             pf, pf_status, l1, l2, legs, grid, values['tx38'],
             round(difference, 4) if difference is not None else None, comparison,
             direction_class,
             round(same_direction, 4) if same_direction is not None else None,
             round(opposite_direction, 4) if opposite_direction is not None else None,
             round(same_error, 4) if same_error is not None else None,
             round(opposite_error, 4) if opposite_error is not None else None,
             round(spread, 3) if spread is not None else None, ages, intervals)

def parse(fragment):
    global last_source_update
    try:
        root = ET.fromstring(fragment)
    except ET.ParseError as exc:
        log.warning('Invalid XML fragment: %s', exc)
        return False
    if root.tag != 'mt':
        return False
    client.publish(AVAIL, 'online', qos=1, retain=True)
    saw_grid = False
    for element in root:
        tag, attrs = element.tag, element.attrib
        t = attrs.get('t')
        if tag in ('tx39', 'tx60', 'tx62', 'tx113', 'tx38') and t is not None:
            timestamp = time.monotonic()
            previous = raw_measurement_times.get(tag)
            if previous is not None:
                raw_measurement_intervals[tag] = timestamp - previous
            raw_measurements[tag] = t
            raw_measurement_times[tag] = timestamp
            if tag == 'tx113':
                saw_grid = True
        if tag in ('tx113', 'tx38') and t is not None:
            key = 'grid_power' if tag == 'tx113' else 'solar_power'
            v = number_first(t)
            if v is not None:
                if key == 'solar_power' and 0 <= v < 0.12:
                    v = 0.0  # Nighttime solar offset filter from prior bridge.
                set_value(key, v)
                source_times[key] = time.monotonic()
                source_revision[key] += 1
                last_source_update = time.monotonic()
        elif tag == 'tx72' and t is not None:
            set_value('solar_current', number_last(t))
        elif tag == 'tx421' and t is not None:
            set_value('demand', number_last(t))
        elif tag == 'tx420' and t is not None:
            set_value('demand_limit', number_last(t))
        elif tag == 'tx60' and t is not None:
            set_value('l1_power', number_first(t))
        elif tag == 'tx62' and t is not None:
            set_value('l2_power', number_first(t))
        elif tag == 'tx59' and t is not None:
            set_value('l1_current', number_last(t))
        elif tag == 'tx61' and t is not None:
            set_value('l2_current', number_last(t))
        elif tag == 'tx78' and t is not None:
            set_value('l1_voltage', number_last(t))
        elif tag == 'tx79' and t is not None:
            set_value('l2_voltage', number_last(t))
        elif tag == 'tx39' and t is not None:
            pf = number_first(t)
            if pf is not None and -1.0 <= pf <= 1.0:
                set_value('power_factor', pf)
            else:
                now = time.monotonic()
                def raw_with_age(tag_name):
                    raw = raw_measurements.get(tag_name)
                    seen = raw_measurement_times.get(tag_name)
                    return '%r (age=%.1fs)' % (raw, now - seen) if seen is not None else 'not received'
                l1 = number_first(raw_measurements['tx60']) if 'tx60' in raw_measurements else None
                l2 = number_first(raw_measurements['tx62']) if 'tx62' in raw_measurements else None
                grid = number_first(raw_measurements['tx113']) if 'tx113' in raw_measurements else None
                solar = number_first(raw_measurements['tx38']) if 'tx38' in raw_measurements else None

                ages = {
                    tag_name: now - raw_measurement_times[tag_name]
                    for tag_name in ('tx60', 'tx62', 'tx113', 'tx38')
                    if tag_name in raw_measurement_times
                }
                max_age = max(ages.values()) if ages else None
                age_spread = (
                    max(raw_measurement_times[k] for k in ('tx60', 'tx62', 'tx113')
                        if k in raw_measurement_times)
                    - min(raw_measurement_times[k] for k in ('tx60', 'tx62', 'tx113')
                          if k in raw_measurement_times)
                    if all(k in raw_measurement_times for k in ('tx60', 'tx62', 'tx113'))
                    else None
                )
                legs = l1 + l2 if l1 is not None and l2 is not None else None
                difference = abs(grid) - legs if grid is not None and legs is not None else None
                if difference is None:
                    comparison = 'MISSING'
                elif max(ages.get(k, float('inf')) for k in ('tx60', 'tx62', 'tx113')) > 12:
                    comparison = 'STALE'
                elif age_spread is not None and age_spread > PAIR_WINDOW:
                    comparison = 'UNPAIRED'
                elif abs(difference) <= 0.15:
                    comparison = 'MATCH_MAGNITUDE'
                else:
                    comparison = 'MISMATCH'

                log.warning(
                    'PENSAR PF DIAG | invalid_pf=%r | '
                    'L1=%s L2=%s legs_sum=%s grid=%s solar=%s home=%s | '
                    'abs_grid_minus_legs=%s kW comparison=%s '
                    'leg_grid_time_spread=%s | '
                    'L1_raw=%s L2_raw=%s Grid_raw=%s Solar_raw=%s',
                    t, l1, l2, legs, grid, solar, state.get('home_power'),
                    round(difference, 4) if difference is not None else None,
                    comparison,
                    round(age_spread, 3) if age_spread is not None else None,
                    raw_with_age('tx60'), raw_with_age('tx62'),
                    raw_with_age('tx113'), raw_with_age('tx38')
                )
        elif tag == 'tx29' and t is not None:
            set_value('frequency', number_last(t))
        elif tag == 'tx73' and t is not None:
            set_value('temperature', number_last(t))
        elif tag in ('tx33', 'tx32', 'tx31', 'tx30') and t is not None:
            name = {'tx33': 'downstairs_ac', 'tx32': 'upstairs_ac',
                    'tx31': 'water_heater', 'tx30': 'dryer'}[tag]
            nums = re.findall(r'[-+]?\d+(?:\.\d+)?', t)
            if len(nums) >= 2:
                set_value(name + '_kva', float(nums[0]))
                set_value(name + '_current', float(nums[1]))
        elif tag.startswith('lr') and tag.endswith('led') and tag[2:-3] in ('1', '2', '3', '4') and 'i' in attrs:
            set_value('relay_' + tag[2:-3], 'ON' if attrs['i'] == '1' else 'OFF')
    if saw_grid:
        log_grid_diagnostic(time.monotonic())
    return True


# Time-weighted trailing average of accepted home-power readings.
# Between updates, the latest accepted value is held (zero-order hold).
home_samples = deque()

def smoothed_home(now, new_value):
    home_samples.append((now, new_value))
    cutoff = now - SMOOTH_WINDOW
    while len(home_samples) > 1 and home_samples[1][0] <= cutoff:
        home_samples.popleft()
    if len(home_samples) == 1:
        return new_value
    total = 0.0
    for i, (start, val) in enumerate(home_samples):
        segment_start = max(start, cutoff) if i else cutoff
        segment_end = home_samples[i + 1][0] if i + 1 < len(home_samples) else now
        if segment_end > segment_start:
            total += val * (segment_end - segment_start)
    return total / SMOOTH_WINDOW


def flush_derived():
    global last_source_update, last_sync_skip_log
    now = time.monotonic()
    if last_source_update is None or now - last_source_update < BURST_IDLE:
        return
    last_source_update = None
    keys = ('solar_power', 'grid_power')
    fresh = {k: source_revision[k] > last_derived_revision[k] for k in keys}
    ages = {k: now - source_times[k] if k in source_times else None for k in keys}
    delta = (abs(source_times['solar_power'] - source_times['grid_power'])
             if all(k in source_times for k in keys) else None)
    if not all(fresh.values()):
        if SYNC_DIAGNOSTICS and now - last_sync_skip_log >= SYNC_SKIP_LOG_INTERVAL:
            log.info('SYNC SKIP missing_fresh | solar_fresh=%s grid_fresh=%s | '
                     'solar_age=%s grid_age=%s | solar_rev=%d/%d grid_rev=%d/%d',
                     fresh['solar_power'], fresh['grid_power'],
                     '%.2fs' % ages['solar_power'] if ages['solar_power'] is not None else 'none',
                     '%.2fs' % ages['grid_power'] if ages['grid_power'] is not None else 'none',
                     source_revision['solar_power'], last_derived_revision['solar_power'],
                     source_revision['grid_power'], last_derived_revision['grid_power'])
            last_sync_skip_log = now
        return
    if delta > PAIR_WINDOW:
        log.warning('SYNC SKIP outside_window | delta=%.3fs window=%.3fs | '
                    'solar=%.3f age=%.2fs grid=%.3f age=%.2fs | '
                    'solar_rev=%d grid_rev=%d',
                    delta, PAIR_WINDOW, state['solar_power'], ages['solar_power'],
                    state['grid_power'], ages['grid_power'],
                    source_revision['solar_power'], source_revision['grid_power'])
        return
    grid = state['grid_power']
    solar = state['solar_power']
    home = max(0, solar + grid)
    set_value('grid_import', max(grid, 0))
    set_value('grid_export', max(-grid, 0))
    set_value('home_power', home)
    smoothed = smoothed_home(now, home)
    set_value('home_power_smoothed', smoothed)
    last_derived_revision.update(source_revision)
    if SYNC_DIAGNOSTICS:
        log.info('SYNC ACCEPT | solar=%.3f grid=%.3f home=%.3f | '
                 'delta=%.3fs solar_age=%.2fs grid_age=%.2fs | '
                 'solar_rev=%d grid_rev=%d | raw_solar=%r raw_grid=%r',
                 solar, grid, home, delta, ages['solar_power'], ages['grid_power'],
                 source_revision['solar_power'], source_revision['grid_power'],
                 raw_measurements.get('tx38'), raw_measurements.get('tx113'))
    log.debug('Paired solar=%.3f grid=%.3f home=%.3f smoothed=%.3f', solar, grid, home, smoothed)


def run_pensar():
    global last_source_update, last_sync_skip_log
    last_sync_skip_log = 0.0
    state.clear()
    home_samples.clear()
    raw_measurements.clear()
    raw_measurement_times.clear()
    raw_measurement_intervals.clear()
    source_times.clear()
    source_revision.update({'solar_power': 0, 'grid_power': 0})
    last_derived_revision.update({'solar_power': 0, 'grid_power': 0})
    last_source_update = None
    with socket.create_connection((PENSAR_HOST, PENSAR_PORT), timeout=10) as sock:
        sock.settimeout(0.15)
        log.info('Connected to Pensar %s:%s', PENSAR_HOST, PENSAR_PORT)
        buf = b''
        next_poll = 0.0
        last_data = time.monotonic()
        while True:
            now = time.monotonic()
            if now >= next_poll:
                sock.sendall(b'\x0a\x00')
                next_poll = now + INTERVAL
            try:
                chunk = sock.recv(65536)
                if not chunk:
                    raise ConnectionError('Pensar closed TCP connection')
                buf += chunk
                last_data = time.monotonic()
                if len(buf) > 2_000_000:
                    raise ValueError('Oversized TCP buffer')
                while b'\x00' in buf:
                    packet, buf = buf.split(b'\x00', 1)
                    if packet.strip():
                        parse(packet.decode('utf-8', errors='replace'))
            except socket.timeout:
                pass
            flush_derived()
            if time.monotonic() - last_data > 45:
                raise TimeoutError('No Pensar data for 45 seconds')


def main():
    log.info('Connecting to MQTT %s:%s', MQTT_HOST, MQTT_PORT)
    client.connect(MQTT_HOST, MQTT_PORT, keepalive=60)
    client.loop_start()
    while True:
        if not connected:
            time.sleep(1)
            continue
        try:
            run_pensar()
        except Exception as exc:
            log.warning('Pensar connection lost: %s; retrying in 5s', exc)
            client.publish(AVAIL, 'offline', qos=1, retain=True)
            time.sleep(5)


if __name__ == '__main__':
    main()