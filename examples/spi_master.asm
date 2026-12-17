; SPI master, mode 0, MSB first, 7 core cycles per bit (SCK high 3, low 4).
; Pins: SCK = pin 0, CS_N = pin 1 (SCK and CS_N are driven together by `set`), MOSI = pin 2, MISO = pin 3.
; Host pushes the bytes to send; each answer byte lands in the RX FIFO. CS_N is low for one byte at a time.
.out_base 2
.out_count 1
.set_base 0
.set_count 2
.in_base 3
.jmp_pin 3
    set pins, 2          ; idle levels first: CS_N high, SCK low (pins power up low)
    set pindirs, 3       ; then turn SCK and CS_N into outputs
    set x, 1
    mov osr, x
    out pindirs, 1       ; MOSI is an output
start:
    pull block           ; byte to send
    mov osr, ::osr       ; reverse so that OUT (LSB first) sends the MSB first
    set pins, 0 [3]      ; CS_N low, 4 cycles of setup
    set x, 7
bit:
    out pins, 1 [1]      ; MOSI = next bit while SCK is low
    set pins, 1 [1]      ; SCK rises (slave samples MOSI here)
    in pins, 1           ; master samples MISO while SCK is high
    set pins, 0          ; SCK falls
    jmp x--, bit
    mov isr, ::isr       ; first bit received ends up as the MSB
    push block
    set pins, 2 [3]      ; CS_N high
    jmp start
