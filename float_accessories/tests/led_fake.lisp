; Stands in for the LED strip library, whose calls the tests rename to test-led-*, and
; records what the real led.lisp and fa_led library do with it.
(def calls nil)
(def looks nil)  ; per segment: effect palette color speed brightness cycle
(def values nil) ; per segment
(def duties nil) ; per PWM channel
(defun log-call (c) (setq calls (append calls (list c))))
(defun test-led-deinit () (log-call '(deinit)))
(defun test-led-seg-def (i pin typ num off tim) (log-call (list 'def i pin typ num off tim)))
(defun test-led-seg-overlay-def () (log-call (cons 'ovdef (rest-args))))
(defun test-led-init (n) (log-call (list 'init n)))
(defun test-led-fps (n) (log-call (list 'fps n)))
(defun test-led-seg-color-fade (s r) (log-call (list 'fade s r)))
(defun test-led-seg-blend (s ms) (log-call (list 'blend s ms)))
(defun test-led-seg-reverse (s r) (log-call (list 'rev s r)))
(defun test-led-seg-look (s fx pal col spd bri cyc) {
    (log-call (list 'look s fx pal col spd bri cyc))
    (setq looks (acons s (list fx pal col spd bri cyc) looks))
})
(defun test-led-seg-fx-val (s v) {
    (log-call (list 'val s v))
    (setq values (acons s v values))
})
(defun test-led-seg-size (s n) (log-call (list 'size s n)))
(defun test-led-seg-overlay (s c b) (log-call (list 'ov s c b)))
(defun pwm-start (f d ch pin res) (log-call (list 'pwm ch pin)))
(defun pwm-set-duty (d ch) {
    (log-call (list 'duty ch d))
    (setq duties (acons ch d duties))
})
(defun pwm-stop (ch) (log-call (list 'pwmstop ch)))

(defun effect (seg) (ix (assoc looks seg) 0))
(defun color (seg) (ix (assoc looks seg) 2))
(defun brightness (seg) (ix (assoc looks seg) 4))
(defun value (seg) (assoc values seg))

; Settings that are not 0 unless a test says otherwise
(def light-defaults '((led-front-highbeam-pin . -1) (led-rear-highbeam-pin . -1)
    (led-max-brightness . 1.0) (led-dim-on-highbeam-ratio . 1.0)
    (led-front-highbeam-max . 1.0) (led-rear-highbeam-max . 1.0)
    (led-brake-light-min-amps . -4.0) (led-brake-light-hard-amps . -25.0) (idle-timeout . 300) (idle-timeout-shutoff . 600)
    (led-effect-speed . 100) (led-effect-speed-idle . 100) (led-effect-speed-startup . 100)
    (led-color-front . 0xFFFFFF) (led-color-rear . 0xFF0000) (led-mode-footpad . 5) (led-mode-button . 5)))
; The same pattern front and rear
(defun both (pattern) (list (cons 'led-mode pattern) (cons 'led-mode-rear pattern)))
; Give the native library these settings. segs: status, front, rear, footpad, button.
(defun lights-setup (segs settings) {
    (setq led-segs segs)
    (setq light-settings settings)
    (ext-fa-led-setup (append '(-1 0 0 0 0 0) (map light-setting led-shared-keys) segs (map light-setting led-setting-keys)))
})
(def light-settings nil)
(defun light-setting (key) (or (assoc light-settings key) (assoc light-defaults key) 0))
(defun lights-tick () {
    (ext-test-time test-now)
    (led-try-tick)
    (led-tick)
})
