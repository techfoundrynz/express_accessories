; Fake firmware, then checks of the README example (see tests/readme_example.py)
(defun expect (actual wanted)
    (if (not (eq actual wanted)) (exit-error (to-str (list actual 'wanted wanted)))))
(def now 0.0)
(defun systime () now)
(defun secs-since (stamp) { (setq now (+ now 0.05)) (- now stamp) })
(def printed nil)
(defun print (x) (setq printed (cons x printed)))
(defun crc16 (data size) {
    (var crc 0)
    (looprange i 0 size {
        (setq crc (bitwise-xor crc (shl (bufget-u8 data i) 8)))
        (looprange b 0 8
            (setq crc (bitwise-and (if (= (bitwise-and crc 0x8000) 0) (shl crc 1) (bitwise-xor (shl crc 1) 0x1021)) 0xFFFF)))
    })
    crc
})
(def count-frame [22 3 2 0 2 0 20 232 32])
(def cells-frame [22 3 0 32 40 15 241 15 6 15 237 15 240 15 240 15 240 15 240 15 240 15 241 15 241 15 244 15 244 15 244 15 244 15 244 15 243 15 244 15 244 15 244 15 244 50 26])
(def status-frame [22 3 0 0 32 11 166 11 176 11 186 0 0 0 0 0 0 0 0 7 208 0 0 0 0 0 0 0 0 0 136 0 0 0 0 0 0 120 1])
(defun conf-get (key) (if (eq key 'ble-mode-lbm) 3 nil))
(def page nil)
(defun send-data (text) (setq page (cons text page)))
; Every event has its connection in the second place.
(def queue nil)
(defun push (event) (setq queue (append queue (list event))))
(defun ble-client-event () (if queue { (var event (car queue)) (setq queue (cdr queue)) event } nil))
(defun ble-client-dropped () 0)
(def address [1 2 3 4 5 6])
(def bms-adv [10 9 0x78 0x6a 0x62 0x6d 0x73 0x2d 0x31 0x32 0x33])
(defun ble-client-scan (ms) {
    (if (> ms 0) {
        (push (list 'ble-scan-result 65535 [9 9 9 9 9 9] 0 -40 [2 1 6 3 9 88 88]))
        (push (list 'ble-scan-result 65535 address 1 -50 bms-adv))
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
(defun ble-client-exchange-mtu (conn) { (push '(ble-mtu-result 5 23 0)) t })
(def uuid-end [0x00 0x00 0x27 0x60 0x08 0xc2 0x11 0xe1 0x90 0x73 0x0e 0x8a 0xc7 0x2e])
(defun uuid (hi lo) { (var id (bufcreate 16)) (bufcpy id 0 uuid-end 0 14) (bufset-u8 id 14 hi) (bufset-u8 id 15 lo) id })
(defun ble-client-discover-services (conn) {
    (push (list 'ble-service 5 10 20 (uuid 0x10 1)))
    (push '(ble-procedure-done 5 4 0))
    t
})
(defun ble-client-discover-chars (start end conn) {
    (expect (list start end) '(10 20))
    (push (list 'ble-characteristic 5 12 11 4 (uuid 0 1)))
    (push (list 'ble-characteristic 5 14 13 16 (uuid 0 2)))
    (push '(ble-procedure-done 5 5 0))
    t
})
(defun ble-client-discover-descriptors (start end conn) {
    (push (list 'ble-descriptor 5 15 [0x29 0x02]))
    (push '(ble-procedure-done 5 6 0))
    t
})
(defun ble-client-subscribe (handle mode conn) { (push (list 'ble-write-result 5 handle 0)) t })
(def answer t)
; Replies come in parts of at most 20 bytes
(defun ble-client-write (handle request mode conn) {
    (expect (list handle mode conn (bufget-u8 request 1)) '(12 0 5 3))
    (var reply (match (bufget-u16 request 2) (0x0200 count-frame) (0x0020 cells-frame) (0 status-frame)))
    (var pos 0)
    (if answer (loopwhile (< pos (buflen reply)) {
        (var size (- (buflen reply) pos))
        (if (> size 20) (setq size 20))
        (var part (bufcreate size))
        (bufcpy part 0 reply pos size)
        (push (list 'ble-notification 5 14 0 part nil))
        (setq pos (+ pos size))
    }))
    t
})
; ---- The example runs here ----
(defun near (actual wanted) (if (> (abs (- actual wanted)) 0.001) (exit-error (to-str (list actual 'near wanted)))))
(defun check-pack () {
    (var line (car printed))
    (expect (ix line 0) "Pack V")
    (near (ix line 1) 81.405)
    (near (ix line 3) 3.846)
    (near (ix line 5) 26.05)
    (near (ix line 7) -2.0)
    (expect ssbms-cell-count 20)
    (expect (ssbms-reg ssbms-cells 0) 4081)
})
; Nothing saved: no scan, until the page asks for one
(sleep 0.3)
(expect connected nil)
(expect (car printed) nil)
(expect (car page) "ssbms-ble-progress 0 No BMS saved; press Scan to select a BMS")
(ssbms-ble-request-scan)
(sleep 0.5)
(defun sent (text) { (var found nil) (loopforeach line page (if (eq line text) (setq found t))) found })
(expect (sent "ssbms-found 16909060 84279553 -50 xjbms-123") t)
(expect (sent "ssbms-scan-done 1") t)
; Select it
(ssbms-ble-select 16909060 84279553)
(expect (sent "ssbms-ble-selected 1 16909060 84279553") t)
(sleep 1.5)
(expect connected address)
(expect (sent "ssbms-ble-link 1 16909060 84279553 -50") t)
(check-pack)
; Forget it
(ssbms-ble-select 0 0)
(sleep 1.0)
(expect connected nil)
(expect (car printed) "No BMS data")
; Stops and frees everything
(setq running nil)
(sleep 0.5)
(expect (list ssbms-rx ssbms-tx ssbms-cells ssbms-status blec-alive) '(nil nil nil nil nil))
(check t)
