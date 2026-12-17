; WS2812 / NeoPixel LED driver, assumes a 50 MHz core clock. 62 cycles per bit = 800 kHz.
;   bit 0: high 17 cycles (340 ns), low 45     bit 1: high 35 cycles (700 ns), low 27
; Pin 0 is the data line. Host pushes the colour bytes in the order the LEDs want them (G, R, B).
.out_base 0
.out_count 1
.set_base 0
.set_count 1
    set pindirs, 1
    set pins, 0
start:
    pull block
    mov osr, ::osr       ; MSB first
    set x, 7
bit:
    set pins, 1 [1]      ; line goes high
    out y, 1             ; next bit into Y
    jmp !y, zero
one:                     ; hold high until cycle 35
    nop [7]
    nop [7]
    nop [7]
    nop [6]
    set pins, 0 [7]      ; line low, then pad the low time to 27 cycles
    nop [7]
    nop [7]
    nop [1]
    jmp x--, bit
    jmp start
zero:                    ; hold high until cycle 17
    nop [7]
    nop [4]
    set pins, 0 [7]      ; line low, then pad the low time to 45 cycles
    nop [7]
    nop [7]
    nop [7]
    nop [7]
    nop [3]
    jmp x--, bit
    jmp start
