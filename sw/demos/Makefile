# Demo firmware for the Croc RV32I side (runs at 0x1000_0000, 4 KiB SRAM). The .hex files are
# committed so the benches run without the RISC-V toolchain; regenerate with `make -C sw/demos`.
# O=<dir> builds elsewhere (tb/libcrac compares that build with the committed .hex).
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
LDFLAGS := -T $(FW)/link.ld -Wl,--gc-sections -Wl,--no-warn-rwx-segments -lgcc

all: $(O)/rt_scene.hex

$(O)/rt_scene.elf: $(FW)/crt0.S $(HERE)rt_scene.c $(HERE)rt_scene_cfg.h $(HERE)rt_scene_data.h \
                   $(LIB)/crac.c $(LIB)/crac.h $(LIB)/crac_regs.h $(FW)/link.ld
	$(CC) $(CFLAGS) $(FW)/crt0.S $(HERE)rt_scene.c $(LIB)/crac.c $(LDFLAGS) -o $@
	$(SIZE) $@

$(O)/%.bin: $(O)/%.elf
	$(OBJCOPY) -O binary $< $@

$(O)/%.hex: $(O)/%.bin
	python3 -c "import struct,sys; d=open('$<','rb').read(); d+=b'\x00'*((-len(d))%4); print('\n'.join(f'{w:08x}' for (w,) in struct.iter_unpack('<I', d)))" > $@

clean:
	rm -f $(O)/*.elf $(O)/*.bin

.PHONY: all clean
.PRECIOUS: $(O)/%.elf $(O)/%.bin
