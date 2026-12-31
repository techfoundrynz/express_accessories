@const-start

; The horn and the startup tone, kept in the settings flash (NVS). The page builds them and
; has the library; an adapter plays them on the motor.
;
; A tone is one array of at most 480 bytes, so that it fits in one message:
;   version 1, volume in 0.1 V, length of the name, the name, then 3 bytes per event:
;   wait since the event before in 0.01 s, voice * 64 + level (0 = silent, 63 = full), MIDI key
(def TONE-MAX 480)
(def TONE-HORN 0)
(def TONE-STARTUP 1)

; Set by the adapter: (tone) plays one now, nil stops, 'changed means another horn.
(def tone-player nil)

(defun tone-key (slot) (str-merge "fa-tone" (str-from-n slot "%d")))

(defun tone-valid (tone)
    (and (> (buflen tone) 3) (<= (buflen tone) TONE-MAX)
         (= (bufget-u8 tone 0) 1) (<= (bufget-u8 tone 1) 40)
         (> (- (buflen tone) (bufget-u8 tone 2)) 3)
         (= (mod (- (buflen tone) (bufget-u8 tone 2)) 3) 0)))

; nil when the slot is empty. The read also fails before the first write of a new board.
(defun tone-read (slot) {
    (var r (trap (nvs-read (tone-key slot))))
    (if (and (eq (ix r 0) 'exit-ok) (ix r 1) (tone-valid (ix r 1))) (ix r 1))
})

(defun tone-volume (tone) (/ (bufget-u8 tone 1) 10.0))

(defun tone-events (tone) {
    (var start (+ 3 (bufget-u8 tone 2)))
    (var events (bufcreate (- (buflen tone) start)))
    (bufcpy events 0 tone start (buflen events))
    events
})

; To the page: 102, 4, slot, tone. An empty slot has no tone.
(defun tone-send (slot) {
    (var tone (tone-read slot))
    (var reply (bufcreate (+ 3 (if tone (buflen tone) 0))))
    (bufset-u8 reply 0 FLOAT_ACCESSORIES_MAGIC)
    (bufset-u8 reply 1 (assoc float-accessories-cmds 'COMMAND_TONE))
    (bufset-u8 reply 2 slot)
    (if tone (bufcpy reply 3 tone 0 (buflen tone)))
    (send-data reply)
    (free reply)
})

(defun tone-store (slot tone) {
    (var r (trap (if tone (nvs-write (tone-key slot) tone)
        (if (tone-read slot) (nvs-erase (tone-key slot)) t))))
    (if (eq (ix r 0) 'exit-error) (send-msg "The tone could not be saved on the board."))
    (if (and (= slot TONE-HORN) tone-player) (tone-player 'changed))
    (tone-send slot)
})

; From the page: 102, 4, what, slot, tone. 0 asks for both, 1 saves (no tone empties the slot),
; 2 plays the tone once, 3 stops.
(defun tone-rx (data) {
    (var what (if (> (buflen data) 2) (bufget-u8 data 2) 255))
    (var slot (if (> (buflen data) 3) (bufget-u8 data 3) 255))
    (var tone (if (> (buflen data) 4) {
        (var copy (bufcreate (- (buflen data) 4)))
        (bufcpy copy 0 data 4 (buflen copy))
        copy
    }))
    (if (or (not tone) (tone-valid tone))
        (cond
            ((= what 0) { (tone-send TONE-HORN) (tone-send TONE-STARTUP) })
            ((and (= what 1) (<= slot TONE-STARTUP)) (tone-store slot tone))
            ((and (= what 2) tone)
                (cond ((not (and tone-player (vehicle-fresh)))
                          (send-msg "Tones need Refloat to be connected."))
                      ((running-state) (send-msg "Get off the board first."))
                      (t (tone-player tone))))
            ((and (= what 3) tone-player) (tone-player nil))))
})

@const-end
