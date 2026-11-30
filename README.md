[![Validate with HACS Action](https://github.com/phoinixgrr/kingsmith_ha/actions/workflows/hacs-validation.yml/badge.svg)](https://github.com/phoinixgrr/kingsmith_ha/actions/workflows/hacs-validation.yml)
[![Validate with hassfest Action](https://github.com/phoinixgrr/kingsmith_ha/actions/workflows/hassfest-validation.yaml/badge.svg)](https://github.com/phoinixgrr/kingsmith_ha/actions/workflows/hassfest-validation.yaml)
[![Tests](https://github.com/phoinixgrr/kingsmith_ha/actions/workflows/tests.yml/badge.svg)](https://github.com/phoinixgrr/kingsmith_ha/actions/workflows/tests.yml)
[![codecov](https://codecov.io/gh/phoinixgrr/kingsmith_ha/branch/main/graph/badge.svg)](https://codecov.io/gh/phoinixgrr/kingsmith_ha)

<h1><img src="custom_components/kingsmith/brand/logo.png" alt="Kingsmith WalkingPad for Home Assistant" width="420"></h1>

Control and monitor a Kingsmith / Xiaomi WalkingPad from Home Assistant over Bluetooth. No cloud, no KS Fit app.

- Start and stop the belt, change the speed, wake the pad from standby
- Speed, belt state, session time, steps, distance and calories
- Works through any Bluetooth adapter or [ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy/)
  (the proxy needs `bluetooth_proxy: active: true`)

<img src="images/device.png" alt="The device page in Home Assistant" width="420">

## Supported devices

| | Device |
|---|---|
| Tested | **Xiaomi Kingsmith WalkingPad R2 Pro** (12 km/h). It advertises as `KS-HC-BR2C`, reports the model `WLT6200`, firmware `100.00.01` |
| Might work | Pads with the same older protocol: A1, A1 Pro, R1 Pro, C1, C2 (see [ph4-walkingpad](https://github.com/ph4r05/ph4-walkingpad)). The sensors are the safest part. The Belt switch may behave differently, because the A1 stops with a "speed 0" command and the R2 Pro with a start/stop toggle |
| Not supported | Newer pads that use standard Bluetooth FTMS and advertise as `KS-HD-*`, `KS-AP-*`, `KS-MC21-*` (Z1, R3, MC21...) |

Setup only lists devices that advertise a name starting with `KS-`. If you try another model, open an issue with the
output of `python3 tools/probe.py 30` (run it with the integration disabled), whether it worked or not.

## Installation

**HACS:** add `https://github.com/phoinixgrr/kingsmith_ha` as a custom repository (type Integration), install
**Kingsmith WalkingPad** and restart.

**Manual:** copy `custom_components/kingsmith/` into your `custom_components/` folder and restart.

## Setup

Wake the pad and close the KS Fit app. The pad shows up under **Settings > Devices & services > Discovered**, click
**Add**. If it doesn't, use **Add integration > Kingsmith WalkingPad**.

The pad talks to one Bluetooth client at a time. While Home Assistant is connected the KS Fit app can't connect, and
the other way round. To use the app, disable the integration entry first.

A pad that is off or asleep doesn't advertise. Home Assistant finds it again when you wake it.

## Entities

For a pad named `KS-HC-BR2C 5748`:

| Entity | |
|---|---|
| `switch.ks_hc_br2c_5748_belt` | Start and stop the belt |
| `number.ks_hc_br2c_5748_set_speed` | Speed in km/h, 1.0 to 12.0, only while the belt runs |
| `button.ks_hc_br2c_5748_wake_up` | Wake the pad from standby. The belt doesn't move |
| `sensor.ks_hc_br2c_5748_belt_state` | `standby`, `idle`, `starting`, `running` or `stopping` |
| `sensor.ks_hc_br2c_5748_speed` | km/h |
| `sensor.ks_hc_br2c_5748_session_time` | Seconds, as counted by the pad |
| `sensor.ks_hc_br2c_5748_steps` | Steps in this session |
| `sensor.ks_hc_br2c_5748_distance` | Metres. Calculated, see below |
| `sensor.ks_hc_br2c_5748_calories` | kcal. Estimated, see below |
| `binary_sensor.ks_hc_br2c_5748_running` | On while the belt runs |
| `binary_sensor.ks_hc_br2c_5748_connection` | On while Home Assistant holds the Bluetooth link |

Everything is unavailable while the link is down. It reconnects on its own.

## Using the belt safely

- **Someone has to be on the belt.** Turning the switch on starts the belt after the pad's own countdown of about 4
  seconds, at about 4 km/h. If nobody is on it, the pad stops it again a few seconds later. Don't start the belt from
  an automation unless you know it's clear.
- Start and stop are **one command on the pad**, a toggle. The integration checks the state, sends it once, waits for
  the pad to confirm and never repeats it. If the belt doesn't react you get an error and nothing more is sent.
- Stopping is refused during the start countdown. The speed can only be changed while the belt runs.

## Distance and calories

The pad reports speed, state, session time and steps. Distance and calories are worked out here:

- **Distance** is the speed, averaged between two readings, times the elapsed time of the pad's session clock.
- **Calories** use the ACSM equations for level ground: walking up to 6 km/h, running from 8 km/h, blended in
  between. The result is a gross figure, resting metabolism included, like most treadmill displays. It's an estimate
  that depends on your weight and nothing else.

Both count from the start of the session, or from the moment Home Assistant connected if that was later. They start
again from 0 when the pad's session clock restarts, and they don't survive a Home Assistant restart.

Set your weight under **Settings > Devices & services > Kingsmith WalkingPad > Configure** (default 70 kg). A change
applies to the calories that follow, not to the ones already counted.

## Known limits

- Only one model was tested, the R2 Pro. Speeds were tried from 2 up to 10 km/h. The 12 km/h limit is the pad's
  rated maximum.
- A session that started before Home Assistant connected is counted only from the moment of connecting.
- The pad's own distance and calorie values are not used, because their units couldn't be confirmed.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Not discovered | The pad is off or asleep, the KS Fit app is connected, or no active Bluetooth proxy is in range |
| Everything unavailable | The link dropped. It retries with backoff, up to 60 s |
| Keeps dropping | The pad's radio is weak. Put the adapter or proxy within a few metres |

For a bug report, enable debug logging and attach the output of `python3 tools/probe.py 30`:

```yaml
logger:
  logs:
    custom_components.kingsmith: debug
```

## How it works

The protocol is undocumented. It was worked out from the Android app and is written up in
[docs/protocol.md](docs/protocol.md), with the method in [docs/reverse-engineering.md](docs/reverse-engineering.md).

## Development

```sh
pip install -r requirements_test.txt
pytest
```

The tests use frames captured from a real pad. The Bluetooth link itself is only exercised against a real pad.

## Disclaimer

An independent project, not affiliated with or endorsed by Kingsmith, Xiaomi or Wi-linktech. The names only say which
device it works with. The protocol was worked out for interoperability with a device the author owns. No vendor code,
assets or app packages are included.

## License

[AGPL-3.0](LICENSE)
