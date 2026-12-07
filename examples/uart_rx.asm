; UART receiver, 8N1, one bit = 8 core cycles. RX on pin 0.
; Delay field maxes out at 7, so the 11-cycle skip to the middle of bit 0 is split in two.
.in_base 0
.jmp_pin 0
start:
    wait 0 pin 0 [7]     ; falling edge of start bit (+7 delay = 8 cycles)
    nop [2]              ; +3 cycles = 11, so `set` runs at edge+11
    set x, 7             ; first sample lands at edge+12 = middle of bit 0
bit:
    in pins, 1 [6]       ; sample (7 cycles)
    jmp x--, bit         ; +1 cycle = 8 per bit
    push block           ; byte to the host
    jmp start
