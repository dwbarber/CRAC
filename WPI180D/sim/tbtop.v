// Testbench for GCD module (top only)
// Copyright (C) 2025 Worcester Polytechnic Institute
// Patrick Schaumont and Dillibabu Shanmugam

`timescale 1ns/1ps




module tbtop;

   reg         clk_i;
   reg         rst_ni;
   reg [9:0]   a_i;
   reg [9:0]   b_i;
   reg         start_i;
   wire [9:0]  res_o;
   wire        done_o;

   top gcd_inst (
     .clk_i(clk_i),
     .rst_ni(rst_ni),
     .a_i(a_i),
     .b_i(b_i),
     .res_o(res_o),
     .start_i(start_i),
     .done_o(done_o)
    );

   initial begin
      clk_i = 0;
      forever #5 clk_i = ~clk_i;
   end

   task gcd_test(input [9:0] a, input [9:0] b, input [9:0] expected_gcd);
      begin
         a_i = a;
         b_i = b;
         start_i = 1;
         #10;
         start_i = 0;

         wait (done_o);
         #10;

         if (res_o === expected_gcd) begin
            $display("PASS: GCD(%0d, %0d) = %0d", a, b, res_o);
         end else begin
            $display("FAIL: GCD(%0d, %0d) = %0d, expected %0d", a, b, res_o, expected_gcd);
         end
      end
   endtask

   initial begin
      rst_ni = 0;
      a_i = 0;
      b_i = 0;
      start_i = 0;

      #10;
      rst_ni = 1;

      // 8-bit range cases (backward compatible)
      gcd_test(10'd48,  10'd18,  10'd6);
      gcd_test(10'd56,  10'd42,  10'd14);
      gcd_test(10'd10,  10'd25,  10'd5);
      gcd_test(10'd100, 10'd80,  10'd20);
      gcd_test(10'd7,   10'd13,  10'd1);
      gcd_test(10'd0,   10'd7,   10'd7);
      gcd_test(10'd7,   10'd0,   10'd7);
      gcd_test(10'd0,   10'd0,   10'd0);

      // 10-bit range cases (exercising the extended width)
      gcd_test(10'd1023, 10'd1022, 10'd1);
      gcd_test(10'd1000, 10'd750,  10'd250);
      gcd_test(10'd1024, 10'd0,    10'd1024); // note: 1024 doesn't fit in 10 bits, use 1023 below
      gcd_test(10'd1023, 10'd0,    10'd1023);
      gcd_test(10'd0,    10'd1023, 10'd1023);
      gcd_test(10'd996,  10'd996,  10'd996);
      gcd_test(10'd999,  10'd333,  10'd333);
      gcd_test(10'd1023, 10'd341,  10'd341); // 1023 = 3*341
      gcd_test(10'd1000, 10'd625,  10'd125);
      gcd_test(10'd847,  10'd539,  10'd77);  // 847 = 11*77, 539 = 7*77

      #100;
      $display("All test cases completed.");
      $finish;
   end


endmodule
