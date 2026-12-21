"""Ace Attorney yazı dinleyicisi: harf çizen işleve ve kod dağıtıcısına kanca..

Adresler Türkçe v0.3 ARM9'unda (özgünle aynı yerde; ARM9 kodu yamada değişmedi):
  0x20245b8  harf çizen işlev girişi, R0 = yazı durumu (0x20cf4b4). Sütun >= 32 ise harfi çizmeden döner.
  0x2024614  harfin bitmap'i 0x20cdfe0'a okunmuş, R4 = yazı durumu
  0x2024af4  kontrol kodu dağıtımı (blx), R2 = kod, R10 = yazı durumu; kod bekletiyorsa her karede yeniden çağrılır
Yazı durumu: +0x0c okunan yer (RAM), +0x14 harf/kod, +0x1c bekleme sayacı, +0x20 sütun, +0x24 x (piksel),
+0x26 satır, +0x4a mesaj no + 128, +0x50 renk, +0x51 hız (kare/harf; 0 = kutu tek karede), +0x5b bayrak (bit 0 ortalı).
Harf ilerlemesi: ARM9 0x20b3d08 genişlik tablosu (yuva < 0x110), yoksa 14. Bitmap 16x16, 4 bit, satır başı 8 bayt, düşük yarım önce.
"""
import struct

ST = 0x20cf4b4
H_GIRIS, H_BITMAP, H_KOD = 0x20245b8, 0x2024614, 0x2024af4
GLYPH_BUF, GEN_TABLO = 0x20cdfe0, 0x20b3d08
SATIR_HARF = 32


def sag_piksel(bm):
    """Bitmap'te sıfır olmayan en sağ sütun (0-15), boşsa -1. UYARI: çizici baytları 0x20246e8'de bir tablodan geçirip
    yerleştiriyor; bu düz okuma gerçek boyalı sütunu VERMEZ (ölçüldü: 5-9 px sağa kayık). Yalnız boşluk harfini
    (hiç piksel yok) ayırmak için kullanılır; 'son_piksel' alanı güvenilir değildir."""
    s = -1
    for y in range(16):
        for b in range(8):
            v = bm[y * 8 + b]
            if v & 0x0f and 2 * b > s: s = 2 * b
            if v & 0xf0 and 2 * b + 1 > s: s = 2 * b + 1
    return s


class Dinleyici:
    def __init__(self, emu, betik):
        self.e, self.B = emu, betik
        emu.hook(H_GIRIS, cap=(0, 0, 0x60))
        emu.hook(H_BITMAP, cap=(4, 0x14, 2), cap2=(16, GLYPH_BUF, 128))
        emu.hook(H_KOD, cap=(10, 0, 0x60))
        self.gen = emu.read(GEN_TABLO, 0x110)          # yuva -> ilerleme
        self.sag = {}                                  # yuva -> boyalı en sağ sütun (oyunun okuduğu bitmap)
        self.kutular = {}                              # (m, k) -> kayıt
        self.sira = []                                 # kutuların görülme sırası
        self.son_kod = None                            # bu karede en son çalışan kod (kod, yer)
        self.bayt = 0                                  # dökülen metin çıktısının boyu (maliyet ölçüsü)

    def ilerleme(self, yuva): return self.gen[yuva] if yuva < 0x110 else 14

    def kare(self):
        """Bir karenin kanca kayıtlarını işler. Dönüş: bu karede çalışan kodlar [(kod, yer)]."""
        kodlar = []
        for h in self.e.hits():
            if h.addr == H_KOD:
                c = h.cap; kodlar.append((h.regs[2], struct.unpack_from('<I', c, 0xc)[0]))
            elif h.addr == H_BITMAP:
                y = struct.unpack_from('<H', h.cap, 0)[0]
                if y not in self.sag: self.sag[y] = sag_piksel(h.cap2)
            elif h.addr == H_GIRIS:
                self._harf(h)
        self.son_kod = kodlar[-1] if kodlar else None
        return kodlar

    def _harf(self, h):
        c = h.cap
        pos, = struct.unpack_from('<I', c, 0xc)
        yuva, = struct.unpack_from('<H', c, 0x14)
        sut, = struct.unpack_from('<H', c, 0x20)
        x, = struct.unpack_from('<h', c, 0x24)
        sat, = struct.unpack_from('<H', c, 0x26)
        renk, bayrak = c[0x50], c[0x5b]
        mk = self.B.nerede(pos)
        if mk is None: return
        K = self.kutular.get(mk)
        if K is None or K['_bitti']:
            if K is not None: K['gorulme'] += 1
            else:
                K = self.kutular[mk] = {'yer': '%d.%d' % mk, 'gorulme': 1, 'kare': self.e.frame}
                self.sira.append(mk)
            K.update(_bitti=False, _harf=[], ortali=bool(bayrak & 1))
        K['_harf'].append((sat, sut, x, yuva, renk, pos))

    def yuklendi(self):
        """Anlık kayıt yüklenince: yarım kalan kutular atılır (ölçülmüşler kalır)."""
        for mk in list(self.kutular):
            K = self.kutular[mk]
            if K['_bitti']: continue
            if 'satirlar' in K: K['_bitti'] = True
            else: del self.kutular[mk]; self.sira.remove(mk)
        self.e.hits()

    def kutu_bitti(self, mk):
        """Kutu sonu kodu ilk kez çalışınca çağrılır: satırları ölçer."""
        K = self.kutular.get(mk)
        if K is None or K['_bitti']: return None
        K['_bitti'] = True
        S = {}
        for sat, sut, x, yuva, renk, pos in K['_harf']:
            S.setdefault(sat, []).append((sut, x, yuva, renk))
        satirlar = []
        for sat in sorted(S):
            L = S[sat]
            cizilen = [t for t in L if t[0] < SATIR_HARF]
            cizilmeyen = len(L) - len(cizilen)
            metin = ''.join(self.yaz(y) for _, _, y, _ in L)
            if cizilen:
                x0 = cizilen[0][1]; sx, son_x, sy, _ = cizilen[-1]
                # sondaki boşluklar ölçüye girmez (metin.py de rstrip ile ölçer)
                dolu = [t for t in cizilen if self.sag.get(t[2], 0) >= 0]
                ilerleme = son_x + self.ilerleme(sy) - x0
                pk = max((t[1] + self.sag.get(t[2], -1) for t in dolu), default=x0 - 1)
                ilerleme_dolu = (dolu[-1][1] + self.ilerleme(dolu[-1][2]) - x0) if dolu else 0
            else:
                x0 = ilerleme = ilerleme_dolu = 0; pk = -1
            satirlar.append({'satir': sat, 'metin': metin, 'harf': len(L), 'cizilmeyen': cizilmeyen,
                             'x0': x0, 'ilerleme': ilerleme, 'ilerleme_dolu': ilerleme_dolu,
                             'son_piksel': pk, 'renk': sorted({t[3] for t in L})})
        K['satirlar'] = satirlar
        K['tasan'] = [s['satir'] for s in satirlar if s['cizilmeyen'] or s['son_piksel'] >= 256]
        self.bayt += len(repr(satirlar).encode())
        return K

    def yaz(self, yuva):
        return self.B.harf(yuva)
