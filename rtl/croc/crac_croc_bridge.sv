// crac_croc_bridge.sv: Croc coprocessor bridge into crac_top's host CSR port.
// Combines obi_to_csr (clk_cpu) + csr_cdc (clk_cpu <-> clk_core) + 2nd csr_arb
// (SPI host m0 > Croc m1) + croc_rst_strap (active-high hold-in-reset).
`default_nettype none
module crac_croc_bridge #(
  parameter logic [31:0] BASE_ADDR = 32'h2000_1000,
  parameter int          ID_W      = 4,
  parameter bit          ASYNC_CDC = 1'b1
) (
  // Croc CPU clock domain
  input  wire logic            clk_cpu,
  input  wire logic            rst_cpu_n,
  input  wire logic            croc_rst_strap, // 1 = hold Croc isolated/reset; GPU standalone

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
  output logic                 cpu_irq,

  // GPU core clock domain
  input  wire logic            clk_core,
  input  wire logic            rst_core_n,

  // External SPI/UART host CSR port (m0, higher priority)
  input  wire logic            spi_req,
  output logic                 spi_gnt,
  input  wire logic            spi_we,
  input  wire logic [11:0]     spi_addr,
  input  wire logic [31:0]     spi_wdata,
  output logic                 spi_rvalid,
  output logic [31:0]          spi_rdata,

  // Combined host CSR port to crac_top
  output logic                 gpu_req,
  input  wire logic            gpu_gnt,
  output logic                 gpu_we,
  output logic [11:0]          gpu_addr,
  output logic [31:0]          gpu_wdata,
  input  wire logic            gpu_rvalid,
  input  wire logic [31:0]     gpu_rdata,
  input  wire logic            gpu_irq
);
  logic strap_cpu, strap_core;
  sync2 u_strap_cpu  (.clk(clk_cpu),  .rst_n(rst_cpu_n),  .d(croc_rst_strap), .q(strap_cpu));
  sync2 u_strap_core (.clk(clk_core), .rst_n(rst_core_n), .d(croc_rst_strap), .q(strap_core));

  logic        cpu_csr_req, cpu_csr_gnt, cpu_csr_we, cpu_csr_rvalid;
  logic [11:0] cpu_csr_addr;
  logic [31:0] cpu_csr_wdata, cpu_csr_rdata;

  logic        obi_gnt_int;
  obi_to_csr #(.BASE_ADDR(BASE_ADDR), .ID_W(ID_W)) u_obi (
    .clk(clk_cpu), .rst_n(rst_cpu_n),
    .obi_req(obi_req && !strap_cpu), .obi_gnt(obi_gnt_int), .obi_we, .obi_be, .obi_addr, .obi_wdata, .obi_aid,
    .obi_rvalid, .obi_rdata, .obi_rid, .obi_err,
    .csr_req(cpu_csr_req), .csr_gnt(cpu_csr_gnt), .csr_we(cpu_csr_we),
    .csr_addr(cpu_csr_addr), .csr_wdata(cpu_csr_wdata),
    .csr_rvalid(cpu_csr_rvalid), .csr_rdata(cpu_csr_rdata)
  );
  assign obi_gnt = obi_gnt_int && !strap_cpu;

  logic        core_croc_req, core_croc_gnt, core_croc_we, core_croc_rvalid;
  logic [11:0] core_croc_addr;
  logic [31:0] core_croc_wdata, core_croc_rdata;
  logic        raw_cpu_irq;

  csr_cdc #(.ASYNC_CDC(ASYNC_CDC)) u_cdc (
    .clk_cpu, .rst_cpu_n,
    .m_req(cpu_csr_req), .m_gnt(cpu_csr_gnt), .m_we(cpu_csr_we),
    .m_addr(cpu_csr_addr), .m_wdata(cpu_csr_wdata),
    .m_rvalid(cpu_csr_rvalid), .m_rdata(cpu_csr_rdata),
    .cpu_irq(raw_cpu_irq),
    .clk_core, .rst_core_n,
    .s_req(core_croc_req), .s_gnt(core_croc_gnt), .s_we(core_croc_we),
    .s_addr(core_croc_addr), .s_wdata(core_croc_wdata),
    .s_rvalid(core_croc_rvalid), .s_rdata(core_croc_rdata),
    .core_irq(gpu_irq)
  );
  assign cpu_irq = raw_cpu_irq && !strap_cpu;

  logic [31:0] arb_rdata;
  csr_arb u_host_arb (
    .clk(clk_core), .rst_n(rst_core_n),
    .m0_req(spi_req), .m0_we(spi_we), .m0_addr(spi_addr), .m0_wdata(spi_wdata),
    .m0_gnt(spi_gnt), .m0_rvalid(spi_rvalid),
    .m1_req(core_croc_req && !strap_core), .m1_we(core_croc_we),
    .m1_addr(core_croc_addr), .m1_wdata(core_croc_wdata),
    .m1_gnt(core_croc_gnt), .m1_rvalid(core_croc_rvalid),
    .rdata(arb_rdata),
    .s_req(gpu_req), .s_we(gpu_we), .s_addr(gpu_addr), .s_wdata(gpu_wdata),
    .s_gnt(gpu_gnt), .s_rvalid(gpu_rvalid), .s_rdata(gpu_rdata)
  );
  assign spi_rdata       = arb_rdata;
  assign core_croc_rdata = arb_rdata;
endmodule
`default_nettype wire
