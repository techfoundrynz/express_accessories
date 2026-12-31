@const-start

; Provider-independent, temporary brightness override. Local config is never
; modified. A provider must renew its lease; disable/disconnect releases it.
(def lighting-source 0)
(def lighting-time 0)
(def lighting-ride 0.0)
(def lighting-idle 0.0)
(def lighting-status 0.0)

(defun lighting-release () (setq lighting-source 0))

(defun lighting-override-active ()
    (and (> lighting-source 0) (integration-is lighting-source)
         (not sim-active) (< (secs-since lighting-time) 1.0)))

(defun lighting-override (source ride idle status) {
    (if (and (integration-is source)
             (>= ride 0.0) (<= ride 1.0) (>= idle 0.0) (<= idle 1.0)
             (>= status 0.0) (<= status 1.0))
        (atomic
            (setq lighting-ride ride)
            (setq lighting-idle idle)
            (setq lighting-status status)
            (setq lighting-time (systime))
            (setq lighting-source source)))
})

(defun own-highbeam ()
    (> (+ (get-config 'led-front-highbeam-mode) (get-config 'led-rear-highbeam-mode)) 0))

; Then the on/off switch is for the status bar, which it leaves on otherwise.
(defun only-status-bar ()
    (and (eq (rest led-segs) '(-1 -1 -1 -1)) (not (own-highbeam))))

(defun own-lights ()
    (and (= (get-config 'led-enabled) 1) (or (own-highbeam) (not-eq led-segs '(-1 -1 -1 -1 -1)))))

(defun remote-ask-vehicle (mask values) {
    (setq vehicle-lights-want (list mask values))
    nil
})

; Lights page of the Pubmote remote. A bit in mask changes a value: 1 lights,
; 2 highbeam, 4 riding, 8 idle and 16 status brightness in percent. Same effect
; as the controls on the settings page. Returns the state after the change, or nil
; until the vehicle has confirmed it: the remote then asks again.
(defun remote-lights (mask values ride idle status)
    (cond
        ((or (own-lights) (not vehicle-lights) (< vehicle-lights 0))
            (remote-own-lights mask values ride idle status))
        ((!= (bitwise-and (bitwise-and mask 3) (bitwise-xor vehicle-lights values)) 0)
            (remote-ask-vehicle (bitwise-and mask 3) values))
        ((not vehicle-lcm) (list (+ vehicle-lights 28) 0 0 0 0)) ; No brightness
        ((eq vehicle-lcm t) nil)
        ; No highbeam: for a module, Refloat's headlights only change the brightness.
        (t {
            ; While the lights are off, the status bar stays on, and the others show what
            ; they will be when on. A change of those turns the lights on.
            (var on (= (bitwise-and vehicle-lights 1) 1))
            (var old (if (or on (not vehicle-lcm-on)) vehicle-lcm
                (list (ix vehicle-lcm-on 0) (ix vehicle-lcm-on 1) (ix vehicle-lcm 2))))
            (var pick (fn (bit new i) (if (= (bitwise-and mask bit) 0) (ix old i) (min new 100))))
            (var want (list (pick 4 ride 0) (pick 8 idle 1) (pick 16 status 2)))
            (var now (if on want (list 0 0 (ix want 2))))
            (var ask (!= (bitwise-and mask 28) 0))
            (if (and ask (or on vehicle-lcm-on)) (setq vehicle-lcm-on want))
            (cond
                ((and (not on) (!= (bitwise-and mask 12) 0) (= (bitwise-and mask 1) 0))
                    (remote-ask-vehicle 1 1))
                ((or (not ask) (eq now vehicle-lcm)) (append (list (+ vehicle-lights 36)) want '(100)))
                (t {
                    (setq vehicle-lcm-want now)
                    nil
                }))
        })))

(defun remote-own-lights (mask values ride idle status) {
    (var has (fn (bits bit) (if (= (bitwise-and bits bit) 0) 0 1)))
    (var pick (fn (bit new old) (if (= (has mask bit) 1) new old)))
    (var to-pct (fn (x) (to-i (+ (* x 100.0) 0.5))))
    (if (!= mask 0)
        (recv-control (pick 1 (has values 1) led-on) (pick 2 (has values 2) led-highbeam-on)
            (pick 4 (/ (min ride 100) 100.0) led-brightness) led-brightness-highbeam
            (pick 8 (/ (min idle 100) 100.0) led-brightness-idle)
            (pick 16 (/ (min status 100) 100.0) led-brightness-status)
            bms-charge-state))
    (var follow (lighting-override-active))
    ; The lights are off in the vehicle.
    (var dark (and follow (= (+ lighting-ride lighting-idle lighting-status) 0)))
    (if (and dark (= (bitwise-and (bitwise-and mask values) 1) 1)) (remote-ask-vehicle 1 1) (list
        (+ (if dark 0 (to-i led-on)) (* 2 (to-i led-highbeam-on))
           (if (own-lights) 4 0)
           (if (own-highbeam) 8 0)
           (if follow 16 0)
           (if (>= (ix led-segs 0) 0) 32 0))
        (to-pct (if follow lighting-ride led-brightness))
        (to-pct (if follow lighting-idle led-brightness-idle))
        (to-pct (if follow lighting-status led-brightness-status))
        (to-pct (get-config 'led-max-brightness))))
})

@const-end
