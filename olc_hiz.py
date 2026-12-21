"""Hız ölçüsü: ekransız saniyede kaç kare (gerçek zaman 60)..

    ../venv/bin/python -I olc_hiz.py <rom.nds> [anlık_kayıt] [kare]

Anlık kayıt verilirse oradan (oyun sahnesi), verilmezse açılıştan 300 kare sonra ölçülür.
Dört durum: 3D açık/kapalı x kanca yok/AA yazı kancaları (üç adres).
"""
import sys, time
sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from ndsemu import Emu

rom = sys.argv[1]; st = open(sys.argv[2], 'rb').read() if len(sys.argv) > 2 and sys.argv[2] != '-' else None
N = int(sys.argv[3]) if len(sys.argv) > 3 else 1200
e = Emu(rom, render3d=True)
if st: e.load_state(st)
else: e.run(300)
S = e.save_state()
for d3 in (True, False):
    for kanca in (False, True):
        e.load_state(S); e.set_3d(d3); e.unhook_all()
        if kanca:
            e.hook(0x20245b8, cap=(0, 0, 0x60)); e.hook(0x2024614, cap=(4, 0x14, 2), cap2=(16, 0x20cdfe0, 128)); e.hook(0x2024af4, cap=(10, 0, 0x60))
        t = time.time(); e.run(N); dt = time.time() - t; e.hits()
        print('3D %-5s kanca %-5s %5d kare %.2f sn = %4.0f kare/sn (gerçek zamanın %.1f katı)' % (
            'açık' if d3 else 'kapalı', 'var' if kanca else 'yok', N, dt, N / dt, N / dt / 60))
e.close()
