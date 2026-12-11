// tsmc18_io_stub.v: behavioural stand-ins for the TSMC tpd018nv pad cells and the course
// cemid_label macro, for simulating rtl/chip/chip.sv. Simulation only; never synthesize.
// PDDW (pull-down) / PDUW (pull-up): PAD = OEN ? z : I; C = IE ? PAD : 0; PE enables the pull.
`timescale 1ns/1ps
/* verilator lint_off DECLFILENAME */
/* verilator lint_off UNUSEDSIGNAL */
module PDDW0812SCDG (input wire I, input wire OEN, input wire DS, input wire PE, input wire IE,
                     inout wire PAD, output wire C);
  assign PAD = OEN ? 1'bz : I;
  bufif1 (weak0, weak1) u_pd (PAD, 1'b0, PE);
  assign C = IE ? (PAD === 1'bz ? 1'b0 : PAD) : 1'b0;
endmodule
module PDUW0812SCDG (input wire I, input wire OEN, input wire DS, input wire PE, input wire IE,
                     inout wire PAD, output wire C);
  assign PAD = OEN ? 1'bz : I;
  bufif1 (weak0, weak1) u_pu (PAD, 1'b1, PE);
  assign C = IE ? (PAD === 1'bz ? 1'b1 : PAD) : 1'b0;
endmodule
module PVDD1CDG (inout wire VDD);    endmodule
module PVSS1CDG (inout wire VSS);    endmodule
module PVDD2CDG (inout wire VDDPST); endmodule
module PVSS2CDG (inout wire VSSPST); endmodule
module PVDD2POC (inout wire VDDPST); endmodule
module cemid_label;                  endmodule
/* verilator lint_on UNUSEDSIGNAL */
/* verilator lint_on DECLFILENAME */
