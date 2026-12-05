// GCD Module
// Copyright (c) 2025 Worcester Polytechnic Institute
// Patrick Schaumont and Dillibabu Shanmugam

module top (input  wire       clk_i,
            input wire        rst_ni,
            input wire [9:0]  a_i,
            input wire [9:0]  b_i,
            output reg [9:0]  res_o,
            input wire        start_i,
            output reg        done_o,

            // scan
            input wire        scan_en_i,
            input wire        scan_mode_i,
            input wire        tdi_i,
            output wire       tdo_o
            );

   reg [9:0]                  a_reg, b_reg;
   reg                        active;

   always @(posedge clk_i or negedge rst_ni) begin
      if (!rst_ni) begin
         a_reg  <= 10'b0;
         b_reg  <= 10'b0;
         res_o  <= 10'b0;
         done_o <= 1'b0;
         active <= 1'b0;
      end else begin
         if (start_i && !active) begin
            a_reg  <= a_i;
            b_reg  <= b_i;
            done_o <= 1'b0;
            active <= 1'b1;
         end else if (active) begin
            if ((a_reg == 10'b0) && (b_reg > 10'b0))
              begin
                 res_o  <= b_reg;
                 done_o <= 1'b1;
                 active <= 1'b0;
              end
            else if ((b_reg == 10'b0) && (a_reg >= 10'b0))
              begin
                 res_o  <= a_reg;
                 done_o <= 1'b1;
                 active <= 1'b0;
              end
            else if (a_reg > b_reg)
              a_reg <= a_reg - b_reg;
            else if (b_reg > a_reg)
              b_reg <= b_reg - a_reg;
            else
              begin
                 res_o  <= a_reg;
                 done_o <= 1'b1;
                 active <= 1'b0;
              end
         end
      end
   end
endmodule
