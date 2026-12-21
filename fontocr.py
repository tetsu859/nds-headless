"""Read text from the DS screen using the game's own NFTR fonts.

No game specific addresses: give it the ROM, it finds every NFTR font inside (plain, LZ10/LZ11
compressed, inside NARC archives or embedded in other files) and matches glyph bitmaps against
the screen pixel by pixel.

    from fontocr import FontOCR
    ocr = FontOCR.from_rom('game.nds')          # NoFontError if the ROM has no NFTR font
    top, bottom = emu.screens()
    for line in ocr.read(top): print(line['text'], line['x'], line['y'])
    ocr.read_emu(emu)                           # {'top': [...], 'bottom': [...]}

Matching is palette independent: a glyph pixel of ink level v (1..2**bpp-1) must have one screen
colour, the same for every pixel of that level, and that colour must not appear where the glyph has
a different level, inside the glyph's ink box widened by one pixel. Colours are never compared with
any expected value, so the same code works for white text on a picture and black text on paper.

Rotated fonts (NFTR rotation flag, e.g. Love Plus+ R90) are matched on the rotated screen.

The NFTR parsing follows two NFTR readers written for our translation work (Love Plus+ and
Pokemon Black tools); the format notes come from the public NFTR documentation.
"""
import struct
import numpy as np
from scipy import ndimage

EIGHT = np.ones((3, 3), bool)                  # 8-connected components

__all__ = ['FontOCR', 'Font', 'find_fonts', 'rom_files']


# ---------------------------------------------------------------- ROM, compression, archives
def rom_files(rom):
    """NDS ROM bytes -> list of (file id, name, bytes). Names from the FNT; overlays get 'overlay'."""
    fnt_off, fnt_len, fat_off, fat_len = struct.unpack_from('<IIII', rom, 0x40)
    names = {}

    def walk(dir_id, prefix):
        ent, first, _ = struct.unpack_from('<IHH', rom, fnt_off + (dir_id & 0xfff) * 8)
        p, fid = fnt_off + ent, first
        while True:
            t = rom[p]; p += 1
            if t == 0: break
            n = t & 0x7f; name = rom[p:p + n].decode('latin-1'); p += n
            if t & 0x80:
                sub, = struct.unpack_from('<H', rom, p); p += 2
                walk(sub, prefix + name + '/')
            else:
                names[fid] = prefix + name; fid += 1
    try: walk(0xf000, '')
    except (struct.error, IndexError): pass
    out = []
    for i in range(fat_len // 8):
        a, b = struct.unpack_from('<II', rom, fat_off + 8 * i)
        if b > a and b <= len(rom):
            out.append((i, names.get(i, 'file%04d' % i), rom[a:b]))
    return out


def lz_decompress(d):
    """LZ10 / LZ11 (BIOS style) -> bytes, or None if it does not look like one."""
    if len(d) < 4 or d[0] not in (0x10, 0x11): return None
    size = int.from_bytes(d[1:4], 'little'); p = 4
    if size == 0:
        if len(d) < 8: return None
        size = int.from_bytes(d[4:8], 'little'); p = 8
    if size < 16 or size > 64 * len(d) or size > 32 << 20: return None
    out = bytearray(); ext = d[0] == 0x11
    try:
        while len(out) < size:
            flags = d[p]; p += 1
            for bit in range(8):
                if len(out) >= size: break
                if not flags & (0x80 >> bit):
                    out.append(d[p]); p += 1; continue
                if not ext:
                    b1, b2 = d[p], d[p + 1]; p += 2
                    n = (b1 >> 4) + 3; disp = ((b1 & 15) << 8 | b2) + 1
                else:
                    b1 = d[p]; hi = b1 >> 4
                    if hi == 0:
                        b2, b3 = d[p + 1], d[p + 2]; p += 3
                        n = ((b1 & 15) << 4 | b2 >> 4) + 0x11; disp = ((b2 & 15) << 8 | b3) + 1
                    elif hi == 1:
                        b2, b3, b4 = d[p + 1], d[p + 2], d[p + 3]; p += 4
                        n = ((b1 & 15) << 12 | b2 << 4 | b3 >> 4) + 0x111; disp = ((b3 & 15) << 8 | b4) + 1
                    else:
                        b2 = d[p + 1]; p += 2
                        n = hi + 1; disp = ((b1 & 15) << 8 | b2) + 1
                if disp > len(out): return None
                for _ in range(n): out.append(out[-disp])
    except IndexError:
        return None
    return bytes(out[:size])


def narc_files(d):
    """NARC bytes -> list of member bytes, or None."""
    if d[:4] != b'NARC': return None
    try:
        p = struct.unpack_from('<H', d, 12)[0]
        if d[p:p + 4] != b'BTAF': return None
        n = struct.unpack_from('<I', d, p + 8)[0]; tab = p + 12
        p += struct.unpack_from('<I', d, p + 4)[0]
        if d[p:p + 4] != b'BTNF': return None
        p += struct.unpack_from('<I', d, p + 4)[0]
        if d[p:p + 4] != b'GMIF': return None
        base = p + 8
        return [d[base + a:base + b] for a, b in (struct.unpack_from('<II', d, tab + 8 * i) for i in range(n))]
    except struct.error:
        return None


# ---------------------------------------------------------------- NFTR
class Font:
    """One NFTR font: glyph bitmaps (numpy uint8 levels), widths, code map."""

    def __init__(self, v, name=''):
        v = bytes(v)
        if v[:4] != b'RTFN': raise ValueError('not NFTR')
        self.name = name
        hdr = struct.unpack_from('<H', v, 12)[0]
        if v[hdr:hdr + 4] != b'FNIF': raise ValueError('no FINF')
        self.line_height = v[hdr + 9]
        self.encoding = v[hdr + 15]                   # 0 UTF-8, 1 UTF-16, 2 SJIS, 3 CP1252
        cglp, cwdh, cmap = struct.unpack_from('<III', v, hdr + 16)
        c = cglp - 8
        if v[c:c + 4] != b'PLGC': raise ValueError('no CGLP')
        csize = struct.unpack_from('<I', v, c + 4)[0]
        self.cw, self.ch, cell = v[c + 8], v[c + 9], struct.unpack_from('<H', v, c + 10)[0]
        self.bpp, self.rotation = v[c + 14], v[c + 15]
        if self.bpp not in (1, 2, 4, 8) or not cell or not self.cw or not self.ch: raise ValueError('bad CGLP')
        n = min((csize - 16) // cell, (len(v) - c - 16) // cell)
        if n <= 0: raise ValueError('no glyphs')
        raw = np.frombuffer(v, np.uint8, n * cell, c + 16).reshape(n, cell)
        # some games keep (left, width, advance) in front of each bitmap instead of CWDH (Pokemon B/W)
        self.prefix = max(0, cell - (self.cw * self.ch * self.bpp + 7) // 8)
        bits = np.unpackbits(raw[:, self.prefix:], axis=1)[:, :self.cw * self.ch * self.bpp]
        bits = bits.reshape(n, self.ch * self.cw, self.bpp)
        weights = (1 << np.arange(self.bpp - 1, -1, -1)).astype(np.uint8)
        self.glyphs = (bits * weights).sum(axis=2).astype(np.uint8).reshape(n, self.ch, self.cw)
        self.widths = {}                              # glyph -> (left, glyph width, advance)
        o, guard = cwdh, 0
        while o and o + 8 <= len(v) and guard < 4096:
            first, last, nxt = struct.unpack_from('<HHI', v, o)
            for i in range(max(0, last - first + 1)):
                if o + 8 + 3 * i + 3 <= len(v):
                    self.widths[first + i] = struct.unpack_from('<bBB', v, o + 8 + 3 * i)
            o = nxt; guard += 1
        self.cmap = {}                                # code -> glyph
        o, guard = cmap, 0
        while o and o + 12 <= len(v) and guard < 4096:
            a, b, kind, nxt = struct.unpack_from('<HHHxxI', v, o)
            d = o + 12
            if kind == 0:
                g, = struct.unpack_from('<H', v, d)
                for k in range(a, b + 1): self.cmap[k] = g + k - a
            elif kind == 1:
                for k in range(a, b + 1):
                    g, = struct.unpack_from('<H', v, d + 2 * (k - a))
                    if g != 0xffff: self.cmap[k] = g
            else:
                cnt, = struct.unpack_from('<H', v, d)
                for i in range(min(cnt, (len(v) - d - 2) // 4)):
                    k, g = struct.unpack_from('<HH', v, d + 2 + 4 * i); self.cmap[k] = g
            o = nxt; guard += 1
        if self.prefix >= 3 and not self._table_sane():
            self.widths = {g: (int(np.int8(raw[g, 0])), int(raw[g, 1]), int(raw[g, 2])) for g in range(n)}
        self.chars = {}                               # glyph -> character (first code wins)
        for k in sorted(self.cmap):
            g = self.cmap[k]
            if g < n and g not in self.chars: self.chars[g] = self.decode(k)

    def _table_sane(self):
        gl = [g for k, g in self.cmap.items() if 0x21 <= k < 0x7f and g < len(self.glyphs)]
        good = [g for g in gl if g in self.widths and 0 < self.widths[g][2] <= self.cw + 4]
        return bool(gl) and len(good) >= 0.9 * len(gl) and len({self.widths[g][2] for g in good}) > 1

    def decode(self, k):
        try:
            if self.encoding == 2 and k > 0xff:
                return bytes([k >> 8, k & 0xff]).decode('shift_jis')
            if self.encoding == 3 and k < 0x100:
                return bytes([k]).decode('cp1252')
            return chr(k)
        except (UnicodeDecodeError, ValueError):
            return '\ufffd'

    def advance(self, g):
        return self.widths.get(g, (0, self.cw, self.cw))[2]

    def __repr__(self):
        return 'Font(%s, %dx%d, %dbpp, %d glyphs, rot %d)' % (self.name, self.cw, self.ch, self.bpp, len(self.glyphs), self.rotation)


def find_fonts(rom):
    """Every NFTR in the ROM: plain files, LZ10/LZ11, NARC members, and RTFN blocks inside other files."""
    fonts, seen = [], set()

    def scan(name, d, depth=0):
        if depth > 2 or len(d) < 16: return
        if d[:4] == b'NARC':
            for i, m in enumerate(narc_files(d) or []): scan('%s/%d' % (name, i), m, depth + 1)
            return
        # LZ: decompress only when the first literals look like a font or an archive (fast, no false work)
        if d[0] in (0x10, 0x11) and len(d) < 8 << 20 and (d[5:9] in (b'RTFN', b'NARC') or d[9:13] in (b'RTFN', b'NARC')):
            u = lz_decompress(d)
            if u and (b'RTFN' in u or u[:4] == b'NARC'):
                scan(name + '(lz)', u, depth + 1); return
        p = d.find(b'RTFN')
        while p >= 0:
            size = struct.unpack_from('<I', d, p + 8)[0] if p + 12 <= len(d) else 0
            if p == 0: size = len(d)              # whole-file font: trust the file, size fields can be wrong (Pokemon B/W)
            if 0x40 <= size <= len(d) - p:
                blob = bytes(d[p:p + size]); key = hash(blob)
                if key not in seen:
                    seen.add(key)
                    try: fonts.append(Font(blob, name if p == 0 else '%s@%#x' % (name, p)))
                    except (ValueError, struct.error, IndexError): pass
            p = d.find(b'RTFN', p + 4)

    for _, name, d in rom_files(rom):
        scan(name, d)
    return fonts


# ---------------------------------------------------------------- matching
class NoFontError(Exception):
    pass


MIN_ANCHOR = 3          # glyphs whose anchor mask has fewer ink pixels are found in a second pass, near found lines
MIN_LINE_INK = 12       # a line needs this much ink in non-trivial glyphs...
MIN_SINGLE_INK = 20     # ...and, if it has one glyph only, that glyph needs this much (sparkles look like 、 ^ ')
MAX_UNKNOWN = 0.3       # line dropped if same-colour ink around it that no glyph explains exceeds this share of its ink
                        # (pre-rendered pictures of text whose digits happen to equal font glyphs)


def _pack(mask):
    return mask.shape, np.packbits(mask, axis=None).tobytes()


class FontOCR:
    """Screen reader built from a list of Font objects."""

    def __init__(self, fonts):
        self.fonts = [f for f in fonts if f.chars]
        self.orients = {}            # (font index, k) -> template tables
        for fi, f in enumerate(self.fonts):
            for k in ((1,) if f.rotation else (0,)):
                self.orients[(fi, k)] = self._templates(f, k)

    @classmethod
    def from_rom(cls, rom):
        if isinstance(rom, str): rom = open(rom, 'rb').read()
        fonts = find_fonts(rom)
        if not fonts:
            raise NoFontError('no NFTR font found in this ROM: the game draws text with its own font format, '
                              'so screen reading needs a game specific listener')
        return cls(fonts)

    # -- templates
    def _templates(self, f, k):
        big, small, sizes = {}, [], set()
        best = {}                                      # bitmap -> glyph (lowest code wins for identical shapes)
        code_of = {}
        for code, g in f.cmap.items():
            if g < len(f.glyphs) and (g not in code_of or code < code_of[g]): code_of[g] = code
        def pref(g):                                   # identical bitmaps: letter > digit > other, then lowest code
            ch = f.chars.get(g) or ''
            return (0 if ch.isalpha() else 1 if ch.isdigit() else 2, code_of[g])
        for g in sorted(code_of, key=pref):
            ch = f.chars.get(g)
            if ch is None or not ch.isprintable() or ch.isspace(): continue
            G = np.rot90(f.glyphs[g], k) if k else f.glyphs[g]
            if not G.any(): continue
            key = G.tobytes() + bytes(G.shape)
            if key in best: continue
            best[key] = g
            levels = [v for v in range(1, 1 << f.bpp) if (G == v).any()]
            anchors = {('lvl', v): G == v for v in levels}
            if len(levels) > 1: anchors[('all', 0)] = G > 0
            for (kind, v), A in anchors.items():
                ys, xs = np.nonzero(A)
                oy, ox = ys.min(), xs.min()
                box = A[oy:ys.max() + 1, ox:xs.max() + 1]
                ent = (g, ch, kind, v, int(oy), int(ox), G)
                if int(A.sum()) < MIN_ANCHOR:
                    if kind == 'all' or len(levels) == 1: small.append(ent + (box,))
                    continue
                # index by the largest component of the anchor box (a dot or a short stroke would match everywhere)
                lab, nl = ndimage.label(box, EIGHT)
                cnt = np.bincount(lab.ravel()); cnt[0] = 0
                first = int(np.argmax(cnt))
                sl = ndimage.find_objects(lab)[first - 1]
                comp = lab[sl] == first
                key = _pack(comp)
                big.setdefault(key, []).append(ent + (box, sl[0].start, sl[1].start))
                sizes.add(int(comp.sum()))
        return {'big': big, 'small': small, 'sizes': sizes, 'font': f}

    # -- one screen
    def read(self, screen):
        """screen: numpy (H, W, 3) uint8. Returns a list of lines:
        {'text', 'x', 'y', 'font', 'chars': [{'ch', 'x', 'y', 'w', 'h'}]} in screen coordinates."""
        S = np.asarray(screen)
        flat = (S[..., 0].astype(np.int32) << 16) | (S[..., 1].astype(np.int32) << 8) | S[..., 2]
        lines = []
        for k in sorted({k for _, k in self.orients}):
            img = np.rot90(flat, k) if k else flat
            H, W = img.shape
            hits = []
            for (fi, kk), T in self.orients.items():
                if kk == k: hits += [h + (fi,) for h in self._find(img, T)]
            # one pixel belongs to one glyph: hits on well supported lines (same font, row and colour) win
            support = {}
            for h in hits: support[(h[6], h[0], h[5])] = support.get((h[6], h[0], h[5]), 0) + 1
            hits.sort(key=lambda h: (-support[(h[6], h[0], h[5])], -h[4]))
            occ = np.zeros((H, W), bool)
            kept = {}
            for h in hits:
                f = self.fonts[h[6]]
                G = np.rot90(f.glyphs[h[2]], k) if k else f.glyphs[h[2]]
                m = self._place(G > 0, h[0], h[1], H, W)
                if m is None or (occ[m[0]] & m[1]).any(): continue
                occ[m[0]] |= m[1]; kept.setdefault(h[6], []).append(h[:6])
            for fi, hs in kept.items():
                lines += self._lines(img, self.orients[(fi, k)], hs, fi, k, flat.shape, occ)
        lines.sort(key=lambda L: (L['y'], L['x']))
        return lines

    def read_emu(self, emu):
        """Both screens of an ndsemu.Emu: {'top': [lines], 'bottom': [lines]}."""
        top, bottom = emu.screens()
        return {'top': self.read(top), 'bottom': self.read(bottom)}

    def text(self, screen):
        return '\n'.join(L['text'] for L in self.read(screen))

    def _colours(self, img):
        vals, counts = np.unique(img, return_counts=True)
        n = img.size
        return [int(v) for v, c in zip(vals, counts) if c >= MIN_ANCHOR]

    def _find(self, img, T):
        H, W = img.shape
        hits = []
        counts = np.array(sorted(T['sizes']))
        tab = T['big']
        for c in self._colours(img):
            M = img == c
            lab, n = ndimage.label(M, EIGHT)
            if not n: continue
            px = np.bincount(lab.ravel())
            good = np.nonzero(np.isin(px, counts))[0]
            good = good[good > 0]
            if not len(good): continue
            objs = ndimage.find_objects(lab)
            for L in good:
                sl = objs[L - 1]
                ents = tab.get(_pack(lab[sl] == L))
                if not ents: continue
                for e in ents:
                    box, cy, cx = e[7], e[8], e[9]
                    y, x = sl[0].start - cy, sl[1].start - cx
                    bh, bw = box.shape
                    if y < 0 or x < 0 or y + bh > H or x + bw > W: continue
                    if not np.array_equal(M[y:y + bh, x:x + bw], box): continue
                    h = self._verify(img, c, e, y - e[4], x - e[5])
                    if h: hits.append(h)
        return hits

    @staticmethod
    def _verify(img, c, e, Y, X):
        """Whole-cell check at cell origin (Y, X). Returns a hit tuple or None."""
        g, ch, kind, v, oy, ox, G = e[:7]
        H, W = img.shape
        gh, gw = G.shape
        A = (G == v) if kind == 'lvl' else (G > 0)
        ys, xs = np.nonzero(A)
        y0, y1, x0, x1 = ys.min() - 1, ys.max() + 2, xs.min() - 1, xs.max() + 2   # ink box + 1 px ring, cell coords
        cy0, cy1, cx0, cx1 = max(y0, -Y), min(y1, H - Y), max(x0, -X), min(x1, W - X)
        if cy0 >= cy1 or cx0 >= cx1: return None
        sub = img[Y + cy0:Y + cy1, X + cx0:X + cx1]
        Gp = np.zeros((y1 - y0, x1 - x0), bool)
        iy0, iy1, ix0, ix1 = max(0, y0), min(gh, y1), max(0, x0), min(gw, x1)
        Gp[iy0 - y0:iy1 - y0, ix0 - x0:ix1 - x0] = A[iy0:iy1, ix0:ix1]
        Gs = Gp[cy0 - y0:cy1 - y0, cx0 - x0:cx1 - x0]
        if not np.array_equal(sub == c, Gs): return None
        if kind == 'lvl':                              # other ink levels: one colour each, not c
            for w in range(1, int(G.max()) + 1):
                if w == v: continue
                m = G == w
                if not m.any(): continue
                yy, xx = np.nonzero(m); yy = yy + Y; xx = xx + X
                inside = (yy >= 0) & (yy < H) & (xx >= 0) & (xx < W)
                vals = img[yy[inside], xx[inside]]
                if len(vals) and (vals.min() != vals.max() or vals[0] == c): return None
        ink = int((G > 0).sum())
        return (Y, X, g, ch, ink, c)

    def _lines(self, img, T, kept, fi, k, shape, occ):
        f = T['font']
        H, W = img.shape
        groups = {}
        for h in kept: groups.setdefault((h[0], h[5]), []).append(h)
        for key in list(groups):
            if all(self._trivial(f, h[2], k) for h in groups[key]): del groups[key]
        # second pass: small glyphs (punctuation) only on rows and colours where a line already exists
        for (Y, c), hs in list(groups.items()):
            M = img == c
            for e in T['small']:
                g, ch, kind, v, oy, ox, G, box = e
                bh, bw = box.shape
                y = Y + oy
                if y < 0 or y + bh > H: continue
                xmin = max(0, min(h[1] for h in hs) - 2 * f.cw); xmax = min(W - bw, max(h[1] for h in hs) + 3 * f.cw)
                for x in range(xmin, xmax + 1):
                    if not np.array_equal(M[y:y + bh, x:x + bw], box): continue
                    hit = self._verify(img, c, e, Y, x - ox)
                    if not hit: continue
                    m = self._place(G > 0, Y, x - ox, H, W)
                    if m is None or (occ[m[0]] & m[1]).any(): continue
                    occ[m[0]] |= m[1]; hs.append(hit)
        sp = f.cmap.get(0x20)
        space = f.advance(sp) if sp is not None else max(2, f.cw // 2)
        out = []
        for (Y, c), hs in groups.items():
            hs.sort(key=lambda h: h[1])
            x0 = max(0, hs[0][1] - f.cw); x1 = min(W, hs[-1][1] + 2 * f.cw)
            band = (img[max(0, Y):min(H, Y + f.ch), x0:x1] == c) & ~occ[max(0, Y):min(H, Y + f.ch), x0:x1]
            if band.sum() > MAX_UNKNOWN * sum(h[4] for h in hs): continue
            seg = []
            for h in hs:
                left, _, adv = f.widths.get(h[2], (0, f.cw, f.cw))
                pen = h[1] - left
                if seg:
                    gap = pen - seg[-1][1]
                    if gap > 4 * max(space, 1) + f.cw:
                        out.append(seg); seg = []
                    elif gap >= max(1, space * 0.6):
                        seg.append((None, pen, ' ' * max(1, int(round(gap / max(space, 1))))))
                seg.append((h, pen + adv, h[3]))
            if seg: out.append(seg)
        lines = []
        for seg in out:
            ink = [h[4] for h, _, _ in seg if h is not None and h[3].isalnum() and not self._trivial(f, h[2], k)]
            if sum(ink) < MIN_LINE_INK or (len(ink) == 1 and ink[0] < MIN_SINGLE_INK): continue
            lines.append(self._line(seg, f, fi, k, shape))
        return lines

    @staticmethod
    def _trivial(f, g, k):
        """Solid rectangle glyph (bar, dash, square dot): alone it proves nothing."""
        G = f.glyphs[g] > 0
        ys, xs = np.nonzero(G)
        box = G[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        return bool(box.all())

    @staticmethod
    def _place(mask, Y, X, H, W):
        gh, gw = mask.shape
        y0, x0, y1, x1 = max(0, Y), max(0, X), min(H, Y + gh), min(W, X + gw)
        if y0 >= y1 or x0 >= x1: return None
        return (slice(y0, y1), slice(x0, x1)), mask[y0 - Y:y1 - Y, x0 - X:x1 - X]

    def _line(self, seg, f, fi, k, shape):
        chars, text = [], ''
        Hs, Ws = shape
        for h, _, s in seg:
            text += s
            if h is None: continue
            G = np.rot90(f.glyphs[h[2]], k) if k else f.glyphs[h[2]]
            ys, xs = np.nonzero(G)
            ry, rx, rh, rw = h[0] + ys.min(), h[1] + xs.min(), ys.max() - ys.min() + 1, xs.max() - xs.min() + 1
            if k:                                      # rotated frame (ry, rx) -> screen (y = rx, x = Ws - 1 - ry)
                sx, sy, sw, sh = Ws - (ry + rh), rx, rh, rw
            else:
                sx, sy, sw, sh = rx, ry, rw, rh
            chars.append({'ch': h[3], 'x': int(sx), 'y': int(sy), 'w': int(sw), 'h': int(sh)})
        return {'text': text.strip(), 'x': min(c['x'] for c in chars), 'y': min(c['y'] for c in chars),
                'font': f.name, 'rotated': bool(k), 'chars': chars}


def main(argv):
    import sys
    if len(argv) < 2:
        raise SystemExit('usage: python3 fontocr.py game.nds screen.png   (one screen 256x192 or both stacked 256x384)')
    try:
        ocr = FontOCR.from_rom(argv[0])
    except NoFontError as e:
        print('fontocr:', e); sys.exit(2)
    from PIL import Image
    im = np.asarray(Image.open(argv[1]).convert('RGB'))
    for L in ocr.read(im):
        print('%3d %3d  %s' % (L['x'], L['y'], L['text']))


if __name__ == '__main__':
    import sys
    main(sys.argv[1:])
