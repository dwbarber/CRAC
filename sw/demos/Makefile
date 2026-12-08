# Demo firmware for the Croc RV32I side (runs at 0x1000_0000). The .hex files are committed so the
# benches run without the RISC-V toolchain; regenerate with `make -C sw/demos`.
# O=<dir> builds elsewhere (tb/libcrac compares that build with the committed .hex).
# SRAM_<demo> is the SRAM each demo is linked for (the bench sizes the stand-in CPU to match;
# status words sit in the top 16 B, see demo.h).
RISCV_PREFIX ?= /opt/riscv/bin/riscv32-unknown-elf-
CC      := $(RISCV_PREFIX)gcc
OBJCOPY := $(RISCV_PREFIX)objcopy
SIZE    := $(RISCV_PREFIX)size
HERE    := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))
LIB     := $(HERE)../libcrac
FW      := $(HERE)../fw
O       ?= $(HERE:/=)
CFLAGS  := -march=rv32i -mabi=ilp32 -Os -ffreestanding -nostdlib -Wall -Wextra -Werror \
           -ffunction-sections -fdata-sections -I$(LIB) -I$(HERE)
LDFLAGS := -Wl,--gc-sections -Wl,--no-warn-rwx-segments -lgcc

DEMOS := rt_scene mandel_zoom story blur pong vtx_cull stage_d mandel_zoom_e story_e
SRAM_rt_scene    := 4096
SRAM_mandel_zoom := 4096
SRAM_story       := 4096
SRAM_blur        := 4096
SRAM_pong        := 4096
SRAM_vtx_cull    := 4096
SRAM_stage_d     := 8192
SRAM_mandel_zoom_e := 4096
SRAM_story_e     := 4096

LIBDEPS := $(FW)/crt0.S $(LIB)/crac.c $(LIB)/crac.h $(LIB)/crac_regs.h $(FW)/link.ld
DEPS_rt_scene    := $(HERE)rt_scene_cfg.h $(HERE)rt_scene_data.h
DEPS_mandel_zoom := $(HERE)demo.h $(HERE)mandel_zoom_data.h
DEPS_story       := $(HERE)demo.h $(HERE)story_data.h
DEPS_blur        := $(HERE)demo.h $(HERE)blur_data.h
DEPS_pong        := $(HERE)demo.h
DEPS_vtx_cull    := $(HERE)demo.h $(HERE)vtx_cull_data.h
DEPS_stage_d     := $(HERE)demo.h $(HERE)pong.c
DEPS_mandel_zoom_e := $(HERE)demo.h $(HERE)mandel_zoom.c $(HERE)mandel_zoom_data.h
DEPS_story_e     := $(HERE)demo.h $(HERE)story.c $(HERE)story_data.h
# Extra compiler flags per demo (they also reach libcrac)
XFLAGS_mandel_zoom_e := -DCRAC_COMP_CTRL_EXTRA=0x8u
XFLAGS_story_e       := -DCRAC_COMP_CTRL_EXTRA=0x8u

all: $(DEMOS:%=$(O)/%.hex)

.SECONDEXPANSION:
$(O)/link_%.ld: $(FW)/link.ld
	sed 's/LENGTH = 4K/LENGTH = $*/' $< > $@

$(O)/%.elf: $(HERE)%.c $(LIBDEPS) $$(DEPS_$$*) $(O)/link_$$(SRAM_$$*).ld
	$(CC) $(CFLAGS) $(XFLAGS_$*) -DDEMO_SRAM_BYTES=$(SRAM_$*)u $(FW)/crt0.S $(HERE)$*.c $(LIB)/crac.c \
	    -T $(O)/link_$(SRAM_$*).ld $(LDFLAGS) -o $@
	$(SIZE) $@

$(O)/%.bin: $(O)/%.elf
	$(OBJCOPY) -O binary $< $@

$(O)/%.hex: $(O)/%.bin
	python3 -c "import struct,sys; d=open('$<','rb').read(); d+=b'\x00'*((-len(d))%4); print('\n'.join(f'{w:08x}' for (w,) in struct.iter_unpack('<I', d)))" > $@

clean:
	rm -f $(O)/*.elf $(O)/*.bin $(O)/link_*.ld

.PHONY: all clean
.PRECIOUS: $(O)/%.elf $(O)/%.bin $(O)/link_%.ld
