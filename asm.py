"""Assembler for the protocol emulator.  Usage: python asm.py prog.asm [-o prog.hex]

Syntax (one instruction per line, ';' starts a comment, optional '[n]' delay 0..7):
    .out_base N  .out_count N  .set_base N  .set_count N  .in_base N  .jmp_pin N  .od_mask N
    label:
    jmp [cond,] target      cond: !x  x--  !y  y--  pin  !pin   (default: always)
    wait 0|1 pin N
    in  pins|x|y|null, count(1-8)
    out pins|x|y|pindirs|null, count(1-8)
    push [block|noblock]    pull [block|noblock]
    mov dst, [!|::]src      dst: x y pins isr osr   src: x y pins null isr osr status
    set pins|x|y|pindirs, value(0-31)
    nop    halt
"""
import re
import sys
import json
from isa import *
from iss import CFG_FIELDS


class AsmError(Exception):
    pass


def _num(tok, lo, hi, what):
    try:
        v = int(tok, 0)
    except ValueError:
        raise AsmError(f"{what}: '{tok}' is not a number")
    if not lo <= v <= hi:
        raise AsmError(f"{what}: {v} out of range {lo}..{hi}")
    return v


def _pick(table, tok, what):
    if tok not in table:
        raise AsmError(f"{what}: '{tok}' not one of {sorted(table)}")
    return table[tok]


def _encode(mn, ops, delay, labels):
    if mn == "jmp":
        if len(ops) == 1:
            cond, tgt = "always", ops[0]
        elif len(ops) == 2:
            cond, tgt = ops
        else:
            raise AsmError("jmp takes [cond,] target")
        a = _pick(JMP_COND, cond, "jmp condition")
        b = labels[tgt] if tgt in labels else _num(tgt, 0, MEM_WORDS - 1, "jmp target")
        return pack(OP_JMP, delay, a, b)
    if mn == "wait":
        t = ops[0].split() if len(ops) == 1 else ops
        if len(t) != 3 or t[1] != "pin":
            raise AsmError("wait syntax: wait 0|1 pin N")
        return pack(OP_WAIT, delay, (_num(t[0], 0, 1, "wait polarity") << 4) | _num(t[2], 0, 7, "pin"), 0)
    if mn in ("in", "out"):
        if len(ops) != 2:
            raise AsmError(f"{mn} syntax: {mn} target, count")
        table, opc = (IN_SRC, OP_IN) if mn == "in" else (OUT_DST, OP_OUT)
        n = _num(ops[1], 1, 8, "bit count")
        return pack(opc, delay, _pick(table, ops[0], f"{mn} target"), 0 if n == 8 else n)
    if mn in ("push", "pull"):
        mode = ops[0] if ops else "block"
        if mode not in ("block", "noblock"):
            raise AsmError(f"{mn}: expected block or noblock")
        return pack(OP_PP, delay, ((1 if mode == "block" else 0) << 1) | (1 if mn == "pull" else 0), 0)
    if mn == "mov":
        if len(ops) != 2:
            raise AsmError("mov syntax: mov dst, [!|::]src")
        src, opm = ops[1], "none"
        if src.startswith("!"):
            src, opm = src[1:], "invert"
        elif src.startswith("::"):
            src, opm = src[2:], "reverse"
        return pack(OP_MOV, delay, _pick(MOV_DST, ops[0], "mov dst"),
                    (MOV_OP[opm] << 3) | _pick(MOV_SRC, src, "mov src"))
    if mn == "set":
        if len(ops) != 2:
            raise AsmError("set syntax: set dst, value")
        return pack(OP_SET, delay, _pick(SET_DST, ops[0], "set dst"), _num(ops[1], 0, 31, "set value"))
    if mn == "nop":
        return pack(OP_MISC, delay, MISC_NOP, 0)
    if mn == "halt":
        return pack(OP_MISC, delay, MISC_HALT, 0)
    raise AsmError(f"unknown instruction '{mn}'")


def assemble(text):
    """Return (words, cfg_dict, labels)."""
    cfg, labels, items = {}, {}, []
    for ln, raw in enumerate(text.splitlines(), 1):
        line = raw.split(";")[0].strip()
        while line:
            m = re.match(r"^([A-Za-z_]\w*)\s*:\s*(.*)$", line)
            if not m:
                break
            if m.group(1) in labels:
                raise AsmError(f"line {ln}: duplicate label {m.group(1)}")
            labels[m.group(1)] = len(items)
            line = m.group(2).strip()
        if not line:
            continue
        if line.startswith("."):
            parts = line[1:].split()
            if len(parts) != 2 or parts[0] not in CFG_FIELDS:
                raise AsmError(f"line {ln}: bad directive '{line}'")
            hi = {"out_count": 8, "set_count": 8, "od_mask": 255}.get(parts[0], 7)
            cfg[parts[0]] = _num(parts[1], 0, hi, parts[0])
            continue
        delay = 0
        m = re.search(r"\[\s*(\d+)\s*\]\s*$", line)
        if m:
            delay = _num(m.group(1), 0, 7, "delay")
            line = line[:m.start()].strip()
        mn, _, rest = line.partition(" ")
        ops = [o.strip() for o in rest.split(",")] if rest.strip() else []
        items.append((ln, mn.lower(), ops, delay))
    if len(items) > MEM_WORDS:
        raise AsmError(f"program has {len(items)} instructions, memory holds {MEM_WORDS}")
    words = []
    for ln, mn, ops, delay in items:
        try:
            words.append(_encode(mn, ops, delay, labels))
        except AsmError as e:
            raise AsmError(f"line {ln}: {e}")
    return words, cfg, labels


def disasm(word):
    op, d, a, b = unpack(word)
    inv = lambda t, v: next((k for k, x in t.items() if x == v), "?")
    dl = f" [{d}]" if d else ""
    if op == OP_JMP:
        c = inv(JMP_COND, a)
        return f"jmp {'' if c == 'always' else c + ', '}{b}{dl}"
    if op == OP_WAIT:
        return f"wait {(a >> 4) & 1} pin {a & 7}{dl}"
    if op == OP_IN:
        return f"in {inv(IN_SRC, a)}, {b or 8}{dl}"
    if op == OP_OUT:
        return f"out {inv(OUT_DST, a)}, {b or 8}{dl}"
    if op == OP_PP:
        return f"{'pull' if a & 1 else 'push'} {'block' if a & 2 else 'noblock'}{dl}"
    if op == OP_MOV:
        pre = {0: "", 1: "!", 2: "::"}[(b >> 3) & 3]
        return f"mov {inv(MOV_DST, a)}, {pre}{inv(MOV_SRC, b & 7)}{dl}"
    if op == OP_SET:
        return f"set {inv(SET_DST, a)}, {b}{dl}"
    return ("halt" if a == MISC_HALT else "nop") + dl


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    src = sys.argv[1]
    out = sys.argv[sys.argv.index("-o") + 1] if "-o" in sys.argv else src.rsplit(".", 1)[0] + ".hex"
    try:
        words, cfg, _ = assemble(open(src).read())
    except AsmError as e:
        sys.exit(f"error: {e}")
    with open(out, "w") as f:
        padded = words + [NOP_WORD] * (MEM_WORDS - len(words))     # the host always loads all 32 words
        f.write("\n".join(f"{w:04x}" for w in padded) + "\n")
    with open(out.rsplit(".", 1)[0] + ".cfg.json", "w") as f:
        json.dump(cfg, f, indent=1)
    print(f"{len(words)} instructions (padded to {MEM_WORDS} words) -> {out}")


if __name__ == "__main__":
    main()
