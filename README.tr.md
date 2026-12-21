# nds-headless

Python'dan sürülen, ekransız bir Nintendo DS emülatörü. melonDS 1.1 çekirdeği pencere, ses ve ön yüz olmadan
paylaşımlı kütüphane olarak derlenir; üstünde küçük bir C API ve `ctypes` sarmalayıcı var.
Çeviri denetimi için yazıldı: oyunu koddan oynat, yazı çizen işleve kanca koy, oyunun gösterdiği her metin
kutusunu gerçek piksel genişliğiyle, ekran görüntüsü almadan kaydet.

[English](README.md)

## İki katman

| Katman | Dosyalar | Oyuna özel mi? |
|---|---|---|
| Çekirdek: ekransız emülatör ve Python API | `kaynak/`, `Makefile`, `al.sh`, `ndsemu.py`, `olc_hiz.py`, `baslik.py` | Hayır. melonDS'in çalıştırdığı her DS ROM'unu çalıştırır. |
| Oyunun yazı tipiyle ekran okuma | `fontocr.py` | Hayır. Yazıyı NFTR yazı tipiyle çizen her oyun. |
| Yazı dinleyicisi ve sürücü | `aa/` | Evet. Tek oyunun (Ace Attorney) adresleri, betik biçimi ve menü mantığı. |

Başka bir oyunda çekirdek aynen kalır, yeni bir dinleyici yazılır: oyunun yazı çizen işlevini ve bellekteki
yazı durumunu bul, kanca koy, dalları betiğinden oku. `aa/` çalışan bir örnek.

## Neler var (çekirdek)

- ROM yükleme (isteğe bağlı `.sav`), kare ilerletme, tuşlar, alt ekrana dokunma.
- ARM9 belleğini okuma ve yazma.
- Bellekte anlık kayıt (bayt olarak al, geri yükle).
- İki ekran numpy dizisi olarak, `(192, 256, 3)` `uint8`.
- ARM9 komut kancası: işlemci bir adrese gelince yazmaçları kaydeder, bellekten bayt kopyalar (bir yazmaca göre
  ya da mutlak adresten). İstenirse yazmaçları değiştirebilen bir Python işlevi çağırır.
- Hız için 3D çizim kapatılabilir.

## Kurulum

Linux x86_64'te (Ubuntu 24.04) denendi. Gerekenler: `git`, `make`, C++17 derleyici (clang ya da g++),
Python 3 ve numpy. cmake gerekmez.

```sh
git clone https://github.com/tetsu859/nds-headless
cd nds-headless
./al.sh            # melonDS 1.1'i (sabit commit) indirir, kanca yamasını uygular
make -j2           # build/libmelonds_emu.so (2 çekirdekte ~6 dakika)
pip install numpy scipy  # PNG çıktısı için Pillow da
```

## Örnek

```python
from ndsemu import Emu

e = Emu('oyun.nds', render3d=False)    # süreç başına bir Emu
e.run(300)                             # 300 kare
e.press('a', frames=6)                 # A'yı 6 kare basılı tut, bırak
e.tap(128, 96)                         # alt ekrana dokun
print(e.read(0x2000000, 16).hex())     # ARM9 ana bellek
ust, alt = e.screens()                 # numpy (192, 256, 3)
st = e.save_state(); e.run(60); e.load_state(st)
e.hook(0x2024614, cap=(4, 0x14, 2))    # bu adreste R4+0x14'ten 2 bayt kopyala
e.run(60)
for h in e.hits(): print(hex(h.addr), h.frame, h.regs[0], h.cap)
```

API'nin tamamı `ndsemu.py`'deki açıklamalarda. Hız ölçüsü: `python3 olc_hiz.py oyun.nds`.
Herhangi bir ROM'la hızlı deneme (START, A ve dokunma; iki ekranı PNG'ye yazar, kare/sn verir):
`python3 baslik.py oyun.nds cikti.png 3000 --3d`.

## Denenen oyunlar

Çekirdek, `baslik.py` ile, 3000 kare, 3D açık, temiz kopyadan. Hepsi açıldı, yalnız tuşla başlık ekranını
geçti ve iki ekranı çizdi. Hızlar 4 çekirdekli sunucuda ağır yük altında ölçüldü (yük ortalaması ~6);
alt sınır olarak okuyun, kıyas ölçüsü olarak değil.

| Oyun | ROM boyu | Sonuç | Hız |
|---|---|---|---|
| Phoenix Wright: Ace Attorney (Türkçe hayran derlemesi) | 64 MB | 1. dava baştan sona `aa/` ile, aşağıda | 87-131 kare/sn |
| Pokémon Black (ABD/Avrupa, DSi destekli, DS kipinde) | 256 MB | profesörün tanıtımı | 32 kare/sn |
| Chrono Trigger (ABD) | 128 MB | oyun içi, dünya haritası | 23 kare/sn |
| Love Plus+ (Japonya) | 512 MB | ana menü | 21 kare/sn |

Yazı dinleyicisi yalnız Ace Attorney için var. Ötekiler çekirdeğin tek oyuna bağlı olmadığını gösteriyor.

## Ace Attorney örneği (`aa/`)

`aa/` bu aracın yazılma nedeni: Phoenix Wright: Ace Attorney (DS) 1. davasını koddan oynatır, her metin
kutusunu kaydeder. Adresler, ARM9 kodu yamaladığı sürümle aynı kalan bir Türkçe hayran çevirisi derlemesinde
bulundu; başka sürümlerde farklı olabilir.

- `aa/dinleyici.py` harf çizen işleve ve kontrol kodu dağıtıcısına kanca koyar, her kutu için kaydeder: betikteki
  mesaj ve kutu numarası, her satırın yazısı, başlangıç x'i, piksel genişliği, rengi ve 32 sütun sınırını
  aşan harf (oyun bunları sessizce çizmez).
- `aa/dava1.py` davayı sürer. Seçim ve kanıtta deneme yanılma yok: doğru cevap betikten (dalı soruya geri
  dönmeyen seçenek) ve oyunun ARM9'daki kanıt tablosundan okunur. Yanlış dallar anlık kayıttan bir kez gezilir;
  oyun akışının hiç açmadığı mesajlar, betik okuyucusu bellekte o mesaja çevrilerek açılır. Kapsama betiğin
  kendi mesaj listesine göre ölçülür.
- Çeviri projesinin betik çözücüsü (`mes.py`, `rom.py`, `metin.py`) gerekir; bu depoda yok, klasörü `--araclar`
  ile verilir.

```sh
python3 -I aa/dava1.py --rom oyun.nds --araclar araclar/yolu --cikti cikti/
```

Türkçe derlemede ölçülen (4 çekirdekli sunucu, başka işler çalışırken):

| | |
|---|---|
| Görülen metin kutusu | 1. dava betiğindeki 801 kutunun 801'i (114 mesajın 114'ü) |
| Süre | 29.861 kare, 345 sn |
| Çevrimdışı genişlik denetleyicimizle aynı satır | 1.500'ün 1.500'ü (aynı yazı, aynı piksel genişliği) |
| Hız, mahkeme sahnesi | 3D açık 87-102, kapalı 99-131 kare/sn (gerçek zamanın 1,5-2,2 katı) |
| Hız, başlık ekranı | 146-189 kare/sn |
| Kanca maliyeti | ölçüm oynamasının içinde |

## Ekrandan yazı okuma (`fontocr.py`)

Yazıyı almanın ikinci, oyundan bağımsız yolu: ROM'u ver, ekranı oyunun kendi yazı tipleriyle okusun.
Adres ya da kanca gerekmez.

```python
from ndsemu import Emu
from fontocr import FontOCR, NoFontError

ocr = FontOCR.from_rom('oyun.nds')    # ROM'daki bütün NFTR yazı tipleri (düz, LZ10/LZ11, NARC, gömülü)
e = Emu('oyun.nds'); e.run(2000)
for satir in ocr.read_emu(e)['bottom']:
    print(satir['x'], satir['y'], satir['text'])      # satir['chars']: her glif x, y, w, h ile
```

Komut satırından, kaydedilmiş ekran görüntüsüyle: `python3 fontocr.py oyun.nds ekran.png` (Pillow gerekir).

Nasıl eşliyor: her glifin her mürekkep seviyesi, en büyük bağlı parçasının bitmap'iyle dizine girer. Ekranda her renk
bağlı parçalara ayrılıp dizinde aranır, sonra glifin tamamı denetlenir: her mürekkep seviyesi tek renk olmalı,
çapa rengi glifin çevresinde başka yerde görünmemeli. Hiçbir renk önceden beklenmez; fotoğraf üstünde beyaz yazı da
kağıt üstünde siyah yazı da aynı yolla okunur. Bitmap'i aynı gliflerde harf rakama tercih edilir. Döndürülmüş yazı
tipleri (Love Plus+ R90) çalışır; yazı ekranda aşağı doğru akar. Yalnız noktalama boyunda işaretlerden oluşan,
tek ve küçük glifli ya da çevresindeki aynı renkli mürekkebin %30'undan fazlasını açıklayamayan satırlar atılır
(rakamları yazı tipiyle aynı olan yazı resimleri). numpy ve scipy gerekir.

Koddan, START, A ve dokunmayla denendi; her oyunun kendi metin dosyalarıyla karşılaştırıldı:

| Oyun | Bulunan yazı tipi | Okunan satır | Oyunun metninde | Not |
|---|---|---|---|---|
| Pokémon Black (ABD/Avrupa) | 5 (2 bit, genişlik glif önünde) | 28 | 28 (24 tam satır, 4'ü yazılmakta) | profesörün bütün açılış konuşması, başlık menüsü |
| Love Plus+ (Japonya) | 2 (1 bit, R90 döndürülmüş) | 2 | 2 | dikey başlıklar; menü düğmeleri resim, okunmaz |
| Tomodachi Collection (Japonya) | 3 (LZ sıkıştırılmış NARC) | 3 | 3 | saat ayarı penceresi |
| Professor Layton and the Curious Village (ABD) | 3 (Shift-JIS) | ad alanı | doğru | menü resim: iki harfi yazı tipiyle aynı, tek başına okundu |
| Phoenix Wright: Ace Attorney, Chrono Trigger, Hotel Dusk, Trace Memory | yok | | | kendi yazı tipi biçimleri: "no NFTR font found" (çıkış kodu 2) |

Yukarıdaki doğruluk kesinliktir (okunan her satır oyunun gerçek bir satırı). Kanıt ekranlarında yazı tipiyle çizilip
kaçırılan yazı yok; yalnız bir pencerenin yarısını örttüğü yazı okunmadı. Bir ekranı okumak 0,6-1,3 sn; glif dizini
oyun başına 10-35 sn (4000 kadar glifli Japonca yazı tipleri).

Okunmayanlar: hazır resim olarak çizilmiş yazı, solan ya da arka planla karışan (saydam) yazı, aynı renkli komşusuna
değen glifler, ölçeklenmiş ya da 3D yazı.

## Sınırlar

- Yalnız yorumlayıcı (JIT yok); kancalar böylece her komutu görür. ARM7'de kanca yok.
- Süreç başına bir emülatör (melonDS'in bazı durumu genel).
- Ses çıkışı, Wi-Fi, DSi kamera ve mikrofon yok.
- Yalnız Linux'ta denendi. Yazı dinleyicisi yalnız bir oyun için var.
- Harfin boyandığı son piksel ölçülmüyor: çizici bitmap baytlarını bir tablodan geçiriyor; genişlik oyunun
  ilerleme tablosundan gelir.
- ROM verilmez. Kendi yasal dökümünüzü kullanın.

## Lisans

GPLv3 ya da sonrası, bkz. `LICENSE`. Üçüncü taraf parçalar ve lisansları: `NOTICE.md`.
