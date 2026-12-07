<!---
This file is used to generate your project datasheet.
-->

## How it works

A tiny programmable pin-processor. Instead of hardwiring UART, SPI or I2C, the chip runs a small program that reads pins, drives pins and waits, with exact cycle timing. The protocol lives in the program, so a new protocol is just a new program loaded after fabrication.

**Core.** 16-bit instructions, 32-word program memory, 8-bit registers X and Y, input and output shift registers, a 4-byte TX FIFO (host to chip) and a 4-byte RX FIFO (chip to host). Instructions: JMP, WAIT, IN, OUT, PUSH/PULL, MOV, SET, NOP/HALT. Every instruction has a 0 to 7 cycle delay field, which gives cycle-exact timing for baud rates and bus clocks. Each of the eight protocol pins (uio[7:0]) can be push-pull or open-drain (needed for I2C and clock stretching). The full instruction set is in docs/ISA.md.

**Host interface.** The host (for example the RP2350 on the demo board) talks to the chip over a SPI slave on ui[0] SCK, ui[1] MOSI, ui[2] CS_N and uo[0] MISO (mode 0, SPI clock below clk/4). A transaction is CS low, a command byte, payload bytes, CS high:

| Command | Meaning |
|---|---|
| 0x01 | Load program: 64 payload bytes = 32 words, high byte first |
| 0x02 | Load config: out_base, out_count, set_base, set_count, in_base, jmp_pin, od_mask |
| 0x03 | Control: bit 0 = run, bit 1 = clear core and FIFOs |
| 0x04 | Push payload bytes into the TX FIFO |
| 0x05 | Read one byte from the RX FIFO (send one dummy byte, the answer is the FIFO head) |
| 0x06 | Read status: bit 0 TX FIFO full, bit 1 RX FIFO empty, bit 2 halted |

Status is also on uo[1] (halted), uo[2] (RX byte available) and uo[3] (TX FIFO has room).

**Toolchain.** `tools/asm.py` turns an assembly file into the 32 program words and the config bytes. `tools/iss.py` is a cycle-accurate Python model of the chip; the RTL is checked against it cycle for cycle, including 25 random programs. Example programs in `examples/`: UART transmit and UART receive (8N1, 8 core cycles per bit).

## How to test

1. Assemble: `python tools/asm.py examples/uart_tx.asm -o uart_tx.hex` (writes `uart_tx.hex` and `uart_tx.cfg.json`).
2. Reset the chip, then send command 0x01 with the 64 program bytes, command 0x02 with the 7 config bytes, command 0x04 with the byte(s) to transmit, and finally command 0x03 with 0x01 to start the core.
3. Watch uio[0]: the UART frame appears there. For UART receive, load `uart_rx.asm`, drive uio[0] with a UART frame, and read the byte with command 0x05.
4. Simulation: `cd test && make` runs all tests (RTL against the Python model, UART frames, SPI host interface).

## External hardware

None required. Connect uio[7:0] to the device you want to talk to. The I/O is 3.3 V, so use a level shifter for 5 V devices. I2C needs external pull-ups.
