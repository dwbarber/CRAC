RISCV_PREFIX ?= /opt/riscv/bin/riscv32-unknown-elf-
CC      := $(RISCV_PREFIX)gcc
OBJCOPY := $(RISCV_PREFIX)objcopy
CFLAGS  := -march=rv32i -mabi=ilp32 -Os -ffreestanding -nostdlib -Wall -Wextra

all: boot_ring.hex

boot_ring.elf: crt0.S boot_ring.c link.ld crac_regs.h
	$(CC) $(CFLAGS) -T link.ld crt0.S boot_ring.c -o $@

boot_ring.bin: boot_ring.elf
	$(OBJCOPY) -O binary $< $@

boot_ring.hex: boot_ring.bin
	python3 -c "import struct,sys; d=open('boot_ring.bin','rb').read(); d+=b'\x00'*((-len(d))%4); print('\n'.join(f'{w:08x}' for (w,) in struct.iter_unpack('<I', d)))" > $@

clean:
	rm -f boot_ring.elf boot_ring.bin boot_ring.hex
