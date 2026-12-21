# nds-headless

Python'dan sürülen, ekransız bir Nintendo DS emülatörü. melonDS 1.1 çekirdeği pencere, ses ve ön yüz olmadan
paylaşımlı kütüphane olarak derlenir; üstünde küçük bir C API ve `ctypes` sarmalayıcı var.
Çeviri denetimi için yazıldı: oyunu koddan oynat, yazı çizen işleve kanca koy, oyunun gösterdiği her metin
kutusunu gerçek piksel genişliğiyle, ekran görüntüsü almadan kaydet.

[English](README.md)

## Neler var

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
pip install numpy  # Pillow yalnız aa/dava1.py --png için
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

## Sınırlar

- Yalnız yorumlayıcı (JIT yok); kancalar böylece her komutu görür. ARM7'de kanca yok.
- Süreç başına bir emülatör (melonDS'in bazı durumu genel).
- Ses çıkışı, Wi-Fi, DSi kamera ve mikrofon yok.
- Yalnız Linux'ta ve tek oyunla denendi.
- Harfin boyandığı son piksel ölçülmüyor: çizici bitmap baytlarını bir tablodan geçiriyor; genişlik oyunun
  ilerleme tablosundan gelir.
- ROM verilmez. Kendi yasal dökümünüzü kullanın.

## Lisans

GPLv3 ya da sonrası, bkz. `LICENSE`. Üçüncü taraf parçalar ve lisansları: `NOTICE.md`.
