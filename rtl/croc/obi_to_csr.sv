// obi_to_csr.sv: OBI subordinate (Croc user_domain window 0x2000_1000..0x2000_1FFF)
// to CRAC 32-bit CSR master. Single-outstanding, echoes OBI transaction ID, returns
// obi_err=1 for out-of-window accesses or non-word writes (be != 4'hF).
`default_nettype none
module obi_to_csr #(
  parameter logic [31:0] BASE_ADDR = 32'h2000_1000,
  parameter int          ID_W      = 4
) (
  input  wire logic            clk,
  input  wire logic            rst_n,

  // OBI subordinate interface (Croc user_domain compatible)
  input  wire logic            obi_req,
  output logic                 obi_gnt,
  input  wire logic            obi_we,
  input  wire logic [3:0]      obi_be,
  input  wire logic [31:0]     obi_addr,
  input  wire logic [31:0]     obi_wdata,
  input  wire logic [ID_W-1:0] obi_aid,
  output logic                 obi_rvalid,
  output logic [31:0]          obi_rdata,
  output logic [ID_W-1:0]      obi_rid,
  output logic                 obi_err,

  // CRAC CSR master interface
  output logic                 csr_req,
  input  wire logic            csr_gnt,
  output logic                 csr_we,
  output logic [11:0]          csr_addr,
  output logic [31:0]          csr_wdata,
  input  wire logic            csr_rvalid,
  input  wire logic [31:0]     csr_rdata
);
  localparam logic [1:0]
    S_IDLE = 2'd0,
    S_REQ  = 2'd1,
    S_WAIT = 2'd2,
    S_ERR  = 2'd3;

  logic [1:0]      st;
  logic [ID_W-1:0] id_q;
  logic            we_q;
  logic [11:0]     addr_q;
  logic [31:0]     wdata_q;

  logic in_win, bad_access;
  assign in_win     = (obi_addr[31:12] == BASE_ADDR[31:12]);
  assign bad_access = !in_win || (obi_addr[1:0] != 2'b00) || (obi_we && (obi_be != 4'hF));

  assign obi_gnt   = (st == S_IDLE) && obi_req;
  assign csr_req   = (st == S_REQ);
  assign csr_we    = we_q;
  assign csr_addr  = addr_q;
  assign csr_wdata = wdata_q;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      st         <= S_IDLE;
      id_q       <= '0;
      we_q       <= 1'b0;
      addr_q     <= 12'd0;
      wdata_q    <= 32'd0;
      obi_rvalid <= 1'b0;
      obi_rdata  <= 32'd0;
      obi_rid    <= '0;
      obi_err    <= 1'b0;
    end else begin
      obi_rvalid <= 1'b0;
      obi_err    <= 1'b0;
      case (st)
        S_IDLE: begin
          if (obi_req) begin
            id_q    <= obi_aid;
            we_q    <= obi_we;
            addr_q  <= {obi_addr[11:2], 2'b00};
            wdata_q <= obi_wdata;
            if (bad_access) st <= S_ERR;
            else            st <= S_REQ;
          end
        end
        S_ERR: begin
          obi_rvalid <= 1'b1;
          obi_rdata  <= 32'hBAD0_0ACC;
          obi_rid    <= id_q;
          obi_err    <= 1'b1;
          st         <= S_IDLE;
        end
        S_REQ: begin
          if (csr_gnt) st <= S_WAIT;
        end
        S_WAIT: begin
          if (csr_rvalid) begin
            obi_rvalid <= 1'b1;
            obi_rdata  <= csr_rdata;
            obi_rid    <= id_q;
            obi_err    <= 1'b0;
            st         <= S_IDLE;
          end
        end
        default: st <= S_IDLE;
      endcase
    end
  end
endmodule
`default_nettype wire
