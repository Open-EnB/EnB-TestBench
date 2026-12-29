"""The UI layout query's harness side (test-plan C7): which gadget a click reaches, asked of the running client.

The d3d8shot proxy (d3d8shot_ui.c) walks the gadgets the client's input goes to (KernelClass::Instance -> the
focused task -> its view's GadgetListManager) and answers a trigger line

    gadgets ID KERNEL LOGINVT CLIENTVT PROBE [STEP]

with gadgets_ID.txt beside its log: every gadget in the manager's order with its table, id, window, its model's
W3D name, its tooltip name and text, and for the probed ones the box of client pixels where it is the first gadget
whose Is_Over answers (where a click goes to it) and a point inside. This module finds the three addresses for an
exe (its map beside it; the retail install's from docs/data/symbols.json), names the tables (the map's or
symbols.json's ??_7 symbols), gives each gadget its key and reads the answer. A 64-bit client is loaded at another
address than its map's each time (ASLR); the answer's root line has the focused task's table, whose place in the map
gives the shift.

A gadget's key (what `click gadget @KEY` and gadgets.txt's `@KEY` name): the client's own names, in this order:
  WINDOW/MODEL   the window's class and its model's W3D name when that is a mesh of a container ('PDAInterface/
                 TSI14A.OPTIONS_BUT': the window's .w3d and the mesh, W3D's 16-character names as the client has them);
  WINDOW/TIP     else its tooltip name (Set_Tooltip_Name's '%s_%s_%d': 'ChatPanelInterface/UI_COMBO_BOX_Chat_0');
  WINDOW/FontSys:WORDS  else, for a line of text (a model named FontSys), its words, spaces as '_'
                 ('ChatPanelInterface/FontSys:Get_Help': a drop-down's row);
  WINDOW/MODEL   else its model's other name ('TSI14A', 'SLIDER_VERT');
  WINDOW/CLASS   else its own class;
with '#N' (N = 2, 3, ...) after the second and later gadgets of the same key, in the manager's order.

    python tools/harness/uilookup.py addresses [--exe PATH | --retail]
    python tools/harness/uilookup.py show FILE [--exe PATH | --retail]     # a gadgets_*.txt, keys and boxes
"""
import argparse
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import machine  # noqa: E402
SYMBOLS = machine.enb('docs', 'data', 'symbols.json')
RETAIL_KERNEL = 0xBDADBC        # KernelClass::Instance: Get_Instance 0x443250 'mov eax, [0xBDADBC]'

KERNEL_SYMS = ('?Instance@KernelClass@@2PAV1@A', '?Instance@KernelClass@@2PEAV1@EA')       # 32-bit, 64-bit
LOGIN_SYM = '??_7LoginTaskClass@@6B@'
CLIENT_SYM = '??_7ClientTaskClass@@6B@'


def vtable_class(symbol):
    """'??_7Name@@6B@' -> 'Name'; a secondary table '??_7Name@@6BBase@@@' -> 'Name'; a template keeps its text."""
    m = re.match(r'\?\?_7(.+?)@@6B', symbol)
    return m.group(1) if m else symbol


def map_for(exe):
    """The link map beside an exe: NAME.map, else client.map in its folder; None when there is none."""
    if not exe:
        return None
    stem = os.path.splitext(exe)[0] + '.map'
    if os.path.exists(stem):
        return stem
    other = os.path.join(os.path.dirname(exe), 'client.map')
    return other if os.path.exists(other) else None


_cache = {}


def addresses(exe=None, retail=False):
    """{'kernel', 'login', 'client', 'vtables': {address: class}, 'from'} for an exe (its map), or the retail
    install's (symbols.json) when the exe has no map beside it."""
    mp = map_for(exe)
    key = mp or 'retail'
    if key in _cache:
        return _cache[key]
    vt, kernel, login, client = {}, None, None, None
    if mp:
        rx = re.compile(r'^\s*[0-9a-fA-F]{4}:[0-9a-fA-F]{8}\s+(\S+)\s+([0-9a-fA-F]{16}|[0-9a-fA-F]{8})\b')
        with open(mp, encoding='latin1') as f:
            for line in f:
                m = rx.match(line)
                if not m:
                    continue
                sym, va = m.group(1), int(m.group(2), 16)
                if sym.startswith('??_7'):
                    vt.setdefault(va, vtable_class(sym))
                    if sym == LOGIN_SYM:
                        login = va
                    elif sym == CLIENT_SYM:
                        client = va
                elif sym in KERNEL_SYMS:
                    kernel = va
    else:
        with open(SYMBOLS, encoding='utf-8') as f:
            for x in json.load(f):
                if x.get('kind') != 'vtable':
                    continue
                va = int(x['address'], 16)
                vt.setdefault(va, vtable_class(x['symbol']))
                if x['symbol'] == LOGIN_SYM:
                    login = va
                elif x['symbol'] == CLIENT_SYM:
                    client = va
        kernel = RETAIL_KERNEL
    if not (kernel and login and client):
        raise RuntimeError(f'uilookup: no KernelClass::Instance / task tables in {mp or SYMBOLS}')
    res = {'kernel': kernel, 'login': login, 'client': client, 'vtables': vt, 'from': mp or SYMBOLS}
    _cache[key] = res
    return res


def request_line(addr, rid, probe='none', step=4):
    if not isinstance(probe, str):
        probe = ','.join(f'{p:x}' for p in probe) or 'none'
    return f'gadgets {rid} {addr["kernel"]:x} {addr["login"]:x} {addr["client"]:x} {probe} {step}'


def _box(text):
    if text in ('-', '0'):
        return None
    v = [int(t) for t in text.split()]
    return v


def load_shift(addr, source, task_vt):
    """How far from its map's addresses the client was loaded: its focused task's table (the answer's root line)
    less the map's table for that kind of task. 0 without a map or a task, and when the difference is not a whole
    number of 64 KB, the step Windows loads images at: then it is no load shift, and no name is guessed from it."""
    mapped = (addr or {}).get(source) if source in ('login', 'client') else None
    shift = task_vt - mapped if mapped and task_vt else 0
    return shift if shift % 0x10000 == 0 else 0


def parse(path, addr=None):
    """A gadgets_ID.txt -> {'window': (W, H), 'source', 'manager', 'gadgets': [dict]} with each gadget's key."""
    vt, shift = (addr or {}).get('vtables', {}), 0
    res = {'window': None, 'source': None, 'manager': None, 'gadgets': [], 'path': path, 'ms': None, 'at': None}
    with open(path, encoding='latin1') as f:
        for line in f:
            p = line.rstrip('\n').split('\t')
            if p[0] == 'window':
                res['window'] = (int(p[1]), int(p[2]))
                res['ms'] = int(p[9]) if len(p) > 9 else None
            elif p[0] == 'root':
                res['source'] = p[7]
                res['manager'] = int(p[9], 16)
                shift = load_shift(addr, p[7], int(p[5], 16))
            elif p[0] == 'at':
                res['at'] = (int(p[1]), int(p[2]), int(p[3]))
            elif p[0] == 'gadget' and len(p) >= 16:
                g = {'index': int(p[1]), 'list': int(p[2]), 'ptr': int(p[3], 16), 'vt': int(p[4], 16),
                     'id': int(p[5]), 'bits': int(p[6], 16), 'iface': int(p[7], 16), 'iface_vt': int(p[8], 16),
                     'robj_vt': int(p[9], 16), 'model': p[10], 'tip': p[11], 'text': p[12], 'label': p[13]}
                front, hit = _box(p[14]), _box(p[15])
                g['probed'] = p[14] != '-'
                g['front'] = tuple(front[1:5]) if front else None
                g['front_n'] = front[0] if front else 0
                g['point'] = tuple(front[5:7]) if front else None
                g['hit'] = tuple(hit[1:5]) if hit else None
                g['class'] = vt.get(g['vt'] - shift, f'{g["vt"]:08X}')
                g['window'] = vt.get(g['iface_vt'] - shift, f'{g["iface_vt"]:08X}') if g['iface'] else '-'
                g['enabled'] = bool(g['bits'] & 0x20)
                res['gadgets'].append(g)
    seen = {}
    for g in res['gadgets']:
        if '.' in g['model']:                   # a mesh of the window's W3D container: CONTAINER.MESH
            base = f'{g["window"]}/{g["model"]}'
        elif g['tip'] != '-':
            base = f'{g["window"]}/{g["tip"]}'
        elif g['model'] == 'FontSys' and g['label'] != '-':     # a line of text: its words
            base = f'{g["window"]}/FontSys:' + re.sub(r'\s+', '_', g['label'].strip())
        elif g['model'] != '-':
            base = f'{g["window"]}/{g["model"]}'
        else:
            base = f'{g["window"]}/{g["class"]}'
        seen[base] = seen.get(base, 0) + 1
        g['key'] = base if seen[base] == 1 else f'{base}#{seen[base]}'
    return res


def find(dump, key):
    """The gadget whose key is KEY; a key without '#N' also matches case-insensitively."""
    for g in dump['gadgets']:
        if g['key'] == key:
            return g
    low = key.lower()
    for g in dump['gadgets']:
        if g['key'].lower() == low:
            return g
    return None


def clicked(dump):
    """The gadget an 'at:X,Y' answer names (a click at that point goes to it), or None."""
    at = dump and dump.get('at')
    if not at or at[2] < 0:
        return None
    return next((g for g in dump['gadgets'] if g['index'] == at[2]), None)


def front_at(dump, x, y, step=4):
    """The probed gadget whose front box holds (x, y), the smallest such (a probe 'all' answer)."""
    best = None
    for g in dump['gadgets']:
        b = g['front']
        if b and b[0] - step <= x <= b[2] + step and b[1] - step <= y <= b[3] + step:
            area = (b[2] - b[0]) * (b[3] - b[1])
            if best is None or area < best[0]:
                best = (area, g)
    return best[1] if best else None


def inside(g, x, y, step=4):
    """(x, y) within the gadget's front box, give or take the grid's step."""
    b = g and g['front']
    return bool(b) and b[0] - step <= x <= b[2] + step and b[1] - step <= y <= b[3] + step


class Query:
    """Asks the proxy of a running session: trigger(line, seconds) -> taken (e2e's Session._trigger), out the
    proxy's folder (D3D8SHOT_DIR)."""

    def __init__(self, trigger, out, addr, alive=lambda: True):
        self.trigger, self.out, self.addr, self.alive = trigger, out, addr, alive
        self.n = 0

    def ask(self, probe='none', step=4, within=10.0):
        self.n += 1
        rid = f'{time.strftime("%H%M%S")}_{self.n}'
        path = os.path.join(self.out, f'gadgets_{rid}.txt')
        if not self.trigger(request_line(self.addr, rid, probe, step), within):
            return None
        end = time.time() + within
        while time.time() < end and self.alive():
            if os.path.exists(path):
                try:
                    return parse(path, self.addr)
                except OSError:             # just renamed into place and still held (a scanner): read it again
                    pass
            time.sleep(0.02)
        return None

    def locate(self, key, step=4):
        """(gadget, dump) for KEY: the list first, then that one gadget probed; (None, dump) when no key matches."""
        dump = self.ask('none')
        if dump is None:
            return None, None
        g = find(dump, key)
        if g is None:
            return None, dump
        dump = self.ask([g['ptr']], step)
        if dump is None:
            return None, None
        return find(dump, g['key']), dump


def describe(g):
    if g is None:
        return '-'
    b = g['front']
    box = f'({b[0]},{b[1]})-({b[2]},{b[3]}) at {g["point"][0]},{g["point"][1]}' if b else 'not under any point'
    return f'{g["key"]} [{g["class"]}{"" if g["enabled"] else ", disabled"}] {box}'


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('addresses', 'show'):
        p = sub.add_parser(name)
        if name == 'show':
            p.add_argument('file')
        p.add_argument('--exe')
        p.add_argument('--retail', action='store_true')
    a = ap.parse_args(argv)
    addr = addresses(a.exe, a.retail)
    if a.cmd == 'addresses':
        print(f'from {addr["from"]}: kernel {addr["kernel"]:08X} login {addr["login"]:08X} '
              f'client {addr["client"]:08X}, {len(addr["vtables"])} tables')
        return 0
    d = parse(a.file, addr)
    print(f'{d["path"]}: {d["source"]} manager {d["manager"] or 0:08X}, window {d["window"]}, '
          f'{len(d["gadgets"])} gadgets, {d["ms"]} ms')
    for g in d['gadgets']:
        print(f'  {g["index"]:3d} {describe(g)}' + (f'  tip {g["text"]!r}' if g['text'] != '-' else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
