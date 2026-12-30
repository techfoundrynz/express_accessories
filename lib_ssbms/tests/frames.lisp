(defun expect (actual wanted)
    (if (not (if (number? actual) (= actual wanted) (eq actual wanted))) (exit-error (to-str (list actual 'wanted wanted)))))
; The CRC of the firmware (XMODEM)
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
(def lisp-request (bufcreate 8))
(def native-request (bufcreate 8))
(loopforeach req '((0x0200 1) (0x0020 20) (0x0020 32) (0x0000 16)) {
    (expect (lisp-ssbms-request lisp-request (ix req 0) (ix req 1)) 8)
    (expect (ext-ssbms-request native-request (ix req 0) (ix req 1)) 8)
    (expect (to-str lisp-request) (to-str native-request))
})
(def data (bufcreate 80))
(defun scan (used reg count wanted) {
    (expect (ext-ssbms-scan data used reg count) wanted)
    (expect (lisp-ssbms-scan data used reg count) wanted)
})
(loopforeach reply (list (list count-frame 0x0200 1) (list cells-frame 0x0020 20) (list status-frame 0x0000 16)) {
    (var frame (ix reply 0))
    (var reg (ix reply 1))
    (var count (ix reply 2))
    (var size (buflen frame))
    (loopforeach at '(0 1 7) {
        ; Noise that looks like the start of a reply
        (bufclear data 22)
        (bufcpy data at frame 0 size)
        (scan 80 reg count at)
        (scan (+ at size) reg count at)
        (scan (+ at size -1) reg count -1)
        (scan 0 reg count -1)
        (scan 80 (+ reg 1) count -1)
        (scan 80 reg (+ count 1) -1)
        ; Every changed byte makes it invalid
        (looprange i 0 size {
            (var old (bufget-u8 data (+ at i)))
            (bufset-u8 data (+ at i) (bitwise-xor old 1))
            (scan 80 reg count -1)
            (bufset-u8 data (+ at i) old)
        })
    })
})
(check t)
