// melonDS 1.1 çekirdeği için ekransız C API (Python ctypes ile sürülür).
// Tek örnek: kanca tablosu süreç genelidir. Lisans: GPLv3 ya da sonrası, bkz. emu/LISANS.md.

#include <cstdio>
#include <cstring>
#include <vector>
#include <memory>
#include <unordered_map>

#include "NDS.h"
#include "NDSCart.h"
#include "Args.h"
#include "GPU.h"
#include "GPU3D.h"
#include "GPU3D_Soft.h"
#include "Savestate.h"
#include "SPI_Firmware.h"
#include "emuhook.h"

using namespace melonDS;

namespace melonDS { namespace Platform { extern int EmuLogLevel; } }

// ---- kanca ----
namespace melonDS
{
u8 EmuHookBits[0x2000];
int EmuHookActive = 0;
}

// Yakalama: reg 0-15 ise R[reg]+off adresinden, reg 16 ise mutlak off adresinden len bayt; reg -1 yok.
struct HookDef { int reg1; u32 off1; u32 len1; int reg2; u32 off2; u32 len2; };

#pragma pack(push, 1)
struct HookRec
{
    u32 addr;
    u32 frame;
    u32 seq;
    u32 regs[16];
    u32 cpsr;
    u32 caplen;
    u8 cap[128];
    u32 caplen2;
    u8 cap2[128];
};
#pragma pack(pop)

typedef void (*emu_cb_t)(u32 addr);

struct Emu
{
    std::unique_ptr<NDS> nds;
    std::unordered_map<u32, HookDef> hooks;
    std::vector<HookRec> ring;
    u32 ringhead = 0, ringcount = 0, seq = 0;
    u32 dropped = 0;
    u32 frame = 0;
    ARMv5* curcpu = nullptr;
    emu_cb_t cb = nullptr;
    std::vector<u8> sram;
    u32 sramdirty = 0;
};

static Emu* G = nullptr;

namespace melonDS { namespace Platform {
void EmuOnNDSSave(const u8* savedata, u32 savelen, u32 writeoffset, u32 writelen, void*)
{
    if (!G) return;
    if (G->sram.size() != savelen) G->sram.assign(savedata, savedata + savelen);
    else memcpy(G->sram.data() + writeoffset, savedata + writeoffset, writelen);
    G->sramdirty++;
}
}}

static u8 rd8(Emu* e, u32 a)
{
    if ((a & 0xFF000000) == 0x02000000) return e->nds->MainRAM[a & e->nds->MainRAMMask];
    return e->nds->ARM9Read8(a);
}

static void capture(Emu* e, ARMv5* cpu, int reg, u32 off, u32 len, u8* out, u32 maxlen, u32& outlen)
{
    outlen = 0;
    if (reg < 0 || reg > 16) return;
    u32 p = (reg == 16 ? 0 : cpu->R[reg]) + off;
    if (len > maxlen) len = maxlen;
    for (u32 i = 0; i < len; i++) out[i] = rd8(e, p + i);
    outlen = len;
}

namespace melonDS
{
void EmuHookHit(ARMv5* cpu, u32 addr)
{
    Emu* e = G;
    if (!e) return;
    auto it = e->hooks.find(addr);
    if (it == e->hooks.end()) return;
    HookRec& r = e->ring[e->ringhead];
    r.addr = addr; r.frame = e->frame; r.seq = e->seq++;
    for (int i = 0; i < 16; i++) r.regs[i] = cpu->R[i];
    r.regs[15] = addr;
    r.cpsr = cpu->CPSR;
    capture(e, cpu, it->second.reg1, it->second.off1, it->second.len1, r.cap, sizeof(r.cap), r.caplen);
    capture(e, cpu, it->second.reg2, it->second.off2, it->second.len2, r.cap2, sizeof(r.cap2), r.caplen2);
    e->ringhead = (e->ringhead + 1) % e->ring.size();
    if (e->ringcount < e->ring.size()) e->ringcount++; else e->dropped++;
    if (e->cb)
    {
        e->curcpu = cpu;
        e->cb(addr);
        e->curcpu = nullptr;
    }
}
}

// 3D kapalı: hiçbir şey çizmeyen çizici.
class NullRenderer3D : public Renderer3D
{
public:
    NullRenderer3D() : Renderer3D(false) { memset(Line, 0, sizeof(Line)); }
    void Reset(GPU&) override {}
    void RenderFrame(GPU&) override {}
    u32* GetLine(int) override { return Line; }
private:
    u32 Line[256];
};

static std::vector<u8> readfile(const char* p)
{
    std::vector<u8> v;
    FILE* f = fopen(p, "rb");
    if (!f) return v;
    fseek(f, 0, SEEK_END); long l = ftell(f); fseek(f, 0, SEEK_SET);
    v.resize(l);
    if (fread(v.data(), 1, l, f) != (size_t)l) v.clear();
    fclose(f);
    return v;
}

extern "C" {

int emu_version() { return 140; }

// rom: .nds yolu; sav: oyun kaydı yolu ya da NULL. Başarıda 0.
int emu_open(const char* rom, const char* sav, int loglevel, int render3d)
{
    if (G) return -1;
    Platform::EmuLogLevel = loglevel;
    // ROM doğrudan tek tampona okunur (Love Plus+ 512 MB: ikinci kopya yok)
    FILE* rf = fopen(rom, "rb");
    if (!rf) return -2;
    fseek(rf, 0, SEEK_END); long rlen = ftell(rf); fseek(rf, 0, SEEK_SET);
    auto buf = std::make_unique<u8[]>(rlen);
    bool okundu = fread(buf.get(), 1, rlen, rf) == (size_t)rlen;
    fclose(rf);
    if (!okundu || rlen <= 0) return -2;
    G = new Emu;
    G->ring.resize(1 << 16);
    memset(EmuHookBits, 0, sizeof(EmuHookBits));
    EmuHookActive = 0;

    NDSArgs args;
    args.JIT = std::nullopt;
    args.Firmware = Firmware(0);
    if (!render3d) args.Renderer3D = std::make_unique<NullRenderer3D>();
    G->nds = std::make_unique<NDS>(std::move(args), nullptr);

    NDSCart::NDSCartArgs cargs {};
    if (sav)
    {
        auto s = readfile(sav);
        if (!s.empty())
        {
            cargs.SRAM = std::make_unique<u8[]>(s.size());
            memcpy(cargs.SRAM.get(), s.data(), s.size());
            cargs.SRAMLength = s.size();
            G->sram = s;
        }
    }
    u32 len = (u32)rlen;
    auto cart = NDSCart::ParseROM(std::move(buf), len, nullptr, std::move(cargs));
    if (!cart) { delete G; G = nullptr; return -3; }
    G->nds->SetNDSCart(std::move(cart));
    G->nds->Reset();
    G->nds->SetupDirectBoot("rom.nds");
    G->nds->Start();
    return 0;
}

void emu_close()
{
    if (!G) return;
    EmuHookActive = 0;
    delete G;
    G = nullptr;
}

void emu_set_3d(int on)
{
    if (!G) return;
    if (on) G->nds->SetRenderer3D(std::make_unique<SoftRenderer>());
    else G->nds->SetRenderer3D(std::make_unique<NullRenderer3D>());
}

u32 emu_run(u32 n)
{
    u32 lines = 0;
    for (u32 i = 0; i < n; i++) { lines += G->nds->RunFrame(); G->frame++; }
    return lines;
}

u32 emu_frame() { return G->frame; }

// DS tuş sırası: 0 A, 1 B, 2 Select, 3 Start, 4 Sağ, 5 Sol, 6 Yukarı, 7 Aşağı, 8 R, 9 L, 10 X, 11 Y. Bit = basılı.
void emu_keys(u32 pressed) { G->nds->SetKeyMask(~pressed & 0xFFF); }
void emu_touch(int x, int y) { G->nds->TouchScreen(x, y); }
void emu_release() { G->nds->ReleaseScreen(); }

void emu_read(u32 addr, u8* out, u32 len)
{
    if ((addr & 0xFF000000) == 0x02000000 && ((addr + len - 1) & 0xFF000000) == 0x02000000)
    {
        for (u32 i = 0; i < len; i++) out[i] = G->nds->MainRAM[(addr + i) & G->nds->MainRAMMask];
        return;
    }
    for (u32 i = 0; i < len; i++) out[i] = G->nds->ARM9Read8(addr + i);
}

void emu_write(u32 addr, const u8* in, u32 len)
{
    for (u32 i = 0; i < len; i++)
    {
        u32 a = addr + i;
        if ((a & 0xFF000000) == 0x02000000) G->nds->MainRAM[a & G->nds->MainRAMMask] = in[i];
        else G->nds->ARM9Write8(a, in[i]);
    }
}

// Ön tampon: ekran 0 üst, 1 alt; 256x192 u32 (0xAARRGGBB).
const u32* emu_screen(int screen)
{
    int fb = G->nds->GPU.FrontBuffer;
    return G->nds->GPU.Framebuffer[fb][screen ? 1 : 0].get();
}

// Anlık kayıt (bellekte). out NULL ise yalnız boyut döner.
static std::unique_ptr<Savestate> LastState;
u32 emu_state_save()
{
    LastState = std::make_unique<Savestate>(16 * 1024 * 1024);
    G->nds->DoSavestate(LastState.get());
    LastState->Finish();
    return LastState->Length();
}
void emu_state_copy(u8* out) { memcpy(out, LastState->Buffer(), LastState->Length()); LastState.reset(); }
int emu_state_load(const u8* in, u32 len)
{
    std::vector<u8> tmp(in, in + len);
    Savestate s(tmp.data(), len, false);
    if (s.Error) return -1;
    bool ok = G->nds->DoSavestate(&s);
    return ok && !s.Error ? 0 : -2;
}

u32 emu_sram_size() { return G->sram.size(); }
u32 emu_sram_dirty() { return G->sramdirty; }
void emu_sram_copy(u8* out) { memcpy(out, G->sram.data(), G->sram.size()); }

// Kancalar
void emu_hook_add(u32 addr, int reg1, u32 off1, u32 len1, int reg2, u32 off2, u32 len2)
{
    G->hooks[addr] = HookDef{reg1, off1, len1, reg2, off2, len2};
    EmuHookBits[((addr >> 1) & 0xFFFF) >> 3] |= 1 << ((addr >> 1) & 7);
    EmuHookActive = 1;
}
void emu_hook_clear()
{
    G->hooks.clear();
    memset(EmuHookBits, 0, sizeof(EmuHookBits));
    EmuHookActive = 0;
}
u32 emu_hook_recsize() { return sizeof(HookRec); }
u32 emu_hook_dropped() { return G->dropped; }
// Biriken kayıtları sırayla out'a yazar (en çok max), sayısını döner ve kuyruğu boşaltır.
u32 emu_hook_take(HookRec* out, u32 max)
{
    u32 n = G->ringcount < max ? G->ringcount : max;
    u32 start = (G->ringhead + G->ring.size() - G->ringcount) % G->ring.size();
    for (u32 i = 0; i < n; i++) out[i] = G->ring[(start + i) % G->ring.size()];
    G->ringcount -= n;
    return n;
}
void emu_hook_callback(emu_cb_t cb) { G->cb = cb; }

// Geri çağırma içinde (ya da kare arasında) ARM9 yazmaçları
void emu_regs(u32* out)
{
    ARMv5* c = G->curcpu ? G->curcpu : &G->nds->ARM9;
    for (int i = 0; i < 16; i++) out[i] = c->R[i];
    out[16] = c->CPSR;
}
void emu_set_reg(int i, u32 v)
{
    ARMv5* c = G->curcpu ? G->curcpu : &G->nds->ARM9;
    if (i >= 0 && i < 15) c->R[i] = v;
}

}
