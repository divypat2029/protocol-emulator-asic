<!---
This file is used to generate your project datasheet. Please fill in the information below and delete any unused sections.
You can also include images in this folder and reference them in the markdown.
-->

## How it works

This chip is a small programmable pin-processor. Instead of hardwiring UART, SPI or I2C, it runs a tiny program that reads pins, drives pins and waits, with exact cycle timing. The protocol lives in the program, so the chip can speak protocols that were not planned when it was made.

It has a 16-bit instruction set (JMP, WAIT, IN, OUT, PUSH/PULL, MOV, SET, NOP/HALT), registers X and Y, shift registers, TX and RX FIFOs, and a per-instruction delay field for cycle-exact timing. The eight bidirectional pins support open-drain mode for I2C.

A host (for example the RP2350 on the demo board) loads the program through a small byte-wide write port and exchanges data through the FIFOs.

## How to test

1. Assemble a program with the Python assembler in the tools folder.
2. Load it into the chip through the host interface.
3. Start the core and watch the protocol pins.

Example programs for UART, SPI and I2C are included in the repository. Simulation tests run with cocotb from the test folder.

## External hardware

None is required. Connect the protocol pins (uio[7:0]) to the device you want to talk to. For 5 V devices, use a level shifter, since the I/O is 3.3 V.
