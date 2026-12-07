"""Tests for the protocol emulator.

RTL simulation:   checks the Verilog against the Python golden model (tools/iss.py) cycle for cycle.
Gate-level sim:   internal signals are not visible, so only port-level checks run
                  (UART frames decoded from the pins, bytes read back over the SPI host interface).
"""
import os
import random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge

from asm import assemble
from iss import Core, Config
from isa import *

EX = os.path.join(os.path.dirname(__file__), "..", "examples")
SYNC = 2                      # input synchroniser depth in the RTL
HALF = 8                      # SPI half period in core clocks
LEAD = 300                    # port-only mode: cycles to record before the program is surely running


def core_of(dut):
    """Return the core instance if internal signals are visible (RTL sim), else None.
    Set PE_PORTS_ONLY=1 to force port-level checks only (what the gate-level run does)."""
    if os.environ.get("PE_PORTS_ONLY"):
        return None
    try:
        return dut.user_project.u_core
    except AttributeError:
        return None


# ---------------------------------------------------------------- host (SPI) driver
def setui(dut, sck, mosi, cs):
    dut.ui_in.value = sck | (mosi << 1) | (cs << 2)


async def spi_xfer(dut, tx):
    rx = []
    setui(dut, 0, 0, 1)
    await ClockCycles(dut.clk, 4)
    setui(dut, 0, 0, 0)
    await ClockCycles(dut.clk, HALF)
    for byte in tx:
        r = 0
        for i in range(7, -1, -1):
            bit = (byte >> i) & 1
            setui(dut, 0, bit, 0)
            await ClockCycles(dut.clk, HALF)
            setui(dut, 1, bit, 0)
            await ClockCycles(dut.clk, HALF)
            r = (r << 1) | (int(dut.uo_out.value) & 1)
        rx.append(r)
    setui(dut, 0, 0, 0)
    await ClockCycles(dut.clk, HALF)
    setui(dut, 0, 0, 1)
    await ClockCycles(dut.clk, 4)
    return rx


async def load(dut, words, cfg):
    words = list(words) + [NOP_WORD] * (MEM_WORDS - len(words))
    payload = []
    for w in words:
        payload += [w >> 8, w & 0xFF]
    await spi_xfer(dut, [0x01] + payload)
    c = Config(**cfg)
    await spi_xfer(dut, [0x02, c.out_base, c.out_count, c.set_base, c.set_count,
                         c.in_base, c.jmp_pin, c.od_mask])


async def reset(dut):
    cocotb.start_soon(Clock(dut.clk, 20, unit="ns").start())
    dut.ena.value = 1
    dut.uio_in.value = 0xFF
    dut.rst_n.value = 0
    setui(dut, 0, 0, 1)
    await ClockCycles(dut.clk, 6)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 4)


async def status(dut):
    return (await spi_xfer(dut, [0x06, 0x00]))[1]


# ---------------------------------------------------------------- lock-step comparison
def snap_dut(dut):
    c = core_of(dut)
    return dict(pc=int(c.pc.value), x=int(c.x.value), y=int(c.y.value), isr=int(c.isr.value),
                osr=int(c.osr.value), latch=int(c.latch.value), oe=int(c.oe.value),
                delay=int(c.delay.value), halted=int(c.halted.value))


def snap_iss(iss):
    return dict(pc=iss.pc, x=iss.x, y=iss.y, isr=iss.isr, osr=iss.osr, latch=iss.latch,
                oe=iss.oe, delay=iss.delay, halted=int(iss.halted))


async def lockstep(dut, iss, ext_fn, n):
    """Drive the pins for n cycles and record the pin levels.

    With internal visibility (RTL sim): wait for the core to start, then compare RTL and ISS
    state after every cycle. Without it (gate level): just record the port-level waveform."""
    core = core_of(dut)
    if core is not None:
        while int(core.run.value) == 0:
            await FallingEdge(dut.clk)
    wave = []
    for c in range(n):
        dut.uio_in.value = ext_fn(c)
        await FallingEdge(dut.clk)
        if core is not None:
            iss.tick(ext_fn(c - SYNC) if c >= SYNC else 0xFF)
            d, s = snap_dut(dut), snap_iss(iss)
            assert d == s, f"cycle {c}: RTL {d} != ISS {s}"
        oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
        drv_hi, drv_lo = oe & out, oe & ~out & 0xFF
        wave.append(((ext_fn(c - SYNC) if c >= SYNC else 0xFF) | drv_hi) & ~drv_lo & 0xFF)
    return wave


async def run_program(dut, words, cfg, n, ext_fn=None, tx_bytes=()):
    ext_fn = ext_fn or (lambda c: 0xFF)
    await spi_xfer(dut, [0x03, 0x02])            # clear core + FIFOs, run=0
    await load(dut, words, cfg)
    iss = Core(words, Config(**cfg))
    for b in tx_bytes:
        await spi_xfer(dut, [0x04, b])
        iss.host_push_tx(b)
    dut.uio_in.value = 0xFF
    await ClockCycles(dut.clk, 4)
    # Without internal visibility we cannot see when the core starts, so start recording before the
    # run command, allow for its duration, and shift the stimulus so it arrives after the core is running.
    lead = 0 if core_of(dut) is not None else LEAD
    shifted = lambda c: ext_fn(c - lead)
    t = cocotb.start_soon(lockstep(dut, iss, shifted, n + lead))
    await spi_xfer(dut, [0x03, 0x01])            # run
    wave = await t
    await spi_xfer(dut, [0x03, 0x00])            # stop
    return iss, wave


def asm_file(name):
    words, cfg, _ = assemble(open(os.path.join(EX, name)).read())
    return words, cfg


# ---------------------------------------------------------------- tests
@cocotb.test()
async def test_host_interface(dut):
    await reset(dut)
    assert await status(dut) == 0b010                 # rx empty, tx not full, not halted
    for b in (1, 2, 3, 4):
        await spi_xfer(dut, [0x04, b])
    assert await status(dut) == 0b011                 # tx full
    await spi_xfer(dut, [0x03, 0x02])                 # clear
    assert await status(dut) == 0b010


@cocotb.test()
async def test_uart_tx_lockstep(dut):
    await reset(dut)
    words, cfg = asm_file("uart_tx.asm")
    for byte in (0x55, 0xA3, 0x00, 0xFF):
        iss, wave = await run_program(dut, words, cfg, 140, tx_bytes=[byte])
        lvl = [w & 1 for w in wave]
        s = next(i for i in range(1, len(lvl)) if lvl[i - 1] == 1 and lvl[i] == 0)
        val = sum(lvl[s + 12 + 8 * k] << k for k in range(8))
        assert val == byte and lvl[s + 76] == 1, f"UART TX byte {byte:#x} decoded as {val:#x}"
    dut._log.info("UART TX: RTL matches ISS cycle for cycle and decodes correctly")


def uart_frame(byte, t0, bit=8):
    def f(c):
        if c < t0 or c >= t0 + 10 * bit:
            return 0xFF
        k = (c - t0) // bit
        level = 0 if k == 0 else (1 if k == 9 else (byte >> (k - 1)) & 1)
        return 0xFE | level
    return f


@cocotb.test()
async def test_uart_rx_lockstep(dut):
    await reset(dut)
    words, cfg = asm_file("uart_rx.asm")
    for byte in (0x55, 0xA3, 0x00, 0xFF, 0x81):
        iss, _ = await run_program(dut, words, cfg, 180, ext_fn=uart_frame(byte, 30))
        got = (await spi_xfer(dut, [0x05, 0x00]))[1]
        assert got == byte, f"UART RX: sent {byte:#x}, host read {got:#x}"
        if core_of(dut) is not None:
            assert iss.host_pop_rx() == byte
    dut._log.info("UART RX: RTL matches ISS cycle for cycle and delivers the byte over SPI")


def random_program(rng):
    words = []
    for _ in range(MEM_WORDS):
        op = rng.choice([OP_JMP] * 3 + [OP_WAIT, OP_IN, OP_OUT, OP_PP, OP_MOV, OP_SET, OP_SET, OP_MISC])
        d = rng.choice([0, 0, 0, 1, 2, 7])
        if op == OP_JMP:
            a, b = rng.randint(0, 6), rng.randint(0, 31)
        elif op == OP_WAIT:
            a, b = (rng.randint(0, 1) << 4) | rng.randint(0, 7), 0
        elif op == OP_IN:
            a, b = rng.randint(0, 3), rng.randint(0, 8)
        elif op == OP_OUT:
            a, b = rng.randint(0, 4), rng.randint(0, 8)
        elif op == OP_PP:
            a, b = rng.randint(0, 3), 0
            if not (a & 2) and rng.random() < 0.5:
                a |= 2
        elif op == OP_MOV:
            a, b = rng.randint(0, 4), (rng.randint(0, 2) << 3) | rng.randint(0, 6)
        elif op == OP_SET:
            a, b = rng.randint(0, 3), rng.randint(0, 31)
        else:
            a, b = (1 if rng.random() < 0.02 else 0), 0
        words.append(pack(op, d, a, b))
    cfg = dict(out_base=rng.randint(0, 7), out_count=rng.randint(0, 8), set_base=rng.randint(0, 7),
               set_count=rng.randint(0, 5), in_base=rng.randint(0, 7), jmp_pin=rng.randint(0, 7),
               od_mask=rng.choice([0, 0, 0xFF, rng.randint(0, 255)]))
    return words, cfg


@cocotb.test()
async def test_random_programs_lockstep(dut):
    if core_of(dut) is None:
        dut._log.info("gate-level run: internal signals not visible, random lock-step test skipped")
        return
    await reset(dut)
    rng = random.Random(1234)
    for n in range(25):
        words, cfg = random_program(rng)
        # outside world changes every few cycles
        stim = [rng.randint(0, 255) for _ in range(120)]
        ext_fn = lambda c, s=stim: s[(c // 3) % len(s)] if c >= 0 else 0xFF
        tx = [rng.randint(0, 255) for _ in range(rng.randint(0, 4))]
        iss, _ = await run_program(dut, words, cfg, 300, ext_fn=ext_fn, tx_bytes=tx)
        # compare what the RX FIFO ended up holding
        want = []
        while (b := iss.host_pop_rx()) is not None:
            want.append(b)
        got = []
        for _ in want:
            got.append((await spi_xfer(dut, [0x05, 0x00]))[1])
        assert got == want, f"program {n}: RX FIFO RTL {got} != ISS {want}"
    dut._log.info("25 random programs: RTL == ISS every cycle, RX FIFO contents match")
