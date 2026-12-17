; I2C master (write only), open-drain, ~11 cycles per bit, supports clock stretching.
; Pins: SCL = pin 0, SDA = pin 1. Both open-drain (od_mask 3), external pull-ups needed.
; Host pushes: address byte (7-bit address << 1, write), then the data bytes.
; A NACK ends the transfer with a STOP.
.out_base 1
.out_count 1
.set_base 0
.set_count 1
.jmp_pin 1
.od_mask 3
    set pins, 1          ; release SCL and SDA first, so enabling the outputs does not pull the bus low
    mov pins, !null
    set pindirs, 1       ; SCL is an output (open-drain)
    set x, 1
    mov osr, x
    out pindirs, 1       ; SDA is an output (open-drain)
start:
    pull block           ; address byte
    mov pins, null [3]   ; START: SDA falls while SCL is high
    set pins, 0 [3]      ; SCL low
sendbyte:
    mov osr, ::osr       ; MSB first
    set x, 7
bit:
    out pins, 1 [3]      ; SDA = data bit while SCL is low
    set pins, 1          ; release SCL
    wait 1 pin 0 [3]     ; wait until SCL really is high (clock stretching), then hold
    set pins, 0          ; SCL low
    jmp x--, bit
    mov pins, !null [3]  ; release SDA for the ACK bit
    set pins, 1          ; release SCL
    wait 1 pin 0 [1]
    jmp pin, nack        ; SDA still high = NACK
    nop [1]
    set pins, 0 [3]      ; SCL low
    mov y, status        ; bit 0 = TX FIFO empty
    jmp !y, next         ; more bytes waiting
stop:
    mov pins, null [3]   ; SDA low while SCL is low
    set pins, 1 [3]      ; SCL high
    mov pins, !null [3]  ; SDA rises while SCL is high = STOP
    jmp start
nack:
    set pins, 0 [3]
    jmp stop
next:
    pull block
    jmp sendbyte
