// tb_croc_real.sv: Full real-Croc SoC (CVE2 + obi_xbar + bootrom + SRAM + JTAG DM) integrated
// with CRAC GPU (crac_croc_top via crac_user_domain) and QSPI fakes under Verilator --timing.
`timescale 1ns/1ps
`default_nettype none
module tb_croc_real #(
  parameter int unsigned GpioCount     = 32,
  parameter bit          FULL_FEATURES = 1'b0,
  parameter int          STAGE         = 0
);
  import croc_pkg::*;
  import tb_croc_pkg::*;

  // Croc VIP clocks, reset, JTAG, UART, GPIO
  logic rst_n, sys_clk, ref_clk;
  logic jtag_tck, jtag_trst_n, jtag_tms, jtag_tdi, jtag_tdo;
  logic uart_rx, uart_tx;
  logic [GpioCount-1:0] gpio_in, gpio_out, gpio_out_en;

  croc_vip #(.GpioCount(GpioCount)) i_vip (
    .rst_no        ( rst_n       ),
    .sys_clk_o     ( sys_clk     ),
    .ref_clk_o     ( ref_clk     ),
    .jtag_tck_o    ( jtag_tck    ),
    .jtag_trst_no  ( jtag_trst_n ),
    .jtag_tms_o    ( jtag_tms    ),
    .jtag_tdi_o    ( jtag_tdi    ),
    .jtag_tdo_i    ( jtag_tdo    ),
    .uart_rx_o     ( uart_rx     ),
    .uart_tx_i     ( uart_tx     ),
    .gpio_out_en_i ( gpio_out_en ),
    .gpio_out_i    ( gpio_out    ),
    .gpio_in_o     ( gpio_in     )
  );

  // Async GPU core (50 MHz) & VGA pixel (25.175 MHz) clocks (vs Croc sys_clk = 20 MHz)
  logic clk_core = 1'b0, clk_pix = 1'b0;
  always #10.0   clk_core = ~clk_core;
  always #19.875 clk_pix  = ~clk_pix;

  logic synced_rst_n, rst_core_n, rst_pix_n;
  rstgen i_rstgen (
    .clk_i       ( sys_clk      ),
    .rst_ni      ( rst_n        ),
    .test_mode_i ( 1'b0         ),
    .rst_no      ( synced_rst_n ),
    .init_no     ()
  );
  rst_sync u_rcore (.clk(clk_core), .arst_n(rst_n), .rst_n(rst_core_n));
  rst_sync u_rpix  (.clk(clk_pix),  .arst_n(rst_n), .rst_n(rst_pix_n));

  // Croc domain <-> CRAC user domain OBI & IRQs
  sbr_obi_req_t user_sbr_obi_req;
  sbr_obi_rsp_t user_sbr_obi_rsp;
  mgr_obi_req_t user_mgr_obi_req;
  mgr_obi_rsp_t user_mgr_obi_rsp;

  localparam int unsigned NumExternalIrqs = 4;
  logic [NumExternalIrqs-1:0] interrupts;
  logic [GpioCount-1:0]       gpio_in_sync;
  logic                       core_busy;

  croc_domain #(
    .GpioCount       ( GpioCount       ),
    .NumExternalIrqs ( NumExternalIrqs )
  ) i_croc (
    .clk_i              ( sys_clk          ),
    .rst_ni             ( synced_rst_n     ),
    .ref_clk_i          ( ref_clk          ),
    .testmode_i         ( 1'b0             ),
    .jtag_tck_i         ( jtag_tck         ),
    .jtag_tdi_i         ( jtag_tdi         ),
    .jtag_tdo_o         ( jtag_tdo         ),
    .jtag_tms_i         ( jtag_tms         ),
    .jtag_trst_ni       ( jtag_trst_n      ),
    .uart_rx_i          ( uart_rx          ),
    .uart_tx_o          ( uart_tx          ),
    .gpio_i             ( gpio_in          ),
    .gpio_o             ( gpio_out         ),
    .gpio_out_en_o      ( gpio_out_en      ),
    .gpio_in_sync_o     ( gpio_in_sync     ),
    .user_sbr_obi_req_o ( user_sbr_obi_req ),
    .user_sbr_obi_rsp_i ( user_sbr_obi_rsp ),
    .user_mgr_obi_req_i ( user_mgr_obi_req ),
    .user_mgr_obi_rsp_o ( user_mgr_obi_rsp ),
    .interrupts_i       ( interrupts       ),
    .core_busy_o        ( core_busy        )
  );

  logic       mem_ready, boot_done, sck, frame_done, underrun;
  logic [2:0] cs_n;
  logic [3:0] sd_o, sd_oe, sd_i;
  logic [31:0] obi_txns, obi_reads, obi_writes, obi_errs, obi_same_cyc_gnt_rvalid, obi_proto_errs, irq_rises;

  crac_user_domain #(
    .GpioCount       ( GpioCount       ),
    .NumExternalIrqs ( NumExternalIrqs ),
    .FULL_FEATURES   ( FULL_FEATURES   ),
    .STAGE           ( STAGE           )
  ) i_user (
    .clk_i              ( sys_clk          ),
    .ref_clk_i          ( ref_clk          ),
    .rst_ni             ( synced_rst_n     ),
    .testmode_i         ( 1'b0             ),
    .user_sbr_obi_req_i ( user_sbr_obi_req ),
    .user_sbr_obi_rsp_o ( user_sbr_obi_rsp ),
    .user_mgr_obi_req_o ( user_mgr_obi_req ),
    .user_mgr_obi_rsp_i ( user_mgr_obi_rsp ),
    .gpio_in_sync_i     ( gpio_in_sync     ),
    .interrupts_o       ( interrupts       ),
    .clk_core, .rst_core_n, .clk_pix, .rst_pix_n,
    .croc_rst_strap     ( 1'b0             ),
    .mem_ready, .boot_done,
    .qspi_sck(sck), .qspi_cs_n(cs_n), .qspi_sd_o(sd_o), .qspi_sd_oe(sd_oe), .qspi_sd_i(sd_i),
    .dbg_frame_done(frame_done), .dbg_underrun(underrun),
    .obi_txns, .obi_reads, .obi_writes, .obi_errs,
    .obi_same_cyc_gnt_rvalid, .obi_proto_errs, .irq_rises
  );

  // QSPI Flash + PSRAM A (1 MiB) + PSRAM B (64 KiB)
  logic [3:0] fo, foe, ao, aoe, bo, boe;
  qspi_fake #(.KIND(1), .AW(16)) u_f (.clk(clk_core), .sck, .cs_n(cs_n[0]), .din(sd_o), .dout(fo), .doe(foe));
  qspi_fake #(.KIND(0), .AW(20)) u_a (.clk(clk_core), .sck, .cs_n(cs_n[1]), .din(sd_o), .dout(ao), .doe(aoe));
  qspi_fake #(.KIND(0), .AW(16)) u_b (.clk(clk_core), .sck, .cs_n(cs_n[2]), .din(sd_o), .dout(bo), .doe(boe));
  assign sd_i = (foe & fo) | (aoe & ao) | (boe & bo);

  // Cycle counters & underrun sticky tracker
  logic [31:0] core_cyc, cpu_cyc;
  logic        underrun_sticky;
  always_ff @(posedge clk_core or negedge rst_core_n) begin
    if (!rst_core_n) begin
      core_cyc        <= 32'd0;
      underrun_sticky <= 1'b0;
    end else begin
      core_cyc        <= core_cyc + 32'd1;
      if (underrun) underrun_sticky <= 1'b1;
    end
  end
  always_ff @(posedge sys_clk or negedge synced_rst_n) begin
    if (!synced_rst_n) cpu_cyc <= 32'd0;
    else               cpu_cyc <= cpu_cyc + 32'd1;
  end

  // Runtime options
  string binary_path = "";
  string mem_a_path  = "";
  bit    dump_fb     = 1'b0;
  bit    dump_rt     = 1'b0;
  bit    jtag_sba_ck = 1'b0;
  bit    jtag_stress = 1'b0;
  int    max_us      = 50000;
  int    frame_cnt   = 0;

  initial begin
    for (int i = 0; i < (1 << 20); i++) u_a.mem[i] = 8'h00;
    if ($value$plusargs("mem_a=%s", mem_a_path) && mem_a_path.len() > 0) begin
      $display("[TB] Preloading PSRAM A from %s", mem_a_path);
      $readmemh(mem_a_path, u_a.mem);
    end
    void'($value$plusargs("binary=%s", binary_path));
    void'($value$plusargs("dump_fb=%d", dump_fb));
    void'($value$plusargs("dump_rt=%d", dump_rt));
    void'($value$plusargs("jtag_sba_check=%d", jtag_sba_ck));
    void'($value$plusargs("jtag_sba_stress=%d", jtag_stress));
    void'($value$plusargs("max_us=%d", max_us));
  end

  always @(posedge clk_core) begin
    if (dump_fb && frame_done) begin
      if (i_user.u_crac.u_gpu.u_core.front)
        $writememh("frame_0.mem", u_a.mem, 32'h00000, 32'h0EFFF);
      else
        $writememh("frame_0.mem", u_a.mem, 32'h10000, 32'h1EFFF);
      frame_cnt <= frame_cnt + 1;
      $display("[TB] frame_done #%0d at %0t", frame_cnt, $time);
    end
  end

  // Main JTAG boot -> EOC -> state dump sequence
  logic [31:0] jtag_crac_id = 32'd0;
  logic [31:0] eoc_status   = 32'd0;
  logic [31:0] fw0, fw1, fw2, fw3;
  int          jtag_stress_ok = 0;
  int          jtag_stress_bad = 0;

  initial begin
    int fd;
    #ClkPeriodSys;
    #1us;
    if ($isunknown(jtag_tdo)) $fatal(1, "[JTAG] TDO is X after reset");

    i_vip.jtag_init();

    // Optional JTAG SBA direct read of CRAC_ID through Croc dm_obi_top -> obi_xbar -> user_domain -> crac_croc_bridge
    if (jtag_sba_ck) begin
      wait (mem_ready);
      i_vip.jtag_read_reg32(32'h2000_1000, jtag_crac_id);
      $display("[TB] JTAG SBA CRAC_ID = 0x%08x", jtag_crac_id);
    end

    if (binary_path.len() == 0) $fatal(1, "[TB] +binary=<hex> required");
    i_vip.jtag_load_hex(binary_path);

    // Wake CVE2 from bootrom WFI via CLINT msip (exact Croc boot flow)
    $display("@%0t | [TB] Waking CVE2 via CLINT msip", $time);
    i_vip.jtag_write_reg32(ClintBaseAddr, 32'h1);

    // Optional concurrent JTAG SBA reads while CVE2 is actively hammering CRAC CSRs
    // (exercises multi-manager OBI xbar contention + aid/rid routing + backpressure)
    if (jtag_stress) begin
      fork
        begin
          logic [31:0] sba_val;
          for (int k = 0; k < 24; k++) begin
            if (i_croc.i_soc_ctrl.core_status_q[0] === 1'b1) break;
            i_vip.jtag_read_reg32(32'h2000_1000, sba_val, 2);
            if (sba_val === 32'h4352_4143) jtag_stress_ok++;
            else                           jtag_stress_bad++;
          end
        end
      join_none
    end

    // Wait for EOC (bootrom _eoc writes (ret << 1) | 1 to SOC_CTRL.CORESTATUS)
    fork
      begin
        wait (i_croc.i_soc_ctrl.core_status_q[0] === 1'b1);
        eoc_status = i_croc.i_soc_ctrl.core_status_q;
      end
      begin
        repeat (max_us) #1us;
        $display("[TB] TIMEOUT after %0d us (core_cyc=%0d cpu_cyc=%0d obi_txns=%0d)",
                 max_us, core_cyc, cpu_cyc, obi_txns);
        $fatal(1, "[TB] Simulation timeout");
      end
    join_any
    disable fork;

    repeat (20) @(posedge sys_clk);

    // Read CRAC firmware status words from Croc SRAM bank 1 (0x1000_0FF0..0x1000_0FFC)
    fw0 = i_croc.gen_sram_bank[1].i_sram.i_tc_sram.sram[508];
    fw1 = i_croc.gen_sram_bank[1].i_sram.i_tc_sram.sram[509];
    fw2 = i_croc.gen_sram_bank[1].i_sram.i_tc_sram.sram[510];
    fw3 = i_croc.gen_sram_bank[1].i_sram.i_tc_sram.sram[511];

    if (dump_rt) begin
      $writememh("fb0.mem", u_a.mem, 32'h00000, 32'h0EFFF);
      $writememh("ovl.mem", u_a.mem, 32'hC0000, 32'hC77FF);
    end

    fd = $fopen("results.json", "w");
    $fwrite(fd, "{\n");
    $fwrite(fd, "  \"eoc_status\": %0d,\n", eoc_status);
    $fwrite(fd, "  \"exit_code\": %0d,\n", eoc_status >> 1);
    $fwrite(fd, "  \"jtag_crac_id\": %0d,\n", jtag_crac_id);
    $fwrite(fd, "  \"jtag_stress_ok\": %0d,\n", jtag_stress_ok);
    $fwrite(fd, "  \"jtag_stress_bad\": %0d,\n", jtag_stress_bad);
    $fwrite(fd, "  \"fw0\": %0d,\n", fw0);
    $fwrite(fd, "  \"fw1\": %0d,\n", fw1);
    $fwrite(fd, "  \"sentinel\": %0d,\n", fw2);
    $fwrite(fd, "  \"fw3\": %0d,\n", fw3);
    $fwrite(fd, "  \"core_cyc\": %0d,\n", core_cyc);
    $fwrite(fd, "  \"cpu_cyc\": %0d,\n", cpu_cyc);
    $fwrite(fd, "  \"frame_cnt\": %0d,\n", frame_cnt);
    $fwrite(fd, "  \"underrun\": %0d,\n", underrun_sticky);
    $fwrite(fd, "  \"obi_txns\": %0d,\n", obi_txns);
    $fwrite(fd, "  \"obi_reads\": %0d,\n", obi_reads);
    $fwrite(fd, "  \"obi_writes\": %0d,\n", obi_writes);
    $fwrite(fd, "  \"obi_errs\": %0d,\n", obi_errs);
    $fwrite(fd, "  \"obi_same_cyc_gnt_rvalid\": %0d,\n", obi_same_cyc_gnt_rvalid);
    $fwrite(fd, "  \"obi_proto_errs\": %0d,\n", obi_proto_errs);
    $fwrite(fd, "  \"irq_rises\": %0d\n", irq_rises);
    $fwrite(fd, "}\n");
    $fclose(fd);

    $display("[TB] EOC exit=%0d sentinel=0x%08x obi_txns=%0d obi_errs=%0d proto_errs=%0d irq_rises=%0d",
             eoc_status >> 1, fw2, obi_txns, obi_errs, obi_proto_errs, irq_rises);
    $finish;
  end
endmodule
`default_nettype wire
