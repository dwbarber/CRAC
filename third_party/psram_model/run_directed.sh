#!/bin/sh
# Directed + negative tests at every tACLK corner and both invalid-window styles.
set -e
cd "$(dirname "$0")"; mkdir -p build
for d in 0 1 2; do for x in 0 1 2; do
  iverilog -g2012 -I rtl -I tb -DDMODE=$d -DIMODE=$x -o build/dir_$d$x rtl/aps6404l.v rtl/qspi_pmod.v tb/tb_directed.v
  vvp -n build/dir_$d$x > build/dir_$d$x.log
  printf "DELAY_MODE=%s INVALID_MODE=%s: %s\n" $d $x "$(grep -E '^=== [0-9]+ checks|TB_DIRECTED' build/dir_$d$x.log | tr '\n' ' ')"
done; done
