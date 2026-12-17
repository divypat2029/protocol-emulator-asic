# Programmable Protocol Emulator ASIC

A small reprogrammable chip for the Jane Street Protocol Emulator ASIC competition (Tiny Tapeout, IHP 130 nm, 8x4 tiles).

The idea is simple. A microcontroller can fake a serial protocol by flipping pins at exactly the right moments. This chip is built to do only that job. It is a tiny processor whose instructions all deal with pins and timing, and the protocol lives in the program you load, not in the silicon. UART, SPI and I2C are just programs. A protocol nobody planned for is another program.

## What is in the chip

- 8-bit pin processor with 16-bit instructions and a 32-word program memory
- Instructions: `JMP`, `WAIT`, `IN`, `OUT`, `PUSH/PULL`, `MOV`, `SET`, `NOP/HALT`
- A 0 to 7 cycle delay field on every instruction, so timing is exact and set by the program
- Registers X and Y, input and output shift registers, a 4-byte TX FIFO and a 4-byte RX FIFO
- 8 protocol pins (`uio[7:0]`), each push-pull or open-drain, which is what I2C and clock stretching need
- A SPI slave port so a host (the RP2350 on the demo board) can load programs and exchange data

The instruction set is in [docs/ISA.md](docs/ISA.md). The datasheet text and the host protocol are in [docs/info.md](docs/info.md).

## Programs that run on it

All of these are in `examples/` and are tested (see below).

| Program | What it does | Cycles per bit |
|---|---|---|
| `uart_tx.asm` | UART transmitter, 8N1 | 8 |
| `uart_rx.asm` | UART receiver, 8N1, samples mid-bit | 8 |
| `spi_master.asm` | SPI master, mode 0, MSB first | 7 |
| `i2c_master.asm` | I2C master write, clock stretching, NACK handling | about 11 |
| `ws2812.asm` | WS2812 LED driver, 800 kHz at a 50 MHz core clock | 62 |

The last one matters for the point of the contest. The WS2812 protocol has timing that none of the other four share, and it needed no hardware change.

## Pins

| Pin | Function |
|---|---|
| `ui[0]`, `ui[1]`, `ui[2]` | Host SPI: SCK, MOSI, CS_N |
| `uo[0]` | Host SPI MISO |
| `uo[1]`, `uo[2]`, `uo[3]` | HALTED, RX byte available, TX FIFO has room |
| `uio[7:0]` | Protocol pins PIN0 to PIN7, driven by the running program |

## Toolchain

- `tools/asm.py`: assembler. `python tools/asm.py examples/uart_tx.asm -o uart_tx.hex` writes the 32 program words and the config bytes.
- `tools/iss.py`: cycle-accurate Python model of the chip. It is the reference the Verilog is checked against.
- `tools/slaves.py`: simple SPI and I2C slave models, used to test the master programs in a closed loop.

## Running the tests

```
cd test && make                          # Verilog simulation (needs iverilog and cocotb)
python -m pytest tools/test_tools.py     # assembler and model tests
```

How the design is verified, what it caught, and what it does not cover is in [docs/VERIFICATION.md](docs/VERIFICATION.md).

## Limits

- 32 instructions of program memory and an 8-bit datapath, to keep the area small.
- Input pins pass a 2-flop synchronizer, so the core sees a pin change 2 cycles late.
- Program memory and the FIFOs lose their contents when the design is deselected, so the host reloads the program each time it selects the chip.
- Not yet run on real silicon. The IHP CMOS5L shuttle is not back.
- WS2812 timing assumes a 50 MHz core clock. At another clock the delay values need rescaling.

## Layout

```
src/        Verilog: project.v (top), pe_core.v, pe_host.v, pe_fifo.v
test/       cocotb tests (RTL against the Python model, UART frames, host port)
tools/      assembler, Python model, slave models, model tests
examples/   assembly programs
docs/       ISA.md, info.md, VERIFICATION.md
```

## How AI tools were used

I used Claude (Anthropic) throughout this project: to talk through the architecture, to write and revise the Verilog, the Python model and the tests, and to draft these documents. Everything was checked by running it. The Verilog was compared against the Python model in simulation, linted with Verilator, built through the Tiny Tapeout flow, and the gate-level tests pass. The details are in docs/VERIFICATION.md.
