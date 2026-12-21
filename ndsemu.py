"""Ekransız NDS emülatörü (melonDS 1.1 çekirdeği), Python API..

    from ndsemu import Emu
    e = Emu('oyun.nds')            # sav='kayit.sav', render3d=False
    e.run(60)                      # 60 kare
    e.press('a', frames=2)         # tuşa bas, bırak
    e.tap(128, 100)                # alt ekrana dokun
    b = e.read(0x2000000, 16); e.write32(0x20cf4c0, 0)
    st = e.save_state(); e.load_state(st)
    top, bot = e.screens()         # numpy (192, 256, 3) uint8
    e.hook(0x20245b8, cap=(0, 0, 0x60))   # kanca, R0+0 adresinden 0x60 bayt yakala
    for r in e.hits(): r.addr, r.regs, r.cap

Ayrıntı: README.md. Tek örnek: bir süreçte aynı anda bir Emu açılır.
"""
import ctypes, os, struct

KOK = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(KOK, 'build', 'libmelonds_emu.so')

TUS = {'a': 0, 'b': 1, 'select': 2, 'start': 3, 'right': 4, 'left': 5, 'up': 6, 'down': 7,
       'r': 8, 'l': 9, 'x': 10, 'y': 11}
MUTLAK = 16      # yakalamada yazmaç yerine mutlak adres


class HookRec(ctypes.Structure):
    _pack_ = 1
    _fields_ = [('addr', ctypes.c_uint32), ('frame', ctypes.c_uint32), ('seq', ctypes.c_uint32),
                ('regs', ctypes.c_uint32 * 16), ('cpsr', ctypes.c_uint32),
                ('caplen', ctypes.c_uint32), ('_cap', ctypes.c_uint8 * 128),
                ('caplen2', ctypes.c_uint32), ('_cap2', ctypes.c_uint8 * 128)]

    @property
    def cap(self): return bytes(self._cap[:self.caplen])

    @property
    def cap2(self): return bytes(self._cap2[:self.caplen2])


CB = ctypes.CFUNCTYPE(None, ctypes.c_uint32)
_acik = None


def _lib():
    L = ctypes.CDLL(LIB)
    u32, i32, p = ctypes.c_uint32, ctypes.c_int, ctypes.c_void_p
    sig = {
        'emu_version': (i32, []), 'emu_open': (i32, [ctypes.c_char_p, ctypes.c_char_p, i32, i32]), 'emu_close': (None, []),
        'emu_set_3d': (None, [i32]), 'emu_run': (u32, [u32]), 'emu_frame': (u32, []), 'emu_keys': (None, [u32]),
        'emu_touch': (None, [i32, i32]), 'emu_release': (None, []), 'emu_read': (None, [u32, p, u32]),
        'emu_write': (None, [u32, p, u32]), 'emu_screen': (ctypes.POINTER(u32), [i32]),
        'emu_state_save': (u32, []), 'emu_state_copy': (None, [p]), 'emu_state_load': (i32, [p, u32]),
        'emu_sram_size': (u32, []), 'emu_sram_dirty': (u32, []), 'emu_sram_copy': (None, [p]),
        'emu_hook_add': (None, [u32, i32, u32, u32, i32, u32, u32]), 'emu_hook_clear': (None, []),
        'emu_hook_recsize': (u32, []), 'emu_hook_dropped': (u32, []), 'emu_hook_take': (u32, [p, u32]),
        'emu_hook_callback': (None, [p]), 'emu_regs': (None, [p]), 'emu_set_reg': (None, [i32, u32]),
    }
    for ad, (r, a) in sig.items():
        f = getattr(L, ad); f.restype = r; f.argtypes = a
    assert L.emu_hook_recsize() == ctypes.sizeof(HookRec), 'HookRec boyu C ile aynı değil'
    return L


class Emu:
    def __init__(self, rom, sav=None, render3d=True, log=3):
        global _acik
        if _acik is not None: raise RuntimeError('bu süreçte zaten açık bir Emu var; önce close()')
        self.L = _lib()
        r = self.L.emu_open(os.fsencode(rom), os.fsencode(sav) if sav else None, log, 1 if render3d else 0)
        if r: raise RuntimeError('emu_open %d (ROM okunamadı ya da geçersiz)' % r)
        _acik = self; self.keys = 0; self._cb = None
        self._buf = (HookRec * 4096)()

    def close(self):
        global _acik
        if _acik is self: self.L.emu_close(); _acik = None

    def __enter__(self): return self

    def __exit__(self, *a): self.close()

    # --- zaman ---
    @property
    def frame(self): return self.L.emu_frame()

    def run(self, n=1): return self.L.emu_run(n)

    def set_3d(self, on): self.L.emu_set_3d(1 if on else 0)

    # --- giriş ---
    def hold(self, *tuslar):
        """Verilen tuşları basılı tut (boş: hepsini bırak)."""
        self.keys = 0
        for t in tuslar: self.keys |= 1 << TUS[t]
        self.L.emu_keys(self.keys)

    def press(self, *tuslar, frames=2, after=1):
        self.hold(*tuslar); self.run(frames); self.hold(); self.run(after)

    def touch(self, x, y): self.L.emu_touch(x, y)

    def release(self): self.L.emu_release()

    def tap(self, x, y, frames=2, after=1):
        self.touch(x, y); self.run(frames); self.release(); self.run(after)

    # --- bellek ---
    def read(self, addr, n):
        b = ctypes.create_string_buffer(n); self.L.emu_read(addr, b, n); return b.raw

    def write(self, addr, data):
        b = ctypes.create_string_buffer(bytes(data), len(data)); self.L.emu_write(addr, b, len(data))

    def read8(self, a): return self.read(a, 1)[0]

    def read16(self, a): return struct.unpack('<H', self.read(a, 2))[0]

    def read32(self, a): return struct.unpack('<I', self.read(a, 4))[0]

    def write8(self, a, v): self.write(a, struct.pack('<B', v & 0xff))

    def write16(self, a, v): self.write(a, struct.pack('<H', v & 0xffff))

    def write32(self, a, v): self.write(a, struct.pack('<I', v & 0xffffffff))

    def regs(self):
        """R0-R15 ve CPSR (geri çağırma içinde kancanın anındaki yazmaçlar)."""
        b = (ctypes.c_uint32 * 17)(); self.L.emu_regs(b); return list(b)

    def set_reg(self, i, v): self.L.emu_set_reg(i, v)

    # --- ekran ---
    def screens(self, rgb=True):
        """(üst, alt) numpy dizileri. rgb: (192,256,3) uint8; değilse (192,256) uint32 0xAARRGGBB."""
        import numpy as np
        out = []
        for s in (0, 1):
            p = self.L.emu_screen(s)
            a = np.ctypeslib.as_array(p, shape=(192 * 256,)).copy().reshape(192, 256)
            if rgb:
                a = np.stack([(a >> 16) & 0xff, (a >> 8) & 0xff, a & 0xff], axis=-1).astype(np.uint8)
            out.append(a)
        return tuple(out)

    # --- anlık kayıt ---
    def save_state(self):
        n = self.L.emu_state_save(); b = ctypes.create_string_buffer(n); self.L.emu_state_copy(b); return b.raw

    def load_state(self, data):
        b = ctypes.create_string_buffer(data, len(data))
        r = self.L.emu_state_load(b, len(data))
        if r: raise RuntimeError('anlık kayıt yüklenemedi (%d)' % r)

    def sram(self):
        """Oyunun kendi kaydı (oyun yazdıysa ya da sav verildiyse)."""
        n = self.L.emu_sram_size(); b = ctypes.create_string_buffer(n); self.L.emu_sram_copy(b); return b.raw

    @property
    def sram_writes(self): return self.L.emu_sram_dirty()

    # --- kanca ---
    def hook(self, addr, cap=None, cap2=None):
        """ARM9 komut adresine kanca. cap/cap2: (yazmaç, uzaklık, bayt) ya da (MUTLAK, adres, bayt); en çok 128 bayt."""
        a = cap or (-1, 0, 0); b = cap2 or (-1, 0, 0)
        self.L.emu_hook_add(addr, a[0], a[1], a[2], b[0], b[1], b[2])

    def unhook_all(self): self.L.emu_hook_clear()

    def hits(self):
        """Son çağrıdan beri biriken kanca kayıtları (sırayla). Kuyruk 65536; taşarsa eskiler düşer (dropped)."""
        out = []
        while True:
            n = self.L.emu_hook_take(self._buf, len(self._buf))
            out += [self._kopya(self._buf[i]) for i in range(n)]
            if n < len(self._buf): return out

    @staticmethod
    def _kopya(r):
        k = HookRec(); ctypes.pointer(k)[0] = r; return k

    @property
    def dropped(self): return self.L.emu_hook_dropped()

    def on_hook(self, fn):
        """fn(addr): kanca anında, emülasyon içinden çağrılır (regs/read/write/set_reg kullanılabilir). None: kaldır."""
        self._cb = CB(fn) if fn else None
        self.L.emu_hook_callback(ctypes.cast(self._cb, ctypes.c_void_p) if fn else None)
