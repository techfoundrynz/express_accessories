; Fake firmware, then checks of the README example (see tests/test_libraries.py)
(defun expect (actual wanted)
    (if (not (eq actual wanted)) (exit-error (to-str (list actual 'wanted wanted)))))
(def now 0.0)
(defun systime () now)
(defun secs-since (stamp) { (setq now (+ now 0.01)) (- now stamp) })
(def printed nil)
(defun print (x) (setq printed x))
(def role 3)
(defun conf-get (key) (if (eq key 'ble-mode-lbm) role nil))
(def page nil)
(defun send-data (text) (setq page (cons text page)))
; Every event has its connection in the second place.
(def queue nil)
(defun push (event) (setq queue (append queue (list event))))
(defun ble-client-event () (if queue { (var event (car queue)) (setq queue (cdr queue)) event } nil))
(defun ble-client-dropped () 0)
(def address [1 2 3 4 5 6])
(def sensor-adv [2 1 6 10 9 77 121 32 115 101 110 115 111 114])
(defun ble-client-scan (ms) {
    (if (> ms 0) {
        (push (list 'ble-scan-result 65535 [9 9 9 9 9 9] 0 -40 [2 1 6 3 9 88 88]))
        (push (list 'ble-scan-result 65535 address 1 -50 sensor-adv))
        (push (list 'ble-scan-done 65535 0))
    })
    t
})
(def connected nil)
(defun ble-client-connect () {
    (var args (rest-args))
    (cond
        ((= (length args) 3) { (setq connected (car args)) (push '(ble-connect-result 5 5 0)) t })
        ((eq args '(t)) nil)
        ((eq args '(5)) -50)
        ((eq args '(nil 5)) { (setq connected nil) (push '(ble-disconnected 5 5 22)) t })
        (t t))
})
(defun ble-client-discover-services (conn) {
    (push (list 'ble-service 5 1 9 [0x18 0x00]))
    (push (list 'ble-service 5 10 20 [0x18 0x0f]))
    (push '(ble-procedure-done 5 4 0))
    t
})
(defun ble-client-discover-chars (start end conn) {
    (expect (list start end) '(10 20))
    (push (list 'ble-characteristic 5 12 11 2 [0x2a 0x19]))
    (push '(ble-procedure-done 5 5 0))
    t
})
(defun ble-client-read (handle conn) {
    (expect (list handle conn connected) (list 12 5 address))
    (push (list 'ble-read-result 5 12 0 [87]))
    t
})
; ---- The example runs here ----
(expect battery 87)
(expect connected nil)
(expect (list blec-links blec-alive blec-scanner blec-connector) '(nil nil nil nil))
; The page gets each device once, by the address that can be stored.
(blec-open 'sensor (fn () running))
(expect (blec-find 'sensor 1000 'list (fn (packed adv) t) (fn () nil) "found") 2)
(expect (car page) "found 16909060 84279553 -50 My sensor")
(expect (blec-saved-peer 16909060 84279553) (blec-pack address 1))
(expect (blec-saved-peer 0 0) nil)
(def stored nil)
(expect (blec-select "selected" (fn (a b) { (setq stored (list a b)) t }) 1 2) t)
(expect (list stored (car page)) '((1 2) "selected 1 1 2"))
; What to do when it cannot work
(setq role 1)
(expect (blec-problem) "set Express BLE LispBM role to Client or Client and server")
(check t)
