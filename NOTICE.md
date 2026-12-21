# Licensing

nds-headless is released under the GNU General Public License v3.0 or later (see `LICENSE`),
because it links against the melonDS core.

| Part | Version | License | Where |
|---|---|---|---|
| melonDS core | 1.1, git b86390e4428bf38ce4c1ce0e9ca446d6d25955e8, https://github.com/melonDS-emu/melonDS | GPLv3 or later | downloaded by `al.sh` into `melonds-src/` |
| teakra (DSi DSP) | bundled with melonDS 1.1 | MIT | `melonds-src/src/teakra/LICENSE` |
| blip-buf | bundled with melonDS 1.1 | LGPL 2.1 | `melonds-src/src/blip-buf/license.txt` |
| xxHash | bundled with melonDS 1.1 | BSD 2-clause | `melonds-src/src/xxhash/xxhash.h` |
| tiny-AES-c | bundled with melonDS 1.1 | Unlicense | `melonds-src/src/tiny-AES-c/unlicense.txt` |
| sha1 | bundled with melonDS 1.1 | public domain | `melonds-src/src/sha1/sha1.c` |
| FatFs | bundled with melonDS 1.1 | FatFs license (BSD style) | `melonds-src/src/fatfs/` |
| This repository: `kaynak/`, `ndsemu.py`, `olc_hiz.py`, `baslik.py`, `fontocr.py`, `aa/`, `Makefile`, `al.sh` | | GPLv3 or later | here |

The melonDS source is not stored in this repository. `al.sh` clones the pinned 1.1 commit, checks the
commit id and applies the three line hook patch in `kaynak/arm_kanca.patch`. If you distribute the built
`build/libmelonds_emu.so`, distribute its source with it (melonDS 1.1 plus `kaynak/`).

No BIOS or firmware dumps are used: melonDS ships its own open FreeBIOS and generates a firmware image.
No game ROMs, save states or game text are included, and none will be provided.
