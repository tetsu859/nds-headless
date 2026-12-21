// ARM9 komut kancası. melonDS 1.1 ARM.cpp'ye yama ile bağlanır.
#ifndef EMUHOOK_H
#define EMUHOOK_H
#include "types.h"
namespace melonDS
{
class ARMv5;
// Süzgeç: (adres>>1)&0xFFFF bitine bakılır; bit kalkıksa EmuHookHit tam adresi sınar.
extern u8 EmuHookBits[0x2000];
extern int EmuHookActive;
void EmuHookHit(ARMv5* cpu, u32 addr);
}
#define EMUHOOK_CHECK(cpu, addr) \
    do { if (melonDS::EmuHookActive) { u32 _a = (addr); \
        if (melonDS::EmuHookBits[((_a >> 1) & 0xFFFF) >> 3] & (1 << ((_a >> 1) & 7))) \
            melonDS::EmuHookHit(cpu, _a); } } while (0)
#endif
