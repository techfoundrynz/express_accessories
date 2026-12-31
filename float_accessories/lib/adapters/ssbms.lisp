@const-start

; SSBMS / XJBMS backends over lib_ssbms: registration, settings and publishing. Both
; transports use the same library core under their own backend IDs.

; Backend ID publishing through the core, set by the transport's loop.
(def ssbms-source BMS-BACKEND-SSBMS-UART)

(defun ssbms-active ()
    (bms-backend-active ssbms-source))

; A complete snapshot. Voltages in V, temperatures in degrees C, current negative
; while charging. The flags are described in the library's README.
(defun ssbms-on-data (total lowest highest mosfet t1 t2 current flags) {
    (var charging (!= (bitwise-and flags 0x80000) 0))
    (var allowed (= (bitwise-and flags 0xA91) 0))
    (bms-publish-value ssbms-source 'bms-cell-num ssbms-cell-count)
    (looprange i 0 ssbms-cell-count {
        (bms-publish-indexed ssbms-source 'bms-v-cell i (/ (ssbms-reg ssbms-cells i) 1000.0))
        ; A global balancing flag cannot identify individual balancing cells.
        (bms-publish-indexed ssbms-source 'bms-bal-state i 0)
    })
    (bms-publish-value ssbms-source 'bms-v-tot total)
    (bms-publish-value ssbms-source 'bms-v-cell-min lowest)
    (bms-publish-value ssbms-source 'bms-v-cell-max highest)
    ; The BMS has no SoC register. Estimate from the lowest cell and the local
    ; Cell Type curve, independent of the vehicle integration's SOC Estimator.
    (bms-publish-value ssbms-source 'bms-soc (/ (estimate-soc lowest voltage-curve) 100.0))
    (bms-publish-value ssbms-source 'bms-v-charge (if charging total 0.0))
    (bms-publish-value ssbms-source 'bms-i-in current)
    (bms-publish-value ssbms-source 'bms-i-in-ic current)
    (bms-publish-value ssbms-source 'bms-temp-adc-num 2)
    (bms-publish-indexed ssbms-source 'bms-temps-adc 0 t1)
    (bms-publish-indexed ssbms-source 'bms-temps-adc 1 t2)
    (bms-publish-value ssbms-source 'bms-temp-ic mosfet)
    (bms-publish-value ssbms-source 'bms-temp-cell-max (max t1 t2))
    (bms-publish-value ssbms-source 'bms-chg-allowed (if allowed 1 0))
    (bms-publish-status ssbms-source
        (if (!= (bitwise-and flags 0xA00) 0) 1 0)
        (!= (bitwise-and flags 0x80) 0) (!= (bitwise-and flags 1) 0) nil charging)
    (bms-publish-info ssbms-source 'charge-state (if allowed 1 0))
    (bms-publish-info ssbms-source 'balancing (!= (bitwise-and flags 0x800000) 0))
    (bms-mark-received ssbms-source)
    (bms-broadcast ssbms-source charging (!= (bitwise-and flags 0x800000) 0) allowed)
})

; A new session starts without leftover counters/metadata from a previously
; selected BMS.
(defun ssbms-on-link (up)
    (if up {
        (bms-set-freshness ssbms-source SSBMS-STALE-SECONDS)
        (bms-publish-value ssbms-source 'bms-can-id (can-local-id))
        (loopforeach field '(bms-ah-cnt bms-wh-cnt bms-ah-cnt-chg-total
            bms-wh-cnt-chg-total bms-ah-cnt-dis-total bms-wh-cnt-dis-total
            bms-temp-hum bms-hum bms-pres bms-soh bms-data-version)
            (bms-publish-value ssbms-source field 0))
    } (bms-reset-status)))

; ---- UART ----------------------------------------------------------------

(defunret ssbms-uart-init () {
    (var rx (get-config 'ssbms-uart-rx-pin))
    (var tx (get-config 'ssbms-uart-tx-pin))
    (if (or (< rx 0) (< tx 0) (= rx tx)) {
        (dbg-warn "SSBMS UART: set distinct RX and TX pins")
        (return nil)
    })
    ; Firmware uart-read/write have one global UART owner. NMEA uses that same
    ; interface even on another port; u-blox on a different port is independent.
    (if (and (= (get-config 'gnss-enabled) 1)
             (or (= (get-config 'gnss-uart-num) SSBMS-UART)
                 (= (get-config 'gnss-type) 1))) {
        (dbg-warn "SSBMS UART: conflicts with GNSS configuration")
        (return nil)
    })
    (if (not (ssbms-active)) (return nil))
    (ssbms-uart-start rx tx)
    (if (not ssbms-uart-open) (dbg-warn "SSBMS UART: start failed"))
    (return ssbms-uart-open)
})

(defun ssbms-uart-loop () {
    (setq ssbms-source BMS-BACKEND-SSBMS-UART)
    (if (ssbms-uart-init) {
        (ssbms-begin)
        (loopwhile (ssbms-active) (ssbms-cycle))
    })
})

(bms-register BMS-BACKEND-SSBMS-UART ssbms-uart-loop (fn () nil) ssbms-uart-cleanup
    (fn (command value) nil) (fn () 0))

; ---- BLE -----------------------------------------------------------------

; The pinned peer in packed form, or nil to stay idle until explicit selection.
(defun ssbms-ble-pinned ()
    (blec-saved-peer (get-config 'ssbms-ble-paired-address-a) (get-config 'ssbms-ble-paired-address-b)))

; t when the write stuck: set-config refuses writes in test mode.
(defun ssbms-ble-store (a b) {
    (set-config 'ssbms-ble-paired-address-a a)
    (set-config 'ssbms-ble-paired-address-b b)
    (and (= (get-config 'ssbms-ble-paired-address-a) a) (= (get-config 'ssbms-ble-paired-address-b) b) (ext-facfg-store))
})

(defun ssbms-ble-log-active () (dbg-active DBG-BMS))
(defun ssbms-ble-log (warn text) (if warn (dbg-warn text) (dbg DBG-BMS text)))

(bms-register BMS-BACKEND-SSBMS-BLE (fn () {
        (setq ssbms-source BMS-BACKEND-SSBMS-BLE)
        (ssbms-ble-loop)
    }) (fn () nil) ssbms-ble-cleanup
    (fn (command value) nil) (fn () 0))

@const-end
