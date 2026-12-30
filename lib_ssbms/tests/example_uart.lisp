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
(def answer t)
(def uart nil)
(def wire nil)
(def wire-pos 0)
(defun uart-start (port rx tx baud) { (setq uart (list port rx tx baud)) t })
(defun uart-stop () (setq uart nil))
(defun uart-write (request) {
    (expect (bufget-u8 request 1) 3)
    (setq wire (if answer (match (bufget-u16 request 2) (0x0200 count-frame) (0x0020 cells-frame) (0 status-frame)) nil))
    (setq wire-pos 0)
    t
})
; Replies come in parts
(defun uart-read (buffer size offset stop wait) {
    (var n (if wire (- (buflen wire) wire-pos) 0))
    (if (> n size) (setq n size))
    (if (> n 15) (setq n 15))
    (if (> n 0) (bufcpy buffer offset wire wire-pos n))
    (setq wire-pos (+ wire-pos n))
    n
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
(sleep 0.8)
(expect uart '(1 8 9 115200))
(check-pack)
; Tells the host when the BMS stops answering
(setq answer nil)
(sleep 1.5)
(expect (car printed) "No BMS data")
(setq answer t)
(sleep 0.8)
(check-pack)
; Stops and frees everything
(setq running nil)
(sleep 0.3)
(expect (list uart ssbms-rx ssbms-tx ssbms-cells ssbms-status) '(nil nil nil nil nil))
(check t)
