// mem_rom.sv: BRAM slave implementing the mem-port protocol with configurable initial/byte latencies (LAT_CYC=32, BYTE_CYC=4).
// Writes are ignored; stall holds req_ready low; reads outside [BASE, BASE+SIZE) return 0x00.
`default_nettype none
module mem_rom #(
  parameter int          SIZE      = 'hF000,
  parameter logic [24:0] BASE      = 25'h100_0000,
  parameter              INIT_FILE = "",
  parameter int          LAT_CYC   = 32,
  parameter int          BYTE_CYC  = 4
) (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        stall,
  input  wire logic        req_valid,
  output logic             req_ready,
  input  wire logic        req_we,       // writes are accepted and ignored (ROM)
  input  wire logic [24:0] req_addr,
  input  wire logic [7:0]  req_len,
  output logic             rvalid,
  output logic [7:0]       rdata,
  output logic             done
);
  localparam int AW = $clog2(SIZE);

  logic [7:0] mem [0:SIZE-1];
  initial if (INIT_FILE != "") $readmemh(INIT_FILE, mem);

  logic        busy, we_q;
  logic [24:0] addr;
  logic [8:0]  left;      // bytes still to send
  logic [7:0]  cnt;       // countdown to the next byte
  logic [7:0]  q;         // registered BRAM output
  logic        in_win;

  assign req_ready = !busy && !stall;
  assign in_win    = (addr >= BASE) && (addr < BASE + 25'(SIZE));

  always_ff @(posedge clk) q <= mem[AW'(addr - BASE)];   // synchronous read → BRAM

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      busy <= 1'b0; we_q <= 1'b0; addr <= '0; left <= '0; cnt <= '0;
      rvalid <= 1'b0; rdata <= '0; done <= 1'b0;
    end else begin
      rvalid <= 1'b0;
      done   <= 1'b0;
      if (req_valid && req_ready) begin
        busy <= 1'b1; we_q <= req_we; addr <= req_addr;
        left <= {1'b0, req_len} + 9'd1;
        cnt  <= 8'(LAT_CYC + BYTE_CYC - 1);
      end else if (busy) begin
        if (cnt != 0) begin
          cnt <= cnt - 1'b1;
        end else begin
          rvalid <= !we_q;
          rdata  <= in_win ? q : 8'h00;
          addr   <= addr + 1'b1;
          left   <= left - 1'b1;
          cnt    <= 8'(BYTE_CYC - 1);
          if (left == 9'd1) begin
            busy <= 1'b0;
            done <= 1'b1;
          end
        end
      end
    end
endmodule
`default_nettype wire
