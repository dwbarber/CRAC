// Top-level interconnect for GCD Module
// Copyright (c) 2025 Worcester Polytechnic Institute
// Patrick Schaumont and Dillibabu Shanmugam



module chip
  (
   input wire  top_0, // clk_i
   input wire  top_1, // rst_ni
   input wire  top_2, // scan_en_i
   input wire  top_3, // scan_mode_i
   input wire  top_4, // unused
   input wire  top_5, // tdi_i
   output wire top_6, // tdo_o
   input wire  top_7, // unused
   input wire  top_8, // unused
   input wire  top_9, // unused
   input wire  top_10, // unused
   input wire  top_11, // unused

   input wire  left_0, // start_i
   input wire  left_1, // a_i[0]
   input wire  left_2, // a_i[1]
   input wire  left_3, // a_i[2]
   input wire  left_4, // a_i[3]
   input wire  left_5, // a_i[4]
   input wire  left_6, // a_i[5]
   input wire  left_7, // a_i[6]
   input wire  left_8, // a_i[7]
   input wire  left_9, // a_i[8]
   input wire  left_10, // a_i[9]
   input wire  left_11, // unused

   output wire bottom_0, // done_o
   output wire bottom_1, // res_o[0]
   output wire bottom_2, // res_o[1]
   output wire bottom_3, // res_o[2]
   output wire bottom_4, // res_o[3]
   output wire bottom_5, // res_o[4]
   output wire bottom_6, // res_o[5]
   output wire bottom_7, // res_o[6]
   output wire bottom_8, // res_o[7]
   output wire bottom_9, // res_o[8]
   output wire bottom_10, // res_o[9]
   // bottom_11 is POC pad

   input wire  right_0, // b_i[0]
   input wire  right_1, // b_i[1]
   input wire  right_2, // b_i[2]
   input wire  right_3, // b_i[3]
   input wire  right_4, // b_i[4]
   input wire  right_5, // b_i[5]
   input wire  right_6, // b_i[6]
   input wire  right_7, // b_i[7]
   input wire  right_8, // b_i[8]
   input wire  right_9, // b_i[9]
   input wire  right_10, // unused
   input wire  right_11, // unused

   inout       VDDPST,
   inout       VSSPST,
   inout       VDD,
   inout       VSS
   );

   wire        clk_i;
   wire        rst_ni;
   wire [9:0]  a_i;
   wire [9:0]  b_i;
   wire        start_i;
   wire [9:0]  res_o;
   wire        done_o;

   wire        scan_en_i;
   wire        test_mode_i;
   wire        scan_clk_i;
   wire        scan_mode_i;
   wire        tdi_i;
   wire        tdo_o;

   top gcd_inst (.clk_i      (clk_i),
                 .rst_ni     (rst_ni),
                 .a_i        (a_i),
                 .b_i        (b_i),
                 .res_o      (res_o),
                 .start_i    (start_i),
                 .done_o     (done_o),
                 .scan_en_i  (scan_en_i),
                 .scan_mode_i  (scan_mode_i),
                 .tdi_i      (tdi_i),
                 .tdo_o      (tdo_o));

`define PADIN(PADNAME, SIG) \
   PDDW0812SCDG IO_``PADNAME ( .I(1'b0), .OEN(1'b1), .DS(1'b1), .PE(1'b1), .PAD(PADNAME), .C(SIG), .IE(1'b1) )

`define PADUNUSED(PADNAME) \
     PDDW0812SCDG IO_``PADNAME ( .I(1'b0), .OEN(1'b1), .DS(1'b1), .PE(1'b1), .PAD(PADNAME), .C( ), .IE(1'b1) )

`define PADOUT(PADNAME, SIG) \
       PDDW0812SCDG IO_``PADNAME ( .I(SIG), .OEN(1'b0), .DS(1'b1), .PE(1'b1), .PAD(PADNAME), .C(), .IE(1'b0) )

   `PADIN    (top_0, clk_i);
   `PADIN    (top_1, rst_ni);
   `PADIN    (top_2, scan_en_i);
   `PADIN    (top_3, scan_mode_i);
   `PADUNUSED(top_4);
   `PADIN    (top_5, tdi_i);
   `PADOUT   (top_6, tdo_o);
   `PADUNUSED(top_7);
   `PADUNUSED(top_8);
   `PADUNUSED(top_9);
   `PADUNUSED(top_10);
   `PADUNUSED(top_11);

   `PADIN    (left_0, start_i);
   `PADIN    (left_1, a_i[0]);
   `PADIN    (left_2, a_i[1]);
   `PADIN    (left_3, a_i[2]);
   `PADIN    (left_4, a_i[3]);
   `PADIN    (left_5, a_i[4]);
   `PADIN    (left_6, a_i[5]);
   `PADIN    (left_7, a_i[6]);
   `PADIN    (left_8, a_i[7]);
   `PADIN    (left_9, a_i[8]);
   `PADIN    (left_10, a_i[9]);
   `PADUNUSED(left_11);

   `PADOUT   (bottom_0, done_o);
   `PADOUT   (bottom_1, res_o[0]);
   `PADOUT   (bottom_2, res_o[1]);
   `PADOUT   (bottom_3, res_o[2]);
   `PADOUT   (bottom_4, res_o[3]);
   `PADOUT   (bottom_5, res_o[4]);
   `PADOUT   (bottom_6, res_o[5]);
   `PADOUT   (bottom_7, res_o[6]);
   `PADOUT   (bottom_8, res_o[7]);
   `PADOUT   (bottom_9, res_o[8]);
   `PADOUT   (bottom_10, res_o[9]);
   // bottom_11 is POC pad

   `PADIN    (right_0, b_i[0]);
   `PADIN    (right_1, b_i[1]);
   `PADIN    (right_2, b_i[2]);
   `PADIN    (right_3, b_i[3]);
   `PADIN    (right_4, b_i[4]);
   `PADIN    (right_5, b_i[5]);
   `PADIN    (right_6, b_i[6]);
   `PADIN    (right_7, b_i[7]);
   `PADIN    (right_8, b_i[8]);
   `PADIN    (right_9, b_i[9]);
   `PADUNUSED(right_10);
   `PADUNUSED(right_11);

   PVDD1CDG IO_VDD_top(.VDD(VDD));
   PVSS1CDG IO_VSS_top(.VSS(VSS));
   PVDD1CDG IO_VDD_left(.VDD(VDD));
   PVSS1CDG IO_VSS_left(.VSS(VSS));
   PVDD1CDG IO_VDD_right(.VDD(VDD));
   PVSS1CDG IO_VSS_right(.VSS(VSS));
   PVDD1CDG IO_VDD_bottom(.VDD(VDD));
   PVSS1CDG IO_VSS_bottom(.VSS(VSS));

   PVDD2CDG IO_VDDPST_top(VDDPST);
   PVSS2CDG IO_VSSPST_top(VSSPST);
   PVDD2CDG IO_VDDPST_left(VDDPST);
   PVSS2CDG IO_VSSPST_left(VSSPST);
   PVDD2CDG IO_VDDPST_right(VDDPST);
   PVSS2CDG IO_VSSPST_right(VSSPST);
   PVDD2CDG IO_VDDPST_bottom(VDDPST);
   PVSS2CDG IO_VSSPST_bottom(VSSPST);
   PVDD2POC IO_POC(.VDDPST(VDDPST));

endmodule
