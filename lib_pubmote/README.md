# Pubmote

Receiver for the [Pubmote](https://github.com/techfoundrynz/Pubmote) remote on a VESC Express: pairing, stick input and telemetry, over ESP-NOW or Bluetooth. Written in LispBM. [Float Accessories](../float_accessories/README.md) uses it.

This folder is not a package. Copy it next to your package, or add this repository as a submodule.

## Import

VESC Tool ignores imports inside imported files, so all lines must be in your main `.lisp` file. Keep this order and adjust the paths:

```clj
(import "../lib_pubmote/pubmote-consts.lisp" 'pubmote-consts)
(import "../lib_pubmote/pubmote-vars.lisp" 'pubmote-vars)
(import "../lib_pubmote/pubmote-utils.lisp" 'pubmote-utils)
(import "../lib_pubmote/pubmote.lisp" 'pubmote)

(read-eval-program pubmote-consts)
(read-eval-program pubmote-vars)
(read-eval-program pubmote-utils)
(read-eval-program pubmote)
```

Every name starts with `pubmote-` or `PUBMOTE_`.

## Example

A complete receiver. It keeps its settings in the EEPROM and prints the stick position.

```clj
; Settings in RAM, as the secret code is read for every packet
(def cfg (list
    (cons 'pubmote-enabled 1)
    (cons 'pubmote-loop-delay 30)
    (cons 'pubmote-secret-code (or (eeprom-read-i 0) -1))
    (cons 'pubmote-remote-mac-a (or (eeprom-read-i 1) -1))
    (cons 'pubmote-remote-mac-b (or (eeprom-read-i 2) 0))))

(defun cfg-get (key) (assoc cfg key))
(defun cfg-set (key value) (setassoc cfg key value))
(defun cfg-save () {
    (eeprom-store-i 0 (cfg-get 'pubmote-secret-code))
    (eeprom-store-i 1 (cfg-get 'pubmote-remote-mac-a))
    (eeprom-store-i 2 (cfg-get 'pubmote-remote-mac-b))
})

(defun on-control (jsy jsx bt-c bt-z is-rev)
    (print (list "stick" jsy jsx "button" bt-c)))

; fault pitch roll state footpad V erpm m/s A duty phase battery m degC degC odometer SoC
(defun telemetry ()
    (list 0 0.0 0.0 1 0 50.4 0 0.0 0.0 0.0 0.0 0.0 0.0 25.0 25.0 0 0.8))

(pubmote-setup (list
    (cons 'vehicle-type PUBMOTE_VEHICLE_ONEWHEEL)
    (cons 'on-control on-control)
    (cons 'get-telemetry telemetry)
    (cons 'get-config cfg-get)
    (cons 'set-config cfg-set)
    (cons 'save-config cfg-save)
    (cons 'log (fn (level text) (if (< level PUBMOTE_LOG_DEBUG) (print text))))
    (cons 'log-active (fn () nil))))

(defun event-handler ()
    (loopwhile t
        (recv
            ((event-esp-now-rx (? src) (? des) (? data) (? rssi)) (pubmote-rx src des data rssi))
            ((event-data-rx . (? data))
                (if (= (bufget-u8 data 0) PUBMOTE_MAGIC) (pubmote-ble-rx data)))
            (_ nil))))

(event-register-handler (spawn event-handler))
(event-enable 'event-esp-now-rx)
(event-enable 'event-data-rx)
(spawn pubmote-loop)
```

Float Accessories is a larger example: `float_accessories.lisp` has the setup and restarts threads that crash, `lib/utils.lisp` the event handler, `lib/commands.lisp` passes app data on, and `ui.qml.in` has the page for pairing.

## Pairing

1. Start pairing on the remote and run `(pubmote-pair code)` with the code it shows.
2. The state changes from `PUBMOTE_PAIR_IDLE` (0) to `PUBMOTE_PAIR_INITIATED` (1), and to `PUBMOTE_PAIR_BONDING` (2) once the remote has answered.
3. When both show the same code, run `(pubmote-pair -1)` to accept, or `(pubmote-pair -2)` to reject.

After 60 s without an answer it rejects by itself. `on-pairing-state` gets every change, for example to show it on a page.

## Setup

`(pubmote-setup options)` takes a list of `(key . value)` pairs. Call it before `pubmote-loop`. All keys are optional, but without `get-config` the loop does not start.

| Key | Value |
| --- | --- |
| `vehicle-type` | `PUBMOTE_VEHICLE_UNSPECIFIED` (default), `_ONEWHEEL`, `_ESKATE`, `_SCOOTER` or `_EUC`. The remote gets it. |
| `on-control` | `(fn (jsy jsx bt-c bt-z is-rev))`, called for every stick packet. The stick is -1.0 to 1.0. Keep it short. |
| `on-lights` | `(fn (mask values ride idle status))`, for the lights page of the remote, see [Lights](#lights) |
| `on-lock` | `(fn (seq action))`, to lock the board with the remote, see [Lock](#lock) |
| `get-telemetry` | `(fn ())`, returns the list below |
| `get-config` | `(fn (key))`, returns a setting. Also called for every packet, so it must be fast. |
| `set-config` | `(fn (key value))`, changes a setting |
| `save-config` | `(fn ())`, stores the settings after pairing |
| `on-pairing-state` | `(fn (state))`, state is `PUBMOTE_PAIR_*` |
| `send-msg` | `(fn (text))`, message for the user. Printed if not set. |
| `log` | `(fn (level text))`, see [Log](#log). Silent if not set. |
| `log-active` | `(fn ())`, `nil` skips building debug messages. Without it they are all built. |
| `wifi-channel-lock` | `'off` if you manage Wi-Fi yourself, see [Wi-Fi](#wi-fi) |

Settings:

| Key | Value |
| --- | --- |
| `pubmote-enabled` | 1, or 0 to ignore the remote and send nothing |
| `pubmote-loop-delay` | Telemetry rate in Hz. Below 1 it uses 30. |
| `pubmote-secret-code` | Pairing code, set by the library |
| `pubmote-remote-mac-a`, `pubmote-remote-mac-b` | Address of the remote, set by the library. `mac-a` is -1 when not paired, and 0 when paired over Bluetooth. |

Store the last three as 32 bit integers. They are the only ones that the library changes, so `save-config` only has to store these.

Telemetry, in this order:

| # | Value |
| --- | --- |
| 0 | Fault code |
| 1, 2 | Pitch and roll in degrees |
| 3 | State, as in Refloat |
| 4 | Footpad: 0 off, 1 left, 2 right, 3 both |
| 5 | Input voltage |
| 6 | ERPM |
| 7 | Speed in m/s |
| 8 | Motor current in A |
| 9 | Duty cycle, -1.0 to 1.0 |
| 10, 11 | Motor and battery current as a part of their limits, -1.0 to 1.0, negative when braking |
| 12 | Distance in m |
| 13, 14 | Controller and motor temperature in °C |
| 15 | Odometer in m |
| 16 | Battery level, 0.0 to 1.0 |

## Lights

The remote has a page for the lights of the board. It calls `on-lights` once per second while it is open, and for every change:

| Argument | Value |
| --- | --- |
| `mask` | What to change: 1 lights, 2 high beam, 4 riding brightness, 8 idle brightness, 16 brightness of the status bar. 0 only reads. |
| `values` | 1 lights on, 2 high beam on |
| `ride`, `idle`, `status` | Brightness in percent |

Return a list with the state after the change:

| # | Value |
| --- | --- |
| 0 | Sum of: 1 lights on, 2 high beam on, 4 the board has lights, 8 it has a high beam, 16 something else sets the brightness now, 32 it has a status bar |
| 1, 2, 3 | Riding, idle and status bar brightness in percent, as used now |
| 4 | Highest brightness in percent. 0 with 16 above: the brightness is not known, and the remote shows none. |

A lost answer makes the remote ask again with the same values, up to five times within half a second. So return nil while a change still has to be confirmed.

## BMS

The remote has a page for the values of a BMS. It calls `get-bms` once per second while it is open, with 255 or with a cell index. For 255 return a list of whole numbers:

| # | Value |
| --- | --- |
| 0 | Number of cells, 0 without a BMS |
| 1 | Sum of: 1 the values are fresh, 2 charging, 4 balancing, 8 temperature fault, 16 empty, 32 overcharged, 64 the current is known |
| 2 | State of charge in percent |
| 3 | Pack voltage in 0.01 V |
| 4 | Current in 0.1 A, negative while charging |
| 5, 6 | Lowest and highest cell in mV |
| 7, 8 | Hottest cell and the BMS itself in °C, -128 if unknown |

For an index return the voltages of the cells from there on in mV, 24 at most. Add 32768 for a cell that is balancing.

## Lock

The remote can lock the board. It calls `on-lock` with two arguments:

| Argument | Value |
| --- | --- |
| `seq` | Number of the request. A lost answer makes the remote ask again with the same one. |
| `action` | 0 only reads, 1 locks, 2 unlocks, 3 stops the alarm and keeps the lock |

Return 0 for unlocked, 1 for locked, 2 for a warning because the board was moved, 3 for an alarm, 4 if the board is disabled for another reason, 6 while riding, 7 for locked after an alarm, and 255 if there is no vehicle. Return nil while the state is changing.

## Functions

| Function | Use |
| --- | --- |
| `(pubmote-loop)` | Sends telemetry and handles pairing. Run it in its own thread. To stop it, set `pubmote-exit-flag` to `t`. It is `nil` again once the loop has stopped. |
| `(pubmote-rx src des data rssi)` | Pass it every `event-esp-now-rx` |
| `(pubmote-ble-rx data)` | Pass it app data that starts with `PUBMOTE_MAGIC` |
| `(pubmote-pair code)` | 0 or more: start pairing with this code. -1: accept. -2: reject, stop or unpair. |
| `(pubmote-connected)` | 1 if a packet arrived in the last second, else 0 |

`pubmote-version` has the version of the remote once `pubmote-version-received` is `t`. `pubmote-loop-ticks` counts the rounds of the loop. You may reset it.

## Log

| Level | For |
| --- | --- |
| `PUBMOTE_LOG_ERROR` | Not used yet |
| `PUBMOTE_LOG_WARN` | Problems that the user should see |
| `PUBMOTE_LOG_INFO` | Pairing, Wi-Fi channel and version of the remote |
| `PUBMOTE_LOG_DEBUG` | Details. Most that could come with every packet are limited to one every 2 s |

## Wi-Fi

ESP-NOW only works while both sides are on the same channel. If the Express is set to station mode but is not connected, it searches all channels. So the library stops this search on the first packet of the remote, and starts it again 10 s after the last one. A connection to an access point stays as it is.

With `'off` it never does this, and the remote can lose the link while the Express searches.

## Good to know

- Handle an error in your event handler with `trap`, or it stops and the stick with it.
- ESP-NOW needs Wi-Fi turned on, as station or access point. Without it only Bluetooth works.
- Over Bluetooth the remote uses the connection of the Express for apps. Your own app data must not start with `PUBMOTE_MAGIC` (169).
- The telemetry list is that of receiver API version 2. The remote learns the version when it connects.
- `pubmote-vars.lisp` creates its mutex and the throttle list before `@const-start` on purpose. They are changed in place and cannot be in flash.
