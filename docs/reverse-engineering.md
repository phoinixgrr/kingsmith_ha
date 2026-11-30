# How the protocol was found

The vendor does not publish the protocol. This is what was done, including the dead end, because this app is
built differently from most and the usual decompile does not work.

Only protocol facts are written down in this repository. No app code, assets or APK are redistributed.

## 1. Find the app and the device

```sh
adb shell pm list packages | grep -i -E "ksfit|kingsmith|walkingpad"
adb shell dumpsys bluetooth_manager | grep -B2 -A4 <package>
```

The app is KS Fit, package `com.kingsmith.xiaojin` (version 6.6.5). `dumpsys` shows it opening LE connections and
lists the bonded device as `WLT6200` with the end of its address.

## 2. Decompile, and why it only gets you so far

```sh
adb shell pm path com.kingsmith.xiaojin
adb pull <path>/base.apk
jadx -q -j 6 --no-res -d out base.apk
```

Do this in a fresh directory and treat the APK as untrusted data.

The result is mostly empty for our purposes. KS Fit is a **Flutter** app (`libflutter.so`, `libapp.so`, a
`flutter_assets` folder). The treadmill logic is Dart compiled ahead of time into `libapp.so`, which jadx cannot
read. The Java that jadx does produce is plugins: a smartwatch SDK, the Xiaomi account bridge, and the UUIDs of
unrelated SDKs, none of which belongs to the pad.

What the binary still gives you is its strings:

```sh
strings -n 4 libapp.so | grep -i -E "wilink|ftms|walkingpad"
```

That showed a Dart package `ks_blue`, a `WilinkBleDevice` class with `setSpeed`, `setStart`, `setStop`, FTMS
helpers, and the standard FTMS and `FE00` UUIDs. It points at the protocol family but does not give the bytes.

For the bytes, use a Dart AOT decompiler. [blutter](https://github.com/worawit/blutter) compiles the matching Dart
runtime and dumps the app as per-file assembly with the class and method names kept:

```sh
unzip split_config.arm64_v8a.apk 'lib/arm64-v8a/*'
brew install cmake ninja pkg-config icu4c capstone && pip3 install pyelftools requests
python3 blutter.py lib/arm64-v8a out_dir      # detects the Dart version, builds the runtime (several minutes)
```

The walking pad code is in `asm/ks_blue/src/ble/` (`protocol.dart`, `blue_single_module.dart`). Reading it:

- `Protocol.a2Command(b2, b3)` is the helper behind every control command, building `F7 A2 <b2> <b3> crc FD`.
- `setSpeed` calls it with `b2=1`, `b3=round(speed*10)`; `startOrStop` with `b2=4`, `b3=1`; `setMode` with `b2=2`,
  `b3=<mode value>`.
- The `Mode` enum lives in `asm/ks_framework/hardware/enum.dart`; its values are in `pp.txt`.

This was done after the capture below, and agreed with it for speed and start. It was the quicker way to the
commands that the capture did not contain (wake, stop). Do it first next time.

## 3. Capture what the app actually sends

Android can record Bluetooth traffic itself.

1. *Settings > System > Developer options > Enable Bluetooth HCI snoop log*, set to **Enabled** (full, not
   *Filtered*), then switch Bluetooth off and on. Writing the matching setting over `adb` did not work on
   Android 17.
2. Wake the pad, open the app, connect, and do something you can describe: start, change the speed, stop. **Write
   down the speeds**, and stay on the belt, otherwise the pad stops itself.
3. Pull a bugreport, which contains the snoop log:

```sh
adb bugreport .
unzip -o bugreport-*.zip 'FS/data/misc/bluetooth/logs/*'
```

Check which file you got. `btsnooz_hci.log` is a small ring buffer with **no ATT data**; the one you need is
`btsnoop_hci.log`. A log written before the snoop log was enabled is empty of traffic.

4. Open it in Wireshark, or with `tshark`:

```sh
tshark -r btsnoop_hci.log -Y "btatt" -T fields -e frame.time_relative -e hci_h4.direction \
  -e btatt.opcode -e btatt.handle -e btatt.value
```

The service discovery at the start gives the GATT table. Opcode `0x52` is a write command (to `FE02`) and `0x1B` a
notification (from `FE01`).

## 4. Decode

- Writes are short and start with `F7`, notifications start with `F8`, both end in `FD`. The byte before `FD` is a
  sum of the bytes in between, which was verified on every frame.
- `F7 A2 00 00 A2 FD` repeats every two seconds, and its reply changes as the belt moves. The speed commands
  (`...0118bb...`, `...0114b7...`) are 2.4 and 2.0 km/h in tenths, which matched what was done in the app.
- A status reply of 20 bytes carries state, speed, time and a target speed.

## 5. Check it against the pad

Static reading is not enough, so replay it. Close the app (it holds the only connection), then:

```sh
pip install bleak
python3 tools/probe.py 30
```

The probe only polls the status. A connection, a few `A2` polls and valid replies prove the frames, without the
`A5` and `B1` writes the app also sends.

## Things worth knowing

- The pad advertises under a different name (`KS-HC-BR2C`) than the one the phone shows (`WLT6200`). A scan for the
  model name finds nothing.
- It does not advertise while it is off or asleep, or while connected. Scan with the pad awake and the app closed.
- Home Assistant only delivers an advertisement to a callback when its content changed, so reconnecting cannot rely
  on advertisements. The integration runs its own retry loop with exponential backoff.
- Legal note: this is interoperability work on a device the author owns. It is not affiliated with or endorsed by
  Kingsmith, Xiaomi or Wi-linktech.
