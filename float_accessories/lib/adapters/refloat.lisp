@const-start

; Optional Float/Refloat protocol adapter. Core modules never call these names.
(def REFLOAT_MAGIC 101)
(def refloat-cmds '(
    (COMMAND_GET_INFO . 0)
    (COMMAND_GET_ALLDATA . 10)
    (COMMAND_LOCK . 12)
    (COMMAND_LIGHTS_CONTROL . 20)
    (COMMAND_LCM_POLL . 24)
    (COMMAND_LCM_LIGHT_INFO . 25)
    (COMMAND_LCM_LIGHT_CTRL . 26)
    (COMMAND_HUMIDITY . 51)
    (COMMAND_LIGHTS_CONTROL . 202) ; before Refloat 1.2
))

(def discover-can-id -1)
(def refloat-humidity nil)
(def refloat-last-rediscover 0)
(def refloat-generation -1)
(defun refloat-active ()
    (and (integration-is 1) (= refloat-generation integration-generation)))

; --- CAN discovery --------------------------------------------------------
;
; Staged cheapest-first, because can-ping blocks: it waits on a semaphore for up
; to 10 ms inside a lisp extension, and extensions run on the evaluator, so it
; stalls every lisp thread - not just this one. Sweeping 0..254 that way held the
; LED loop at 2-10 Hz for the first minute after boot, and an interleaved sleep
; does not help because the 10 ms is not ours to yield.
;
; So: stored id -> nodes already heard -> narrow ping scan -> full scan. Normally
; only the first two run and nothing blocks.

; Nodes that have sent a CAN status message. comm_can keeps that table
; anyway, so reading it costs nothing and blocks nobody. Trapped because it
; is the one extension here that a much older firmware might not have.
(defun refloat-can-devices-heard () {
    (var r (trap (can-list-devs)))
    (if (eq (ix r 0) 'exit-ok) (ix r 1) '())
})

; Blocking ping sweep - see the note above. Yields 20 ms between probes
; (rather than the old 5 ms) so the LED loop keeps a usable share while this
; runs; it only runs when passive discovery has already failed, so the extra
; wall-clock costs nothing in the common case.
(defun refloat-can-scan-range (from to) {
    (var found '())
    (looprange probe-id from to {
        (if (not (refloat-active)) (break))
        (if (can-ping probe-id) {
            (print (str-merge "Found CAN device at ID: " (str-from-n probe-id)))
            (setq found (append found (list probe-id)))
        })
        (sleep 0.02)
    })
    found
})

; Ask each candidate whether it runs the Float/Refloat package. The answer
; arrives asynchronously on the event thread (float-pkg-telemetry-rx), which
; is what sets can-id in the config - so all we do here is send and wait.
(defunret refloat-try-can-devices (ids) {
    (loopforeach id ids {
        (if (not (refloat-active)) (return nil))
        (setq discover-can-id id)
        (dbg DBG-CAN (str-merge "can probe " (str-from-n id "%d")))
        (refloat-send id (list (assoc refloat-cmds 'COMMAND_GET_ALLDATA) 3))
        (yield 500000)
        (if (not (refloat-active)) (return nil))
        (if (>= can-id 0) (return t))
    })
    (return nil)
})

; Shared tail of a successful discovery.
; float-pkg-telemetry-rx already prints "Float package found on CAN id N"
; when it acquires, so this stays quiet.
(defunret refloat-finish-can-init (original-can-id) {
    (if (not (refloat-active)) (return 0))
    (var found (get-config 'can-id))
    (if (not-eq found original-can-id) (ext-facfg-store))
    (setq need-fetch-cells t)
    (setq need-fetch-limits t)
    (refloat-send found (list (assoc refloat-cmds 'COMMAND_HUMIDITY)))
    1
})

(defunret refloat-init-can () {
    (var original-can-id (get-config 'can-id ))
    (setq can-id -1)
    (var init-time (systime))

    ; Stage 1: the id that answered last time. One frame, no scanning.
    (if (>= original-can-id 0) {
        (dbg DBG-CAN (str-merge "can try stored id " (str-from-n original-can-id "%d")))
        (if (refloat-try-can-devices (list original-can-id))
            (return (refloat-finish-can-init original-can-id)))
    })

    ; Stage 2: passive. Free, and it covers the normal case. Polled for a few
    ; seconds because the ESC's first status message may not have arrived yet
    ; (it also catches an ESC that powers up slightly after this module).
    (loopwhile (and (refloat-active) (< (secs-since init-time) 5)) {
        (var heard (refloat-can-devices-heard))
        (if heard {
            (dbg DBG-CAN (str-merge "can heard " (to-str heard)))
            (if (refloat-try-can-devices heard)
                (return (refloat-finish-can-init original-can-id)))
        })
        (sleep 0.25)
    })

    (if (not (refloat-active)) (return 0))

    ; Stage 3: active scan - the last resort, because it stalls every lisp
    ; thread (see refloat-can-scan-range).
    (dbg-warn "can nothing heard, ping scanning")

    ; Low ids first: a controller id is nearly always small, and every
    ; probe costs ~10ms of frozen evaluator.
    (var scanned (refloat-can-scan-range 0 32))
    (if (refloat-try-can-devices scanned)
        (return (refloat-finish-can-init original-can-id)))
    (setq scanned (refloat-can-scan-range 32 254))
    (if (refloat-try-can-devices scanned)
        (return (refloat-finish-can-init original-can-id)))

    (return 0)
})

(defun refloat-send (can-id cmd) {
    (if (and (refloat-active) (>= can-id 0))
        (send-data (append (list REFLOAT_MAGIC) cmd) 2 can-id))
})


; ---- External LCM brightness --------------------------------------------
(def refloat-lcm-last-poll 0)
(def refloat-lights-cmd 20)
(def refloat-lcm-turn nil) ; The brightness is read next, not the switches

(defun refloat-lcm-changes () (if vehicle-lcm {
    (setq vehicle-lcm t)
    (setq refloat-lcm-turn t)
}))

(defun refloat-lcm-cmd () {
    (var bright vehicle-lcm-want)
    (setq vehicle-lcm-want nil)
    (refloat-lcm-changes)
    (cons (assoc refloat-cmds 'COMMAND_LCM_LIGHT_CTRL) bright)
})

; Refloat sets its own brightness with each switch, and none when off. The status bar
; stays on, and the lights come back as they were.
(defun refloat-switch-cmd (want) {
    (if (and vehicle-lcm (not-eq vehicle-lcm t) (not vehicle-lcm-want)
             (= (bitwise-and vehicle-lights 1) 1))
        (setq vehicle-lcm-on vehicle-lcm))
    (setq vehicle-lights-want nil)
    (setq vehicle-lcm-want (if (and vehicle-lcm-on (= (bitwise-and (ix want 0) 1) 1))
        (if (= (bitwise-and (ix want 1) 1) 1) vehicle-lcm-on (list 0 0 (ix vehicle-lcm-on 2)))))
    (refloat-lcm-changes)
    (append (list refloat-lights-cmd 0 0 0) want)
})

(defun poll-refloat-brightness () {
    (if (refloat-active) {
        (if (>= (secs-since refloat-lcm-last-poll) 0.1) {
            (setq refloat-lcm-last-poll (systime))
            (var want vehicle-lights-want)
            (refloat-send can-id (cond
                ((and (own-lights) (not want)) (list (assoc refloat-cmds 'COMMAND_LCM_POLL)))
                ; Does Refloat have LEDs?
                ((not vehicle-lights) (list (assoc refloat-cmds 'COMMAND_GET_INFO)))
                (want (refloat-switch-cmd want))
                (vehicle-lcm-want (refloat-lcm-cmd))
                ((and vehicle-lcm refloat-lcm-turn) {
                    (setq refloat-lcm-turn nil)
                    (list (assoc refloat-cmds 'COMMAND_LCM_LIGHT_INFO))
                })
                (t {
                    (setq refloat-lcm-turn t)
                    (list refloat-lights-cmd 0 0 0 0 0)
                })))
            ; At once, or the status bar flickers
            (if (and want vehicle-lcm-want) (refloat-send can-id (refloat-lcm-cmd)))
        })
    } {
        (lighting-release)
    })
})

(defun refloat-brightness-rx (data) {
    ; Disabled LCM returns only the header. A full reply has three percentages
    ; at 11..13; optional extension payload after those bytes is ignored.
    (if (and (refloat-active)
             (>= (buflen data) 14)
             (<= (bufget-u8 data 11) 100) (<= (bufget-u8 data 12) 100)
             (<= (bufget-u8 data 13) 100))
        (lighting-override 1 (/ (bufget-u8 data 11) 100.0)
            (/ (bufget-u8 data 12) 100.0) (/ (bufget-u8 data 13) 100.0))
        (lighting-release))
})

(defun refloat-acquire () {
    (if (< can-id 0) {
        (setq can-id discover-can-id)
        (set-config 'can-id can-id)
        (bms-note-can-source (get-bms-val 'bms-can-id))
        (setq need-fetch-cells t)
        (setq need-fetch-limits t)
        (print (str-merge "Float package found on CAN id " (str-from-n can-id)))
    })
})

(defun refloat-telemetry-rx (data) {
    (var mode (bufget-u8 data 2))
    ; Validate each wire format before reading any fields or marking it fresh.
    (if (= mode 69) {
        (if (>= (buflen data) 4) {
            (refloat-acquire)
            (vehicle-publish 1 (list 15 0 0 nil 0 0 -1 0 0 0 0 0 -1 0 0 -1
                0.0 0.0 0.0 (bufget-u8 data 3)))
        })
    } {
        (var required (cond ((= mode 3) 54) ((= mode 2) 40)
                            ((or (= mode 0) (= mode 1)) 33) (t 0)))
        (if (and (> required 0) (>= (buflen data) required)) {
            (var adc1 (/ (bufget-u8 data 11) 50.0))
            (var adc2 (/ (bufget-u8 data 12) 50.0))
            (var sw-byte (bufget-u8 data 10))
            (var sw (bitwise-and sw-byte 0x07))
            (if (= sw 2) (setq sw 3)
                (if (and (= sw 1) (> adc2 adc1)) (setq sw 2)))
            (var voltage (/ (bufget-i16 data 22) 10.0))
            (var soc battery-percent-remaining)
            (if (and (= soc-type 1) (> series-cells 0))
                (setq soc (/ (estimate-soc (/ voltage series-cells) voltage-curve) 100.0))
                (if (and (= soc-type 0) (= mode 3))
                    (setq soc (min 1.0 (/ (bufget-u8 data 53) 200.0)))))
            (refloat-acquire)
            (vehicle-publish 1 (list
                (bitwise-and (bufget-u8 data 9) 0x0F) (shr (bufget-u8 data 9) 4)
                sw (= (bitwise-and sw-byte 0x08) 0x08)
                (/ (bufget-i16 data 19) 10.0) (/ (bufget-i16 data 7) 10.0)
                voltage (/ (bufget-i16 data 24) 10.0) (/ (bufget-i16 data 26) 10.0)
                (/ (bufget-i16 data 28) 10.0) (/ (bufget-i16 data 30) 10.0)
                (/ (- (bufget-u8 data 32) 128) 100.0)
                (if (>= mode 2) (bufget-f32 data 34) -1)
                (if (>= mode 2) (/ (bufget-u8 data 38) 2.0) 0)
                (if (>= mode 2) (/ (bufget-u8 data 39) 2.0) 0)
                (if (= mode 3) (bufget-u32 data 41) -1) soc adc1 adc2 0))
        })
    })
})

(defun refloat-rx (data) {
    (if (and (refloat-active) (>= (buflen data) 2)
             (= (bufget-u8 data 0) REFLOAT_MAGIC)) {
        (match (cossa refloat-cmds (bufget-u8 data 1))
            (COMMAND_LCM_POLL (refloat-brightness-rx data))
            (COMMAND_GET_INFO
                (if (and (not vehicle-lights) (>= (buflen data) 5) (> (bufget-u8 data 4) 0)) {
                    (setq refloat-lights-cmd (if (< (bufget-u8 data 2) 12) 202 20))
                    (setq vehicle-lights -1)
                    (if (= (bufget-u8 data 4) 3) (setq vehicle-lcm t)) ; External
                }))
            (COMMAND_LCM_LIGHT_INFO
                (if vehicle-lcm (setq vehicle-lcm (if (and (>= (buflen data) 6) (= (bufget-u8 data 2) 3))
                    (list (bufget-u8 data 3) (bufget-u8 data 4) (bufget-u8 data 5))))))
            (COMMAND_LIGHTS_CONTROL
                (if (and vehicle-lights (= (buflen data) 3))
                    (setq vehicle-lights (bitwise-and (bufget-u8 data 2) 3))))
            (COMMAND_GET_ALLDATA
                (if (and (>= (buflen data) 3) (>= discover-can-id 0))
                    (refloat-telemetry-rx data)))
            (COMMAND_HUMIDITY (setq refloat-humidity t))
            (_ nil))
        t
    } nil)
})

(defun refloat-start () {
    (setq refloat-generation integration-generation)
    (setq refloat-humidity nil)
    (setq discover-can-id -1)
    (setq refloat-last-rediscover (secs-since 0))
    (if (and (!= (refloat-init-can) 1) (refloat-active))
        (dbg-warn "can no ESC found"))
})

(defun refloat-tick () {
    (if (and (< can-id 0) (> (- (secs-since 0) refloat-last-rediscover) 5)) {
        (setq refloat-last-rediscover (secs-since 0))
        (var heard (refloat-can-devices-heard))
        (if (and heard (refloat-try-can-devices heard))
            (refloat-finish-can-init -1))
    })
    (if (>= can-id 0) {
        (refloat-send can-id (list (assoc refloat-cmds 'COMMAND_GET_ALLDATA) 3))
        (poll-refloat-brightness)
        (refloat-send-tones)
        (if (and refloat-humidity (= (get-config 'humidity-enabled) 1))
            (refloat-send can-id (list (assoc refloat-cmds 'COMMAND_HUMIDITY) (to-byte hum))))
    })
})

; Tones from the motor. The ESC gets the player before its first tone, and with a horn button it
; then watches the button itself, so it works with any remote that sends its buttons to the ESC.
; The horn repeats while the button is pressed, for at most 5 s, and ends when the remote is gone.
; The other tones end when the wheel turns, and all of them near full duty, where they would cost
; torque. Channel 0 is Refloat's own.
; fa-n is the start of the tone that plays now, 0 stops it. Silence is repeated because the ESC
; refuses it during a fault. A string in the source can have at most 255 characters, and a
; command 500.
(def refloat-tones-1a "{(def fa-n 0)(def fa-w 0)(def fa-b 3)(def fa-v 2.0)(def fa-h [0 63 74 100 63 74])
(defun fa-mute () {(foc-play-tone 1 99 0.0)(foc-play-tone 2 99 0.0)(foc-play-tone 3 99 0.0)})")
(def refloat-tones-1b "(defun fa-on () (let ((r (get-remote-state))) (and (= (ix r fa-b) 1) (< (ix r 5) 0.3))))
(defun fa-ok (n h) (and (= fa-n n) (< (abs (get-duty)) 0.75)
(if h (and (fa-on) (< (secs-since n) 5.0)) (< (abs (get-rpm)) 500))))}")
(def refloat-tones-2a "(defun fa-play (d v h) (spawn (fn (n) (let ((i 0) (at 0.0)) {
(fa-mute)
(loopwhile (and (< i (buflen d)) (fa-ok n h)) {
(var w (- (+ at (* 0.01 (bufget-u8 d i))) (secs-since n)))
(if (> w 0.0) (sleep (if (< w 0.02) w 0.02)) {")
(def refloat-tones-2b "(fa-note d i v)
(setq at (+ at (* 0.01 (bufget-u8 d i))))
(setq i (+ i 3))
(if (and h (= i (buflen d))) (setq i 0))})})
(if (or (= fa-n n) (= fa-n 0)) (loopwhile (not (fa-mute)) (sleep 0.02)))
})) (setq fa-n (systime))))")
(def refloat-tones-3a "{(defun fa-note (d i v) (let ((c (bufget-u8 d (+ i 1)))) (foc-play-tone (+ 1 (shr c 6))
(* 440 (pow 2 (/ (- (bufget-u8 d (+ i 2)) 69) 12.0))) (* v (/ (bitwise-and c 63) 63.0)))))")
(def refloat-tones-3b "(defun fa-get (h v) (spawn (fn () (let ((d (canmsg-recv 3 2.0))) (if (not (eq d 'timeout))
(if h {(setq fa-h d)(setq fa-v v)} (fa-play d v nil)))))))}")

; Firmware 6.06 and 7.00 keep each new name in flash, but can forget where the free flash starts,
; and then refuse all new names after a restart. This skips the used flash until each name of the
; player is known. It can only use built-in names itself.
(def refloat-tones-names "(map (fn (y) (loop () (not (str2sym y)) {(def x '(1))
(spawn (fn () (move-to-flash x))) (sleep 0.002)})) (str-split \"defun loopwhile cnd ")
(def refloat-tones-names-2 "fa-n fa-w fa-b fa-v fa-h fa-mute fa-on fa-ok fa-play fa-note fa-get r n h d v i at w c g on was\" \" \"))")

; The button is the place in the remote state: 2 is C, 3 is Z.
(def refloat-tones-watch "(spawn (fn (g) (let ((on t) (was t)) (loopwhile (= g fa-w) {
(setq was on)(setq on (fa-on))
(if (and on (not was)) (fa-play fa-h fa-v t))
(sleep 0.05)}))) (setq fa-w (systime)))}")

(def refloat-tones-sent nil)
(def refloat-startup-done nil)
; What the ESC watches: 0 is nothing, 1 is C, 2 is Z, -1 is unknown
(def refloat-horn-button 0)
; What the ESC still has to get: (t . command) or (nil . events), one per step
(def refloat-tone-queue nil)
(def refloat-tone-time 0)

; Play comes from another thread than the ticks.
(defun refloat-tones-queue (steps) (atomic (setq refloat-tone-queue (append refloat-tone-queue steps))))

; foc-play-tone needs ESC firmware 6.05. An older ESC also cannot answer the query of its current
; limits, as canmsg-send is from 6.05 too, so that answer is the version check.
(defun refloat-tones-ok () (> esc-motor-current-max 0))

(defun refloat-tones-load () (if (not refloat-tones-sent) {
    (setq refloat-tones-sent t)
    (refloat-tones-queue (list
        (cons t (str-merge refloat-tones-names refloat-tones-names-2))
        (cons t (str-merge refloat-tones-1a refloat-tones-1b))
        (cons t (str-merge refloat-tones-2a refloat-tones-2b))
        (cons t (str-merge refloat-tones-3a refloat-tones-3b))))
}))

(defun refloat-tones-forget () {
    (setq refloat-tones-sent nil)
    (if (!= refloat-horn-button 0) (setq refloat-horn-button -1))
})

(defun refloat-tone-add (when-ok what tone) (if tone {
    (refloat-tones-load)
    (refloat-tones-queue (list
        (cons t (str-merge when-ok "(fa-get " what " " (str-from-n (tone-volume tone) "%.1f") ")"
            (if (eq when-ok "") "" ")")))
        (cons nil (tone-events tone))))
}))

; Again after each start of the ESC or of Refloat, which begins in state 0. Not while the
; queries of can-loop wait, because the ESC takes one command at a time.
(defun refloat-send-tones ()
    (if (and (vehicle-fresh) (!= state 0))
        (if (and (refloat-tones-ok) (not (or need-fetch-cells need-fetch-limits))) {
            ; Only when the ESC has just started too, not after a restart of this Express, and
            ; not when the alarm of the lock goes on
            (if (not refloat-startup-done) {
                (setq refloat-startup-done t)
                (if (not (eq (ix lock-conf 0) 2))
                    (refloat-tone-add "(if (< (secs-since 0) 30) " "nil" (tone-read TONE-STARTUP)))
            })
            (var button (get-config 'horn-button))
            (if (!= refloat-horn-button button) {
                (setq refloat-horn-button button)
                (if (> button 0) {
                    (refloat-tones-load)
                    (refloat-tone-add "" "t" (tone-read TONE-HORN))
                    (refloat-tones-queue (list
                        (cons t (str-merge "{(setq fa-b " (str-from-n (+ button 1) "%d") ")" refloat-tones-watch))))
                }
                    (refloat-tones-queue (list (cons t "(setq fa-w 0)"))))
            })
            (if (and refloat-tone-queue (> (secs-since refloat-tone-time) 0.2)) {
                (var next (first refloat-tone-queue))
                (atomic (setq refloat-tone-queue (rest refloat-tone-queue)))
                (setq refloat-tone-time (systime))
                (if (car next) (can-cmd can-id (cdr next)) (canmsg-send can-id 3 (cdr next)))
            })
        })
        { (refloat-tones-forget) (setq refloat-tone-queue nil) }))

(setq tone-player (fn (tone) (if (refloat-active)
    (cond ((eq tone 'changed) (refloat-tones-forget))
          ((and tone (not (refloat-tones-ok))) {
              (setq need-fetch-limits t) ; asked again, in case only its answer got lost
              (send-msg "Tones need ESC firmware 6.05 or newer, and this ESC did not answer.")
          })
          (tone (refloat-tone-add "" "nil" tone))
          (refloat-tones-sent (refloat-tones-queue (list (cons t "(setq fa-n 0)"))))))))

; The sounds of the lock. Each one is a number of pulses and the two pitches they take turns
; with: low ones for a warning, every other one high for the alarm, and down or up. Each command
; ends by itself, and all its names are built in, see above. It resets the timeout of the ESC,
; which Refloat does not do while it is disabled, and which would stop the motor.
(def refloat-alarm-1 "(spawn (fn () (loop ((x ")
(def refloat-alarm-2 ")) (> x 0) {(timeout-reset)
(if (< (abs (get-duty)) 0.5) (foc-play-tone 1 (if (= (bitwise-and x 1) 0) ")
(def refloat-alarm-3 "))(sleep 0.12)(foc-play-tone 1 99 0.0)(sleep 0.08)(setq x (- x 1))})))")

(setq lock-vehicle (fn (what value volts) (if (refloat-active)
    (cond ((eq what 'lock) (refloat-send can-id (list (assoc refloat-cmds 'COMMAND_LOCK) value)))
          ((refloat-tones-ok) {
              (can-cmd can-id (str-merge refloat-alarm-1
                  (ix '("2" "6" "2" "2") value) refloat-alarm-2
                  (ix '("120 120) " "120 800) " "900 600) " "600 900) ") value)
                  (str-from-n volts "%.1f") refloat-alarm-3))
              t
          })))))

(defun refloat-control (jsy jsx bt-c bt-z is-rev)
    (can-send-stick can-id jsy jsx bt-c bt-z))

(defun refloat-stop () {
    (lighting-release)
    (setq refloat-humidity nil)
    (setq discover-can-id -1)
})

(integration-register 1 refloat-start refloat-tick refloat-rx refloat-control refloat-stop)

@const-end
