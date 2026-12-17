import os
import pytest
from asm import assemble, disasm, AsmError
from iss import Core, Config
from isa import *

EX = os.path.join(os.path.dirname(__file__), "..", "examples")


def load_words(name):
    words, cfg, _ = assemble(open(os.path.join(EX, name)).read())
    return words, cfg


def load(src_or_file, is_file=False):
    text = open(os.path.join(EX, src_or_file)).read() if is_file else src_or_file
    words, cfg, _ = assemble(text)
    return Core(words, Config(**cfg))


# ---------- assembler ----------
def test_roundtrip_disasm():
    src = """
    l: jmp x--, l [2]
    wait 1 pin 5
    in pins, 3
    out pindirs, 8
    pull noblock
    push block [7]
    mov y, ::osr
    mov x, !pins
    set pins, 31
    nop
    halt
    """
    words, _, _ = assemble(src)
    again, _, _ = assemble("\n".join(disasm(w) for w in words))
    assert words == again


def test_assembler_errors():
    for bad in ["set pins, 32", "in pins, 9", "bogus", "jmp nowhere", "nop [8]", "mov x, zzz", ".foo 1"]:
        with pytest.raises(AsmError):
            assemble(bad)
    with pytest.raises(AsmError):
        assemble("nop\n" * 33)


def test_directives_and_labels():
    words, cfg, labels = assemble(".out_base 3\n.od_mask 0xff\nstart: nop\nend: jmp start")
    assert cfg == {"out_base": 3, "od_mask": 255} and labels == {"start": 0, "end": 1}
    assert disasm(words[1]) == "jmp 0"


# ---------- core semantics ----------
def test_delay_timing():
    c = load("set x, 1 [3]\nset y, 2\nhalt")
    for _ in range(4):           # cycles 0..3: x set, then 3 delay cycles
        c.tick()
    assert c.x == 1 and c.y == 0
    c.tick()                     # cycle 4: next instruction
    assert c.y == 2


def test_jmp_x_decrement():
    c = load("set x, 4\nl: jmp x--, l\nhalt")
    c.run(1 + 5 + 1)             # set, five jmp executions, halt
    assert c.halted and c.x == 255


def test_jmp_pin_and_wait():
    c = load("wait 0 pin 2\nset x, 9\nhalt")
    c.run(5, lambda i: 0xFF)     # pin 2 high: stalled
    assert c.x == 0 and not c.halted
    c.run(3, lambda i: 0xFB)     # pin 2 low: continues
    assert c.x == 9 and c.halted
    c = load(".jmp_pin 1\njmp pin, t\nset x, 1\nhalt\nt: set x, 2\nhalt")
    c.run(5, lambda i: 0xFF)
    assert c.x == 2


def test_in_out_shifts():
    c = load("pull block\nout x, 3\nout y, 5\nhalt")
    c.host_push_tx(0b10110101)
    c.run(6)
    assert c.x == 0b101 and c.y == 0b10110
    c = load("in x, 4\nin y, 4\nin null, 8\nhalt")      # count 8 encodes as 0
    c.x, c.y = 0xA, 0x5
    c.run(5)
    assert c.isr == 0x00 and c.isr_n == 8


def test_mov_ops():
    c = load("set x, 1\nmov y, ::x\nmov osr, !y\nhalt")
    c.run(4)
    assert c.y == 0x80 and c.osr == 0x7F and c.osr_n == 8


def test_fifo_block_and_noblock():
    c = load("pull block\nmov y, osr\nhalt")
    c.run(5)
    assert c.pc == 0 and not c.halted          # stalled on empty FIFO
    c.host_push_tx(0x42)
    c.run(3)
    assert c.y == 0x42 and c.halted
    c = load("set x, 7\npull noblock\nhalt")    # empty + noblock -> OSR = X
    c.run(3)
    assert c.osr == 7
    c = load("push noblock\n" * 6 + "halt")      # RX FIFO holds 4; extras dropped
    c.isr = 0
    for i in range(6):
        c.isr = i
        c.tick()
    assert list(c.rx) == [0, 1, 2, 3]


def test_tx_fifo_depth():
    c = load("halt")
    assert [c.host_push_tx(i) for i in range(5)] == [True] * FIFO_DEPTH + [False]


def test_open_drain_wired_and():
    # pin 1 is open-drain: latch 0 pulls low, latch 1 releases to whatever the outside drives
    c = load(".set_base 1\n.set_count 1\n.od_mask 2\nset pindirs, 1\nset pins, 0\nset pins, 1\nhalt")
    w = c.run(4, lambda i: 0xFF)
    assert (w[1] >> 1) & 1 == 0      # driving 0
    assert (w[2] >> 1) & 1 == 1      # released, pulled up externally
    c = load(".set_base 1\n.set_count 1\n.od_mask 2\nset pindirs, 1\nset pins, 1\nhalt")
    w = c.run(3, lambda i: 0xFD)     # a slave holds pin 1 low while we have released it
    assert (w[1] >> 1) & 1 == 0


def test_pushpull_pin_drive():
    c = load(".set_base 0\n.set_count 2\nset pindirs, 3\nset pins, 2\nhalt")
    w = c.run(3, lambda i: 0xFF)
    assert w[2] & 3 == 2


# ---------- UART programs ----------
def uart_decode(wave, pin=0, bit=8):
    """Find the first falling edge on `pin`, sample bit centres, return (byte, start_idx, stop_ok)."""
    lvl = [(w >> pin) & 1 for w in wave]
    s = next(i for i in range(1, len(lvl)) if lvl[i - 1] == 1 and lvl[i] == 0)
    val = sum(lvl[s + bit + bit // 2 + bit * k] << k for k in range(8))
    return val, s, lvl[s + 9 * bit + bit // 2] == 1


@pytest.mark.parametrize("byte", [0x55, 0xA3, 0x00, 0xFF, 0x01, 0x80])
def test_uart_tx(byte):
    c = load("uart_tx.asm", True)
    c.host_push_tx(byte)
    wave = c.run(120)
    val, start, stop_ok = uart_decode(wave)
    assert val == byte and stop_ok
    assert all(((w >> 0) & 1) == 0 for w in wave[start:start + 8])    # start bit is exactly 8 cycles


def test_uart_tx_back_to_back():
    c = load("uart_tx.asm", True)
    for b in (0x12, 0x34):
        c.host_push_tx(b)
    wave = c.run(200)
    v1, s1, _ = uart_decode(wave)
    v2, s2, _ = uart_decode(wave[s1 + 80:])
    assert (v1, v2) == (0x12, 0x34)
    assert s2 == 1                    # frame period is 81 cycles (one extra cycle for `pull`)


def frame(byte, t0, bit=8):
    """Line level (as 8-bit pin word, pin 0) for a UART frame starting at cycle t0."""
    def f(c):
        if c < t0 or c >= t0 + 10 * bit:
            return 0xFF
        k = (c - t0) // bit
        level = 0 if k == 0 else (1 if k == 9 else (byte >> (k - 1)) & 1)
        return 0xFE | level
    return f


@pytest.mark.parametrize("byte", [0x55, 0xA3, 0x00, 0xFF, 0x01, 0x80])
def test_uart_rx(byte):
    c = load("uart_rx.asm", True)
    c.run(200, frame(byte, 30))
    assert c.host_pop_rx() == byte


def test_uart_rx_back_to_back():
    c = load("uart_rx.asm", True)
    f1, f2 = frame(0xC3, 20), frame(0x5A, 20 + 80)
    c.run(300, lambda i: f1(i) & f2(i))
    assert [c.host_pop_rx(), c.host_pop_rx()] == [0xC3, 0x5A]


def test_uart_loopback():
    """TX program output fed straight into the RX program on a second core."""
    tx, rx = load("uart_tx.asm", True), load("uart_rx.asm", True)
    tx.host_push_tx(0x9C)
    line = 0xFF
    for _ in range(200):
        line = tx.tick(0xFF) | 0xFE
        rx.tick(line)
    assert rx.host_pop_rx() == 0x9C


# ---------- SPI / I2C / WS2812 example programs ----------
from slaves import SPISlave, I2CSlave, closed_loop


def test_spi_master():
    words, cfg = load_words("spi_master.asm")
    slave = SPISlave([0x5A, 0xC3, 0x00])
    send = [0x3C, 0xA5, 0xFF]
    _, iss = closed_loop(words, cfg, slave, 700, tx_bytes=send)
    assert slave.rx_bytes == send
    assert [iss.host_pop_rx() for _ in send] == [0x5A, 0xC3, 0x00]


def test_i2c_master_write_with_stretching():
    words, cfg = load_words("i2c_master.asm")
    slave = I2CSlave(0x42, stretch=9)
    _, iss = closed_loop(words, cfg, slave, 900, tx_bytes=[0x42 << 1, 0xDE, 0xAD, 0x01])
    assert slave.acked_addr and slave.rx_bytes == [0xDE, 0xAD, 0x01]
    assert slave.stops >= 1


def test_i2c_master_nack():
    words, cfg = load_words("i2c_master.asm")
    slave = I2CSlave(0x50)                       # nobody at 0x42
    _, iss = closed_loop(words, cfg, slave, 400, tx_bytes=[0x42 << 1])
    assert not slave.acked_addr and slave.rx_bytes == [] and slave.stops >= 1


def test_ws2812_timing():
    words, cfg = load_words("ws2812.asm")
    data = [0xA5, 0x0F, 0xF0]
    c = Core(words, Config(**cfg))
    for b in data:
        c.host_push_tx(b)
    wave = [w & 1 for w in c.run(3 * 8 * 64 + 200)]
    edges = [i for i in range(1, len(wave)) if wave[i] != wave[i - 1]]
    rises, falls = edges[0::2], edges[1::2]
    bits = []
    for r, f in zip(rises, falls):
        high = f - r
        assert high in (17, 35), f"unexpected high time {high}"
        bits.append(1 if high == 35 else 0)
    got = [int("".join(map(str, bits[i * 8:i * 8 + 8])), 2) for i in range(3)]
    assert got == data
    periods = [b - a for a, b in zip(rises, rises[1:])]
    assert all(62 <= p <= 66 for p in periods), periods
