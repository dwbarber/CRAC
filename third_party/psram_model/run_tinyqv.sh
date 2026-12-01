#!/bin/sh
# tinyQV qspi_controller (silicon-proven on this Pmod) against the model.
# For every clock / latency config / board corner: run a write-read soak,
# then predict pass/fail from the analytic window and tinyQV's measured
# sample point, and check that the simulation agrees.
cd "$(dirname "$0")"; mkdir -p build; rc=0
iv() { iverilog -g2012 -I rtl -I tb "$@" rtl/aps6404l.v rtl/qspi_pmod.v ext/tinyqv_qspi_ctrl.v tb/tb_tinyqv.v 2>/dev/null; }
printf "%-6s %-4s %-14s %-8s %-38s %-8s %s\n" clkMHz cfg corner S_ns "sim result" predict agree
for fc in 32 64 100; do
  T=$(python3 -c "print(1000.0/$fc)")
  for cfg in 0 1 2 3 4 5 6 7; do
    for corner in ideal basys3-max basys3-min; do
      case $corner in
        ideal)      pars="T_SCK_OUT=0 T_SD_OUT=0 T_CS_OUT=0 T_SD_IN=0"; d=0;;
        basys3-max) pars=$(python3 tools/qspi_timing.py --corner max); d=0;;
        basys3-min) pars=$(python3 tools/qspi_timing.py --corner min); d=1;;
      esac
      pf="-Ptb_tinyqv.TCLK=$T -Ptb_tinyqv.CFG=$cfg"; for kv in $pars; do pf="$pf -Ptb_tinyqv.$kv"; done
      out=build/tq_${fc}_${cfg}_${corner}
      iv -DDMODE=$d $pf -o $out; vvp -n $out > $out.log
      line=$(grep '^RESULT' $out.log)
      verdict=$(python3 - "$line" "$fc" "$pars" "$d" <<'PY'
import sys, re
line, fc, pars, d = sys.argv[1], float(sys.argv[2]), sys.argv[3], int(sys.argv[4])
kv = dict(re.findall(r"(\w+)=(-?[\d.]+)", line))
p = {k: float(v) for k, v in (x.split("=") for x in pars.split())}
P = 2000.0 / fc
aclk = 5.5 if d == 0 else 2.0
opn = p["T_SCK_OUT"] + aclk + p["T_SD_IN"]
cls = P + p["T_SCK_OUT"] + 1.5 + p["T_SD_IN"]
S = float(kv["S0"])
pred = "pass" if opn < S < cls else "fail"
simok = int(kv["bad"]) == 0
sim = "pass" if simok else "fail"
merr, chde, cspe = int(kv["model_errors"]), int(kv["tchd_errs"]), int(kv["tcsp_errs"])
# chip-side CE#/SCK margins = controller-side margin + skew between the CS and SCK nets
chd_chip = float(kv["CHD"]) + p["T_CS_OUT"] - p["T_SCK_OUT"]
csp_chip = float(kv["CSP"]) + p["T_SCK_OUT"] - p["T_CS_OUT"]
pred_chd, pred_csp = chd_chip < 3.0, csp_chip < 2.5
errs_ok = (chde > 0) == pred_chd and (cspe > 0) == pred_csp and merr == chde + cspe
tag = ("tCHD " if pred_chd else "") + ("tCSP" if pred_csp else "")
print(f'{S:7.2f}  {"data ok" if simok else "DATA BAD ("+kv["bad"]+"/"+kv["checked"]+")":22s} merr={merr:<4d}{" ("+tag.strip()+")" if merr else "":8s} {pred:5s}{" +"+tag.strip() if tag else "":6s} {"yes" if pred == sim and errs_ok else "NO"}')
PY
)
      case "$verdict" in *NO) rc=1;; esac
      printf "%-6s %-4s %-14s %s\n" $fc $cfg $corner "$verdict"
    done
  done
done
exit $rc
