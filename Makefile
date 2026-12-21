# melonDS 1.1 çekirdeğini ekransız paylaşımlı kütüphane olarak derler.
# cmake gerekmez. JIT ve OpenGL kapalı (yorumlayıcı: kancalar her komutta çalışır).
# Kullanım: ./al.sh (kaynak + yama), sonra: nice make -j2
SRC := melonds-src/src
OUT := build
ifeq ($(origin CXX),default)
CXX := c++
endif
ifeq ($(origin CC),default)
CC := cc
endif
OPT ?= -O2
CXXFLAGS := -std=c++17 $(OPT) -fPIC -fwrapv -Wno-invalid-offsetof -w -I$(SRC) -I$(SRC)/teakra/include -Ikaynak -I$(OUT)
CFLAGS := $(OPT) -fPIC -fwrapv -w -I$(SRC)

CORE := ARCodeFile ARDatabaseDAT AREngine ARM ARMInterpreter ARMInterpreter_ALU ARMInterpreter_Branch \
  ARMInterpreter_LoadStore CP15 CRC32 DMA DMA_Timings DSi DSi_AES DSi_Camera DSi_DSP DSi_I2C DSi_I2S DSi_NAND \
  DSi_NDMA DSi_NWifi DSi_SD DSi_SPI_TSC FATIO FATStorage GBACart GBACartMotionPak GPU GPU2D GPU2D_Soft GPU3D \
  GPU3D_Soft GPU3D_Texcache Mic NDS NDSCart NDSCartR4 ROMList FreeBIOS RTC Savestate SPI SPI_Firmware SPU Utils \
  Wifi WifiAP DSP_HLE/UcodeBase DSP_HLE/AACUcode DSP_HLE/G711Ucode DSP_HLE/GraphicsUcode
CSRC := fatfs/ff fatfs/ffsystem fatfs/ffunicode sha1/sha1 tiny-AES-c/aes xxhash/xxhash blip-buf/blip_buf
TEAKRA := ahbm apbp btdmp disassembler dma timer memory_interface mmio parser processor teakra

OBJS := $(addprefix $(OUT)/core/,$(addsuffix .o,$(CORE))) \
        $(addprefix $(OUT)/c/,$(addsuffix .o,$(CSRC))) \
        $(addprefix $(OUT)/teakra/,$(addsuffix .o,$(TEAKRA))) \
        $(OUT)/emu/platform.o $(OUT)/emu/capi.o

all: $(OUT)/libmelonds_emu.so

$(OUT)/version.h:
	@mkdir -p $(OUT)
	printf '#ifndef VERSION_H\n#define VERSION_H\n#define MELONDS_URL "https://melonds.kuribo64.net"\n#define MELONDS_VERSION_BASE "1.1"\n#define MELONDS_VERSION_SUFFIX "-headless"\n#define MELONDS_VERSION MELONDS_VERSION_BASE MELONDS_VERSION_SUFFIX\n#endif\n' > $@

$(OUT)/core/%.o: $(SRC)/%.cpp $(OUT)/version.h
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) -c $< -o $@
$(OUT)/c/%.o: $(SRC)/%.c
	@mkdir -p $(dir $@)
	$(CC) $(CFLAGS) -c $< -o $@
$(OUT)/teakra/%.o: $(SRC)/teakra/src/%.cpp
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) -c $< -o $@
$(OUT)/emu/%.o: kaynak/%.cpp kaynak/emuhook.h $(OUT)/version.h
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) -c $< -o $@

$(OUT)/libmelonds_emu.so: $(OBJS)
	$(CXX) -shared -o $@ $(OBJS) -lpthread -ldl

clean:
	rm -rf $(OUT)
.PHONY: all clean
