# Protocol Emulator ISA v0.2

An 8-bit pin-processor. The protocol lives in the program, not in the silicon.

## Machine state
- Program memory: 32 x 16-bit words (loaded by the host; lost when the design is deselected)
- Registers: X, Y, ISR, OSR (all 8-bit), ISR/OSR bit counters
- TX FIFO (host to chip) and RX FIFO (chip to host): 4 x 8-bit each
- 8 protocol pins: output latch, output enable, optional open-drain per pin
- Config (set by host): out_base, out_count, set_base, set_count, in_base, jmp_pin, od_mask

## Instruction word
`[15:13] opcode | [12:10] delay | [9:5] argA | [4:0] argB`

An instruction takes 1 cycle plus `delay` cycles (0-7). A stalled instruction (wait, blocking push/pull)
retries every cycle; its delay starts after it finally executes.

| Op | Name | argA | argB |
|---|---|---|---|
| 000 | JMP | cond: 0 always, 1 !x, 2 x-- , 3 !y, 4 y--, 5 pin, 6 !pin | target address |
| 001 | WAIT | bit4 = polarity, bits 2:0 = pin (absolute) | - |
| 010 | IN | src: 0 pins, 1 x, 2 y, 3 null | bit count 1-8 (8 encodes as 0) |
| 011 | OUT | dst: 0 pins, 1 x, 2 y, 3 pindirs, 4 null | bit count 1-8 |
| 100 | PUSH/PULL | bit0: 0 push, 1 pull; bit1: 1 block | - |
| 101 | MOV | dst: 0 x, 1 y, 2 pins, 3 isr, 4 osr | bits 4:3 op (0 none, 1 invert, 2 bit-reverse), bits 2:0 src: 0 x, 1 y, 2 pins, 3 null, 4 isr, 5 osr, 6 status |
| 110 | SET | dst: 0 pins, 1 x, 2 y, 3 pindirs | 5-bit immediate |
| 111 | MISC | 0 nop, 1 halt | - |

## Semantics
- `x--` / `y--`: jump if non-zero, then decrement (always decrements).
- IN/OUT shift right (LSB first). IN puts new bits at the top of ISR, so 8 single-bit INs leave the first bit in bit 0.
- `pull block` stalls on an empty TX FIFO; `pull noblock` on empty copies X into OSR. PULL sets the OSR count to 8.
- `push` writes ISR to the RX FIFO and clears ISR. `push noblock` on a full FIFO drops the byte.
- OUT/MOV `pins` write `out_count` bits at `out_base`; SET `pins` writes `set_count` bits at `set_base`. `pindirs` targets the output enables the same way.
- Open-drain pin (od_mask bit set) with output enabled: latch 0 pulls the pin low, latch 1 releases it (wired-AND with the outside world). This gives I2C and clock stretching (`wait 1 pin SCL`).
- `status` = bit0 TX FIFO empty, bit1 RX FIFO full.

## Tools
- `tools/asm.py prog.asm -o prog.hex` writes `prog.hex` (one 16-bit word per line) and `prog.cfg.json`
- `tools/iss.py` is the cycle-accurate golden model the RTL will be checked against
- `python -m pytest tools/test_tools.py` runs the tests

## Hardware notes
- Protocol inputs go through a 2-flop synchroniser, so the core sees a pin change 2 core cycles after it happens
  on the pad. The golden model takes this as `ext_fn(c - 2)` in the lock-step test; account for it in tight timing.
- ISR/OSR bit counters exist in the golden model only; no instruction reads them, so the RTL leaves them out.
- The host must load all 32 program words (the assembler pads with NOPs); program memory is not reset.
- Core clock = chip clock. The host SPI clock must stay below clk/4.
