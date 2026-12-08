// crac_user_domain.sv: Croc user_domain integration wrapper hooking CRAC's crac_croc_top
// into Croc's OBI user subordinate demux (0x2000_1000..0x2000_1FFF) + fast IRQ 0 (CVE2 IRQ 20).
// Also includes a passive OBI protocol checker on the crac_croc_top subordinate port.
`default_nettype none
module crac_user_domain import user_pkg::*; import croc_pkg::*; #(
  parameter int unsigned GpioCount       = 16,
  parameter int unsigned NumExternalIrqs = 4,
  parameter bit          FULL_FEATURES   = 1'b0,
  parameter int          STAGE           = 0
) (
  // Croc CPU clock domain
  input  wire logic                        clk_i,
  input  wire logic                        ref_clk_i,
  input  wire logic                        rst_ni,
  input  wire logic                        testmode_i,

  input  sbr_obi_req_t                     user_sbr_obi_req_i,
  output sbr_obi_rsp_t                     user_sbr_obi_rsp_o,

  output mgr_obi_req_t                     user_mgr_obi_req_o,
  input  mgr_obi_rsp_t                     user_mgr_obi_rsp_i,

  input  wire logic [GpioCount-1:0]        gpio_in_sync_i,
  output logic [NumExternalIrqs-1:0]       interrupts_o,

  // GPU core & pixel domains
  input  wire logic                        clk_core,
  input  wire logic                        rst_core_n,
  input  wire logic                        clk_pix,
  input  wire logic                        rst_pix_n,
  input  wire logic                        croc_rst_strap,

  // GPU QSPI & debug pins
  output logic                             mem_ready,
  output logic                             boot_done,
  output logic                             qspi_sck,
  output logic [2:0]                       qspi_cs_n,
  output logic [3:0]                       qspi_sd_o,
  output logic [3:0]                       qspi_sd_oe,
  input  wire logic [3:0]                  qspi_sd_i,
  output logic                             dbg_frame_done,
  output logic                             dbg_underrun,

  // Passive OBI monitor counters
  output logic [31:0]                      obi_txns,
  output logic [31:0]                      obi_reads,
  output logic [31:0]                      obi_writes,
  output logic [31:0]                      obi_errs,
  output logic [31:0]                      obi_same_cyc_gnt_rvalid,
  output logic [31:0]                      obi_proto_errs,
  output logic [31:0]                      irq_rises
);
  // No user manager port used
  assign user_mgr_obi_req_o = '0;

  // User subordinate demux (mirrors Croc's rtl/user_domain.sv)
  sbr_obi_req_t [NumDemuxSbr-1:0] all_user_sbr_obi_req;
  sbr_obi_rsp_t [NumDemuxSbr-1:0] all_user_sbr_obi_rsp;

  sbr_obi_req_t user_error_obi_req;
  sbr_obi_rsp_t user_error_obi_rsp;
  sbr_obi_req_t user_design_obi_req;
  sbr_obi_rsp_t user_design_obi_rsp;

  assign user_error_obi_req               = all_user_sbr_obi_req[UserError];
  assign all_user_sbr_obi_rsp[UserError]  = user_error_obi_rsp;
  assign user_design_obi_req              = all_user_sbr_obi_req[UserDesign];
  assign all_user_sbr_obi_rsp[UserDesign] = user_design_obi_rsp;

  logic [cf_math_pkg::idx_width(NumDemuxSbr)-1:0] user_idx;

  addr_decode #(
    .NoIndices ( NumDemuxSbr                    ),
    .NoRules   ( $size(UserAddrMap)             ),
    .addr_t    ( logic[SbrObiCfg.DataWidth-1:0] ),
    .rule_t    ( addr_map_rule_t                ),
    .Napot     ( 1'b0                           )
  ) i_addr_decode_periphs (
    .addr_i           ( user_sbr_obi_req_i.a.addr ),
    .addr_map_i       ( UserAddrMap               ),
    .idx_o            ( user_idx                  ),
    .dec_valid_o      (),
    .dec_error_o      (),
    .en_default_idx_i ( 1'b1      ),
    .default_idx_i    ( UserError )
  );

  obi_demux #(
    .ObiCfg      ( SbrObiCfg     ),
    .obi_req_t   ( sbr_obi_req_t ),
    .obi_rsp_t   ( sbr_obi_rsp_t ),
    .NumMgrPorts ( NumDemuxSbr   ),
    .NumMaxTrans ( 2             )
  ) i_obi_demux (
    .clk_i,
    .rst_ni,
    .sbr_port_select_i ( user_idx             ),
    .sbr_port_req_i    ( user_sbr_obi_req_i   ),
    .sbr_port_rsp_o    ( user_sbr_obi_rsp_o   ),
    .mgr_ports_req_o   ( all_user_sbr_obi_req ),
    .mgr_ports_rsp_i   ( all_user_sbr_obi_rsp )
  );

  // CRAC GPU + Croc OBI/CDC bridge at 0x2000_1000..0x2000_1FFF
  logic cpu_irq, gpu_irq;
  logic hs_n, vs_n, de;
  logic [5:0] rgb;
  logic [71:0] ids;

  assign user_design_obi_rsp.r.r_optional = 1'b0;

  localparam bit USE_MANUAL = (STAGE == 0);
  localparam bit ALL        = USE_MANUAL && FULL_FEATURES;

  crac_croc_top #(
    .T_PU_US     ( 1                       ),
    .BOOT_EN     ( 1'b0                    ),
    .CMDPROC_EN  ( USE_MANUAL              ),
    .COPY_EN     ( ALL                     ),
    .COMPUTE_EN  ( ALL                     ),
    .RT_EN       ( ALL                     ),
    .RT_FRAME_EN ( ALL                     ),
    .OVERLAY_EN  ( ALL                     ),
    .STAGE       ( STAGE                   ),
    .BASE_ADDR   ( 32'h2000_1000           ),
    .ID_W        ( SbrObiCfg.IdWidth       ),
    .ASYNC_CDC   ( 1'b1                    )
  ) u_crac (
    .clk_cpu        ( clk_i                         ),
    .rst_cpu_n      ( rst_ni                        ),
    .croc_rst_strap ( croc_rst_strap                ),
    .obi_req        ( user_design_obi_req.req       ),
    .obi_gnt        ( user_design_obi_rsp.gnt       ),
    .obi_we         ( user_design_obi_req.a.we      ),
    .obi_be         ( user_design_obi_req.a.be      ),
    .obi_addr       ( user_design_obi_req.a.addr    ),
    .obi_wdata      ( user_design_obi_req.a.wdata   ),
    .obi_aid        ( user_design_obi_req.a.aid     ),
    .obi_rvalid     ( user_design_obi_rsp.rvalid    ),
    .obi_rdata      ( user_design_obi_rsp.r.rdata   ),
    .obi_rid        ( user_design_obi_rsp.r.rid     ),
    .obi_err        ( user_design_obi_rsp.r.err     ),
    .cpu_irq        ( cpu_irq                       ),
    .clk_core, .rst_core_n, .clk_pix, .rst_pix_n,
    .spi_req(1'b0), .spi_gnt(), .spi_we(1'b0), .spi_addr(12'd0), .spi_wdata(32'd0),
    .spi_rvalid(), .spi_rdata(), .gpu_irq,
    .mem_ready, .boot_done,
    .force_bars(1'b0), .btn_pause(1'b0), .btn_step(1'b0), .btn_next(1'b0),
    .pad_latch(), .pad_clk(), .pad_data(1'b1),
    .qspi_sck, .qspi_cs_n, .qspi_sd_o, .qspi_sd_oe, .qspi_sd_i,
    .qspi1_sck(), .qspi1_cs_n(), .qspi1_sd_o(), .qspi1_sd_oe(), .qspi1_sd_i(4'd0),
    .vga_hs_n(hs_n), .vga_vs_n(vs_n), .vga_de(de), .vga_rgb(rgb),
    .dbg_ids(ids), .dbg_frame_done, .dbg_underrun
  );

  // Route CRAC CPU IRQ into Croc external interrupt 0 (maps to CVE2 fast IRQ 4 = mip[20]).
  assign interrupts_o = {{(NumExternalIrqs-1){1'b0}}, cpu_irq};

  // Error subordinate for addresses outside UserAddrMap
  obi_err_sbr #(
    .ObiCfg      ( SbrObiCfg     ),
    .obi_req_t   ( sbr_obi_req_t ),
    .obi_rsp_t   ( sbr_obi_rsp_t ),
    .NumMaxTrans ( 1             ),
    .RspData     ( 32'hBADCAB1E  )
  ) i_user_err (
    .clk_i,
    .rst_ni,
    .testmode_i ( testmode_i         ),
    .obi_req_i  ( user_error_obi_req ),
    .obi_rsp_o  ( user_error_obi_rsp )
  );

  // Passive OBI protocol monitor on user_design_obi_{req,rsp}
  logic                       pending_q;
  logic [SbrObiCfg.IdWidth-1:0] pending_id_q;
  logic                       stall_q;
  sbr_obi_a_chan_t            stall_a_q;
  logic                       irq_prev_q;

  wire obi_hs  = user_design_obi_req.req && user_design_obi_rsp.gnt;
  wire obi_rsp = user_design_obi_rsp.rvalid;

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      pending_q               <= 1'b0;
      pending_id_q            <= '0;
      stall_q                 <= 1'b0;
      stall_a_q               <= '0;
      irq_prev_q              <= 1'b0;
      obi_txns                <= 32'd0;
      obi_reads               <= 32'd0;
      obi_writes              <= 32'd0;
      obi_errs                <= 32'd0;
      obi_same_cyc_gnt_rvalid <= 32'd0;
      obi_proto_errs          <= 32'd0;
      irq_rises               <= 32'd0;
    end else begin
      irq_prev_q <= cpu_irq;
      if (cpu_irq && !irq_prev_q) irq_rises <= irq_rises + 32'd1;

      // Check A-channel stability while req && !gnt
      if (stall_q) begin
        if (!user_design_obi_req.req || (user_design_obi_req.a !== stall_a_q)) begin
          $display("[OBI_MON] ERROR: A-channel changed while stalled (req=%0b)", user_design_obi_req.req);
          obi_proto_errs <= obi_proto_errs + 32'd1;
        end
      end
      stall_q   <= user_design_obi_req.req && !user_design_obi_rsp.gnt;
      stall_a_q <= user_design_obi_req.a;

      // Check R-channel matching
      if (obi_rsp) begin
        if (!pending_q) begin
          $display("[OBI_MON] ERROR: rvalid with no outstanding transaction");
          obi_proto_errs <= obi_proto_errs + 32'd1;
        end else if (user_design_obi_rsp.r.rid !== pending_id_q) begin
          $display("[OBI_MON] ERROR: rid mismatch got=%0h exp=%0h",
                   user_design_obi_rsp.r.rid, pending_id_q);
          obi_proto_errs <= obi_proto_errs + 32'd1;
        end
        if (user_design_obi_rsp.r.err) obi_errs <= obi_errs + 32'd1;
      end

      // Check single-outstanding grant discipline + track same-cycle gnt&rvalid overlap
      if (obi_hs) begin
        if (pending_q && !obi_rsp) begin
          $display("[OBI_MON] ERROR: second gnt while previous txn still outstanding");
          obi_proto_errs <= obi_proto_errs + 32'd1;
        end
        if (pending_q && obi_rsp) begin
          obi_same_cyc_gnt_rvalid <= obi_same_cyc_gnt_rvalid + 32'd1;
        end
        pending_q    <= 1'b1;
        pending_id_q <= user_design_obi_req.a.aid;
        obi_txns     <= obi_txns + 32'd1;
        if (user_design_obi_req.a.we) obi_writes <= obi_writes + 32'd1;
        else                          obi_reads  <= obi_reads  + 32'd1;
      end else if (obi_rsp) begin
        pending_q <= 1'b0;
      end
    end
  end

  logic unused_u;
  assign unused_u = ^{ref_clk_i, user_mgr_obi_rsp_i, gpio_in_sync_i, gpu_irq, hs_n, vs_n, de, rgb, ids};
endmodule
`default_nettype wire
