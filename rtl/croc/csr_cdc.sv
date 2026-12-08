// csr_cdc.sv: 2-phase toggle-handshake clock-domain crossing for single-outstanding
// CRAC CSR transactions (clk_cpu <-> clk_core) plus 2-FF IRQ synchronizer.
`default_nettype none
module csr_cdc #(
  parameter bit ASYNC_CDC = 1'b1
) (
  // CPU clock domain (e.g., Croc @ 50 MHz)
  input  wire logic        clk_cpu,
  input  wire logic        rst_cpu_n,
  input  wire logic        m_req,
  output logic             m_gnt,
  input  wire logic        m_we,
  input  wire logic [11:0] m_addr,
  input  wire logic [31:0] m_wdata,
  output logic             m_rvalid,
  output logic [31:0]      m_rdata,
  output logic             cpu_irq,

  // GPU core clock domain (e.g., CRAC @ 80 MHz)
  input  wire logic        clk_core,
  input  wire logic        rst_core_n,
  output logic             s_req,
  input  wire logic        s_gnt,
  output logic             s_we,
  output logic [11:0]      s_addr,
  output logic [31:0]      s_wdata,
  input  wire logic        s_rvalid,
  input  wire logic [31:0] s_rdata,
  input  wire logic        core_irq
);
  generate if (ASYNC_CDC) begin : g_async
    // CPU-side request registers (stable while pend == 1)
    logic        pend;
    logic        req_tog;
    logic        cmd_we;
    logic [11:0] cmd_addr;
    logic [31:0] cmd_wdata;

    // Core-side response registers (stable after ack_tog updates until next req_tog)
    logic        ack_tog;
    logic [31:0] rsp_rdata;

    logic req_sync, ack_sync;
    sync2 u_req_sync (.clk(clk_core), .rst_n(rst_core_n), .d(req_tog), .q(req_sync));
    sync2 u_ack_sync (.clk(clk_cpu),  .rst_n(rst_cpu_n),  .d(ack_tog), .q(ack_sync));
    sync2 u_irq_sync (.clk(clk_cpu),  .rst_n(rst_cpu_n),  .d(core_irq), .q(cpu_irq));

    assign m_gnt = m_req && !pend && (req_tog == ack_sync);

    always_ff @(posedge clk_cpu or negedge rst_cpu_n) begin
      if (!rst_cpu_n) begin
        pend      <= 1'b0;
        req_tog   <= 1'b0;
        cmd_we    <= 1'b0;
        cmd_addr  <= 12'd0;
        cmd_wdata <= 32'd0;
        m_rvalid  <= 1'b0;
        m_rdata   <= 32'd0;
      end else begin
        m_rvalid <= 1'b0;
        if (m_gnt) begin
          pend      <= 1'b1;
          req_tog   <= ~req_tog;
          cmd_we    <= m_we;
          cmd_addr  <= m_addr;
          cmd_wdata <= m_wdata;
        end else if (pend && (ack_sync == req_tog)) begin
          pend     <= 1'b0;
          m_rvalid <= 1'b1;
          m_rdata  <= rsp_rdata;
        end
      end
    end

    localparam logic [1:0]
      C_IDLE = 2'd0,
      C_REQ  = 2'd1,
      C_WAIT = 2'd2;
    logic [1:0] cst;

    assign s_req   = (cst == C_REQ);
    assign s_we    = cmd_we;
    assign s_addr  = cmd_addr;
    assign s_wdata = cmd_wdata;

    always_ff @(posedge clk_core or negedge rst_core_n) begin
      if (!rst_core_n) begin
        cst       <= C_IDLE;
        ack_tog   <= 1'b0;
        rsp_rdata <= 32'd0;
      end else begin
        case (cst)
          C_IDLE: begin
            if (req_sync != ack_tog) cst <= C_REQ;
          end
          C_REQ: begin
            if (s_gnt) cst <= C_WAIT;
          end
          C_WAIT: begin
            if (s_rvalid) begin
              rsp_rdata <= s_rdata;
              ack_tog   <= req_sync;
              cst       <= C_IDLE;
            end
          end
          default: cst <= C_IDLE;
        endcase
      end
    end
  end else begin : g_sync
    assign s_req    = m_req;
    assign m_gnt    = s_gnt;
    assign s_we     = m_we;
    assign s_addr   = m_addr;
    assign s_wdata  = m_wdata;
    assign m_rvalid = s_rvalid;
    assign m_rdata  = s_rdata;
    assign cpu_irq  = core_irq;
    logic unused_cdc;
    assign unused_cdc = ^{clk_cpu, rst_cpu_n, clk_core, rst_core_n};
  end endgenerate
endmodule
`default_nettype wire
