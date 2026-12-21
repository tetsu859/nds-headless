"""Ace Attorney 1. dava: Türkçe v0.3 ROM'unu ekransız emülatörde koddan ilerletir, her kutunun gerçek çizimini döker.
Ekran görüntüsü alınmaz; ilerleme bellekteki yazı durumundan ve kanca kayıtlarından okunur.

    python3 -I aa/dava1.py --rom ROM.nds --araclar ARACLAR/ [--cikti cikti/] [--kare N] [--png 6.0,6.2,6.4 [--yalniz-png]]

ARACLAR: mes.py, rom.py, metin.py'nin klasörü (çeviri projesinde; bu depoda yok).

Yol:
  - kutu sonu (02, 2d) ve 0a: A; metin hızı 0 (kutu tek karede); {bekle:N} (0c) sayacı kısaltılır
  - seçenek (08, 09): hedefler betikten okunur; her seçenek anlık kayıttan denenir, soruya dönen yanlış sayılır, ilerleyenle sürülür
  - çapraz sorgu ifadesi (15): her ifadede önce L (Hold it!) dalı anlık kayıttan denenir, sonra A ile sonraki ifade;
    bir ifade üçüncü kez gelirse (doğru kanıtı bilmiyoruz) kör döngü yerine atlama
  - atlama: okuma yerini bir 0d koduna, durum+0x4c'yi hedef mesaj + 128 yapar; oyun kendi 0d işleyicisiyle mesajı açar.
    Hedef: şimdikinden büyük, metinli kutusu görülmemiş ilk mesaj
  - takılma (TAKILMA kare okuma yeri değişmez): atlama

Çıktı: <cikti>/aa_dava1.json, <cikti>/aa_dava1_gunluk.txt, --png ile <cikti>/kutu_<mesaj>_<kutu>.png
"""
import collections, json, os, struct, sys, time

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)
from ndsemu import Emu                      # noqa: E402
from aa import betik                        # noqa: E402
from aa.betik import Betik, SON, BETIK_RAM  # noqa: E402
from aa.dinleyici import Dinleyici, ST     # noqa: E402

ROM = None                       # --rom
CIKTI = os.path.join(KOK, 'cikti')   # --cikti
KOD_BEKLE, KOD_IFADE = 0x0c, 0x15
TUS_BEKLER = (0x02, 0x2d, 0x0a)
KUTU_KAPAT = SON + (0x0a, 0x15, 0x0d, 0x07, 0x08, 0x09, 0x21, 0x2c)   # bu kodlar çalışınca o kutunun harfleri bitmiştir
SUNMA_TABLO, SUNMA_BOLUM, SUNMA_ISLEV = 0x20b42a8, 0x20ceb08 + 0x69, 0x203054c   # kanıt sunma dalları (ARM9)
L_BEKLE = 30                      # ifade açılınca L bu kadar kare sonra tutuyor   # A bekleyen kodlar (0a: 'bir kez daha soruyorum:' gibi kutu sonu)
SECIM_HAZIR = 40                  # seçenek ekranı açılınca düğmeler bu kadar karede hazır
TAKILMA = 600                     # bu kadar kare okuma yeri değişmezse takıldı say
DAL_SINIR = 4000                  # bir dalı denerken en çok kare


def mesaj(e): return e.read16(ST + 0x4a) - 128


class Surucu:
    def __init__(self, gunluk):
        self.B = Betik(ROM, 1)
        self.e = Emu(ROM, render3d=False)
        self.D = Dinleyici(self.e, self.B)
        self.verimsiz = 0
        self.zorla = None; self.sunulan = []; self.sunma = {}; self.normal_st = None; self.normal_kare = -10 ** 9
        self.e.hook(SUNMA_ISLEV); self.e.on_hook(self._sunma_kanca)
        self.g = gunluk
        self.kod_kare = collections.Counter()      # karenin son kodu -> kare sayısı
        self.mesaj_giris = collections.Counter()
        self.son_mesaj = None; self.son_yer = None; self.ilerleme_kare = 0
        self.a_bas = 0; self.son_kodlar = []
        self.secimler = []; self.secim_sayac = collections.Counter(); self.cozulen = {}
        self.ifade_l = set(); self.ifade_gecis = collections.Counter(); self.sorgular = []
        self.png = set(); self.png_yazildi = set(); self.yalniz_png = False; self.son_biten = None
        self.atlamalar = []; self.yol = 'oyun'; self.son_ifade = (None, 0)
        self.ifadeler = sorted({m for (m, k) in [self.B.nerede(BETIK_RAM + p) or (-1, 0) for p, v, x in self.B.T if v == 0x0f]} - {-1})
        self.basis_hedef = {}
        for p, v, x in self.B.T:
            if v == 0x0f: self.basis_hedef[self.B.nerede(BETIK_RAM + p)[0]] = x[0] - 128
        self.geri_0a = collections.defaultdict(set)          # mesaj -> 0a ile ona dönen (yanlış cevap) mesajlar
        for p, v, x in self.B.T:
            if v == 0x0a: self.geri_0a[x[0] - 128].add(self.B.nerede(BETIK_RAM + p)[0])
        self.sorgu_cozulen = set(); self.kanitlar = []; self.kanit_pencere = collections.Counter()
        self.sifir = [BETIK_RAM + p for p, v, x in self.B.T if v == 0x0d]   # betikteki 0d kodları (atlama için)

    def log(self, s):
        self.g.write('[%d] %s\n' % (self.e.frame, s)); self.g.flush()

    def gorulmemis(self):
        """Metinli kutusu görülmemiş mesajlar."""
        gor = {mk for mk, K in self.D.kutular.items() if 'satirlar' in K}
        return sorted({m for m, k in self.B.metinli if (m, k) not in gor})

    # --- temel kare ---
    def acilis(self):
        """Başlık ve menüden 1. davaya: A ile (Yeni Oyun, 1. dava). Betik 1 yüklenince durur."""
        e = self.e; e.run(300)
        for _ in range(40):
            e.press('a', frames=6); e.run(50)
            if self.B.ayni_mi(e) and mesaj(e) == 0: break
        else: raise RuntimeError('betik 1 yüklenmedi')
        self.D.kare(); self.log('1. dava açıldı, betik bellekte bayt bayt aynı')
        self.sunma_oku()

    def _kodlar_ek(self, kodlar):
        for kod, pos in kodlar:
            if kod in KUTU_KAPAT:
                mk = self.B.nerede(pos)
                if mk:
                    K = self.D.kutu_bitti(mk)
                    if K is not None: K.setdefault('yol', self.yol); self.son_biten = mk

    def kare(self):
        e = self.e
        if e.read8(ST + 0x51): e.write8(ST + 0x51, 0)          # metin hızı: kutu tek karede
        e.run(1)
        kodlar = self.D.kare(); self.son_kodlar = kodlar
        self._kodlar_ek(kodlar)
        m = mesaj(e)
        if m != self.son_mesaj: self.mesaj_giris[m] += 1; self.son_mesaj = m
        yer = e.read32(ST + 0xc)
        if yer != self.son_yer: self.ilerleme_kare = e.frame; self.son_yer = yer
        son = kodlar[-1][0] if kodlar else None
        self.kod_kare[son] += 1
        if son == KOD_BEKLE:                                     # {bekle:N}: sayacı bitir
            v = e.read16(ST + 0x1c)
            if v & 0xff > 1: e.write16(ST + 0x1c, (v & 0xff00) | 1)
        elif son in TUS_BEKLER:                                  # kutu sonu: tuş bekliyor
            if son == 0x02 and self.yol == 'oyun' and not self.sorgu_kipi() and e.frame - self.normal_kare > 3000:
                self.normal_st = e.save_state(); self.normal_kare = e.frame
            if self.png and self.son_biten in self.png and self.son_biten not in self.png_yazildi:
                e.run(20); self.png_yaz(self.son_biten)
            e.hold('a'); e.run(1); e.hold(); self.a_bas += 1
            self._kodlar_ek(self.D.kare())
        return son

    def png_yaz(self, mk):
        """Kanıt: üst ekran (numpy tamponu) + altında dinleyicinin okuduğu satırlar. Yalnız --png ile, 3 kutu."""
        from PIL import Image, ImageDraw, ImageFont
        top, bot = self.e.screens(); K = self.D.kutular[mk]; self.png_yazildi.add(mk)
        olcek = 3; W, H = 256 * olcek, 192 * olcek
        im = Image.new('RGB', (W, H + 40 + 26 * len(K['satirlar'])), (255, 255, 255))
        im.paste(Image.fromarray(top).resize((W, H), Image.NEAREST), (0, 0))
        d = ImageDraw.Draw(im)
        try: f = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf', 17)
        except OSError: f = ImageFont.load_default()
        d.text((8, H + 8), 'dinleyici: betik 1, kutu %s, kare %d' % (K['yer'], self.e.frame), fill=(0, 0, 0), font=f)
        for i, S in enumerate(K['satirlar']):
            d.text((8, H + 34 + 26 * i), '%d. %-36s x0=%d genişlik=%d px' % (S['satir'] + 1, S['metin'][:36], S['x0'], S['ilerleme_dolu']), fill=(0, 0, 90), font=f)
        yol = os.path.join(CIKTI, 'kutu_%s.png' % K['yer'].replace('.', '_'))
        im.save(yol); self.log('kanıt PNG: %s' % yol)
        if self.yalniz_png and self.png <= self.png_yazildi: raise SystemExit('PNG kipi: 3 görüntü yazıldı')

    def yukle(self, st):
        self.e.load_state(st); self.D.yuklendi(); self.ilerleme_kare = self.e.frame; self.son_yer = None

    # --- kararlar ---
    def karar(self, son):
        """('secim', yer, hedefler) | ('ifade', yer, mesaj) | None"""
        if not self.son_kodlar: return None
        pos = self.son_kodlar[-1][1]
        if son in (0x08, 0x09):
            n = 2 if son == 0x08 else 3
            return 'secim', pos, [v - 128 for v in struct.unpack('<%dH' % n, self.e.read(pos + 2, 2 * n))]
        if son == KOD_IFADE and mesaj(self.e) not in self.ifadeler: return 'kanit', pos, mesaj(self.e)   # 21 penceresi + 15
        if son == KOD_IFADE: return 'ifade', pos, mesaj(self.e)
        if son == 0x21: return 'kanit', pos, mesaj(self.e)
        return None

    def dal(self, pos, sinir=DAL_SINIR):
        """Bir seçimden sonra sür: ('geri' aynı karara döndü | 'ileri' başka karar | 'takıldı' | 'süre'), ilk mesaj."""
        e = self.e; ilk = None; f0 = e.frame; self.ilerleme_kare = e.frame; m0 = mesaj(e)
        while e.frame - f0 < sinir:
            son = self.kare(); m = mesaj(e)
            if ilk is None:
                if m != m0: ilk = m
                elif e.frame - f0 > TAKILMA: return 'takıldı', ilk
                continue
            k = self.karar(son)
            if k and k[1] == pos: return 'geri', ilk
            if k: return 'ileri', ilk
            if e.frame - self.ilerleme_kare > TAKILMA:
                self.log('  dal takıldı: mesaj %d, son kod %s, yer %s' % (m, son if son is None else hex(son),
                                                                       self.B.nerede(e.read32(ST + 0xc))))
                return 'takıldı', ilk
        return 'süre', ilk

    def sec(self, i):
        e = self.e; e.run(SECIM_HAZIR); self.D.kare()
        for _ in range(i): e.press('down', frames=3, after=8)
        e.press('a', frames=3, after=2); self.D.kare()

    def secim(self, pos, hedef):
        self.secim_sayac[pos] += 1
        yer = self.B.nerede(pos)
        if self.secim_sayac[pos] > 2: return self.atla('aynı seçim %s üçüncü kez' % (yer,))
        if pos in self.cozulen:
            self.sec(self.cozulen[pos]); r, ilk = self.dal(pos); return r
        S = self.e.save_state(); sonuc = []
        for i in range(len(hedef)):
            self.yukle(S); self.yol = 'secim'
            self.sec(i); r, ilk = self.dal(pos)
            sonuc.append((i, r, ilk, self.e.save_state() if r != 'geri' else None))
            self.log('seçim %s -> hedef %s: %d. seçenek, %s, ilk mesaj %s' % (yer, hedef, i, r, ilk))
        self.yol = 'oyun'
        q = mesaj(self.e) if False else yer[0]
        dogru = [i for i, t in enumerate(hedef) if not self.soruya_doner(t, q)]      # betikten: zinciri soruya dönmeyen
        ileri = [x for x in sonuc if x[0] in dogru and x[3] is not None][:1]
        self.secimler.append({'yer': '%d.%d' % yer, 'hedef': hedef, 'sonuc': [x[1] for x in sonuc], 'betikten_dogru': dogru,
                              'secilen': ileri[0][0] if ileri else None})
        if not ileri:
            self.yukle(S); return self.atla('seçim %s: ilerleyen seçenek yok' % (yer,))
        i, r, ilk, st = ileri[0]
        self.yukle(st); self.cozulen[pos] = i
        return r

    def ifade(self, pos, m, yeni=True):
        """Çapraz sorgu ifadesi: L dalı (bir kez), sonra A. Bir ifade üçüncü kez gelirse atla."""
        e = self.e
        if m not in self.ifade_l:
            self.ifade_l.add(m); S = e.save_state(); self.yol = 'sorgu'
            e.run(L_BEKLE); e.press('l', frames=3, after=2); self.D.kare()
            r, ilk = self.dal(pos)
            self.log('ifade %d: L (Hold it!) dalı %s, ilk mesaj %s' % (m, r, ilk))
            self.sorgular.append({'ifade': m, 'l': r, 'ilk': ilk})
            self.yukle(S); self.yol = 'oyun'
        if yeni: self.ifade_gecis[m] += 1
        if yeni and self.ifade_gecis[m] == 2 and m in self.sunma and self.blok_son(m) not in self.sorgu_cozulen:
            if self.kanit_dene(pos, m, ac_r=True): return
        if self.ifade_gecis[m] > 3: return self.atla('çapraz sorgu döngüsü (ifade %d dördüncü kez)' % m)
        e.run(10); e.press('a', frames=3, after=2); self._kodlar_ek(self.D.kare())

    def blok_son(self, m):
        """İfadenin sorgu bloğunun son mesajı: bloktaki ifadelerin Hold it! hedeflerinin en büyüğü."""
        i = self.ifadeler.index(m); j = i
        while i > 0 and self.ifadeler[i - 1] == self.ifadeler[i] - 1: i -= 1
        while j + 1 < len(self.ifadeler) and self.ifadeler[j + 1] == self.ifadeler[j] + 1: j += 1
        return max(self.basis_hedef[q] for q in self.ifadeler[i:j + 1])

    def sun(self, k, ac_r):
        e = self.e
        if ac_r: e.run(L_BEKLE); e.press('r', frames=4, after=2)
        e.run(60); e.tap(55 + 48 * (k % 4), 83 + 48 * (k // 4), frames=4, after=2); e.run(120); e.tap(128, 13, frames=4, after=2)
        self.D.kare()

    def sunma_oku(self):
        """Kanıt sunma dalları oyunun kendi tablosundan: ARM9 0x20b42a8[bölüm], kayıt (ifade+128, kanıt no, hedef+128, bayrak).
        Okuyan işlev 0x203054c (R0 ifade mesajı+128, R1 sunulan kanıt; dönüş hedef ya da 0). Bölüm sırası 0x20ceb08+0x69."""
        e = self.e; i = e.read8(SUNMA_BOLUM); p = e.read32(SUNMA_TABLO + 4 * i); T = {}
        while True:
            q, k, h, b = struct.unpack('<HHHH', e.read(p, 8))
            if q == 0xffff: break
            T[q - 128] = (k, h - 128); p += 8
        self.sunma = T
        self.log('sunma tablosu (bölüm %d): %s' % (i, ', '.join('ifade %d + kanıt %d -> %d' % (q, k, h) for q, (k, h) in sorted(T.items()))))

    def _sunma_kanca(self, addr):
        if addr == SUNMA_ISLEV and self.zorla is not None:
            r = self.e.regs(); self.sunulan.append((r[0] - 128, r[1], self.zorla)); self.e.set_reg(1, self.zorla)

    def kanit_dene(self, pos, m, ac_r):
        """Tablodaki doğru kanıtı TEK sunuşla verir (deneme yok): Mahkeme Kaydı'nın ilk yuvası seçilir, oyun tabloya
        bakarken (0x203054c) R1 tablodaki kanıt no yapılır. Tabloda yoksa False."""
        if m not in self.sunma: return False
        e = self.e; k, h = self.sunma[m]; self.zorla = k; self.yol = 'kanit'
        self.sun(0, ac_r)
        f0 = e.frame; basari = False
        while e.frame - f0 < DAL_SINIR:
            self.kare()
            if mesaj(e) == h: basari = True; break
            if e.frame - self.ilerleme_kare > TAKILMA: break
        self.zorla = None; self.yol = 'oyun'; self.ilerleme_kare = e.frame
        self.log('kanıt sunma (betikteki tablo): %s %d + kanıt %d -> hedef %d: %s; oyunun gördüğü %s' % (
            'ifade' if ac_r else '21 penceresi', m, k, h, 'tuttu' if basari else 'TUTMADI', self.sunulan[-1:]))
        self.kanitlar.append({'yer': m, 'kanit': k, 'hedef': h, 'sorgu': ac_r, 'tuttu': basari})
        if basari and ac_r: self.sorgu_cozulen.add(self.blok_son(m))
        return basari

    def atla(self, neden):
        """Okuma yerini bir 0d'ye çevirip durum+0x4c ile görülmemiş sıradaki mesaja geçer."""
        e = self.e; m = mesaj(e); G = self.gorulmemis()
        if not G: self.log('atlama gerekmedi (%s): görülmeyen kutu yok' % neden); return 'bitti'
        ileri = [x for x in G if x > m]
        h = ileri[0] if ileri else G[0]
        if self.atlamalar and self.atlamalar[-1]['hedef'] == h and self.atlamalar[-1]['kutu'] == len(self.D.kutular):
            self.log('atlama tutmadı (%s; hedef %d yine, yeni kutu yok): duruyorum' % (neden, h)); return 'bitti'
        e.write16(ST + 0x4c, h + 128); e.write32(ST + 0xc, self.sifir[0]); e.write16(ST + 0x1c, 0)
        if self.atlamalar and len(self.D.kutular) - self.atlamalar[-1]['kutu'] <= 1: self.verimsiz += 1
        else: self.verimsiz = 0
        if self.verimsiz >= 3:
            self.log('art arda 3 atlama 1 kutudan az verdi (%s): oyun yolu bitti, tamamlamaya geçiyorum' % neden); return 'bitti'
        self.atlamalar.append({'mesaj': m, 'hedef': h, 'neden': neden, 'kare': e.frame, 'kutu': len(self.D.kutular)})
        self.log('atlama: %s; mesaj %d -> %d' % (neden, m, h))
        self.ilerleme_kare = e.frame; self.yol = 'atlama'
        return 'atla'

    def sonraki(self, m):
        """Betikte mesaj bitince nereye gidilir: 0a ya da 2c hedefi, yoksa m+1 (0d). Seçim/sorgu mesajında None."""
        a = self.B.bas[m]; e = self.B.bas[m + 1] if m + 1 < len(self.B.bas) else len(self.B.b)
        K = [(v, x) for p, v, x in self.B.T if a <= p < e]
        for v, x in K:
            if v in (0x08, 0x09, 0x15, 0x21): return None
        for v, x in K:
            if v in (0x0a, 0x2c): return x[0] - 128
        return m + 1

    def soruya_doner(self, t, q, adim=8):
        for _ in range(adim):
            if t == q: return True
            t = self.sonraki(t) if t is not None and 0 <= t < len(self.B.bas) else None
            if t is None: return False
        return False

    def sorgu_kipi(self):
        """Şimdiki mesaj bir çapraz sorgu bloğunda mı (ifadeler, Hold it! dalları, döngü mesajı)."""
        m = mesaj(self.e)
        return any(q - 1 <= m <= self.blok_son(q) for q in self.ifadeler)

    def tamamla(self, sinir=3000):
        """Görülmemiş her mesaja, normal kipte alınmış anlık kayıttan bellekle doğrudan geçer (0d yolu), mesaj bitene kadar sürer."""
        e = self.e
        if self.normal_st is None: self.log('tamamlama: normal kip anlık kaydı yok'); return
        for h in self.gorulmemis():
            if h not in self.gorulmemis(): continue
            self.yukle(self.normal_st); self.yol = 'atlama'
            e.write16(ST + 0x4c, h + 128); e.write32(ST + 0xc, self.sifir[0]); e.write16(ST + 0x1c, 0)
            f0 = e.frame; once = len([1 for K in self.D.kutular.values() if 'satirlar' in K]); girdi = False
            while e.frame - f0 < sinir:
                son = self.kare(); m = mesaj(e)
                if m == h: girdi = True
                elif girdi: break                                  # mesaj bitti
                k = self.karar(son)
                if k and girdi and self.e.frame - self.ilerleme_kare > 60: break
                if e.frame - self.ilerleme_kare > TAKILMA: break
            yeni = len([1 for K in self.D.kutular.values() if 'satirlar' in K]) - once
            kalan = [k for (m, k) in self.B.metinli if m == h and 'satirlar' not in self.D.kutular.get((m, k), {})]
            self.atlamalar.append({'tamamlama': True, 'hedef': h, 'yeni_kutu': yeni, 'kalan_kutu': kalan, 'kare': e.frame - f0})
            self.log('tamamlama: mesaj %d, %d yeni kutu, kalan %s, %d kare' % (h, yeni, kalan, e.frame - f0))
        self.yol = 'oyun'

    def calis(self, en_cok):
        t0 = time.time(); f0 = self.e.frame
        while self.e.frame - f0 < en_cok:
            if not self.B.ayni_mi(self.e):
                self.log('betik 1 bellekten çıktı (dava bitti ya da sonraki betik yüklendi)'); return 'betik'
            son = self.kare()
            k = self.karar(son)
            if k and k[0] == 'secim': self.secim(k[1], k[2])
            elif k and k[0] == 'ifade':
                if k[1] != self.son_ifade[0] or self.e.frame - self.son_ifade[1] > 120:
                    self.ifade(k[1], k[2], yeni=k[1] != self.son_ifade[0]); self.son_ifade = (k[1], self.e.frame)
            elif k and k[0] == 'kanit':
                self.kanit_pencere[k[1]] += 1
                if self.kanit_pencere[k[1]] == 1:
                    if not self.kanit_dene(k[1], k[2], ac_r=False): self.atla('21 penceresi: tabloda yok ya da tutmadı')
                elif self.kanit_pencere[k[1]] > 2000: self.atla('21 penceresinde kaldı')
            elif self.son_ifade[0] and self.e.read32(ST + 0xc) != self.son_ifade[0] and son not in (KOD_IFADE, None):
                self.son_ifade = (None, 0)
            if self.e.frame - self.ilerleme_kare > 3 * TAKILMA and k:
                if self.atla('kararda bekledi: %s' % (k[:1],)) == 'bitti': return 'bitti'
            elif self.e.frame - self.ilerleme_kare > TAKILMA and not k:
                if self.atla('takıldı: son kod %s, yer %s' % (son if son is None else hex(son),
                                                             self.B.nerede(self.e.read32(ST + 0xc)))) == 'bitti': return 'bitti'
            if self.e.frame % 600 == 0 and not self.gorulmemis():
                self.log('bütün metinli kutular görüldü'); return 'bitti'
            if self.e.frame % 3000 == 0:
                self.log('mesaj %d, %d kutu, %.0f kare/sn' % (mesaj(self.e), len(self.D.kutular),
                                                               (self.e.frame - f0) / (time.time() - t0)))
        return 'süre'


def main(A):
    global ROM, CIKTI
    if '--rom' not in A or '--araclar' not in A:
        raise SystemExit(__doc__)
    ROM = A[A.index('--rom') + 1]
    betik.yukle(A[A.index('--araclar') + 1])
    if '--cikti' in A: CIKTI = A[A.index('--cikti') + 1]
    os.makedirs(CIKTI, exist_ok=True)
    en_cok = int(A[A.index('--kare') + 1]) if '--kare' in A else 200000
    g = open(os.path.join(CIKTI, 'aa_dava1_gunluk.txt'), 'w')
    S = Surucu(g); t0 = time.time()
    S.yalniz_png = '--yalniz-png' in A
    if '--png' in A: S.png = {tuple(map(int, y.split('.'))) for y in A[A.index('--png') + 1].split(',')[:3]}
    S.acilis()
    sonuc = S.calis(en_cok)
    gk0 = len({mk for mk, K in S.D.kutular.items() if 'satirlar' in K} & S.B.metinli)
    S.log('oyun yoluyla görülen: %d / %d metinli kutu' % (gk0, len(S.B.metinli)))
    S.tamamla()
    sure = time.time() - t0
    gk = {mk for mk, K in S.D.kutular.items() if 'satirlar' in K}
    S.log('bitti: %s, %d kare, %.1f sn, %d / %d metinli kutu, A %d' % (sonuc, S.e.frame, sure, len(gk & S.B.metinli), len(S.B.metinli), S.a_bas))
    S.log('kare başına son kod: %s' % sorted(((hex(k) if k is not None else '-'), v) for k, v in S.kod_kare.items()))
    S.log('görülmeyen mesajlar: %s' % S.gorulmemis())
    out = {'rom': os.path.basename(ROM), 'oyun_yolu_kutu': gk0, 'kare': S.e.frame, 'sure_sn': round(sure, 1), 'sonuc': sonuc, 'a': S.a_bas,
           'metin_bayt': S.D.bayt, 'secimler': S.secimler, 'sorgular': S.sorgular, 'atlamalar': S.atlamalar, 'kanitlar': S.kanitlar,
           'kutular': [{k: v for k, v in S.D.kutular[mk].items() if not k.startswith('_')} for mk in S.D.sira]}
    json.dump(out, open(os.path.join(CIKTI, 'aa_dava1.json'), 'w'), ensure_ascii=False, indent=1)
    open(os.path.join(CIKTI, 'son.state'), 'wb').write(S.e.save_state())
    S.e.close()


if __name__ == '__main__':
    main(sys.argv[1:])
