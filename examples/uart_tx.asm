; UART transmitter, 8N1, one bit = 8 core cycles. TX on pin 0.
.out_base 0
.out_count 1
.set_base 0
.set_count 1
    set pins, 1          ; idle high first, so enabling the output does not glitch the line
    set pindirs, 1
start:
    pull block           ; wait for a byte from the host
    set pins, 0 [6]      ; start bit (7 cycles)
    set x, 7             ; +1 cycle = 8
bit:
    out pins, 1 [6]      ; data bit, LSB first (7 cycles)
    jmp x--, bit         ; +1 cycle = 8 per bit
    set pins, 1 [6]      ; stop bit (7 cycles)
    jmp start            ; +1 cycle = 8
