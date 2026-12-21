# nds-headless

A headless Nintendo DS emulator you drive from Python. It is the melonDS 1.1 core built as a shared
library with no window, no audio and no frontend, plus a small C API and a `ctypes` wrapper.
It was built for translation QA: run a game from code, hook the function that draws text, and record
every text box the game shows, with real pixel widths, without taking screenshots.

[Türkçe](README.tr.md)

## Two layers

| Layer | Files | Game specific? |
|---|---|---|
| Core: headless emulator and Python API | `kaynak/`, `Makefile`, `al.sh`, `ndsemu.py`, `olc_hiz.py`, `baslik.py` | No. Runs any DS ROM melonDS runs. |
| Text listener and driver | `aa/` | Yes. Addresses, script format and menu logic of one game (Ace Attorney). |

To use it on another game you keep the core and write a new listener: find that game's text drawing
function and text state in memory, hook it, and read the branches from its script. `aa/` is a worked example.

## What you get (core)

- Load a ROM (and optionally a `.sav`), advance frames, press buttons, touch the bottom screen.
- Read and write ARM9 memory.
- Save states in memory (bytes in, bytes out).
- Both screens as numpy arrays, `(192, 256, 3)` `uint8`.
- ARM9 instruction hooks: when the CPU reaches an address, record the registers and copy bytes from
  memory (relative to a register, or absolute). Optionally call a Python function that can change registers.
- 3D rendering can be switched off for speed.

## Install

Tested on Linux x86_64 (Ubuntu 24.04). You need `git`, `make`, a C++17 compiler (clang or g++),
Python 3 and numpy. cmake is not needed.

```sh
git clone https://github.com/tetsu859/nds-headless
cd nds-headless
./al.sh            # clones melonDS 1.1 (pinned commit) and applies the hook patch
make -j2           # builds build/libmelonds_emu.so (about 6 minutes on 2 cores)
pip install numpy  # Pillow too, only for aa/dava1.py --png
```

## Example

```python
from ndsemu import Emu

e = Emu('game.nds', render3d=False)    # one Emu per process
e.run(300)                             # 300 frames
e.press('a', frames=6)                 # hold A for 6 frames, then release
e.tap(128, 96)                         # touch the bottom screen
print(e.read(0x2000000, 16).hex())     # ARM9 main RAM
top, bottom = e.screens()              # numpy arrays (192, 256, 3)
st = e.save_state(); e.run(60); e.load_state(st)
e.hook(0x2024614, cap=(4, 0x14, 2))    # at this address, copy 2 bytes from R4+0x14
e.run(60)
for h in e.hits(): print(hex(h.addr), h.frame, h.regs[0], h.cap)
```

Full API: the docstrings in `ndsemu.py`. Speed test: `python3 olc_hiz.py game.nds`.
Smoke test on any ROM (presses START, A and touches the screen, saves both screens as PNG, prints fps):
`python3 baslik.py game.nds out.png 3000 --3d`.

## Tested games

The core with `baslik.py`, 3000 frames, 3D on, from a fresh clone. Every one opened, got past the title screen
with button presses alone and drew both screens. Speeds were measured on a 4 core VPS under heavy load
(load average about 6), so treat them as a floor, not a benchmark.

| Game | ROM size | Result | Speed |
|---|---|---|---|
| Phoenix Wright: Ace Attorney (Turkish fan build) | 64 MB | case 1 fully driven by `aa/`, see below | 87 to 131 fps |
| Pokémon Black (USA/Europe, DSi enhanced, run as DS) | 256 MB | intro with the professor | 32 fps |
| Chrono Trigger (USA) | 128 MB | in game, world map | 23 fps |
| Love Plus+ (Japan) | 512 MB | main menu | 21 fps |

Only Ace Attorney has a text listener. The others prove that the core is not tied to one game.

## Ace Attorney example (`aa/`)

`aa/` is the tool this was built for: it plays through case 1 of Phoenix Wright: Ace Attorney (DS) from code
and records every text box. The addresses were found on a Turkish fan translation build whose ARM9 code is
unchanged from the release it patches; other builds may differ.

- `aa/dinleyici.py` hooks the glyph drawing function and the control code dispatcher, and records per box:
  script message and box number, each line's text, start x, pixel width, colour, and any glyph past the
  32 column limit (the game silently skips those).
- `aa/dava1.py` drives the case. Choices and evidence are never tried at random: the right answer is read from
  the script (the option whose branch does not return to the question) and from the game's own evidence table in
  ARM9. Wrong branches are visited once from a save state, and messages the normal path never reaches are opened by
  pointing the script reader at them in memory. Coverage is measured against the script's own message list.
- It needs the script decoder of the translation project (`mes.py`, `rom.py`, `metin.py`), which is not part of
  this repository: pass its folder with `--araclar`.

```sh
python3 -I aa/dava1.py --rom game.nds --araclar path/to/tools --cikti out/
```

Measured on our Turkish build (4 core VPS, other jobs running):

| | |
|---|---|
| Text boxes seen | 801 of 801 in the case 1 script (114 of 114 messages) |
| Time | 29,861 frames, 345 s |
| Lines matching our offline width checker | 1,500 of 1,500 (same text, same pixel width) |
| Speed, court scene | 87 to 102 fps with 3D, 99 to 131 fps without (1.5x to 2.2x real time) |
| Speed, title screen | 146 to 189 fps |
| Hook cost | within measurement noise |

## Limits

- Interpreter only (no JIT), so hooks see every instruction. ARM7 has no hooks.
- One emulator per process (melonDS keeps some global state).
- No audio output, no Wi-Fi, no DSi camera or microphone.
- Only tested on Linux. The text listener exists for one game only.
- The last painted pixel of a glyph is not measured: the drawing routine remaps bitmap bytes through a table,
  so widths come from the game's advance table.
- No ROMs are provided. Use your own legally made dumps.

## License

GPLv3 or later, see `LICENSE`. Third party parts and their licenses: `NOTICE.md`.
