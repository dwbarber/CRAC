// Chip level testbench for GCD module
// Copyright (C) 2025 Worcester Polytechnic Institute
// Patrick Schaumont and Dillibabu Shanmugam

`timescale 1ns/1ps


module tbchip;

   reg         clk_i;
   reg         rst_ni;
   reg [9:0]   a_i;
   reg [9:0]   b_i;
   reg         start_i;
   wire [9:0]  res_o;
   wire        done_o;
   reg         scan_en_i;
   reg         scan_mode_i;
   reg         tdi_i;
   reg         ref_clk_i;
   wire        tdo_o;

   chip gcd_chip (
                                  .top_0    (clk_i),        // clk_i
                                  .top_1    (rst_ni),       // rst_ni
                                  .top_2    (scan_en_i),    // scan_en_i
                                  .top_3    (scan_mode_i),  // scan_mode_i
                                  .top_4    (ref_clk_i),    // unused
                                  .top_5    (tdi_i),        // tdi_i
                                  .top_6    (tdo_o),        // tdo_o
                                  .top_7    (1'b0),         // unused
                                  .top_8    (1'b0),         // unused
                                  .top_9    (1'b0),         // unused
                                  .top_10   (1'b0),         // unused
                                  .top_11   (1'b0),         // unused

                                  .left_0   (start_i),      // start_i
                                  .left_1   (a_i[0]),       // a_i[0]
                                  .left_2   (a_i[1]),       // a_i[1]
                                  .left_3   (a_i[2]),       // a_i[2]
                                  .left_4   (a_i[3]),       // a_i[3]
                                  .left_5   (a_i[4]),       // a_i[4]
                                  .left_6   (a_i[5]),       // a_i[5]
                                  .left_7   (a_i[6]),       // a_i[6]
                                  .left_8   (a_i[7]),       // a_i[7]
                                  .left_9   (a_i[8]),       // a_i[8]
                                  .left_10  (a_i[9]),       // a_i[9]
                                  .left_11  (1'b0),         // unused

                                  .bottom_0 (done_o),       // done_o
                                  .bottom_1 (res_o[0]),     // res_o[0]
                                  .bottom_2 (res_o[1]),     // res_o[1]
                                  .bottom_3 (res_o[2]),     // res_o[2]
                                  .bottom_4 (res_o[3]),     // res_o[3]
                                  .bottom_5 (res_o[4]),     // res_o[4]
                                  .bottom_6 (res_o[5]),     // res_o[5]
                                  .bottom_7 (res_o[6]),     // res_o[6]
                                  .bottom_8 (res_o[7]),     // res_o[7]
                                  .bottom_9 (res_o[8]),     // res_o[8]
                                  .bottom_10(res_o[9]),     // res_o[9]

                                  .right_0  (b_i[0]),       // b_i[0]
                                  .right_1  (b_i[1]),       // b_i[1]
                                  .right_2  (b_i[2]),       // b_i[2]
                                  .right_3  (b_i[3]),       // b_i[3]
                                  .right_4  (b_i[4]),       // b_i[4]
                                  .right_5  (b_i[5]),       // b_i[5]
                                  .right_6  (b_i[6]),       // b_i[6]
                                  .right_7  (b_i[7]),       // b_i[7]
                                  .right_8  (b_i[8]),       // b_i[8]
                                  .right_9  (b_i[9]),       // b_i[9]
                                  .right_10 (1'b0),         // unused
                                  .right_11 (1'b0)          // unused
                                  );

   // Internal scan chain of top/gcd_inst now contains:
   //   res_o      : 10 bits
   //   done_o     :  1 bit
   //   b_reg      : 10 bits
   //   active     :  1 bit
   //   a_reg      : 10 bits
   //   -------------------
   //   total      : 32 bits
   parameter scan_bits   = 32;
   parameter scan_cycles = 32; // number of shift cycles
   reg [scan_bits-1:0] scan_out_reg;

   initial begin
      clk_i = 0;
      forever #5 clk_i = ~clk_i;
   end

   always @(posedge clk_i) begin
      if (scan_mode_i) begin
         scan_out_reg = { scan_out_reg[scan_bits-2:0], tdo_o };
      end
   end

   task do_scan_chain;
      integer i;
      reg [scan_bits-1:0] snapshot;
      begin
         tdi_i      = 1'b0;
         scan_mode_i = 1'b1;
         scan_en_i   = 1'b1;
         ref_clk_i   = clk_i;  // tie scan_clk to main clock
         // Shift 'scan_cycles' times to fill scan_out_reg
         for (i = 0; i < scan_cycles; i = i + 1) begin
            @(posedge clk_i);
         end
         snapshot = scan_out_reg;
         $display("Decoded flip-flop values from scan_out_reg_snap:");
         $display("  gcd_inst_res_o_reg[9] = %b", snapshot[31]);
         $display("  gcd_inst_res_o_reg[8] = %b", snapshot[30]);
         $display("  gcd_inst_res_o_reg[7] = %b", snapshot[29]);
         $display("  gcd_inst_res_o_reg[6] = %b", snapshot[28]);
         $display("  gcd_inst_res_o_reg[5] = %b", snapshot[27]);
         $display("  gcd_inst_res_o_reg[4] = %b", snapshot[26]);
         $display("  gcd_inst_res_o_reg[3] = %b", snapshot[25]);
         $display("  gcd_inst_res_o_reg[2] = %b", snapshot[24]);
         $display("  gcd_inst_res_o_reg[1] = %b", snapshot[23]);
         $display("  gcd_inst_res_o_reg[0] = %b", snapshot[22]);
         $display("  gcd_inst_done_o_reg   = %b", snapshot[21]);
         $display("  gcd_inst_b_reg_reg[9] = %b", snapshot[20]);
         $display("  gcd_inst_b_reg_reg[8] = %b", snapshot[19]);
         $display("  gcd_inst_b_reg_reg[7] = %b", snapshot[18]);
         $display("  gcd_inst_b_reg_reg[6] = %b", snapshot[17]);
         $display("  gcd_inst_b_reg_reg[5] = %b", snapshot[16]);
         $display("  gcd_inst_b_reg_reg[4] = %b", snapshot[15]);
         $display("  gcd_inst_b_reg_reg[3] = %b", snapshot[14]);
         $display("  gcd_inst_b_reg_reg[2] = %b", snapshot[13]);
         $display("  gcd_inst_b_reg_reg[1] = %b", snapshot[12]);
         $display("  gcd_inst_b_reg_reg[0] = %b", snapshot[11]);
         $display("  gcd_inst_active_reg   = %b", snapshot[10]);
         $display("  gcd_inst_a_reg_reg[9] = %b", snapshot[ 9]);
         $display("  gcd_inst_a_reg_reg[8] = %b", snapshot[ 8]);
         $display("  gcd_inst_a_reg_reg[7] = %b", snapshot[ 7]);
         $display("  gcd_inst_a_reg_reg[6] = %b", snapshot[ 6]);
         $display("  gcd_inst_a_reg_reg[5] = %b", snapshot[ 5]);
         $display("  gcd_inst_a_reg_reg[4] = %b", snapshot[ 4]);
         $display("  gcd_inst_a_reg_reg[3] = %b", snapshot[ 3]);
         $display("  gcd_inst_a_reg_reg[2] = %b", snapshot[ 2]);
         $display("  gcd_inst_a_reg_reg[1] = %b", snapshot[ 1]);
         $display("  gcd_inst_a_reg_reg[0] = %b", snapshot[ 0]);
         // Exit scan mode
         scan_mode_i = 1'b0;
         scan_en_i   = 1'b0;
      end
   endtask

   // Task to run a single GCD test
   task gcd_test(input [9:0] a, input [9:0] b, input [9:0] expected_gcd);
      begin
         a_i = a;
         b_i = b;
         start_i = 1;
         @(posedge clk_i);
         @(negedge clk_i);
         start_i = 0;

         wait (done_o);
         @(negedge clk_i);

         if (res_o === expected_gcd) begin
            $display("PASS: GCD(%0d, %0d) = %0d", a, b, res_o);
         end else begin
            $display("FAIL: GCD(%0d, %0d) = %0d, expected %0d", a, b, res_o, expected_gcd);
         end
      end
   endtask

   // Main testbench sequence
   initial begin
      $dumpfile("tbchip.vcd");
      $dumpvars(0, tbchip);

      rst_ni       = 0;
      a_i          = 0;
      b_i          = 0;
      start_i      = 0;
      scan_mode_i  = 1'b0;
      scan_en_i    = 1'b0;
      tdi_i        = 1'b0;
      ref_clk_i    = 1'b0;
      scan_out_reg = {scan_bits{1'b0}};
`ifdef GATELEVEL
      $sdf_annotate(`SDFFILE, tbchip.gcd_chip, , , "MAXIMUM");
`endif
      #10;
      rst_ni = 1;

      // 8-bit range cases (backward compatible)
      gcd_test(10'd48,  10'd18,  10'd6);

`ifdef GATELEVEL
      $display(">>> GATELEVEL is defined: invoking do_scan_chain() now");
      do_scan_chain;
`endif
      gcd_test(10'd56,  10'd42,  10'd14);
      gcd_test(10'd10,  10'd25,  10'd5);
      gcd_test(10'd100, 10'd80,  10'd20);
`ifdef GATELEVEL
      do_scan_chain;
`endif
      gcd_test(10'd7,   10'd13,  10'd1);
      gcd_test(10'd0,   10'd7,   10'd7);
      gcd_test(10'd7,   10'd0,   10'd7);
      gcd_test(10'd0,   10'd0,   10'd0);

      // 10-bit range cases (exercising the extended width)
      gcd_test(10'd1023, 10'd1022, 10'd1);
      gcd_test(10'd1000, 10'd750,  10'd250);
      gcd_test(10'd1023, 10'd0,    10'd1023);
      gcd_test(10'd0,    10'd1023, 10'd1023);
      gcd_test(10'd996,  10'd996,  10'd996);
      gcd_test(10'd999,  10'd333,  10'd333);
      gcd_test(10'd1023, 10'd341,  10'd341); // 1023 = 3*341
      gcd_test(10'd1000, 10'd625,  10'd125);
      gcd_test(10'd847,  10'd539,  10'd77);  // 847 = 11*77, 539 = 7*77

`ifdef GATELEVEL
      do_scan_chain;
`endif

      #100;
      $finish;
   end
endmodule
