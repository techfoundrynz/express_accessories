@const-start

; Board lock: the vehicle is disabled, and moving it sounds an alarm from the motor and
; flashes the lights. The vehicle keeps its own state; the settings flash (NVS) has a
; byte for the lock, so a restart ends neither lock nor alarm.

; Set by the adapter: ('lock 1 0) and ('lock 0 0) ask the vehicle, which shows the result as
; its state. ('sound number volts) plays a warning (0), a second of alarm (1), or that the board
; is locked (2) or unlocked (3). It returns nil if it cannot.
(def lock-vehicle nil)

(def lock-stored nil) ; 1 when locked, 2 while the alarm is on, and 3 after it
(def lock-want nil) ; 1 or 0 until the vehicle has done it, 2 until the alarm is off
(def lock-want-time 0)
(def lock-tries 0)
(def lock-seq nil)
(def lock-held-time 0) ; When the vehicle was last seen disabled

(def lock-level 0) ; 1 warning, 2 alarm
(def lock-start nil) ; nil: the position is taken again
(def lock-time 0)
(def lock-pitch 0.0)
(def lock-roll 0.0)
(def lock-dist 0.0)
(def lock-moved 0)
(def lock-sounded 0)
(def lock-warnings 0)
(def lock-warned 0) ; First one of them

(defun lock-load () {
    (var r (trap (nvs-read "fa-lock")))
    (var b (if (eq (ix r 0) 'exit-ok) (ix r 1)))
    (setq lock-stored (if b (bufget-u8 b 0) 0))
})

(defun lock-store (locked) {
    (setq lock-stored locked)
    (var b (bufcreate 1))
    (bufset-u8 b 0 locked)
    (if (eq (ix (trap (nvs-write "fa-lock" b)) 0) 'exit-error)
        (send-msg "The lock could not be saved. The alarm is off after a restart."))
    (free b)
    (lock-send)
})

(defun lock-linked () (and lock-vehicle lock-stored (vehicle-fresh) (not sim-active)))

; Charging hides the other states, 0 is starting, and during a fault Refloat sends no state.
(defun lock-known () (and (= fault-code 0) (!= state 0) (!= state 14)))

; 0 unlocked, 1 locked, 2 warning, 3 alarm, 4 disabled by something else, 5 changing, 6 riding,
; 7 locked and its alarm went off, 255 no vehicle
(defun lock-state ()
    (cond ((not (lock-linked)) 255)
          (lock-want 5)
          ((and (= lock-stored 3) (= lock-level 0)) 7)
          ((> lock-stored 0) (+ 1 lock-level))
          ((running-state) 6)
          ((and (lock-known) (= state 15)) 4)
          (t 0)))

(defun lock-send () (send-data (str-from-n (lock-state) "lock-state %d")))

(defun lock-set (on)
    (cond ((and (= on 1) (= (get-config 'lock-enabled) 0))
              (send-msg "Turn on Board Lock in the settings and save them first."))
          ((not (lock-linked)) (send-msg "The lock needs Refloat to be connected."))
          ((running-state) (send-msg "Get off the board first."))
          ((= state 14) (send-msg "Unplug the charger first."))
          (t {
              (setq lock-want-time (systime))
              (setq lock-tries 0)
              (setq lock-want on)
              (lock-send)
          })))

; From the remote: 1 locks, 2 unlocks, 3 stops the alarm, 0 only asks. It repeats a request with the same number
; until it gets the state, which it does not while that is changing. Without a vehicle it hides its lock, so
; that is what it gets when the lock is turned off in the settings. A locked board can still be unlocked.
(defun remote-lock (seq action) {
    (if (and (> action 0) (or (not-eq seq lock-seq) (> (secs-since lock-want-time) 10.0))) {
        (setq lock-seq seq)
        (setq lock-want-time (systime))
        (if (= action 3)
            (if (not lock-want) (setq lock-want 2))
            (lock-set (if (= action 1) 1 0)))
    })
    (if lock-want nil {
        (var now (lock-state))
        (if (and (= action 0) (or (= now 0) (= now 6)) (= (get-config 'lock-enabled) 0)) 255 now)
    })
})

(defun lock-quiet () {
    (if (and (> lock-level 0) (>= led-context-id 0)) (led-try -1 0 0 0 0 0 0 0 0 0 0))
    (setq lock-level 0)
    (setq lock-warnings 0)
    (setq lock-start nil)
})

(defun lock-sound (number) {
    (setq lock-sounded (systime))
    (lock-vehicle 'sound number (ix '(1.0 2.0 3.5) (get-config 'lock-volume)))
})

(defun lock-confirm () {
    (var age (secs-since lock-want-time))
    (cond
        ((and (lock-linked) (lock-known) (eq (= state 15) (= lock-want 1))) {
            (var on lock-want)
            (setq lock-want nil)
            (setq lock-held-time (systime))
            (lock-quiet)
            (lock-store on)
            (if (and (not (lock-sound (if (= on 1) 2 3))) (= on 1))
                (send-msg "Locked, but without sound: that needs ESC firmware 6.05 or newer."))
        })
        ((> age 3.0) {
            (var on lock-want)
            (setq lock-want nil)
            (send-msg (if (= on 1) "Refloat did not lock the board." "Refloat did not unlock the board."))
            (lock-send)
        })
        ((and (lock-linked) (>= age lock-tries)) {
            (setq lock-tries (+ lock-tries 1))
            (lock-vehicle 'lock lock-want 0)
        }))
})

; -180 to 180
(defun lock-turn (now before) (- (mod (+ (- now before) 540.0) 360.0) 180.0))

; How far the board is from where it was: 1 is worth a warning. The place follows slowly, so
; that a new position counts as normal after some seconds. The vibration can look like a
; rolling wheel, and when the board stands on its nose its roll says nothing.
(defun lock-move () {
    (if (or (not lock-start) (< (secs-since lock-start) 5.0)) {
        (if (not lock-start) (setq lock-start (systime)))
        (setq lock-pitch pitch-angle)
        (setq lock-roll roll-angle)
        (setq lock-dist distance-abs)
    })
    (if (< (secs-since lock-sounded) 1.5) (setq lock-dist distance-abs))
    (var pitch (lock-turn pitch-angle lock-pitch))
    (var roll (lock-turn roll-angle lock-roll))
    (var dist (- distance-abs lock-dist))
    (var follow (min 1.0 (/ (secs-since lock-time) 5.0)))
    (setq lock-time (systime))
    (setq lock-pitch (+ lock-pitch (* pitch follow)))
    (setq lock-roll (+ lock-roll (* roll follow)))
    (setq lock-dist (+ lock-dist (* dist follow)))
    (var tilt (max (abs pitch) (* (abs roll) (abs (cos (* pitch-angle 0.01745))))))
    (var sensitivity (get-config 'lock-sensitivity))
    (max (/ tilt (ix '(5.0 3.0 2.0) sensitivity))
         (/ dist (ix '(0.2 0.1 0.05) sensitivity)))
})

(defun lock-raise (level) {
    (setq lock-level level)
    (if (>= led-context-id 0) (led-try 13 0 0 0 100 0 0 0 0 0 0))
    (lock-sound (- level 1))
    (if (= level 2) (lock-store 2) (lock-send))
})

; A warning when the board moves. The alarm when it moves three times as far, or at the third
; warning in 30 s. It ends when the board was still for 30 s.
(defun lock-alarm () {
    (var move (lock-move))
    (var resume (and (= lock-stored 2) (= lock-level 0)))
    (if (or resume (>= move 1.0)) (setq lock-moved (systime)))
    (var still (secs-since lock-moved))
    (cond
        ((= lock-level 2) (cond
            ((> still 30.0) { (lock-quiet) (lock-store 3) })
            ((> (secs-since lock-sounded) 2.0) (lock-sound 1))))
        ((or resume (>= move 3.0)) (lock-raise 2))
        ((= lock-level 1) (if (> still 2.0) {
            (var warnings lock-warnings)
            (lock-quiet)
            (setq lock-warnings warnings)
            (setq lock-start 0)
            (lock-send)
        }))
        ((>= move 1.0) {
            (if (or (= lock-warnings 0) (> (secs-since lock-warned) 30.0)) {
                (setq lock-warnings 0)
                (setq lock-warned (systime))
            })
            (setq lock-warnings (+ lock-warnings 1))
            (lock-raise (if (>= lock-warnings 3) 2 1))
        }))
    (if (> lock-level 0) (setq led-try-start (systime)))
})

; Each pass of can-loop.
(defun lock-step () {
    (if (not lock-stored) (lock-load))
    (if (eq lock-want 2) {
        (setq lock-want nil)
        (if (> lock-stored 0) {
            (lock-quiet)
            (lock-store 1)
        })
    })
    (if lock-want (lock-confirm))
    (if (and (> lock-stored 0) (not lock-want))
        (if (lock-linked) {
            (if (or (not (lock-known)) (= state 15)) (setq lock-held-time (systime)))
            ; Enabled again in Refloat's own settings: that ends the lock too.
            (if (or (running-state) (> (secs-since lock-held-time) 1.0)) {
                (lock-quiet)
                (lock-store 0)
            } (if (= fault-code 0) (lock-alarm)))
        } {
            (setq lock-start nil)
            (setq lock-held-time (systime))
        }))
})

@const-end
