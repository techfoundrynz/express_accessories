@const-start

; SSBMS / XJBMS core shared by the UART (ssbms-uart.lisp) and BLE
; (ssbms-ble.lisp) transports, which use the same frames. The host defines
; ssbms-active, ssbms-on-data and ssbms-on-link, see README.md.
; Protocol source: Indy Speed Control 3.8 reverse-engineering spec, 2026-10-31.
; ext-ssbms-request and ext-ssbms-scan own bounded CRC/frame scanning, natively or
; from ssbms-frames.lisp; no protection-register writes.
(def SSBMS-POLL-SECONDS 0.5)
(def SSBMS-STALE-SECONDS 3.0)
(def ssbms-rx nil)
(def ssbms-tx nil)
(def ssbms-cells nil)
(def ssbms-status nil)
(def ssbms-cell-count 0)
(def ssbms-last-snapshot 0)
; Transport read: (reg count destination) -> t once a valid reply is copied.
(def ssbms-transport-read nil)

(defun ssbms-alloc () {
    (setq ssbms-rx (bufcreate 256))
    (setq ssbms-tx (bufcreate 8))
    (setq ssbms-cells (bufcreate 71))
    (setq ssbms-status (bufcreate 39))
})

; Core state only; transports close their own link first.
(defun ssbms-cleanup () {
    (setq ssbms-transport-read nil)
    (if ssbms-rx (free ssbms-rx))
    (if ssbms-tx (free ssbms-tx))
    (if ssbms-cells (free ssbms-cells))
    (if ssbms-status (free ssbms-status))
    (setq ssbms-rx nil)
    (setq ssbms-tx nil)
    (setq ssbms-cells nil)
    (setq ssbms-status nil)
    (setq ssbms-cell-count 0)
})

(defun ssbms-read (reg count destination)
    (and ssbms-transport-read (ssbms-transport-read reg count destination)))

(defun ssbms-reg (frame index) (bufget-u16 frame (+ 5 (* 2 index))))
(defun ssbms-temperature (index) (- (* (ssbms-reg ssbms-status index) 0.1) 273.15))

; Report only complete cell+status cycles, never discovery or half a snapshot.
(defunret ssbms-publish () {
    (if (not (ssbms-active)) (return nil))
    (var total 0.0)
    (var lowest 100.0)
    (var highest 0.0)
    (looprange i 0 ssbms-cell-count {
        (var voltage (/ (ssbms-reg ssbms-cells i) 1000.0))
        ; Reject impossible telemetry before the host sees any of it.
        (if (> voltage 5.0) (return nil))
        (setq total (+ total voltage))
        (if (< voltage lowest) (setq lowest voltage))
        (if (> voltage highest) (setq highest voltage))
    })
    (var mosfet (ssbms-temperature 0))
    (var t1 (ssbms-temperature 1))
    (var t2 (ssbms-temperature 2))
    (loopforeach temperature (list mosfet t1 t2)
        (if (or (< temperature -100.0) (> temperature 200.0)) (return nil)))
    (var flags (+ (shl (ssbms-reg ssbms-status 12) 16) (ssbms-reg ssbms-status 13)))
    ; Register 7 is charging current, not a discharge-current measurement.
    ; VESC convention is negative charging. Ignore its value when not charging.
    (var current (if (!= (bitwise-and flags 0x80000) 0) (- (/ (abs (bufget-i16 ssbms-status 19)) 1000.0)) 0.0))
    (setq ssbms-last-snapshot (systime))
    (ssbms-on-data total lowest highest mosfet t1 t2 current flags)
    (return t)
})

(defun ssbms-poll () {
    (if (= ssbms-cell-count 0)
        (if (ssbms-read 0x0200 1 ssbms-status) {
            (var count (bitwise-and (ssbms-reg ssbms-status 0) 255))
            (if (and (>= count 12) (<= count 32)) (setq ssbms-cell-count count))
        }))
    (if (> ssbms-cell-count 0)
        (if (and (ssbms-read 0x0020 ssbms-cell-count ssbms-cells)
                 (ssbms-read 0x0000 16 ssbms-status))
            (ssbms-publish)))
    (if (> (secs-since ssbms-last-snapshot) SSBMS-STALE-SECONDS) {
        (ssbms-on-link nil)
        (setq ssbms-cell-count 0)
    })
})

; Shared session start once a transport is open: fresh snapshot timer.
(defun ssbms-begin () {
    (setq ssbms-cell-count 0)
    (setq ssbms-last-snapshot (systime))
    (ssbms-on-link t)
})

; One poll cycle, padded to SSBMS-POLL-SECONDS while staying cancellable.
(defun ssbms-cycle () {
    (var cycle-start (systime))
    (ssbms-poll)
    (loopwhile (and (ssbms-active) (< (secs-since cycle-start) SSBMS-POLL-SECONDS))
        (sleep 0.02))
})

@const-end
