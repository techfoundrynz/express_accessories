@const-start

; The two framing functions for packages without native code. Do not load this file
; next to a native library with functions of the same names.

; Build a read request.
(defun ext-ssbms-request (buffer reg count) {
    (bufset-u16 buffer 0 0x1603)
    (bufset-u16 buffer 2 reg)
    (bufset-u16 buffer 4 count)
    (bufset-u16 buffer 6 (crc16 buffer 6) 'little-endian)
    8
})

; Where a complete reply with a valid CRC to exactly this read is in the first used
; bytes, skipping noise, or -1.
(defunret ext-ssbms-scan (buffer used reg count) {
    (var size (+ 7 (* 2 count)))
    (looprange i 0 (- used size -1)
        (if (and (= (bufget-u16 buffer i) 0x1603) (= (bufget-u16 buffer (+ i 2)) reg)
                 (= (bufget-u8 buffer (+ i 4)) (* 2 count))) {
            (var frame (bufcreate size))
            (bufcpy frame 0 buffer i size)
            (var valid (= (crc16 frame (- size 2)) (bufget-u16 frame (- size 2) 'little-endian)))
            (free frame)
            (if valid (return i))
        }))
    (return -1)
})

@const-end
