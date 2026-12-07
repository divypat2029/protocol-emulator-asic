"""Cycle-accurate instruction-set simulator (golden model) for the protocol emulator."""
from collections import deque
from isa import *

CFG_FIELDS = ("out_base", "out_count", "set_base", "set_count", "in_base", "jmp_pin", "od_mask")


class Config:
    def __init__(self, out_base=0, out_count=1, set_base=0, set_count=1,
                 in_base=0, jmp_pin=0, od_mask=0):
        self.out_base, self.out_count = out_base, out_count
        self.set_base, self.set_count = set_base, set_count
        self.in_base, self.jmp_pin, self.od_mask = in_base, jmp_pin, od_mask

    def to_dict(self):
        return {k: getattr(self, k) for k in CFG_FIELDS}


def rev8(v):
    return int(f"{v & 0xFF:08b}"[::-1], 2)


def rotr8(v, n):
    n %= 8
    return ((v >> n) | (v << (8 - n))) & 0xFF


class Core:
    def __init__(self, words, cfg=None):
        if len(words) > MEM_WORDS:
            raise ValueError("program too long")
        self.prog = list(words) + [NOP_WORD] * (MEM_WORDS - len(words))
        self.cfg = cfg or Config()
        self.pc = 0
        self.x = self.y = 0
        self.isr = self.osr = 0
        self.isr_n = self.osr_n = 0
        self.latch = 0          # output data per pin
        self.oe = 0             # output enable (direction) per pin
        self.ext = 0xFF         # what the outside world drives (pull-ups = 1)
        self.delay = 0
        self.halted = False
        self.cycles = 0
        self.tx = deque()       # host -> chip
        self.rx = deque()       # chip -> host

    # ---- host side -------------------------------------------------
    def host_push_tx(self, byte):
        if len(self.tx) >= FIFO_DEPTH:
            return False
        self.tx.append(byte & 0xFF)
        return True

    def host_pop_rx(self):
        return self.rx.popleft() if self.rx else None

    # ---- pins ------------------------------------------------------
    def pins(self):
        """Resolved pin levels: open-drain pins are wired-AND with the outside world."""
        val = 0
        for i in range(8):
            ext_b, lat, oe = (self.ext >> i) & 1, (self.latch >> i) & 1, (self.oe >> i) & 1
            if oe:
                bit = (0 if lat == 0 else ext_b) if (self.cfg.od_mask >> i) & 1 else lat
            else:
                bit = ext_b
            val |= bit << i
        return val

    def _write(self, value, base, count, reg):
        r = self.latch if reg == "latch" else self.oe
        for i in range(count):
            pin = (base + i) % 8
            r = (r & ~(1 << pin)) | (((value >> i) & 1) << pin)
        if reg == "latch":
            self.latch = r
        else:
            self.oe = r

    def _status(self):
        return (1 if not self.tx else 0) | ((1 if len(self.rx) >= FIFO_DEPTH else 0) << 1)

    # ---- execution -------------------------------------------------
    def _exec(self, op, a, b):
        """Execute one instruction. Return False if it stalls (re-executes next cycle)."""
        c = self.cfg
        npc = (self.pc + 1) % MEM_WORDS
        if op == OP_JMP:
            if a == 0:
                taken = True
            elif a == 1:
                taken = self.x == 0
            elif a == 2:
                taken = self.x != 0
                self.x = (self.x - 1) & 0xFF
            elif a == 3:
                taken = self.y == 0
            elif a == 4:
                taken = self.y != 0
                self.y = (self.y - 1) & 0xFF
            elif a == 5:
                taken = bool((self.pins() >> c.jmp_pin) & 1)
            elif a == 6:
                taken = not ((self.pins() >> c.jmp_pin) & 1)
            else:
                raise ValueError(f"bad jmp condition {a}")
            if taken:
                npc = b
        elif op == OP_WAIT:
            if ((self.pins() >> (a & 7)) & 1) != ((a >> 4) & 1):
                return False
        elif op == OP_IN:
            n = b or 8
            src = {0: rotr8(self.pins(), c.in_base), 1: self.x, 2: self.y, 3: 0}[a]
            data = src & ((1 << n) - 1)
            self.isr = ((self.isr >> n) | (data << (8 - n))) & 0xFF
            self.isr_n = min(8, self.isr_n + n)
        elif op == OP_OUT:
            n = b or 8
            data = self.osr & ((1 << n) - 1)
            self.osr >>= n
            self.osr_n = max(0, self.osr_n - n)
            if a == 0:
                self._write(data, c.out_base, c.out_count, "latch")
            elif a == 1:
                self.x = data
            elif a == 2:
                self.y = data
            elif a == 3:
                self._write(data, c.out_base, c.out_count, "oe")
            elif a != 4:
                raise ValueError(f"bad out dest {a}")
        elif op == OP_PP:
            block, pull = (a >> 1) & 1, a & 1
            if pull:
                if self.tx:
                    self.osr, self.osr_n = self.tx.popleft(), 8
                elif block:
                    return False
                else:
                    self.osr, self.osr_n = self.x, 8
            else:
                if len(self.rx) < FIFO_DEPTH:
                    self.rx.append(self.isr)
                elif block:
                    return False
                # non-blocking push on a full FIFO drops the data
                self.isr, self.isr_n = 0, 0
        elif op == OP_MOV:
            opm, src = (b >> 3) & 3, b & 7
            v = {0: self.x, 1: self.y, 2: rotr8(self.pins(), c.in_base), 3: 0,
                 4: self.isr, 5: self.osr, 6: self._status()}[src]
            if opm == 1:
                v = ~v & 0xFF
            elif opm == 2:
                v = rev8(v)
            if a == 0:
                self.x = v
            elif a == 1:
                self.y = v
            elif a == 2:
                self._write(v, c.out_base, c.out_count, "latch")
            elif a == 3:
                self.isr, self.isr_n = v, 0
            elif a == 4:
                self.osr, self.osr_n = v, 8
            else:
                raise ValueError(f"bad mov dest {a}")
        elif op == OP_SET:
            if a == 0:
                self._write(b, c.set_base, c.set_count, "latch")
            elif a == 1:
                self.x = b
            elif a == 2:
                self.y = b
            elif a == 3:
                self._write(b, c.set_base, c.set_count, "oe")
            else:
                raise ValueError(f"bad set dest {a}")
        elif op == OP_MISC:
            if a == MISC_HALT:
                self.halted = True
                return True
        self.pc = npc
        return True

    def tick(self, ext=0xFF):
        """Advance one core cycle. `ext` is what the outside world drives on the 8 pins."""
        self.ext = ext & 0xFF
        self.cycles += 1
        if not self.halted:
            if self.delay > 0:
                self.delay -= 1
            else:
                op, d, a, b = unpack(self.prog[self.pc])
                if self._exec(op, a, b):
                    self.delay = d
        return self.pins()

    def run(self, n, ext_fn=None):
        """Run n cycles; return the resolved pin levels after each cycle."""
        return [self.tick(0xFF if ext_fn is None else ext_fn(c)) for c in range(n)]
