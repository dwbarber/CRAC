// tri_feeder.sv: streams pre-baked 32-bit LE raster records from FEED_BASE into the raster FIFO in 16 B reads.
// Handles END_FRAME (pause/step/next_anim/restart at frame boundaries) and END_ANIM (loop/wrap); drops in-flight reads on jumps.
`default_nettype none
module tri_feeder (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        en,
  input  wire logic [24:0] feed_base,
  input  wire logic        pause,
  input  wire logic        step,          // pulse
  input  wire logic        next_anim,     // pulse
  input  wire logic        restart,       // pulse
  // raster FIFO
  input  wire logic [3:0]  rf_free,       // free words
  output logic             push,
  output logic [31:0]      push_data,
  // mem-port master (read only)
  output logic             req_valid,
  input  wire logic        req_ready,
  output logic [24:0]      req_addr,
  output logic [7:0]       req_len,
  input  wire logic [7:0]  rdata,
  input  wire logic        rvalid,
  input  wire logic        done
);
  logic        started, outstanding, drop, step_pend, skip_req, skipping, restart_req;
  logic [24:0] rd_addr, waddr, frame_start, anim_start;
  logic [1:0]  bcnt;
  logic [23:0] wsr;
  logic [3:0]  rem;                        // words left in the current record
  logic [31:0] w;
  assign w = {rdata, wsr};

  assign req_len = 8'd15;
  assign req_addr = rd_addr;

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      started <= 1'b0; outstanding <= 1'b0; drop <= 1'b0; step_pend <= 1'b0; skip_req <= 1'b0;
      skipping <= 1'b0; restart_req <= 1'b0; rd_addr <= '0; waddr <= '0; frame_start <= '0; anim_start <= '0;
      bcnt <= '0; wsr <= '0; rem <= '0; req_valid <= 1'b0; push <= 1'b0; push_data <= '0;
    end else begin
      push <= 1'b0;
      if (step)      step_pend <= 1'b1;
      if (next_anim) skip_req  <= 1'b1;
      if (restart)   restart_req <= 1'b1;

      if (!started) begin
        if (en) begin
          started <= 1'b1; rd_addr <= feed_base; waddr <= feed_base;
          frame_start <= feed_base; anim_start <= feed_base;
        end
      end else begin
        // issue a 16 B read when 4 words fit and nothing is in flight
        if (!outstanding && !req_valid && en && rf_free >= 4'd4) req_valid <= 1'b1;
        if (req_valid && req_ready) begin req_valid <= 1'b0; outstanding <= 1'b1; rd_addr <= rd_addr + 25'd16; end
        if (outstanding && done) begin outstanding <= 1'b0; drop <= 1'b0; end

        if (rvalid && !drop) begin
          bcnt <= bcnt + 1'b1;
          if (bcnt != 2'd3) wsr <= {rdata, wsr[23:8]};
          else begin
            // a whole word: w (address waddr)
            waddr <= waddr + 25'd4;
            if (skipping) begin
              if (rem == 4'd0 && w[31:28] == 4'd3) begin               // END_ANIM ends the skip
                skipping <= 1'b0;
                if (w[0]) begin rd_addr <= feed_base; waddr <= feed_base; drop <= 1'b1; bcnt <= '0;
                                anim_start <= feed_base; frame_start <= feed_base; end
                else begin anim_start <= waddr + 25'd4; frame_start <= waddr + 25'd4; end
              end else if (rem == 4'd0 && w[31:28] == 4'd1) rem <= w[21] ? 4'd9 : 4'd6;
              else if (rem != 4'd0) rem <= rem - 1'b1;
            end else if (rem != 4'd0) begin
              rem <= rem - 1'b1; push <= 1'b1; push_data <= w;
            end else begin
              case (w[31:28])
                4'd1: begin rem <= w[21] ? 4'd9 : 4'd6; push <= 1'b1; push_data <= w; end
                4'd2: begin
                  push <= 1'b1; push_data <= w;
                  if (restart_req) begin
                    restart_req <= 1'b0; rd_addr <= feed_base; waddr <= feed_base; drop <= 1'b1; bcnt <= '0;
                    anim_start <= feed_base; frame_start <= feed_base;
                  end else if (skip_req) begin skip_req <= 1'b0; skipping <= 1'b1; frame_start <= waddr + 25'd4; end
                  else if (pause && !step_pend) begin                      // replay this frame
                    rd_addr <= frame_start; waddr <= frame_start; drop <= 1'b1; bcnt <= '0;
                  end else begin
                    step_pend <= 1'b0; frame_start <= waddr + 25'd4;
                  end
                end
                4'd3: begin                                                // END_ANIM: loop
                  rd_addr <= anim_start; waddr <= anim_start; frame_start <= anim_start;
                  drop <= 1'b1; bcnt <= '0;
                end
                default: ;                                                 // NOP: drop
              endcase
            end
          end
        end
        // a jump issued while nothing is in flight needs no drop
        if (drop && !outstanding && !(req_valid && req_ready)) drop <= 1'b0;
      end
    end
endmodule
`default_nettype wire
