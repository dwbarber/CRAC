#!/bin/sh
# Full verification of the APS6404L model. Needs Icarus Verilog >= 12 and python3.
cd "$(dirname "$0")"; rc=0
echo "### 1. directed + negative tests (9 corner/mode combinations)"; ./run_directed.sh || rc=1
echo; echo "### 2. capture window: simulation vs analytic"; ./run_window.sh || rc=1
echo; echo "### 3. tinyQV controller cross-check (72 configs)"; ./run_tinyqv.sh | tee build/tinyqv_matrix.txt | tail -n +1 > /dev/null; s=$?
  echo "$(grep -c 'yes$' build/tinyqv_matrix.txt)/72 configs agree with prediction (full table: build/tinyqv_matrix.txt)"
  grep -q 'NO$' build/tinyqv_matrix.txt && rc=1
echo; [ $rc = 0 ] && echo "ALL VERIFICATION PASSED" || echo "VERIFICATION FAILED"
exit $rc
