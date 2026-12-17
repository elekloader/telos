# SPDX-License-Identifier: GPL-2.0-or-later
"""TELOS's store from the computer: on a unit over USB MIDI SysEx (upload.c has the protocol), or in a
card image (an emulator's plusdrive.img), in the layout telos.h describes.

    python tools/telos.py unit [--device KEY] [--port NAME] info|list|add|on|off|remove|clear|format|restart
    python tools/telos.py unit --device analog-rytm-mk2|analog-four-mk2 get NAME [--out FILE] | status
    python tools/telos.py CARD list
    python tools/telos.py CARD add MOD.elemod [MOD.elemod ...] [--off]
    python tools/telos.py CARD on NAME | off NAME | remove NAME
    python tools/telos.py CARD clear

On the Octatrack (octatrack/), CARD is the CF card's folder (USB DISK MODE, or a card reader): the mods
are files in /ELEKLOADER/MODS and /ELEKLOADER/MODS/active names the ones a start loads, a line each:
the file's name, a space, its CRC-32 (zlib's, 8 hex digits). The same commands (list also shows the
last start's status.txt).

    python tools/telos.py E:/ list | add MOD.elemod ... [--off] | on NAME | off NAME | remove NAME | clear

On the Analog Rytm MKII (--device analog-rytm-mk2, its Drive Loader 0.13 or newer, which answers TELOS's
SysEx: elekloader's mods/drive-loader-ar2/TELOS.md) the mods are the .elemod files below the +Drive's
/mods, listed flat by file name, and /mods/active names the ones a boot links. Over `unit` only: an
upload goes over the file of the same name where it is (or into /mods/transfers), so nothing is
removed first; `on` runs the MODS page's check and is refused when the build would not load; a file
in /mods/active or in use is not removed; and FORMAT is refused while +Drive mods run. The Analog Four
MKII (--device analog-four-mk2, its Drive Loader 0.3 or newer: elekloader's mods/drive-loader-a4mk2/TELOS.md)
works the same way over its own store on the +Drive, so INFO's free space and largest run are the
store's, and an upload needs a free run that long even when it replaces a file (the old one is freed
only once the new one is in). From the Rytm's Drive Loader 0.21 (its store in raw eMMC, off the +Drive)
and the A4's 0.9, INFO's protocol is 2 and READ gives a file by name (`get`, `status`): the loaders have
no Data router /mods any more, so READ is how the computer reads them.

It stands alone: Python 3.8 or newer, and for `unit` on macOS and Linux mido and python-rtmidi
(`pip install mido python-rtmidi`; on Windows it talks to winmm itself, through ctypes). The few
helpers it took from elekloader are copied in below (the SysEx packing and the MIDI ports); with
elekloader importable, its ModError is the one raised, so elekloader's tools can catch it.

The store is STORE (first sector, sectors): two directory copies of
4096 bytes (sectors +0 and +8), the crash guard's sector (+16) and the files from sector +32, each
from a sector of its own. A directory: "TELS", u16 version 1, u16 entries, u32 sequence, u32 CRC-32
of the 4096 bytes with this word zero, u32 the store's sectors, u32 the first file sector, 8 zero
bytes, then 63 entries of 64 bytes (name 32, title 16, u32 sector, u32 size, u32 CRC-32, u8 flags
(bit 0 on), 3 zero). The unit reads the valid copy with the higher sequence; a write goes to the
other copy. Every change here rewrites the files packed from sector +32 and both copies.
"""
import argparse
import json
import os
import re
import struct
import sys
import time
import zlib

try:                                    # elekloader's, when it is importable: one error class for both
    from elekloader.elemod import ModError
except ImportError:
    class ModError(ValueError):         # elekloader/elemod.py's
        pass

SECTOR = 512
DIR_BYTES = 4096
DIR_A, DIR_B, ARMED, DATA = 0, 8, 16, 32
MAX = 63
VERSION = 1
ON = 1
ENTRY = struct.Struct('>32s16sIIIB3x')
HEAD = struct.Struct('>4sHHIIII8x')


# The store's place on each device TELOS runs on: 2 MB of the Digitone mk1's eMMC that no stock code
# reaches (README, "The store"). telos.h's TS_SECTOR and TS_SECTORS are the same.
# The Digitakt mk1's, Digitakt II's, Model:Cycles' and Model:Samples' are a file on the +Drive
# (/telos/store, digitakt/store.c): over USB only.
STORE = {'digitone-mk1': (0x380000, 0x1000), 'digitakt-mk1': (None, 0x1000), 'digitakt-mk2': (None, 0x1000),
         'digitone-mk2': (0x7FE000, 0x1000), 'model-cycles': (None, 0x1000), 'model-samples': (None, 0x1000),
         'analog-rytm-mk2': (None, None), 'analog-four-mk2': (None, None)}
# The boxes whose Drive Loader answers TELOS on its +Drive's /mods (mods/drive-loader-ar2/TELOS.md in
# elekloader): no store of TELOS's own, so INFO's sectors are the largest upload the unit takes, a
# same-name upload replaces the file in place (no removal first), and SET, DELETE and FORMAT can be
# refused (S_NO_FIT, S_IN_USE, S_RUNNING). The A4 MKII's (mods/drive-loader-a4mk2/TELOS.md) is the same
# over its loader's own store, so its INFO's sectors, free and largest are that store's (DRIVE_STORE).
DRIVE = {'analog-rytm-mk2', 'analog-four-mk2'}
DRIVE_STORE = {'analog-four-mk2'}
# The MIDI port's name to look for when --port isn't given.
PORT = {'analog-rytm-mk2': 'Rytm', 'analog-four-mk2': 'Analog Four'}


class _Dev:
    def __init__(self, key):
        self.key = key


def store_of(device_key='digitone-mk1'):
    if device_key not in STORE:
        raise ModError('TELOS has no store on %s' % device_key)
    return _Dev(device_key), STORE[device_key]


def _cstr(b):
    return b.split(b'\0', 1)[0].decode('utf-8', 'replace')


def parse_dir(raw, sectors):
    """One directory copy -> (seq, entries) or None when it is not a valid one."""
    if len(raw) != DIR_BYTES:
        return None
    magic, ver, n, seq, crc, secs, data = HEAD.unpack_from(raw)
    if magic != b'TELS' or ver != VERSION or n > MAX or secs != sectors:
        return None
    if zlib.crc32(raw[:12] + b'\0\0\0\0' + raw[16:]) != crc:
        return None
    out = []
    for i in range(n):
        name, title, sec, size, c, flags = ENTRY.unpack_from(raw, 32 + 64 * i)
        out.append({'name': _cstr(name), 'title': _cstr(title), 'sector': sec, 'size': size,
                    'crc': c, 'on': bool(flags & ON)})
    return seq, out


def build_dir(entries, seq, sectors):
    body = bytearray(DIR_BYTES)
    HEAD.pack_into(body, 0, b'TELS', VERSION, len(entries), seq, 0, sectors, DATA)
    for i, e in enumerate(entries):
        ENTRY.pack_into(body, 32 + 64 * i, e['name'].encode()[:31], e['title'].encode()[:15],
                        e['sector'], e['size'], e['crc'], ON if e['on'] else 0)
    struct.pack_into('>I', body, 12, zlib.crc32(bytes(body)))
    return bytes(body)


class Card:
    """A card image, opened for TELOS's store."""

    def __init__(self, path, device_key='digitone-mk1'):
        if device_key in DRIVE:
            raise ModError('the mods on %s are files in its +Drive\'s /mods: use unit' % device_key)
        if STORE.get(device_key, (0,))[0] is None:
            raise ModError('the TELOS store on %s is a file on its +Drive: use unit' % device_key)
        self.path = path
        self.dev, (self.first, self.sectors) = store_of(device_key)

    def _read(self, sector, n):
        with open(self.path, 'rb') as f:
            f.seek((self.first + sector) * SECTOR)
            b = f.read(n)
        return b + bytes(n - len(b))         # past the image's end: never written, zeros

    def _write(self, sector, data):
        with open(self.path, 'r+b') as f:
            f.seek((self.first + sector) * SECTOR)
            f.write(data)

    def read(self):
        """-> (seq, entries with their bytes), (0, []) for a store never written."""
        best = None
        for at in (DIR_A, DIR_B):
            d = parse_dir(self._read(at, DIR_BYTES), self.sectors)
            if d and (best is None or d[0] > best[0]):
                best = d
        if best is None:
            return 0, []
        seq, entries = best
        for e in entries:
            e['data'] = self._read(e['sector'], e['size'])
        return seq, entries

    def write(self, seq, entries):
        """Pack the files from sector DATA and write both directory copies with seq + 1."""
        if len(entries) > MAX:
            raise ModError('the store holds %d mods at most' % MAX)
        at = DATA
        for e in entries:
            e['sector'] = at
            at += (len(e['data']) + SECTOR - 1) // SECTOR
        if at > self.sectors:
            raise ModError('the mods take %d KB, the store has %d KB'
                           % ((at - DATA) // 2, (self.sectors - DATA) // 2))
        for e in entries:
            e['size'] = len(e['data'])
            e['crc'] = zlib.crc32(e['data'])
            pad = (-len(e['data'])) % SECTOR
            self._write(e['sector'], e['data'] + bytes(pad))
        d = build_dir(entries, seq + 1, self.sectors)
        self._write(DIR_A, d)
        self._write(DIR_B, d)
        return seq + 1

    def armed(self):
        return self._read(ARMED, 4) == b'ARMD'


def store_name(name, name_max=31):
    """A file's name in the store: its own, with .modwerk (Modwerk's name for the format) as .elemod, the ending the
    loaders list. A name too long for the store loses "-experimental", then its "-os<version>" tag (the unit is that
    OS), then is cut, with 4 hex digits of the whole name's CRC-32 so two long names never meet."""
    stem, ext = os.path.splitext(name)
    if ext.lower() == '.modwerk':
        ext = '.elemod'
    fits = lambda s: len((s + ext).encode()) <= name_max
    if fits(stem):
        return stem + ext
    for cut in (lambda s: s.replace('-experimental', ''), lambda s: re.sub(r'-os[0-9][0-9A-Za-z.]*$', '', s)):
        stem = cut(stem)
        if fits(stem):
            return stem + ext
    tag = '-%04x' % (zlib.crc32(name.encode()) & 0xFFFF)
    room = name_max - len((tag + ext).encode())
    return stem.encode()[:room].decode('utf-8', 'ignore').rstrip('-._') + tag + ext


def mod_entry(path, dev, on=True, name_max=31):
    data = open(path, 'rb').read()
    try:
        m = json.loads(data)
    except ValueError as e:
        raise ModError('%s: not an .elemod (%s)' % (path, e))
    if not isinstance(m, dict):
        raise ModError('%s: not an .elemod' % path)
    key = (m.get('target') or {}).get('device') or m.get('device')
    if key != dev.key:
        raise ModError('%s: made for %s, not %s' % (path, key, dev.key))
    name = store_name(os.path.basename(path), name_max)
    title = (m.get('title') or m.get('id') or name).upper()
    for cut in (' (', ':'):
        title = title.split(cut)[0]
    return {'name': name, 'title': title[:14], 'on': on, 'data': data}


# ---- the Octatrack's CF card (octatrack/): files and an active list ---------------------------------

class OtCard:
    """The card's /ELEKLOADER/MODS: the .elemod files, and active, the ones a start links (telos.c)."""

    def __init__(self, root):
        self.root = root
        self.dir = os.path.join(root, 'ELEKLOADER', 'MODS')
        self.dev = _Dev('octatrack')

    def _active(self):
        try:
            text = open(os.path.join(self.dir, 'active'), encoding='utf-8', errors='replace').read()
        except OSError:
            return []
        out = []
        for line in text.splitlines():
            line = line.strip()
            if line and not line.startswith('#'):
                out.append(line.rsplit(None, 1)[0] if len(line.split()) > 1 else line)
        return out

    def read(self):
        on = self._active()
        names = sorted(n for n in (os.listdir(self.dir) if os.path.isdir(self.dir) else [])
                       if n.lower().endswith('.elemod') and not n.startswith('.'))
        entries = []
        for n in names:
            data = open(os.path.join(self.dir, n), 'rb').read()
            try:
                m = json.loads(data)
                title = (m.get('title') or m.get('id') or n).upper()
            except ValueError:
                title = '?'
            entries.append({'name': n, 'title': title[:14], 'on': n in on, 'size': len(data),
                            'crc': zlib.crc32(data) & 0xFFFFFFFF})
        order = {n: i for i, n in enumerate(on)}         # the active order kept, new ones after
        entries.sort(key=lambda e: (order.get(e['name'], len(order)), e['name']))
        return entries

    def write(self, entries, new=()):
        os.makedirs(self.dir, exist_ok=True)
        keep = {e['name'] for e in entries}
        for n in os.listdir(self.dir):
            if n.lower().endswith('.elemod') and n not in keep:
                os.remove(os.path.join(self.dir, n))
        for e in new:
            with open(os.path.join(self.dir, e['name']), 'wb') as f:
                f.write(e['data'])
        lines = []
        for e in entries:
            if e['on']:
                data = e.get('data') or open(os.path.join(self.dir, e['name']), 'rb').read()
                lines.append('%s %08x\n' % (e['name'], zlib.crc32(data) & 0xFFFFFFFF))
        with open(os.path.join(self.dir, 'active'), 'w', encoding='utf-8', newline='\n') as f:
            f.write(''.join(lines))

    def status(self):
        for n in ('status.txt', 'armed'):
            try:
                yield n, open(os.path.join(self.dir, n), encoding='utf-8', errors='replace').read()
            except OSError:
                pass


def ot_main(args):
    card = OtCard(args.card)
    entries = card.read()
    if args.cmd == 'list':
        for e in entries:
            print('  %-3s %-40s %-14s %7d bytes  crc %08x' % (
                'ON' if e['on'] else 'off', e['name'], e['title'], e['size'], e['crc']))
        print('%d mods, %d on' % (len(entries), sum(e['on'] for e in entries)))
        for n, text in card.status():
            if n == 'armed':
                if text:
                    print('armed is set: the next start skips the mods once')
            else:
                print('the last start (status.txt):')
                print('  ' + text.rstrip().replace('\n', '\n  '))
        return 0
    new = []
    if args.cmd == 'add':
        for p in args.mods:
            e = mod_entry(p, card.dev, on=not args.off, name_max=127)
            entries = [x for x in entries if x['name'] != e['name']] + [e]
            new.append(e)
    elif args.cmd in ('on', 'off', 'remove'):
        hit = [e for e in entries if e['name'] == args.name]
        if not hit:
            raise ModError('no %s on the card' % args.name)
        if args.cmd == 'remove':
            entries = [e for e in entries if e['name'] != args.name]
        else:
            hit[0]['on'] = args.cmd == 'on'
    elif args.cmd == 'clear':
        entries = []
    card.write(entries, new)
    print('WROTE %s: %d mods, %d on (they load at the next start)' % (
        card.dir, len(entries), sum(e['on'] for e in entries)))
    return 0


# ---- copied from elekloader (GPL-2.0-or-later, as this file): elekloader/datarpc.py's pack7, unpack7,
# open_port and MidoPort, and elekloader/winmm.py's WinmmPort, from elekloader main 848868c. Changes:
# the port's name is the caller's (no default); MidoPort's messages name telos, a missing python-rtmidi
# is a ModError too, and it has close(); winmm.py's module-level ctypes types live in WinmmPort (ctypes
# loads only for a port). ---------------------------------------------------------------------------

def pack7(data):
    """Bytes -> Elektron's 7-bit groups."""
    out = bytearray()
    for i in range(0, len(data), 7):
        g = data[i:i + 7]
        hi = 0
        for k, b in enumerate(g):
            if b & 0x80:
                hi |= 0x40 >> k
        out.append(hi)
        out += bytes(b & 0x7F for b in g)
    return bytes(out)


def unpack7(data):
    """Elektron's 7-bit groups -> bytes."""
    out = bytearray()
    for i in range(0, len(data), 8):
        hi, g = data[i], data[i + 1:i + 8]
        out += bytes(b | (0x80 if hi & (0x40 >> k) else 0) for k, b in enumerate(g))
    return bytes(out)


_UNIT_PORT = re.compile(r'^(\d+\s*-\s*)?elektron\b', re.I)


def pick_port(names, want):
    """The index of the port whose name has `want` in it, a unit's own first: its name starts "Elektron"
    (Windows may put "2 - " before it), so an emulator's or a virtual port named like the device
    (loopMIDI's "rytm-emu") is taken only when no unit's is there. None if none has it."""
    hits = [k for k, n in enumerate(names) if want.lower() in n.lower()]
    own = [k for k in hits if _UNIT_PORT.match(names[k].strip())]
    return (own or hits or [None])[0]


def open_port(name):
    """A unit's USB MIDI ports: winmm's own on Windows (python-rtmidi drops SysEx over 1 KB there),
    mido elsewhere."""
    if sys.platform == 'win32':
        return WinmmPort(name)
    return MidoPort(name)


class MidoPort:
    """A unit's USB MIDI ports through mido (pip install mido python-rtmidi). Not on Windows:
    open_port."""

    def __init__(self, name):
        try:
            import mido
            ins, outs = mido.get_input_names(), mido.get_output_names()     # loads python-rtmidi
        except ImportError:
            raise ModError('telos unit needs mido and python-rtmidi: pip install mido python-rtmidi')
        ki, ko = pick_port(ins, name), pick_port(outs, name)
        i = None if ki is None else ins[ki]
        o = None if ko is None else outs[ko]
        if not i or not o:
            raise ModError('no MIDI port named like %r (inputs: %s)' % (name, ', '.join(ins) or 'none'))
        self.i, self.o = mido.open_input(i), mido.open_output(o)
        self.mido = mido

    def send(self, raw):
        self.o.send(self.mido.Message('sysex', data=bytes(raw[1:-1])))

    def receive(self, timeout):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            m = self.i.poll()
            if m is None:
                time.sleep(0.002)
                continue
            if m.type == 'sysex':
                return bytes((0xF0,)) + bytes(m.data) + bytes((0xF7,))
        return None

    def close(self):
        self.i.close()
        self.o.close()


class WinmmPort:
    """A unit's USB MIDI ports through the Windows MIDI API (winmm, through ctypes: no packages).
    python-rtmidi gives winmm four SysEx buffers of 1 KB, and a longer message does not arrive; this
    port gives it sixteen of 64 KB and joins a message that spans buffers. send(bytes) and
    receive(timeout) -> one whole SysEx message (F0 to F7) or None."""

    NBUF, SIZE, DONE = 16, 65536, 0x1

    def __init__(self, name):
        import collections
        import ctypes
        from ctypes import wintypes
        self.ct, self.wt = ctypes, wintypes

        class MIDIHDR(ctypes.Structure):
            pass
        MIDIHDR._fields_ = [('lpData', ctypes.c_void_p), ('dwBufferLength', wintypes.DWORD),
                            ('dwBytesRecorded', wintypes.DWORD), ('dwUser', ctypes.c_void_p),
                            ('dwFlags', wintypes.DWORD), ('lpNext', ctypes.POINTER(MIDIHDR)),
                            ('reserved', ctypes.c_void_p), ('dwOffset', wintypes.DWORD),
                            ('dwReserved', ctypes.c_void_p * 8)]

        class InCaps(ctypes.Structure):
            _fields_ = [('wMid', wintypes.WORD), ('wPid', wintypes.WORD), ('vDriverVersion', wintypes.UINT),
                        ('szPname', wintypes.WCHAR * 32), ('dwSupport', wintypes.DWORD)]

        class OutCaps(ctypes.Structure):
            _fields_ = [('wMid', wintypes.WORD), ('wPid', wintypes.WORD), ('vDriverVersion', wintypes.UINT),
                        ('szPname', wintypes.WCHAR * 32), ('wTechnology', wintypes.WORD),
                        ('wVoices', wintypes.WORD), ('wNotes', wintypes.WORD), ('wChannelMask', wintypes.WORD),
                        ('dwSupport', wintypes.DWORD)]
        self.HDR = MIDIHDR
        self.hin, self.hout, self.bufs = wintypes.HANDLE(), wintypes.HANDLE(), collections.deque()
        self.mm = mm = ctypes.WinDLL('winmm')

        def names(count, caps_fn, caps):
            out = []
            for k in range(getattr(mm, count)()):
                c = caps()
                getattr(mm, caps_fn)(k, ctypes.byref(c), ctypes.sizeof(c))
                out.append(c.szPname)
            return out
        ins = names('midiInGetNumDevs', 'midiInGetDevCapsW', InCaps)
        outs = names('midiOutGetNumDevs', 'midiOutGetDevCapsW', OutCaps)
        i, o = pick_port(ins, name), pick_port(outs, name)
        if i is None or o is None:
            raise OSError('no MIDI port named like %r (inputs: %s)' % (name, ', '.join(ins) or 'none'))
        self.pending, self.msgs = bytearray(), collections.deque()      # bufs: in the order winmm fills them
        if mm.midiInOpen(ctypes.byref(self.hin), i, 0, 0, 0):          # CALLBACK_NULL
            raise OSError('could not open MIDI input %r (is another program using it?)' % ins[i])
        try:
            if mm.midiOutOpen(ctypes.byref(self.hout), o, 0, 0, 0):
                raise OSError('could not open MIDI output %r' % outs[o])
            for _ in range(self.NBUF):
                mem = ctypes.create_string_buffer(self.SIZE)
                h = MIDIHDR(lpData=ctypes.cast(mem, ctypes.c_void_p), dwBufferLength=self.SIZE)
                mm.midiInPrepareHeader(self.hin, ctypes.byref(h), ctypes.sizeof(h))
                mm.midiInAddBuffer(self.hin, ctypes.byref(h), ctypes.sizeof(h))
                self.bufs.append((h, mem))
            mm.midiInStart(self.hin)
        except BaseException:
            self.close()
            raise
        time.sleep(0.1)     # a message sent within ~50 ms of the start can be lost (loopMIDI, measured)

    def send(self, raw):
        ct = self.ct
        mem = ct.create_string_buffer(bytes(raw), len(raw))
        h = self.HDR(lpData=ct.cast(mem, ct.c_void_p), dwBufferLength=len(raw))
        self.mm.midiOutPrepareHeader(self.hout, ct.byref(h), ct.sizeof(h))
        try:
            if self.mm.midiOutLongMsg(self.hout, ct.byref(h), ct.sizeof(h)):
                raise OSError('could not send to the MIDI port')
            end = time.monotonic() + 5
            while not h.dwFlags & self.DONE:
                if time.monotonic() > end:
                    raise OSError('the MIDI port did not take a message in 5 s')
                time.sleep(0.001)
        finally:
            self.mm.midiOutUnprepareHeader(self.hout, ct.byref(h), ct.sizeof(h))

    def _drain(self):
        ct = self.ct
        while self.bufs and self.bufs[0][0].dwFlags & self.DONE:
            h, mem = self.bufs.popleft()
            self.pending += mem.raw[:h.dwBytesRecorded]
            h.dwBytesRecorded = 0
            h.dwFlags &= ~self.DONE
            self.mm.midiInAddBuffer(self.hin, ct.byref(h), ct.sizeof(h))
            self.bufs.append((h, mem))
        while True:                             # whole messages out of what came
            start = self.pending.find(0xF0)
            if start < 0:
                self.pending.clear()
                return
            end = self.pending.find(0xF7, start)
            if end < 0:
                del self.pending[:start]
                return
            self.msgs.append(bytes(self.pending[start:end + 1]))
            del self.pending[:end + 1]

    def receive(self, timeout):
        end = time.monotonic() + timeout
        while True:
            self._drain()
            if self.msgs:
                return self.msgs.popleft()
            if time.monotonic() >= end:
                return None
            time.sleep(0.002)

    def close(self):
        ct, wt = self.ct, self.wt
        hin, hout, self.hin, self.hout = self.hin, self.hout, wt.HANDLE(), wt.HANDLE()
        if hin:
            self.mm.midiInStop(hin)
            self.mm.midiInReset(hin)
            for h, _mem in self.bufs:
                self.mm.midiInUnprepareHeader(hin, ct.byref(h), ct.sizeof(h))
            self.mm.midiInClose(hin)
        if hout:
            self.mm.midiOutClose(hout)


# ---- the unit, over SysEx (mods/telos-dn1/upload.c) -----------------------------------------------

HDR = bytes((0xF0, 0x7D, 0x54, 0x4C))
C_INFO, C_ENTRY, C_BEGIN, C_DATA, C_END, C_SET, C_DELETE, C_RESTART, C_ABORT, C_FORMAT, C_READ = range(1, 12)
READ_PROTOCOL = 2   # INFO's protocol from which a Drive Loader answers READ (ar2 0.21, a4mk2 0.9)
CHUNK = int(os.environ.get('TELOS_CHUNK', '512'))   # bytes a DATA carries (the unit takes up to 512)
STATUS = {1: 'busy', 2: 'a message it could not read', 3: 'no store yet (format it first)',
          4: 'a file of that name is in the store', 5: 'the store holds %d mods at most' % MAX,
          6: 'no free run of sectors holds it', 7: 'out of order', 8: 'the CRC read back does not match',
          9: 'the card write failed', 10: 'not in the store', 11: 'no upload in progress',
          12: 'the build would not load with it', 13: 'it is in the build or running: switch it off first '
          '(and restart, if it runs)', 14: '+Drive mods are running: switch them off and restart, then format'}
S_BUSY, S_DIR_FULL, S_NO_ROOM, S_NO_FIT, S_IN_USE, S_RUNNING = 1, 5, 6, 12, 13, 14
STATE = {0: '', 1: 'loaded', 2: 'refused', 3: 'dropped'}
# What to do about a boot refusal code (elekloader's docs/FORMAT.md, "+Drive refusal codes"), where the
# store alone can't fix it. 15 (DL_R_TABLE): a contribution or an event subscription names a table the
# flashed build has none of that takes +Drive entries; the unit gives the code, not the table's name.
# The boot's refusal codes by name (docs/FORMAT.md, "+Drive refusal codes"): ENTRY's code and S_NO_FIT's.
REFUSAL = {1: 'missing', 2: 'changed', 3: 'too-big', 4: 'json', 5: 'format', 6: 'target', 7: 'feature',
           8: 'duplicate', 9: 'core', 10: 'requires', 11: 'conflicts', 12: 'export', 13: 'claim', 14: 'import',
           15: 'table', 16: 'full', 17: 'room', 18: 'range', 19: 'limit', 20: 'count', 21: 'site',
           22: 'flashed', 23: 'early', 24: 'stock', 26: 'busy', 27: 'region', 28: 'outside', 29: 'store',
           30: 'clash', 31: 'std', 32: 'ids', 33: 'payloads'}
HINT = {15: 'it adds to a table or event the flashed build does not have: flash the companion mod that '
            'adds it (or a newer core) in your OS with TELOS',
        33: 'the payload table is full: switch off another mod that has a payload'}


class UnitRefused(ModError):
    """A request the unit answered with a status other than OK: .status, and .body (S_NO_FIT's refusal)."""

    def __init__(self, text, status, body=b''):
        ModError.__init__(self, text)
        self.status, self.body = status, body


def refusal(b):
    """S_NO_FIT's body (u8 code, u8 0, u16 arg, 32 bytes detail) -> 'E33 payloads 64: detail'."""
    if len(b) < 4:
        return ''
    code, arg = b[0], struct.unpack_from('>H', b, 2)[0]
    out = 'E%d %s' % (code, REFUSAL.get(code, '?'))
    if arg:
        out += ' %d' % arg
    detail = _cstr(b[4:36])
    if detail:
        out += ': ' + detail
    if code in HINT:
        out += ' (%s)' % HINT[code]
    return out


def request(cmd, seq, body=b''):
    return HDR + bytes((cmd, seq & 0x7F)) + pack7(body) + b'\xf7'


def parse_reply(raw):
    """A SysEx message -> (cmd, seq, status, body), or None if it is not a TELOS reply."""
    raw = bytes(raw)
    if len(raw) < 9 or raw[:4] != HDR or raw[-1] != 0xF7 or not raw[4] & 0x40:
        return None
    plain = unpack7(raw[6:-1])
    if not plain:
        return None
    return raw[4] & 0x3F, raw[5], plain[0], plain[1:]


def _name(s, n):
    b = s.encode()[:n - 1]
    return b + bytes(n - len(b))


class Unit:
    """TELOS on a unit, through a port: an object with send(bytes) and receive(timeout) -> bytes or None
    (one whole SysEx message), as open_port's. The unit answers each request once its UI task
    has carried it out (about a tick), so one request at a time."""

    def __init__(self, port, timeout=None, device_key='digitone-mk1'):
        self.dev, (self.first, self.sectors) = store_of(device_key)
        if timeout is None:                      # a reply waits for the store's write: on the file stores a
            timeout = float(os.environ.get('TELOS_TIMEOUT', '30' if self.first is None else '5'))   # 16 KB block
        self.port, self.timeout, self.seq = port, timeout, 0
        self.drive = device_key in DRIVE         # /mods on the +Drive (DRIVE): no store of TELOS's own
        self.most = MAX

    def call(self, cmd, body=b''):
        for _ in range(100):                     # BUSY: the last request is still being carried out
            self.seq = (self.seq + 1) & 0x7F
            self.port.send(request(cmd, self.seq, body))
            end = time.monotonic() + self.timeout
            while True:
                left = end - time.monotonic()
                raw = self.port.receive(left) if left > 0 else None
                if raw is None:
                    raise ModError('no reply from the unit to command 0x%02x (is TELOS flashed?)' % cmd)
                r = parse_reply(raw)
                if r and r[0] == cmd and r[1] == self.seq:
                    break
            if r[2] != S_BUSY:
                break
            time.sleep(0.05)
        if r[2]:
            why = STATUS.get(r[2], r[2])
            if r[2] == S_DIR_FULL and self.drive:
                why = 'the unit lists %d mods at most' % self.most
            if r[2] == S_NO_FIT and refusal(r[3]):
                why = '%s: %s' % (why, refusal(r[3]))
            raise UnitRefused('the unit refused command 0x%02x: %s' % (cmd, why), r[2], r[3])
        return r[3]

    def info(self):
        b = self.call(C_INFO)
        n, most = struct.unpack_from('>HH', b, 2)
        sectors, free, largest = struct.unpack_from('>III', b, 6)
        self.most = most
        return {'protocol': b[0], 'store': bool(b[1]), 'entries': n, 'most': most, 'sectors': sectors,
                'free': free, 'largest': largest, 'version': _cstr(b[18:26])}

    def read(self):
        """-> the entries, as Card.read's (without their bytes), with their boot state and code."""
        out = []
        for i in range(self.info()['entries']):
            b = self.call(C_ENTRY, bytes((i,)))
            size, crc = struct.unpack_from('>II', b, 4)
            out.append({'name': _cstr(b[12:44]), 'title': _cstr(b[44:60]), 'on': bool(b[0] & ON),
                        'size': size, 'crc': crc, 'state': b[1], 'code': b[2]})
        return out

    def format(self):
        self.call(C_FORMAT)

    def add(self, e, progress=None):
        data = e['data']
        self.call(C_BEGIN, struct.pack('>IIB', len(data), zlib.crc32(data), 1 if e['on'] else 0)
                  + _name(e['name'], 32) + _name(e['title'], 16))
        try:
            for off in range(0, len(data), CHUNK):
                self.call(C_DATA, struct.pack('>I', off) + data[off:off + CHUNK])
                if progress:
                    progress(min(off + CHUNK, len(data)), len(data))
            self.call(C_END)
        except UnitRefused as x:
            if x.status == S_NO_FIT:             # only END answers it: the file is saved, its SET on refused
                raise
            try:
                self.call(C_ABORT)
            except ModError:
                pass
            raise
        except ModError:
            try:
                self.call(C_ABORT)
            except ModError:
                pass
            raise

    def set(self, name, on):
        self.call(C_SET, bytes((1 if on else 0,)) + _name(name, 32))

    def remove(self, name):
        self.call(C_DELETE, _name(name, 32))

    def restart(self):
        self.call(C_RESTART)

    def read_file(self, name):
        """-> a file's bytes by name, over READ (a Drive Loader with INFO protocol 2 or newer): .build,
        .status, .store, .units, active, or a listed mod. Each reply is u32 total, u32 offset, then the
        bytes (384 at most from the loaders; the loop goes by each reply's own length)."""
        out, total = b'', None
        while total is None or len(out) < total:
            b = self.call(C_READ, struct.pack('>I', len(out)) + _name(name, 32))
            total, off = struct.unpack_from('>II', b)
            if off != len(out) or (len(b) == 8 and len(out) < total):
                raise ModError('READ of %s came back at %d of %d, wanted %d' % (name, off, total, len(out)))
            out += b[8:]
        return out[:total]


def unit_main(args, port=None):
    """`python tools/telos.py unit ...`: the store's commands on a unit, over USB MIDI."""
    if port is not None:
        return _unit_run(args, port)
    port = open_port(args.port)
    try:
        return _unit_run(args, port)
    finally:
        if hasattr(port, 'close'):
            port.close()


def _unit_run(args, port):
    u = Unit(port, device_key=getattr(args, 'device', None) or 'digitone-mk1')
    inf = u.info()
    if u.drive:
        return _drive_run(u, inf, args)
    if args.cmd in ('info', 'list'):
        print('TELOS %s on the unit: %s, %d of %d mods, %d KB free (largest run %d KB) of %d KB' % (
            inf['version'], 'a store' if inf['store'] else 'no store yet', inf['entries'], inf['most'],
            inf['free'] // 2, inf['largest'] // 2, (inf['sectors'] - DATA) // 2))
        if args.cmd == 'list':
            for e in u.read():
                st = STATE.get(e['state'], '?') + (' %d' % e['code'] if e['code'] else '')
                print('  %-3s %-31s %-14s %7d bytes  crc %08x  %s' % (
                    'ON' if e['on'] else 'off', e['name'], e['title'], e['size'], e['crc'], st))
                if e['code'] in HINT:
                    print('      E%d: %s' % (e['code'], HINT[e['code']]))
        return 0
    if args.cmd == 'format' or (args.cmd == 'add' and not inf['store']):
        u.format()
        print('FORMATTED the TELOS store on the unit')
        if args.cmd == 'format':
            return 0
    if args.cmd == 'add':
        have = {e['name']: e['size'] for e in u.read()}
        mods = [mod_entry(p, u.dev, on=not args.off) for p in args.mods]

        def secs(n):
            return (n + SECTOR - 1) // SECTOR
        # Room first: the unit takes a name only once its old copy is removed, so a file that can't fit
        # even without that copy is refused here, before anything is removed (a store formatted just now
        # is empty: no check).
        if inf['store']:
            free = inf['free']
            for e in mods:
                old = secs(have[e['name']]) if e['name'] in have else 0
                if secs(len(e['data'])) > free + old:
                    raise ModError('%s needs %d KB and the store has %d KB free; nothing was sent' % (
                        e['name'], secs(len(e['data'])) // 2, (free + old) // 2))
                free += old - secs(len(e['data']))
        for e in mods:
            replaced = e['name'] in have
            if replaced:
                u.remove(e['name'])
            try:
                u.add(e, lambda d, n: print('\r  %s %d / %d' % (e['name'], d, n), end='', flush=True))
            except ModError as x:
                if not replaced:
                    raise
                raise ModError("%s (the unit's old %s was removed first: send it again)" % (x, e['name']))
            print('\nSENT %s (%s)' % (e['name'], 'on' if e['on'] else 'off'))
        print('They load after a restart: MODS (TELOS) > APPLY & RESTART, or %s unit restart' % prog())
    elif args.cmd in ('on', 'off'):
        u.set(args.name, args.cmd == 'on')
        print('%s is %s from the next boot' % (args.name, args.cmd.upper()))
    elif args.cmd == 'remove':
        u.remove(args.name)
        print('REMOVED %s' % args.name)
    elif args.cmd == 'clear':
        for e in u.read():
            u.remove(e['name'])
        print('CLEARED the store')
    elif args.cmd == 'restart':
        u.restart()
        print('the unit restarts')
    return 0


def _drive_run(u, inf, args):
    """unit_main on a box whose Drive Loader answers TELOS on /mods (DRIVE)."""
    store = u.dev.key in DRIVE_STORE             # INFO's room is a store's (the A4), not one upload stage's
    if args.cmd in ('info', 'list'):
        if store:
            print('TELOS %s on the unit (loader store): %d of %d mods, %d KB free (largest run %d KB) of %d KB'
                  % (inf['version'], inf['entries'], inf['most'], inf['free'] // 2, inf['largest'] // 2,
                     inf['sectors'] // 2))
        else:
            print('TELOS %s on the unit (%s): %d of %d mods, uploads up to %d KB' % (
                '/mods' if inf['protocol'] < READ_PROTOCOL else 'raw eMMC store',
                inf['version'], inf['entries'], inf['most'], inf['largest'] // 2))
        if args.cmd == 'list':
            for e in u.read():
                st = STATE.get(e['state'], '?') + (' E%d %s' % (e['code'], REFUSAL.get(e['code'], '?'))
                                                   if e['code'] else '')
                # an off file's CRC is 0: the loader gives /mods/active's, and the file isn't in it
                print('  %-3s %-31s %-14s %7d bytes  crc %-8s  %s' % (
                    'ON' if e['on'] else 'off', e['name'], e['title'], e['size'],
                    '%08x' % e['crc'] if e['on'] else '-', st))
                if e['code'] in HINT:
                    print('      E%d: %s' % (e['code'], HINT[e['code']]))
        return 0
    if args.cmd in ('get', 'status'):
        if inf['protocol'] < READ_PROTOCOL:
            raise ModError('%s needs the Drive Loader\'s READ (TELOS protocol %d; this unit answers %d): '
                           'flash a newer TELOS' % (args.cmd, READ_PROTOCOL, inf['protocol']))
        data = u.read_file(args.name if args.cmd == 'get' else '.status')
        if args.cmd == 'get' and args.out:
            with open(args.out, 'wb') as f:
                f.write(data)
            print('READ %s: %d bytes to %s' % (args.name, len(data), args.out))
        else:
            sys.stdout.write(data.decode('latin-1'))
            if data and not data.endswith(b'\n'):
                sys.stdout.write('\n')
        return 0
    if args.cmd == 'format':
        u.format()
        print('FORMATTED: everything in the loader\'s /mods is gone')
        return 0
    if args.cmd == 'add':
        mods = [mod_entry(p, u.dev, on=not args.off) for p in args.mods]
        for e in mods:                           # each must fit the stage (or the store's largest run) on its own
            if len(e['data']) > inf['largest'] * SECTOR:
                raise ModError('%s is %d KB and the unit takes uploads up to %d KB%s; nothing was sent' % (
                    e['name'], (len(e['data']) + 1023) // 1024, inf['largest'] // 2,
                    ' (its store\'s largest free run)' if store else ''))
        refused, sent = [], []
        for e in mods:                           # a same-name upload replaces the file where it is: no removal
            try:
                u.add(e, lambda d, n: print('\r  %s %d / %d' % (e['name'], d, n), end='', flush=True))
            except UnitRefused as x:
                if x.status == S_NO_ROOM:        # never make room by removing: say so and stop
                    raise ModError('%s not sent: no free run on the unit holds its %d KB. Nothing was removed; '
                                   'remove a mod you no longer need (%s unit --device %s remove NAME), then add '
                                   'again. Sent before it: %s' % (
                                       e['name'], (len(e['data']) + 1023) // 1024, prog(), u.dev.key,
                                       ', '.join(sent) or 'none'))
                if x.status != S_NO_FIT:
                    raise
                print('\nSENT %s, but not on: %s' % (e['name'], refusal(x.body) or STATUS[S_NO_FIT]))
                refused.append(e['name'])
                sent.append(e['name'])
                continue
            sent.append(e['name'])
            print('\nSENT %s (%s)' % (e['name'], 'on' if e['on'] else 'off'))
        print('They load after a restart: SETTINGS > GLOBAL > MODS > APPLY & RESTART, or %s unit --device %s'
              ' restart' % (prog(), u.dev.key))
        if refused:
            raise ModError('%d sent but left off, the build would not load with them: %s' % (
                len(refused), ', '.join(refused)))
    elif args.cmd in ('on', 'off'):
        u.set(args.name, args.cmd == 'on')
        print('%s is %s from the next boot' % (args.name, args.cmd.upper()))
    elif args.cmd == 'remove':
        u.remove(args.name)
        print('REMOVED %s' % args.name)
    elif args.cmd == 'clear':
        # Off first, all of them, then the files: a file in /mods/active isn't removed, and one still
        # running isn't either until a restart.
        entries = u.read()
        left = [e['name'] for e in entries if e['on']]
        while left:                              # a mod another one requires goes off after it
            last, again = None, []
            for n in left:
                try:
                    u.set(n, False)
                except UnitRefused as x:
                    if x.status != S_NO_FIT:
                        raise
                    last = x
                    again.append(n)
            if len(again) == len(left):
                raise ModError('could not switch off %s: %s' % (', '.join(again), last))
            left = again
        kept = []
        for e in entries:
            try:
                u.remove(e['name'])
            except UnitRefused as x:
                if x.status != S_IN_USE:
                    raise
                kept.append(e['name'])
        if kept:
            raise ModError('%d still in use, switched off but kept: restart, then clear again (%s)' % (
                len(kept), ', '.join(kept)))
        print('CLEARED /mods (saved data stays parked: FORGET DATA on the MODS page)')
    elif args.cmd == 'restart':
        u.restart()
        print('the unit restarts (APPLY & RESTART: the working project kept)')
    return 0


def prog():
    """How the user runs this: the file, or pip's command (or the exe)."""
    return 'python tools/telos.py' if sys.argv[0].endswith('.py') else 'telos'


def main(argv=None):
    ap = argparse.ArgumentParser(prog=prog(), description="TELOS's store, on a unit or in a card image.")
    ap.add_argument('card', help='the card image (an emulator\'s plusdrive.img), unit: the unit over '
                                 'USB MIDI SysEx, or a folder: an Octatrack\'s CF card')
    ap.add_argument('--device', default='digitone-mk1')
    ap.add_argument('--port', help='with unit: a MIDI port whose name has this in it (Digitone, Rytm for '
                                   'analog-rytm-mk2, Analog Four for analog-four-mk2)')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('list')
    a = sub.add_parser('add')
    a.add_argument('mods', nargs='+')
    a.add_argument('--off', action='store_true', help='add them switched off')
    for c in ('on', 'off', 'remove'):
        sub.add_parser(c).add_argument('name')
    sub.add_parser('clear')
    for c in ('info', 'restart', 'format'):
        sub.add_parser(c, help='unit only')
    g = sub.add_parser('get', help='unit only: a file by name over READ (.build, .status, .store, .units, '
                                   'active or a mod), Rytm and A4 MKII')
    g.add_argument('name')
    g.add_argument('--out', help='write it to this file (else print it)')
    sub.add_parser('status', help='unit only: the last boot\'s .status over READ, Rytm and A4 MKII')
    args = ap.parse_args(argv)
    if args.port is None:
        args.port = PORT.get(args.device, 'Digitone')
    try:
        if args.cmd in ('get', 'status') and (args.card != 'unit' or args.device not in DRIVE):
            raise ModError('%s is for a Rytm or A4 MKII unit: %s unit --device analog-rytm-mk2 %s' % (
                args.cmd, prog(), args.cmd))
        if args.card == 'unit':
            return unit_main(args)
        if os.path.isdir(args.card):
            if args.cmd in ('info', 'restart', 'format'):
                raise ModError('%s is for the Digitone mk1\'s unit' % args.cmd)
            return ot_main(args)
        if args.cmd in ('info', 'restart', 'format'):
            raise ModError('%s is for the unit: %s unit %s' % (args.cmd, prog(), args.cmd))
        card = Card(args.card, args.device)
        seq, entries = card.read()
        if args.cmd == 'list':
            print('TELOS store at sector 0x%x, %d KB, sequence %d%s' % (
                card.first, card.sectors // 2, seq, ', crash guard set' if card.armed() else ''))
            used = sum((e['size'] + SECTOR - 1) // SECTOR for e in entries)
            for e in entries:
                print('  %-3s %-31s %-14s %7d bytes  crc %08x' % (
                    'ON' if e['on'] else 'off', e['name'], e['title'], e['size'], e['crc']))
            print('%d mods, %d KB of %d KB' % (len(entries), used // 2, (card.sectors - DATA) // 2))
            return 0
        if args.cmd == 'add':
            for p in args.mods:
                e = mod_entry(p, card.dev, on=not args.off)
                entries = [x for x in entries if x['name'] != e['name']] + [e]
        elif args.cmd in ('on', 'off', 'remove'):
            hit = [e for e in entries if e['name'] == args.name]
            if not hit:
                raise ModError('no %s in the store' % args.name)
            if args.cmd == 'remove':
                entries = [e for e in entries if e['name'] != args.name]
            else:
                hit[0]['on'] = args.cmd == 'on'
        elif args.cmd == 'clear':
            entries = []
        seq = card.write(seq, entries)
        print('WROTE the TELOS store: %d mods, sequence %d' % (len(entries), seq))
        return 0
    except (ModError, OSError) as e:
        print('REFUSED: %s' % e, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
