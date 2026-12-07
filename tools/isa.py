"""Protocol Emulator ISA v0.2 -- 8-bit datapath, 16-bit instructions.

Word layout:  [15:13] opcode | [12:10] delay | [9:5] argA | [4:0] argB
An instruction takes 1 cycle plus `delay` extra cycles (delay 0..7).
"""

OP_JMP, OP_WAIT, OP_IN, OP_OUT, OP_PP, OP_MOV, OP_SET, OP_MISC = range(8)

JMP_COND = {"always": 0, "!x": 1, "x--": 2, "!y": 3, "y--": 4, "pin": 5, "!pin": 6}
IN_SRC = {"pins": 0, "x": 1, "y": 2, "null": 3}
OUT_DST = {"pins": 0, "x": 1, "y": 2, "pindirs": 3, "null": 4}
SET_DST = {"pins": 0, "x": 1, "y": 2, "pindirs": 3}
MOV_DST = {"x": 0, "y": 1, "pins": 2, "isr": 3, "osr": 4}
MOV_SRC = {"x": 0, "y": 1, "pins": 2, "null": 3, "isr": 4, "osr": 5, "status": 6}
MOV_OP = {"none": 0, "invert": 1, "reverse": 2}

MISC_NOP, MISC_HALT = 0, 1

MEM_WORDS = 32          # instruction memory depth
FIFO_DEPTH = 4          # TX and RX FIFO depth (bytes)


def pack(op, delay, a, b):
    if not (0 <= op < 8 and 0 <= delay < 8 and 0 <= a < 32 and 0 <= b < 32):
        raise ValueError(f"field out of range: op={op} delay={delay} a={a} b={b}")
    return (op << 13) | (delay << 10) | (a << 5) | b


def unpack(word):
    return (word >> 13) & 7, (word >> 10) & 7, (word >> 5) & 31, word & 31


NOP_WORD = pack(OP_MISC, 0, MISC_NOP, 0)
