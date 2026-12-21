"""Genellik denemesi: herhangi bir DS ROM'unu ekransız açar, başlık ekranını tuşla geçmeye çalışır,
iki ekranı tek PNG'ye yazar ve hızı ölçer. Oyuna özel hiçbir şey kullanmaz.

    python3 -I baslik.py oyun.nds cikti.png [kare=3000] [--3d]

Her 120 karede bir sırayla START ve A'ya basar, arada alt ekranın ortasına dokunur.
"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ndsemu import Emu


def main(A):
    if len(A) < 2: raise SystemExit(__doc__)
    rom, png = A[0], A[1]
    kare = int(A[2]) if len(A) > 2 and A[2].isdigit() else 3000
    t0 = time.time(); e = Emu(rom, render3d='--3d' in A); t_ac = time.time() - t0
    t0 = time.time(); bas = 0
    while e.frame < kare:
        e.run(120)
        tus = ('start', 'a', None)[bas % 3]; bas += 1
        if tus: e.press(tus, frames=4)
        else: e.tap(128, 96, frames=4)
    sure = time.time() - t0
    from PIL import Image
    ust, alt = e.screens()
    im = Image.new('RGB', (256, 384)); im.paste(Image.fromarray(ust), (0, 0)); im.paste(Image.fromarray(alt), (0, 192))
    im.resize((512, 768), Image.NEAREST).save(png)
    dolu = int((ust.reshape(-1, 3).std(axis=0).sum() + alt.reshape(-1, 3).std(axis=0).sum()) > 1)
    print('%s: açılış %.1f sn, %d kare %.1f sn = %.0f kare/sn (3D %s), ekran %s -> %s' % (
        os.path.basename(rom), t_ac, e.frame, sure, e.frame / sure, 'açık' if '--3d' in A else 'kapalı',
        'dolu' if dolu else 'BOŞ', png))
    e.close()


if __name__ == '__main__':
    main(sys.argv[1:])
