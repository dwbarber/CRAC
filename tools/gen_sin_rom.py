#!/usr/bin/env python3
"""Regenerate rtl/geom/sin_rom.sv from model/cracmodel/geom.py QSIN (the golden table).
tb/geom/test_geom.py::test_sin_rom checks all 256 angles against the model."""
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "model"))
from cracmodel.geom import QSIN      # noqa: E402

rows = ["      " + " ".join(f"7'd{i}: q = 15'd{QSIN[i]};" for i in range(k, min(k + 4, 65))) for k in range(0, 65, 4)]
src = f"""// sin_rom.sv: 65-entry quarter-wave LUT mapping 8-bit angle (256 = full turn) to signed Q1.14 sin.
`default_nettype none
module sin_rom (
  input  wire logic [7:0]         a,
  output logic signed [15:0]      s
);
  logic [6:0]  k;
  logic [14:0] q;
  assign k = a[6] ? (7'd64 - {{1'b0, a[5:0]}}) : {{1'b0, a[5:0]}};
  always @(*) begin
    case (k)
{chr(10).join(rows)}
      default: q = 15'd0;
    endcase
  end
  assign s = a[7] ? -$signed({{1'b0, q}}) : $signed({{1'b0, q}});
endmodule
`default_nettype wire
"""
(REPO / "rtl/geom/sin_rom.sv").write_text(src)
print("wrote rtl/geom/sin_rom.sv")
