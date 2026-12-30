@const-start

; Minimum input voltage, stop logging when voltage drops lower
(def vin-min 18)

; Local data to log, in the format of lib_sdlog
(def loglist-local '(
        ("Last Update s"                 (get-var (secs-since can-last-activity-time)))
        ("Input Voltage" "V"             (get-var vin))
        ("Current" "A"                  (get-var tot-current))
        ("Current In" "A"               (get-var bat-current))
        ("Duty"                         (get-var duty-cycle-now))
        ("Temp Fet" "degC" 1            (get-var fet-temp-filtered))
        ("Temp Motor" "degC" 1          (get-var motor-temp-filtered))
        ("kmh_vesc" "km/h" "Speed VESC" (get-var speed))
        ("roll"                         (get-var roll-angle))
        ("pitch"                        (get-var pitch-angle))
        ("fault"                        (get-var fault-code))
        ("ADC1" "V"                     (get-var footpad-adc1-t))
        ("ADC2" "V"                     (get-var footpad-adc2-t))
))

; Messages of the library
(defun sdlog-report (kind text)
    (match kind
        (msg (send-msg text))
        (warn (dbg-warn text))
        (error (dbg-err text))
        (_ (dbg DBG-SDLOG text))))

(defun start-log (append-gnss rate) (sdlog-start loglist-local rate (= append-gnss 1)))

; Voltage monitor thread that stops logging if the voltage drops too low
(defun logger-monitor () {
    (loopwhile t {
        (var low-vin (and (< vin vin-min) (!= vin -1)))
        (var no-card (and sdlog-running (= (second (f-fatinfo)) 0)))
        (if (or low-vin no-card) {
            (if sdlog-running
                (dbg-warn (if low-vin
                    (str-merge "sdlog stop, vin " (str-from-n (to-float vin) "%.1f"))
                    "sdlog stop, no SD card")))
            (sdlog-stop)
        })
        (sleep 1.0)
    })
})

(defun log-loop () {
    (sleep 10)
    (spawn 40 logger-monitor)
    (if (get-config 'log-enabled)
        (start-log
            (get-config 'log-append-gnss)
            (get-config 'log-rate)
    ))
})
@const-end