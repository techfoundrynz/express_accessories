# SD log

Logs values to the SD card of a VESC Express, a fixed number of times per second. VESC Tool can open the logs. Written in LispBM, based on the logger of [LogUI](https://github.com/vedderb/vesc_pkg/tree/main/logui). [Float Accessories](../float_accessories/README.md) uses it.

LogUI is a complete package with its own settings and page. Use this library to log from your own package.

This folder is not a package. Copy it next to your package, or add this repository as a submodule.

## Example

```clj
(import "../lib_sdlog/sdlog.lisp" 'sdlog)
(read-eval-program sdlog)

; The library calls this with its messages
(defun sdlog-report (kind text)
    (if (not (eq kind 'debug)) (print text)))

(def esc-id 10)
(def fields '(
    ("Input Voltage" "V" (canget-vin esc-id))
    ("rpm" "" "ERPM" 0 (canget-rpm esc-id))
    ("Battery" "%" 1 (* 100.0 (get-bms-val 'bms-soc)))
))

(sdlog-start fields 10 false)

; Stop in time when the battery is disconnected
(spawn (fn () (loopwhile t {
    (if (and sdlog-running (< (canget-vin esc-id) 18.0)) (sdlog-stop))
    (sleep 1.0)
})))
```

VESC Tool ignores imports inside imported files, so the import must be in your main `.lisp` file. Every name starts with `sdlog-`.

## Fields

A field is a list. Only the last entry is needed, but the order is fixed:

`(key unit name precision is-relative is-time value)`

| Entry | Value |
| --- | --- |
| `key`, `unit`, `name` | Strings. The name is the key if not set. |
| `precision` | Number of decimals, 2 if not set |
| `is-relative` | `true` to show changes since the start |
| `is-time` | `true` if the value is a time |
| `value` | Lisp to run for every line. It must be a list, so write `(+ my-value 0)` for a variable. |

## Functions

| Function | Use |
| --- | --- |
| `(sdlog-start fields rate append-gnss)` | Start a log with `rate` lines per second. Stops a running log first. With `append-gnss` `true` it adds the position, and waits for one before it starts. |
| `(sdlog-stop)` | Stop the log |
| `sdlog-running` | `true` while a log runs |

You must define `(sdlog-report kind text)`. The kind is `'msg` for the user, `'warn`, `'error` or `'debug`.

An error in a value stops the log and is reported.
