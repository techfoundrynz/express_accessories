# Bluetooth client

Lets several scripts of a VESC Express package connect to other Bluetooth devices at the same time. The firmware has one queue for the events of all connections, and only one scan or connection attempt can run. This library sends each event to its owner, lets owners take turns, and turns the steps of a connection into simple calls that wait for a result. Written in LispBM. [Float Accessories](../float_accessories/README.md) uses it for SSBMS.

This folder is not a package. Copy it next to your package, or add this repository as a submodule.

Needs firmware with the `ble-client-*` functions, and VESC Express > Bluetooth > LispBM role set to Client or Client and server. Do not use `ble-client-event`, `ble-client-scan` or `ble-client-connect` next to it.

## Example

Reads the battery level of a sensor.

```clj
(import "../lib_ble_client/ble-client.lisp" 'ble-client)
(read-eval-program ble-client)

(def running t)
(def battery -1)

(defun read-battery (conn) {
    (var found (blec-service 'sensor conn (fn (uuid) (blec-uuid16 uuid 0x180F)) 5.0))
    (if found (loopforeach c (ix found 1)
        (if (blec-uuid16 (ix c 4) 0x2A19) {
            (var data (blec-read 'sensor conn (ix c 1) nil 5.0))
            (if data (setq battery (bufget-u8 data 0)))
        })))
})

(defun connect-sensor () {
    (var peer (blec-find 'sensor 5000 'link
        (fn (packed adv) (eq (blec-adv-name adv) "My sensor"))
        (fn () nil) ""))
    (var conn (if peer (blec-open-link 'sensor peer 10000) nil))
    (if conn {
        (read-battery conn)
        (blec-drop 'sensor conn)
    })
})

(def problem (blec-problem))
(if problem (print problem)
    (if (blec-start) {
        (blec-open 'sensor (fn () running))
        (connect-sensor)
        (blec-release 'sensor)
    }))
```

VESC Tool ignores imports inside imported files, so the import must be in your main `.lisp` file. Every name starts with `blec-` or `BLEC-`.

## Functions

`owner` is a symbol of your choice, one for each script. Times are in seconds, except `ms`. Functions that wait return `nil` when they fail. `(assoc blec-errors owner)` then has the reason, for example `(connect 9)` or `(ble-connect-result timeout)`.

| Function | Use |
| --- | --- |
| `(blec-problem)` | `nil` if Bluetooth is ready, else a text with what to do |
| `(blec-role)` | The LispBM role: 0 disabled, 1 server, 2 client, 3 both, -1 unknown |
| `(blec-start)` | Call once before the rest. `t` if it worked. |
| `(blec-open owner alive)` | Register. All waiting stops when `(alive)` returns `nil`. |
| `(blec-release owner)` | Stop everything of this owner and close its links |
| `(blec-find owner ms 'link matcher stop "")` | Scan until `(matcher packed-address advertisement)` returns `t`. Returns `(address type)`. `(stop)` returns `t` to end it early. |
| `(blec-find owner ms 'list matcher stop tag)` | Sends `tag a b rssi name` to the page with `send-data` for each match. Returns their number, or -2 if another owner is scanning. |
| `(blec-open-link owner peer ms)` | Connect to the result of `blec-find`. Returns the connection. |
| `(blec-linked owner conn)` | `t` while connected and no event was lost |
| `(blec-mtu owner conn seconds)` | Negotiate a larger MTU and return it |
| `(blec-service owner conn predicate seconds)` | Find the service for which `(predicate uuid)` returns `t`. Returns `(service characteristics)`. |
| `(blec-read owner conn handle long-read seconds)` | Read a value |
| `(blec-notify owner conn characteristics handle last seconds)` | Turn on notifications. `last` is the last handle of the service. |
| `(blec-event owner)` | The next event of this owner or `nil`, such as `(ble-notification handle status data indication)` |
| `(blec-drop owner conn)` | Disconnect |

A service is `(kind first-handle last-handle uuid)`. A characteristic is `(kind handle declaration properties uuid)`. Write with `ble-client-write` of the firmware.

To remember a device, `(blec-pack address type)` puts its address in a buffer of two 32 bit integers and `(blec-saved-peer a b)` turns them back into one, or `nil` if they are 0. Compare buffers with `blec-bytes-eq`. `blec-select` and `blec-report` send such an address to the page.
