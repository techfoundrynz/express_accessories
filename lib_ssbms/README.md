# SSBMS / XJBMS

Reads an SSBMS or XJBMS battery management system from a VESC Express, over UART or Bluetooth: cell voltages, temperatures, charging current and status. It only reads, it cannot change settings of the BMS. Written in LispBM. [Float Accessories](../float_accessories/README.md) uses it.

This folder is not a package. Copy it next to your package, or add this repository as a submodule.

The protocol comes from reverse engineering. The scale of the values and the sign of the current are not confirmed on a real BMS yet.

## Example

Your package defines three functions: `ssbms-active`, `ssbms-on-data` and `ssbms-on-link`. This part is the same for UART and Bluetooth:

```clj
(import "../lib_ssbms/ssbms.lisp" 'ssbms)
(import "../lib_ssbms/ssbms-frames.lisp" 'ssbms-frames)
(read-eval-program ssbms)
(read-eval-program ssbms-frames)

(def running t)
(defun ssbms-active () running)

(defun ssbms-on-data (total lowest highest mosfet t1 t2 current flags)
    (print (list "Pack V" total "lowest cell V" lowest "degC" t1 "A" current)))

(defun ssbms-on-link (up)
    (if (not up) (print "No BMS data")))
```

VESC Tool ignores imports inside imported files, so all imports must be in your main `.lisp` file. Every name starts with `ssbms-` or `SSBMS-`, except `ext-ssbms-request` and `ext-ssbms-scan` in `ssbms-frames.lisp`. Leave that file out if your package has native functions with these names, as Float Accessories does.

### UART

Connect RX of the ESP to TX of the BMS and the other way around. This uses pins 8 and 9.

```clj
(import "../lib_ssbms/ssbms-uart.lisp" 'ssbms-uart)
(read-eval-program ssbms-uart)

(spawn (fn () {
    (if (ssbms-uart-start 8 9) {
        (ssbms-begin)
        (loopwhile (ssbms-active) (ssbms-cycle))
    })
    (ssbms-uart-cleanup)
}))
```

It uses UART 1 at 115200 baud. The firmware has one UART for `uart-read` and `uart-write`, so nothing else can use these, and a GNSS receiver cannot use UART 1.

### Bluetooth

Needs [lib_ble_client](../lib_ble_client/README.md) and its Bluetooth settings. It only connects to a BMS that was selected before, so it never reads the battery of someone else.

```clj
(import "../lib_ble_client/ble-client.lisp" 'ble-client)
(import "../lib_ssbms/ssbms-ble.lisp" 'ssbms-ble)
(read-eval-program ble-client)
(read-eval-program ssbms-ble)

; The selected BMS. Keep these in your settings.
(def bms-a 0)
(def bms-b 0)
(defun ssbms-ble-pinned () (blec-saved-peer bms-a bms-b))
(defun ssbms-ble-store (a b) {
    (setq bms-a a)
    (setq bms-b b)
    t
})

(defun ssbms-ble-log (warn text) (if warn (print text)))
(defun ssbms-ble-log-active () nil)

(spawn (fn () {
    (ssbms-ble-loop)
    (ssbms-ble-cleanup)
}))
```

The page sends `(ssbms-ble-request-scan)` to search for 5 seconds, `(ssbms-ble-select a b)` to select a BMS from the results, and `(ssbms-ble-select 0 0)` to forget it. Send `a` and `b` with `i32` after the number, for example `(ssbms-ble-select 5i32 6i32)`, because LispBM only keeps 28 bits of a plain number. It gets these texts:

| Text | Meaning |
| --- | --- |
| `ssbms-found a b rssi name` | A BMS found by the scan |
| `ssbms-scan-done count` | The scan ended. -1: not running, -2: scan failed or busy. |
| `ssbms-ble-selected ok a b` | `ok` is 1 if the selection was saved |
| `ssbms-ble-progress phase text` | 0 stopped or failed, 1 to 5 connecting, 6 connected |
| `ssbms-ble-link connected a b rssi` | Every second while connected, and once with zeros after that |

## Functions you define

| Function | Called |
| --- | --- |
| `(ssbms-active)` | Very often. Return `nil` to stop. |
| `(ssbms-on-data total lowest highest mosfet t1 t2 current flags)` | About twice per second, after a complete and valid reading. Voltages in V, temperatures in °C, charging current in A (negative, 0 when not charging). |
| `(ssbms-on-link up)` | With `t` when reading starts, and with `nil` when there was no data for 3 seconds. The `nil` can repeat. |
| `(ssbms-ble-pinned)` | Bluetooth only. The selected BMS from `blec-saved-peer`, or `nil`. |
| `(ssbms-ble-store a b)` | Bluetooth only. Save the selected BMS. Return `t` if it worked. |
| `(ssbms-ble-log warn text)` | Bluetooth only. A text for the log. `warn` is `t` for problems. |
| `(ssbms-ble-log-active)` | Bluetooth only. Return `t` to also log every device found. |

In `ssbms-on-data`, `ssbms-cell-count` is the number of cells and `(ssbms-reg ssbms-cells i)` is the voltage of cell `i` in mV. `flags` has these bits:

| Bits | Meaning |
| --- | --- |
| `0x80000` | Charging |
| `0x800000` | Balancing |
| `0xA91` | Any of them set: charging is not allowed |
| `0xA00` | Temperature fault |
| `0x80` | Battery empty |
| `0x1` | Overcharged |
