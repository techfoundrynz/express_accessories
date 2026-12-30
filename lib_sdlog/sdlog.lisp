@const-start

; Logs values to the SD card of a VESC Express. Based on the logger of vesc_pkg's
; logui. The host defines (sdlog-report kind text), see README.md.
;
; Format of a field
; (optKey optName optUnit optPrecision optIsRel optIsTime value-function)
;
; All entries except value-function are optional and
; default values will be used if they are left out.

(def sdlog-running false)

(defun sdlog-parse (id lst res-fun)
    (looprange row 0 (length lst)
        (let (
                (field (ix lst row))
                (get-field
                    (fn (type default)
                        (let ((f (first field)))
                            (if (eq (type-of f) type)
                                (progn
                                    (setvar 'field (rest field))
                                    f
                                )
                                default
                ))))
                (key       (get-field type-array (str-from-n row "Field %d")))
                (unit      (get-field type-array ""))
                (name      (get-field type-array key))
                (precision (get-field type-i 2))
                (is-rel    (get-field type-symbol false))
                (is-time   (get-field type-symbol false))
            )
            (res-fun
                id ; CAN id
                row ; Field
                key ; Key
                name ; Name
                unit ; Unit
                precision ; Precision
                is-rel ; Is relative
                is-time ; Is timestamp
            )
)))

(defun sdlog-thd (rate lst) {
    (loopwhile sdlog-running {
            ; Trapped: one bad field expression used to kill the writer
            ; thread silently, leaving sdlog-running true and the UI claiming
            ; the log was still recording.
            (var r (trap (log-send-f32 -2 0
                (map
                    (fn (x) (eval (ix x -1)))
                    lst
                )
            )))
            (if (eq (ix r 0) 'exit-error) {
                (sdlog-report 'error (str-merge "sdlog write " (to-str r)))
                (setq sdlog-running false)
            })
            (sleep (/ 1.0 rate))
    })
})

; Start a log of these fields, rate times per second. append-gnss is true or false.
(defun sdlog-start (fields rate append-gnss)
    (progn
        (sdlog-stop)
        (if (eq fields nil)
            (sdlog-report 'msg "Nothing to log")

            (progn
                (sdlog-parse -2 fields 'log-config-field)

                (if (= (second (f-fatinfo)) 0) (sdlog-report 'warn "sdlog no SD card"))

                (log-start
                    -2 ; CAN id
                    (length fields) ; Field num
                    rate ; Rate Hz
                    true ; Append time
                    append-gnss ; Append gnss
                )

                (setq sdlog-running true)
                (def sdlog-thd-id (spawn sdlog-thd rate fields))
                (sdlog-report 'debug (str-merge "sdlog start " (str-from-n (length fields) "%d")
                    " fields " (str-from-n rate "%.1f") "Hz"))
                (sdlog-report 'msg "Log Started")
        ))
))

(defun sdlog-stop ()
    (progn
        (log-stop -2)
        (if sdlog-running
            (progn
                (setq sdlog-running false)
                (wait sdlog-thd-id)
                (sdlog-report 'msg "Log stopped")
                (if (= (second (f-fatinfo)) 0) {
                    (sdlog-report 'msg "SD Card Error")
                })
        ))
))

@const-end
