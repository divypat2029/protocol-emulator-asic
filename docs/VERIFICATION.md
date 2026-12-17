# Verification

## Approach

The chip is small and every instruction is cycle-exact, so the most useful check is to compare it, cycle by cycle, against an independent model.

1. **Golden model.** `tools/iss.py` is a Python model of the chip. It executes one instruction per cycle with the same delay, stall and FIFO behaviour as the hardware.
2. **Lock-step comparison.** The cocotb tests run the Verilog and the model side by side. After every clock cycle they compare `pc`, `x`, `y`, `isr`, `osr`, the output latch, the output enables, the delay counter and the halted flag. Any difference fails the test and prints the cycle number and both states. The Verilog sees its inputs through a 2-flop synchronizer, so the model is fed the same stimulus 2 cycles later.
3. **Everything goes through the real host interface.** Programs, config and data are loaded over the SPI host port, exactly as the RP2350 would do it. This tests the host interface and the core together.

## What is tested

| Test | What it checks |
|---|---|
| Host interface | Status bits, TX FIFO fill and clear over SPI |
| UART transmit | Frames for 4 different bytes, decoded from the pins; RTL equals model every cycle |
| UART receive | 5 different bytes fed in as UART frames; the host reads each byte back over SPI |
| Random programs | 25 random 32-instruction programs, 300 cycles each. Random config (pin groups, counts, open-drain masks), random pin stimulus changing every 3 cycles, random TX FIFO contents. RTL equals model every cycle, and the RX FIFO contents match at the end |
| SPI master | Closed loop against a SPI slave model. The slave receives the bytes sent, the host reads the replies |
| I2C master | Closed loop against an I2C slave that stretches the clock for 9 cycles on every byte. Address ACK, three data bytes, STOP. A second model test covers a NACK |
| WS2812 | The 800 kHz waveform is decoded from the pin; 24 bits with high times of 17 or 35 cycles |
| Assembler and model | 31 pytest tests: encode/decode round trips, error messages, delay timing, FIFO blocking and non-blocking behaviour, open-drain wired-AND |

The random test generates only valid instruction encodings and covers every instruction type, including stalls on empty and full FIFOs and open-drain pins.

## Gate level and lint

- The Tiny Tapeout `gl_test` job runs the tests on the synthesized gate-level netlist. The internal-signal comparisons are skipped there, because the netlist does not keep those names, so it runs the port-level checks: the host interface and the UART transmit and receive frames. All of them pass.
- The Verilog is clean under `verilator --lint-only -Wall`.
- The Tiny Tapeout precheck passes.

## What the tests caught

- **Host MISO timing.** The first version of the SPI host port changed the output bit at the wrong moment. The UART receive read-back returned the right byte with its last bit wrong. The slave now only changes MISO on the falling clock edge.
- **Pin start-up glitch.** The chip's pins power up driving low. The first SPI master briefly dropped chip select before setting it high, and the slave model counted it as a transfer. All the example programs now set the idle level before enabling the output.
- **Synthesis blow-up.** A per-bit loop in the pin-write function made Yosys run out of memory. It was rewritten with masks and a rotate, which is also smaller.

## What this does not cover

- No formal verification yet. The random lock-step test is the main substitute.
- The comparison model and the Verilog were written by the same person (with AI help), so a misreading of the specification could appear in both. The protocol tests (decoding real UART, SPI and I2C behaviour against independent slave models and the WS2812 timing numbers) are the guard against that.
- Nothing has run on silicon yet.

## Reproducing

```
cd test && make                          # all cocotb tests, with the lock-step checks
PE_PORTS_ONLY=1 make                     # port-level checks only, as in the gate-level run
python -m pytest tools/test_tools.py     # assembler and model tests
```

## AI tools

Claude (Anthropic) was used to help design the architecture and to write the Verilog, the Python model, the tests and this text. I ran every test and the full Tiny Tapeout flow. The verification above is what the results are based on, not the use of the tool.
