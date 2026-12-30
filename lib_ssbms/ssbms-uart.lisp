@const-start

; SSBMS / XJBMS UART transport: 115200 8N1 over the core in ssbms.lisp.
(def SSBMS-UART 1)
(def SSBMS-UART-BAUD 115200)
(def ssbms-uart-open nil)

; Open the UART. t when it started; ssbms-uart-cleanup closes it.
(defun ssbms-uart-start (rx tx) {
    (ssbms-alloc)
    (setq ssbms-transport-read ssbms-uart-read)
    (setq ssbms-uart-open (uart-start SSBMS-UART rx tx SSBMS-UART-BAUD))
})

; One request in flight. Accumulate fragmented reads, skip noise/bad CRCs and
; unrelated or wrong-sized replies. A timeout discards the partial transaction.
; All UART reads are bounded and nonblocking so cancellation stays prompt.
(defunret ssbms-uart-read (reg count destination) {
    (if (not (ssbms-active)) (return nil))
    ; Drain at most the firmware's 512-byte RX ring before issuing a new read.
    (looprange i 0 2 (uart-read ssbms-rx 256 0 nil 0))
    (ext-ssbms-request ssbms-tx reg count)
    (if (not (uart-write ssbms-tx)) (return nil))
    (var started (systime))
    (var used 0)
    (loopwhile (and (ssbms-active) (< (secs-since started) 0.3) (< used 256)) {
        (setq used (+ used (uart-read ssbms-rx (if (< used 192) 64 (- 256 used)) used nil 0)))
        (var offset (ext-ssbms-scan ssbms-rx used reg count))
        (if (and (>= offset 0) (ssbms-active)) {
            (bufcpy destination 0 ssbms-rx offset (+ 7 (* 2 count)))
            (return t)
        })
        (sleep 0.005)
    })
    (return nil)
})

(defun ssbms-uart-cleanup () {
    (if ssbms-uart-open (uart-stop))
    (setq ssbms-uart-open nil)
    (ssbms-cleanup)
})

@const-end
