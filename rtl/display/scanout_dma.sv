// scanout_dma.sv: core-domain framebuffer DMA on arbiter port P0.
// Latches front_base on frame_evt, fetches 480 lines (each 320 px row twice, 160 B @ 256 B stride),
// and queues watermark-bounded chunks into the scanout async FIFO with zero idle gap between bursts.
`default_nettype none
module scanout_dma
(
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        en,
  input  wire logic [24:0] front_base,
  input  wire logic [6:0]  chunk,
  input  wire logic [6:0]  wm,
  input  wire logic        frame_evt,
  input  wire logic [6:0]  fifo_level,
  output logic             fifo_wr_en,
  output logic [7:0]       fifo_wdata,
  output logic             req_valid,
  input  wire logic        req_ready,
  output logic             req_we,
  output logic [24:0]      req_addr,
  output logic [7:0]       req_len,
  input  wire logic        rvalid,
  input  wire logic [7:0]  rdata,
  input  wire logic        done
);
  localparam int LINES = 2 * crac_pkg::SRC_H;

  logic        running;
  logic [1:0]  n_open;
  logic [1:0]  n_abort;
  logic [7:0]  inflight;
  logic [8:0]  line;
  logic [7:0]  col;
  logic [24:0] base_q;

  logic [6:0] chunk_c, n;
  logic [7:0] left;
  assign chunk_c = (chunk == 7'd0) ? 7'd1 : ((chunk > 7'd64) ? 7'd64 : chunk);
  assign left    = 8'(crac_pkg::SRC_ROW_BYTES) - col;
  assign n       = (left < {1'b0, chunk_c}) ? left[6:0] : chunk_c;

  logic [8:0] occ;
  assign occ = {2'b0, fifo_level} + {1'b0, inflight};

  logic issue;
  assign issue = running && !req_valid && (n_abort == 2'd0)
              && (occ <= {2'b0, wm})
              && (occ + {2'b0, n} <= 9'(crac_pkg::SCAN_FIFO_DEPTH));

  logic push;
  assign push       = rvalid && (n_abort == 2'd0);
  assign req_we     = 1'b0;
  assign fifo_wr_en = push;
  assign fifo_wdata = rdata;

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      running <= 1'b0; n_open <= '0; n_abort <= '0; inflight <= '0;
      line <= '0; col <= '0; base_q <= '0;
      req_valid <= 1'b0; req_addr <= '0; req_len <= '0;
    end else begin
      if (req_valid && req_ready) req_valid <= 1'b0;

      n_open <= n_open + {1'b0, issue && !frame_evt} - {1'b0, done};

      if (frame_evt) begin
        base_q   <= front_base;
        line     <= '0;
        col      <= '0;
        running  <= en;
        inflight <= '0;
        n_abort  <= n_open - {1'b0, done};
      end else begin
        if (done && n_abort != 2'd0) n_abort <= n_abort - 1'b1;
        inflight <= inflight + (issue ? {1'b0, n} : 8'd0) - {7'd0, push};
        if (issue) begin
          req_valid <= 1'b1;
          req_addr  <= base_q + {8'd0, line[8:1], col};
          req_len   <= {1'b0, n - 7'd1};
          if (col + {1'b0, n} == 8'(crac_pkg::SRC_ROW_BYTES)) begin
            col <= '0;
            if (line == 9'(LINES - 1)) running <= 1'b0;
            else line <= line + 1'b1;
          end else begin
            col <= col + {1'b0, n};
          end
        end
      end
    end

`ifndef SYNTHESIS
  /* verilator lint_off SYNCASYNCNET */
  always @(posedge clk)
    if (rst_n && fifo_wr_en && (fifo_level == 7'(crac_pkg::SCAN_FIFO_DEPTH)))
      $fatal(1, "scanout_dma: push into a full FIFO (request rule violated)");
  /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
