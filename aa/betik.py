"""Ace Attorney betiği: bayt uzaklığından (mesaj, kutu) bulma..

Betik çözümü bu depoda DEĞİL: çeviri projesinin araç klasöründeki mes.py, rom.py, metin.py kullanılır
(yükle(klasör) ile verilir; dava1.py'de --araclar). Kutu numarası metin.py'deki 'yer' ile aynıdır:
mesaj içindeki bütün kutular (02, 2d, 2e ile biten), metinsizler de sayılır.
"""
import bisect, os, sys

import importlib

mes = rom = metin = None


def yukle(araclar):
    """mes.py, rom.py, metin.py'nin bulunduğu klasörü yükler."""
    global mes, rom, metin
    araclar = os.path.abspath(araclar)
    for ad in ('mes.py', 'rom.py', 'metin.py'):
        if not os.path.exists(os.path.join(araclar, ad)):
            raise SystemExit('betik araçları bulunamadı: %s (%s gerekli)' % (araclar, ad))
    sys.path.insert(0, araclar)
    mes, rom, metin = (importlib.import_module(m) for m in ('mes', 'rom', 'metin'))

BETIK_RAM = 0x211e1c0      # açılmış oyun betiğinin RAM başı (metin.py)
SON = (0x02, 0x2d, 0x2e)


class Betik:
    def __init__(self, rom_yolu, n):
        R = rom.Rom(open(rom_yolu, 'rb').read())
        self.n = n
        self.b = mes.lz10_ac(mes.parcalar(R.oku(1))[n])[0]
        of, T = mes.coz(self.b)
        g, ek = mes.parcala(self.b)
        self.bas = list(of[:len(g)])                 # mesaj başları (bayt)
        self.T = T                                   # [(uzaklık, değer, argümanlar)]
        self.off = [t[0] for t in T]
        self.yer = {}                                # öge uzaklığı -> (mesaj, kutu)
        self.metinli = set()                         # harfi olan kutular
        self.kutu_sonu = {}                          # (mesaj, kutu) -> son kodun uzaklığı
        kutu = {}                                    # mesaj -> şimdiki kutu sırası
        for p, v, x in T:
            m = bisect.bisect_right(self.bas, p) - 1
            if m < 0: continue
            k = kutu.get(m, 0)
            self.yer[p] = (m, k)
            if v >= 0x80: self.metinli.add((m, k))
            if v in SON: self.kutu_sonu[(m, k)] = p; kutu[m] = k + 1

    def nerede(self, ram):
        """RAM adresi -> (mesaj, kutu) ya da None."""
        p = ram - BETIK_RAM
        if p in self.yer: return self.yer[p]
        i = bisect.bisect_right(self.off, p) - 1
        return self.yer.get(self.off[i]) if i >= 0 else None

    def mesaj_bas_ram(self, m): return BETIK_RAM + self.bas[m]

    def ayni_mi(self, emu):
        return emu.read(BETIK_RAM, len(self.b)) == self.b

    @staticmethod
    def harf(yuva):
        """Font yuvası -> okunur harf (metin.py'nin tablosu)."""
        return metin.harf(yuva + 0x80)
