// scanout_dma.sv: core-domain scanout fetcher on arbiter P0, reading 480 VGA lines (each 320x240 row twice, 160 B/row, 256 B stride).
// Issues next chunk when (fifo_level + inflight <= wm) and FIFO free space >= chunk; frame_evt aborts open requests.
`default_nettype none
module scanout_dma
(
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        en,            // CTRL.scanout_en
  input  wire logic [24:0] front_base,
  input  wire logic [6:0]  chunk,         // bytes per request, 1..64 (0 treated as 1)
  input  wire logic [6:0]  wm,            // watermark, bytes
  input  wire logic        frame_evt,     // single-cycle pulse, core domain
  input  wire logic [6:0]  fifo_level,    // 0..64
  output logic             fifo_wr_en,
  output logic [7:0]       fifo_wdata,
  // mem-port master, read only
  output logic             req_valid,
  input  wire logic        req_ready,
  output logic             req_we,
  output logic [24:0]      req_addr,
  output logic [7:0]       req_len,       // bytes - 1
  input  wire logic        rvalid,
  input  wire logic [7:0]  rdata,
  input  wire logic        done
);
  localparam int LINES = 2 * crac_pkg::SRC_H;       // 480 VGA lines

  logic        running;
  logic [1:0]  n_open;      // requests accepted or queued, not yet done (0..2)
  logic [1:0]  n_abort;     // of those, how many belong to an aborted frame
  logic [7:0]  inflight;    // bytes requested, not yet pushed (0..128)
  logic [8:0]  line;        // 0..479
  logic [7:0]  col;         // 0..159
  logic [24:0] base_q;

  logic [6:0] chunk_c, n;
  logic [7:0] left;                                // bytes left in this row, 1..160
  assign chunk_c = (chunk == 7'd0) ? 7'd1 : ((chunk > 7'd64) ? 7'd64 : chunk);
  assign left    = 8'(crac_pkg::SRC_ROW_BYTES) - col;
  assign n       = (left < {1'b0, chunk_c}) ? left[6:0] : chunk_c;   // left < 64 here

  logic [8:0] occ;                                 // level + inflight, up to 192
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

      // open-request bookkeeping: +1 on issue, -1 on done
      n_open <= n_open + {1'b0, issue && !frame_evt} - {1'b0, done};

      if (frame_evt) begin
        base_q   <= front_base;
        line     <= '0;
        col      <= '0;
        running  <= en;
        inflight <= '0;
        n_abort  <= n_open - {1'b0, done};       // everything still open gets dropped
      end else begin
        if (done && n_abort != 2'd0) n_abort <= n_abort - 1'b1;
        inflight <= inflight + (issue ? {1'b0, n} : 8'd0) - {7'd0, push};
        if (issue) begin
          req_valid <= 1'b1;
          req_addr  <= base_q + {8'd0, line[8:1], col};
          req_len   <= {1'b0, n - 7'd1};
          if (col + {1'b0, n} == 8'(crac_pkg::SRC_ROW_BYTES)) begin
            col <= '0;
            if (line == 9'(LINES - 1)) running <= 1'b0;   // frame complete; wait for frame_evt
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
