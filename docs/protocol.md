# WalkingPad (WLT6200) Bluetooth protocol

Read from an HCI snoop capture of the vendor app (KS Fit 6.6.5) and confirmed against a real pad. Addresses in
the examples are placeholders. See [reverse-engineering.md](reverse-engineering.md) for how it was found.

The integration reads the status and sends three control commands: wake, start or stop, and speed. See
[Commands, as built by the app](#commands-as-built-by-the-app).

## The device

| Field | Value |
|---|---|
| Advertised name | `KS-HC-BR2C` |
| Name over GATT (0x2A00) and model (0x2A24) | `WLT6200` |
| Manufacturer (0x2A29) | `Wi-linktech` |
| Hardware / software revision | `1.0` / `100.00.01` |
| Advertised service | `0000fe00-0000-1000-8000-00805f9b34fb` |
| Manufacturer data | the last bytes carry the end of the device address |
| Connectable | yes, **one connection at a time** |

The pad stops advertising while a central is connected, and when it is switched off or asleep. The advertised name
is not the model name, so match on the service UUID and the `KS-` prefix.

## GATT

No pairing or encryption is needed.

| Service | Characteristic | Handle | Properties |
|---|---|---|---|
| `0xFE00` | `0xFE01` | 0x12 (CCCD 0x13) | read, notify |
| `0xFE00` | `0xFE02` | 0x15 | write without response |
| `0xFF00` | `0xFF01` | 0x18 | write (not used in the capture) |
| `0x180A` | `0x2A29`, `0x2A24`, `0x2A27`, `0x2A28` | | read |

The negotiated MTU was 185, so every frame fits one notification, but frames can still arrive glued together or
split, so the parser reassembles them.

## Frames

```
F7 <cmd> <payload ...> <crc> FD      command, written to FE02
F8 <cmd> <payload ...> <crc> FD      reply or event, notified on FE01
```

`crc` is the sum of the bytes between the header and the crc, modulo 256. Every frame in the capture matches.
`FD` also occurs inside payloads, so a frame end is only accepted when the byte before it is the matching crc.

## Status

The vendor app sends `F7 A2 00 00 A2 FD` every 2 seconds. The reply is 20 bytes:

```
F8 A2 | 01 | 24 | 01 | 00 00 0E | 00 00 00 | 00 00 01 | 27 | 00 00 00 | FE FD
        |    |    |    |          |          |          |    |
        |    |    |    |          |          |          |    +-- not decoded
        |    |    |    |          |          |          +------- byte 14, meaning not known (0x27 here)
        |    |    |    |          |          +------------------ steps
        |    |    |    |          +----------------------------- distance, units of 10 m (inferred)
        |    |    |    +---------------------------------------- session time, seconds (14)
        |    |    +--------------------------------------------- mode (1 in the whole capture)
        |    +-------------------------------------------------- current speed, tenths of km/h (3.6)
        +------------------------------------------------------- belt state
```

Belt states seen:

| Value | Seen when |
|---|---|
| `4` | standby: the pad has been left alone for a while, mode byte is `2`, session time reads 0 |
| `0` | idle, awake and ready (mode byte `1`). Also right after a session, with the session time kept |
| `9`, `8`, `7`, `6` | right after the start command: a countdown of about four seconds, one state per step, before the belt moves |
| `1` | belt running (also while it ramps up or down) |
| `3` | seen once, at about 0.8 km/h while the belt slowed down after a stop, just before `0`. Called `stopping` here |

Observed live: with the pad in standby a start command (`F7 A2 04 01 A7 FD`) is **ignored**. After waking the pad
with its own button (state `0`, mode `1`) the same command gives `9`, `7`, then `1` and the belt ramps from about
1 km/h to its start speed of about 4 km/h within two seconds. When nobody is on the belt it stops by itself.

Session time keeps its value after the belt stops and the pad idles.

- **Steps** count real steps. In a 28 second walk at about 4 km/h the counter went from 2 to 45, roughly two per
  second. (In an earlier capture it moved a little with nobody on the belt, so expect small drift at the start.)
- **Distance** is a counter of units of **10 m**, which is an inference from one session: it reached 3 after 28
  seconds at about 4 km/h, and 28 s at 1.1 m/s is about 31 m. It steps once every ten seconds or so, so it is
  coarse. Confirm the unit against the pad's display before relying on it.
- **Byte 14** is not a target speed, as first assumed. It read `0x14` and `0x27` in the first capture (equal to
  the speeds last used), but `0x01` in later sessions. Its meaning is unknown.

## Events

While the belt moves the pad also pushes unsolicited frames:

| Frame | Meaning (inferred) |
|---|---|
| `F8 B2 02 0C <v> crc FD` | speed changed, `v` in tenths of km/h, one per step of the ramp |
| `F8 B2 03 0D 00 <s> crc FD` | session clock tick every 2 s, `s` seconds |
| `F8 B2 04 09 ...` | seen at the start and when the belt came to rest |
| `F8 B2 0A 0D ...`, `F8 B2 07 02 ...`, `F8 B2 05 19 ...` | periodic or one-off, not decoded |

Not needed, the status poll already carries everything the entities use.

## Seen in the capture but not used

| Frame | Notes |
|---|---|
| `F7 A5 <t:4> EF 1A crc FD` | **clock sync**, sent once right after connecting. `t` is the local time as seconds (the capture decodes to the local wall-clock time of the phone). The meaning of the last two bytes is not known, they are copied from the capture. The pad answers `F8 A5 ...` and a `F8 B2 05 19 ...` event. **Not needed** for status polling |
| `F7 A6 00 00 00 00 A6 FD` | parameters query. The reply (`F8 A6 ...`, split over two notifications) came in the capture but not on later connections |
| `F7 A7 AA <n> crc FD` | **session history** (`n` = number of records, the app sends 255). See below |
| `F7 B1 06 07 15 16 08 18 1E 27 FD` | sent once after the first start. Possibly a time sync. Not decoded |
| `F7 A2 04 01 A7 FD` | start the belt |
| `F7 A2 01 <v> crc FD` | set speed, `v` in tenths of km/h. `…0118bbfd` is 2.4, `…0114b7fd` is 2.0 |

## Commands, as built by the app

Decompiling the app (see [reverse-engineering.md](reverse-engineering.md)) shows that every control command is the
same helper, `Protocol.a2Command(b2, b3)`, which builds `F7 A2 <b2> <b3> crc FD`:

| App function | b2 | b3 | Frame | Verified |
|---|---|---|---|---|
| `setSpeed(v)` | `01` | `round(v * 10)` | `F7 A2 01 <v*10> crc FD` | yes, in the capture (2.4, 2.0 km/h) |
| `startOrStop()` | `04` | `01` | `F7 A2 04 01 A7 FD` | yes, it started and (sent again) stopped the belt on a real pad |
| `setMode(mode)` | `02` | `mode` | `F7 A2 02 <mode> crc FD` | yes, `manual` woke a pad from standby |

`startOrStop` is a single command with no separate stop, so it is a **toggle**. Confirmed on the pad: sent while
the belt ran, the same `F7 A2 04 01 A7 FD` brought it to a halt, with the speed falling from 3.9 to 0 km/h over
about four seconds (the state stays `1` until the belt is almost still, then goes to `0`). `tools/cycle.py` does the
whole wake, start, stop round trip and never sends the command a third time.

The mode values come from the app's `Mode` enum: `auto` 0, `manual` 1, `standby` 2, then 3 to 13 for models and
programs this pad is not known to use (`newer` 3, `normal` 6, `walk` 7, `hiit` 8, `burn` 9, `other` 10, `massage`
11, `programCourse` 12, `programCustom` 13). Waking a pad from standby is `setMode(manual)`, that is
`F7 A2 02 01 A5 FD`. A start sent to a pad in standby is ignored, so a wake comes first.

Tested on the WLT6200: with the pad in standby (`state 4`, `mode 2`) that frame took it to `state 0`, `mode 1` in
about a second, and the pad pushed `F8 B2 02 01 01 B6 FD`. `tools/wake.py` does this and only sends it when the
pad reports standby.

## Session history (A7)

The pad stores a summary of finished sessions. The app syncs them with `F7 A7 AA <n> crc FD`. Findings on the
WLT6200:

- With `n = 255` the pad did not answer; `n` from 1 to 20 returned the **latest record**, and the same one every
  time, so only one record seems to be kept (or the request returns the newest one).
- The reply is 20 bytes: `F8 A7 <id:4> <time:2> <dist:2> <steps:2> <x:2> <y:2> <z:2> crc FD`.
- Two records, from two sessions:

| Session | id | time | dist | steps | x | y | z |
|---|---|---|---|---|---|---|---|
| 21 s | `6B 04 C2 C9` | 21 | 0 | 3 | 0 | 12 | 0 |
| 11 s | `6B 04 CC 88` | 11 | 0 | 6 | 0 | 14 | 0 |
| 63 s at 2 km/h | `6B 04 CC 88` | 63 | 2 | 69 | 0 | **140** | 0 |

`time` and `steps` match the status frame of the same session. `y` (12, 14 and 140) is a candidate for
calories in hundredths of a kcal (the app has a `calorie` property that it scales by 0.01, and 140 would be 1.4 kcal
for a minute of slow walking), but nothing confirms it, because the app only shows sessions it ran itself. The
integration therefore does not use it and estimates calories from the speed instead. The `id` is probably the start time as seconds on the pad's own clock; before the first clock sync it was
about a day ahead of real time.

To pin `y` down, compare a longer session against the calories the app shows for it.

## Safety behaviour of the pad

If nobody is on the belt it stops by itself after a few seconds, confirmed twice (a capture with nobody on it, and
stepping off during a live run). The app's stop is the `startOrStop` toggle (see above), which was not captured, because every
stop seen so far was this automatic one.

## Compared with the community documentation

The same framing, GATT characteristics and status layout are described for older WalkingPad models by the
[ph4-walkingpad](https://github.com/ph4r05/ph4-walkingpad) project (a Python library and its protocol notes, written
for the WalkingPad A1 and reported to work on the R1 Pro). Read from its documentation and source, not tested here
on those models:

| | ph4-walkingpad | This pad (WLT6200) |
|---|---|---|
| Service and characteristics | `0xFE00`, notify `0xFE01`, write `0xFE02` | same |
| Frames, checksum | `F7`/`F8` ... crc `FD`, crc is the sum of the bytes in between | same |
| Status | `F7 A2 00 00 A2 FD`, reply `F8 A2 <state> <speed> <mode> <time:3> <dist:3> <steps:3> ...` | same layout |
| Distance counter | units of **10 m** (1 km is 100 units) | consistent with the one session measured here |
| Mode values | `0` auto, `1` manual, `2` standby | same |
| Byte 14 | the last speed set from the app, in tenths of km/h | read as the last speed used in the first capture, but `1` later, see above |
| Speed | `F7 A2 01 <v> crc FD` | same |
| Start | `F7 A2 04 01 crc FD` | same |
| **Stop** | a **speed command with 0** | **not tested here**. This pad stops with the same `F7 A2 04 01` start command, sent again (a toggle) |

So the commands overlap, but the stop behaviour is a real difference: that is why the integration only claims what
it tested on the WLT6200.

## What is not known

- The meaning of state values beyond 0, 1, 4, 7 and 9, and of the mode byte beyond 1 (manual) and 2 (standby).
- Byte 14 of the status frame (see above), and the two bytes after it, which the community notes list as unknown and
  as the last controller button.
- Whether a speed of 0 also stops this pad. The app's own stop is the toggle, which is what the integration sends.
- The purpose of `A5`, `A6`, `A7` and `B1`.
- Other models of the same family (`KS-WLT-W1`, `KS-WLT-W20`, ...) and the "Wilink FTMS" devices the app also
  speaks to. Only this pad was tested.
