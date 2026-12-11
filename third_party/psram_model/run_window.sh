#!/bin/sh
# Measure the capture window in simulation and compare it with the analytic
# numbers from tools/qspi_timing.py. Exits non-zero on any mismatch.
cd "$(dirname "$0")"; mkdir -p build
STEP=0.25; rc=0
run() {  # board corner dmode f -> prints "lo hi nwin errors"
  b=$1; c=$2; d=$3; f=$4
  if [ "$b" = ideal ]; then pars="T_SCK_OUT=0 T_SD_OUT=0 T_CS_OUT=0 T_SD_IN=0"
  else pars=$(python3 tools/qspi_timing.py --board $b --corner $c); fi
  P=$(python3 -c "print(1000.0/$f)")
  pflags="-Ptb_window.P=$P -Ptb_window.STEP=$STEP"
  for kv in $pars; do pflags="$pflags -Ptb_window.$kv"; done
  out=build/win_${b}_${c}_${d}_${f}
  iverilog -g2012 -I rtl -I tb -DDMODE=$d $pflags -o $out rtl/aps6404l.v rtl/qspi_pmod.v tb/tb_window.v || exit 2
  vvp -n $out > $out.log
  w=$(grep '^WINDOW' $out.log | cut -d' ' -f2-); e=$(grep '^ERRORS' $out.log | cut -d' ' -f2)
  echo "$w $e"
}
printf "%-7s %-5s | %-28s | %-28s | %s\n" board f_MHz "sim open (max corner, tACLK max)" "sim close (min corner)" "analytic open/close -> result"
for b in ideal basys3; do for f in 12.5 25 50; do
  set -- $(run $b max 0 $f); lo=$1; e1=$4
  set -- $(run $b min 1 $f); hi=$2; e2=$4
  set -- $(python3 tools/qspi_timing.py --board $b --window $f); aop=$2; acl=$3
  ok=$(python3 -c "
st=$STEP+1e-9
# first passing sample is the first grid point after 'open'; last is the last one before 'close'
print('MATCH' if ($lo-st < $aop <= $lo) and ($hi <= $acl < $hi+st) and $e1==0 and $e2==0 else 'MISMATCH')")
  [ "$ok" = MATCH ] || rc=1
  printf "%-7s %-5s | open %-23s | close %-22s | %.2f / %.2f -> %s\n" $b $f "$lo (model errs $e1)" "$hi (model errs $e2)" $aop $acl $ok
done; done
echo "--- random tACLK (DELAY_MODE=2), max corner: the window must contain the guaranteed one"
for f in 25 50; do
  set -- $(run basys3 max 2 $f); lo=$1; hi=$2
  set -- $(python3 tools/qspi_timing.py --board basys3 --window $f); aop=$2
  r=$(python3 -c "print('OK' if $lo <= $aop+$STEP+1e-6 else 'BAD')"); [ $r = OK ] || rc=1
  echo "  $f MHz: sim window $lo .. $hi, guaranteed open $aop -> $r"
done
echo "--- INVALID_MODE=1 (2-state friendly: inverted data instead of X), basys3 max corner"
for f in 25 50; do
  b=basys3; pars=$(python3 tools/qspi_timing.py --board $b --corner max); P=$(python3 -c "print(1000.0/$f)")
  pflags="-Ptb_window.P=$P -Ptb_window.STEP=$STEP"; for kv in $pars; do pflags="$pflags -Ptb_window.$kv"; done
  iverilog -g2012 -I rtl -I tb -DDMODE=0 -DIMODE=1 $pflags -o build/win_inv_$f rtl/aps6404l.v rtl/qspi_pmod.v tb/tb_window.v
  vvp -n build/win_inv_$f > build/win_inv_$f.log
  w=$(grep '^WINDOW' build/win_inv_$f.log | cut -d' ' -f2-)
  set -- $w; [ "$3" = 1 ] || rc=1
  echo "  $f MHz: window $1 .. $2, contiguous windows: $3"
done
exit $rc
