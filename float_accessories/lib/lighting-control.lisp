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

; Lights page of the Pubmote remote. A bit in mask changes a value: 1 lights,
; 2 highbeam, 4 riding, 8 idle and 16 status brightness in percent. Same effect
; as the controls on the settings page. Returns the state after the change.
(defun remote-lights (mask values ride idle status) {
    (var has (fn (bits bit) (if (= (bitwise-and bits bit) 0) 0 1)))
    (var pick (fn (bit new old) (if (= (has mask bit) 1) new old)))
    (var to-pct (fn (x) (to-i (+ (* x 100.0) 0.5))))
    (if (!= mask 0)
        (recv-control (pick 1 (has values 1) led-on) (pick 2 (has values 2) led-highbeam-on)
            (pick 4 (/ (min ride 100) 100.0) led-brightness) led-brightness-highbeam
            (pick 8 (/ (min idle 100) 100.0) led-brightness-idle)
            (pick 16 (/ (min status 100) 100.0) led-brightness-status)
            bms-charge-state))
    (var highbeam (> (+ (get-config 'led-front-highbeam-mode) (get-config 'led-rear-highbeam-mode)) 0))
    (var follow (lighting-override-active))
    (list
        (+ (to-i led-on) (* 2 (to-i led-highbeam-on))
           (if (and (= (get-config 'led-enabled) 1) (or highbeam (not-eq led-segs '(-1 -1 -1 -1 -1)))) 4 0)
           (if highbeam 8 0)
           (if follow 16 0)
           (if (>= (ix led-segs 0) 0) 32 0))
        (to-pct (if follow lighting-ride led-brightness))
        (to-pct (if follow lighting-idle led-brightness-idle))
        (to-pct (if follow lighting-status led-brightness-status))
        (to-pct (get-config 'led-max-brightness)))
})

@const-end
