"""Behavioural models of the outside world (SPI slave, I2C slave) and a closed-loop runner.

closed_loop() runs the golden model together with a slave model, cycle by cycle, and records the
pin stimulus the slave produced. The RTL tests replay exactly that stimulus (through the 2-flop
input synchroniser) and check the RTL stays in lock-step with the golden model.
"""
from asm import assemble
from iss import Core, Config

SYNC = 2


class SPISlave:
    """SPI mode 0, MSB first. SCK = pin 0, CS_N = pin 1, MOSI = pin 2, MISO = pin 3."""

    def __init__(self, tx_bytes):
        self.tx_list, self.k = list(tx_bytes), 0
        self.rx_bytes = []
        self.sck = 0
        self.cs = 1
        self.rx = self.cnt = self.idx = 0
        self.tx = 0xFF
        self.miso = 1

    def drive(self):
        return 0xFF & ~((0 if self.miso else 1) << 3)

    def observe(self, pins):
        sck, cs, mosi = pins & 1, (pins >> 1) & 1, (pins >> 2) & 1
        if cs:
            self.cnt = self.idx = self.rx = 0
            self.miso = 1
        else:
            if self.cs:                                   # CS_N just fell: start a byte
                self.tx = self.tx_list[self.k] if self.k < len(self.tx_list) else 0xFF
                self.k += 1
                self.miso = (self.tx >> 7) & 1
            if sck and not self.sck:                      # rising edge: sample MOSI
                self.rx = (self.rx << 1) | mosi
                self.cnt += 1
                if self.cnt == 8:
                    self.rx_bytes.append(self.rx)
                    self.cnt, self.rx = 0, 0
            if not sck and self.sck:                      # falling edge: next MISO bit
                self.idx += 1
                self.miso = (self.tx >> (7 - self.idx)) & 1 if self.idx < 8 else 1
        self.sck, self.cs = sck, cs


class I2CSlave:
    """Write-only I2C slave. SCL = pin 0, SDA = pin 1. Optionally stretches the clock."""

    def __init__(self, addr, stretch=0):
        self.addr, self.stretch = addr, stretch
        self.scl = self.sda = 1
        self.state = "idle"
        self.bitcnt = self.shift = 0
        self.rx_bytes = []
        self.acked_addr = False
        self.ack_drive = False
        self.stretch_left = 0
        self.stops = 0

    def drive(self):
        v = 0xFF
        if self.ack_drive:
            v &= ~0x02
        if self.stretch_left > 0:
            v &= ~0x01
        return v

    def observe(self, pins):
        scl, sda = pins & 1, (pins >> 1) & 1
        if self.stretch_left > 0:
            self.stretch_left -= 1
        if self.scl and scl:
            if self.sda and not sda:                      # START
                self.state, self.bitcnt, self.shift = "addr", 0, 0
                self.ack_drive = False
            elif not self.sda and sda:                    # STOP
                self.state = "idle"
                self.ack_drive = False
                self.stops += 1
        if self.state in ("addr", "data"):
            if not self.scl and scl and self.bitcnt < 8:  # rising edge: sample a data bit
                self.shift = (self.shift << 1) | sda
                self.bitcnt += 1
            if self.scl and not scl:                      # falling edge
                if self.bitcnt == 8:
                    if self.state == "addr":
                        if (self.shift >> 1) == self.addr and not (self.shift & 1):
                            self.acked_addr = True
                            self.ack_drive, self.state = True, "data"
                        else:
                            self.state = "idle"
                    else:
                        self.rx_bytes.append(self.shift)
                        self.ack_drive = True
                    self.bitcnt = 9
                    self.stretch_left = self.stretch
                elif self.bitcnt == 9:                    # end of the ACK clock
                    self.ack_drive = False
                    self.bitcnt = self.shift = 0
        self.scl, self.sda = scl, sda


def closed_loop(words, cfg, slave, n, tx_bytes=()):
    """Run the golden model against `slave` for n cycles. Returns (stimulus, iss)."""
    iss = Core(words, Config(**cfg))
    for b in tx_bytes:
        iss.host_push_tx(b)
    stim = []
    for c in range(n):
        ext = slave.drive()
        stim.append(ext)
        iss.tick(stim[c - SYNC] if c >= SYNC else 0xFF)
        saved, iss.ext = iss.ext, ext                     # what the pads show right now
        world = iss.pins()
        iss.ext = saved
        slave.observe(world)
    return stim, iss


def assemble_file(path):
    words, cfg, _ = assemble(open(path).read())
    return words, cfg
