// tb_chip_vsim.sv: Verilator (--binary --timing) Stage A full-chip run: crac_top + qspi_fake
// memories + a SNES pad model. Power-up -> boot FSM loads image.mem (flash offset 0) ->
// geometry engine -> raster -> scanout. No CSR host traffic at all.
// pad_script.mem[f] = buttons (1 = pressed) shown on the pad while geometry frame f is set up.
// Logs: "pose <frame> <present> <buttons>" for every geometry pose update, frame_<n>.mem per
// rendered frame, "boot <status>" when boot_done rises, "pal <96 bits>" at the end.
`timescale 1ns/1ps
`default_nettype none
module tb_chip_vsim;
  parameter int NFRAMES = 3;
  parameter bit PAD_CONNECTED = 1'b1;
  parameter int HANDOVER_AT = 0;          // > 0: after this many frames the host clears CTRL.geom_en
                                          // and the feeder plays bake.mem (RAM A 0x60000)
  parameter int FLIP_AT = 0;              // > 0: after this many frames preload table1.mem @ 0x3E200 and flip TABLE_SEL
  parameter logic [31:0] FLIP_OBJ_CTRL = 32'h0000_0D01;
  parameter bit STAGE_B_EN = 1'b1;
  parameter bit ASSERT_NO_UNDERRUN = 1'b0;
  parameter int STAGE = 0;                // crac_pkg::STAGE_* profile on crac_top
  parameter int N_INIT = 0;               // > 0: host writes host_init.mem (addr, data pairs) right after reset
  logic clk_core = 1'b0, clk_pix = 1'b0, rst_n = 1'b0;
  always #10     clk_core = ~clk_core;
  always #19.875 clk_pix  = ~clk_pix;
  logic rst_core_n, rst_pix_n;
  rst_sync u_rc (.clk(clk_core), .arst_n(rst_n), .rst_n(rst_core_n));
  rst_sync u_rp (.clk(clk_pix),  .arst_n(rst_n), .rst_n(rst_pix_n));

  logic        sck, hs_n, vs_n, de, frame_done, boot_done, mem_ready, latch, pclk, pdata;
  logic [2:0]  cs_n;
  logic [3:0]  sd_o, sd_oe, sd_i, fo, foe, ao, aoe, bo, boe;
  logic [5:0]  rgb;
  logic        h_req = 1'b0, h_gnt, h_rvalid;
  logic [11:0] h_addr = '0;
  logic [31:0] h_wdata = '0;

  crac_top #(.PAD_HALF(20), .PAD_POLL(3000), .ASSERT_NO_UNDERRUN(ASSERT_NO_UNDERRUN), .STAGE_B_EN(STAGE_B_EN),
             .STAGE(STAGE)) dut (.clk_core, .rst_core_n, .clk_pix, .rst_pix_n,
    .host_req(h_req), .host_gnt(h_gnt), .host_we(1'b1), .host_addr(h_addr), .host_wdata(h_wdata), .host_rvalid(h_rvalid),
    .host_rdata(), .irq(), .ext_req(), .ext_we(), .ext_addr(), .ext_wdata(), .ext_rdata(32'd0),
    .p4_req_valid(1'b0), .p4_req_ready(), .p4_req_we(1'b0), .p4_req_addr(25'd0), .p4_req_len(8'd0),
    .p4_wdata(8'd0), .p4_wready(), .p4_rvalid(), .p4_done(), .mem_rdata(), .mem_ready, .boot_done,
    .force_bars(1'b0), .btn_pause(1'b0), .btn_step(1'b0), .btn_next(1'b0),
    .pad_latch(latch), .pad_clk(pclk), .pad_data(pdata),
    .qspi_sck(sck), .qspi_cs_n(cs_n), .qspi_sd_o(sd_o), .qspi_sd_oe(sd_oe), .qspi_sd_i(sd_i),
    .qspi1_sck(), .qspi1_cs_n(), .qspi1_sd_o(), .qspi1_sd_oe(), .qspi1_sd_i(4'd0),
    .vga_hs_n(hs_n), .vga_vs_n(vs_n), .vga_de(de), .vga_rgb(rgb),
    .dbg_ids(), .dbg_frame_done(frame_done), .dbg_underrun());

  qspi_fake #(.KIND(1), .AW(19)) u_f (.clk(clk_core), .sck, .cs_n(cs_n[0]), .din(sd_o), .dout(fo), .doe(foe));
  qspi_fake #(.KIND(0), .AW(19)) u_a (.clk(clk_core), .sck, .cs_n(cs_n[1]), .din(sd_o), .dout(ao), .doe(aoe));
  qspi_fake #(.KIND(0), .AW(19)) u_b (.clk(clk_core), .sck, .cs_n(cs_n[2]), .din(sd_o), .dout(bo), .doe(boe));
  assign sd_i = (foe & fo) | (aoe & ao) | (boe & bo);
  initial $readmemh("image.mem", u_f.mem);
  initial if (HANDOVER_AT > 0) $readmemh("bake.mem", u_a.mem, 32'h60000);
  initial if (FLIP_AT > 0)     $readmemh("table1.mem", u_a.mem, 32'h3E200);

  task automatic host_write(input logic [11:0] a, input logic [31:0] d);
    @(negedge clk_core); h_req = 1'b1; h_addr = a; h_wdata = d;
    while (!h_gnt) @(negedge clk_core);
    @(negedge clk_core); h_req = 1'b0;
    while (!h_rvalid) @(negedge clk_core);
  endtask
  logic [31:0] init_mem [0:63];
  initial if (N_INIT > 0) begin
    $readmemh("host_init.mem", init_mem);
    wait (rst_core_n);
    for (int i = 0; i < N_INIT; i++) host_write(init_mem[2 * i][11:0], init_mem[2 * i + 1]);
    $fwrite(fd, "host_init %0d at %0t\n", N_INIT, $time); $fflush(fd);
  end
  initial if (HANDOVER_AT > 0) begin
    wait (nframe == HANDOVER_AT);
    host_write(12'h06C, 32'h106_0000);             // FEED_BASE
    host_write(12'h008, 32'h00FF_0035);            // CTRL: run, geom_en = 0
    $fwrite(fd, "handover at %0t\n", $time); $fflush(fd);
  end
  initial if (FLIP_AT > 0) begin
    wait (nframe == FLIP_AT);
    host_write(12'h260, FLIP_OBJ_CTRL);            // CSR_OBJ_CTRL: set table_sel_next=1 (latched at next vsync)
    $fwrite(fd, "flip at %0t obj_ctrl %08x\n", $time, FLIP_OBJ_CTRL); $fflush(fd);
  end

  // ---------------- SNES pad: 16-bit shift register, active-low, bits 12..15 read 1
  logic [11:0] script [0:63];
  initial $readmemh("pad_script.mem", script);
  integer gframe = 0;
  logic [15:0] sr = 16'hFFFF;
  logic pclk_q = 1'b1;
  always @(posedge clk_core) begin
    pclk_q <= pclk;
    if (latch) sr <= {4'hF, ~script[gframe]};
    else if (pclk && !pclk_q) sr <= {1'b1, sr[15:1]};
  end
  assign pdata = PAD_CONNECTED ? sr[0] : 1'b0;          // the pad cell pulls a missing pad low

  // ---------------- logs
  integer fd, nframe = 0;
  initial fd = $fopen("log.txt", "w");
  always @(posedge clk_core) begin
    if (dut.u_core.g_geom.u_geom.st == 4'd1) begin       // S_POSE
      $fwrite(fd, "pose %0d %0d %03x\n", gframe, dut.pad_present, dut.pad_btn); $fflush(fd);
      gframe <= gframe + 1;
    end
  end
  logic boot_q = 1'b0;
  always @(posedge clk_core) begin
    boot_q <= boot_done;
    if (boot_done && !boot_q) begin
      $fwrite(fd, "boot %02x at %0t\n", dut.boot_status, $time); $fflush(fd);
      if (NFRAMES == 0) begin                       // boot-only run (bad image)
        repeat (20) @(posedge clk_core);
        $fwrite(fd, "ctrl %08x\n", dut.u_core.ctrl); $fclose(fd); $finish;
      end
    end
  end
  always @(posedge clk_core) if (frame_done) begin
    if (dut.u_core.front) $writememh($sformatf("frame_%0d.mem", nframe), u_a.mem, 32'h00000, 32'h0EFFF);
    else                  $writememh($sformatf("frame_%0d.mem", nframe), u_a.mem, 32'h10000, 32'h1EFFF);
    $fwrite(fd, "frame %0d at %0t raster %0d geom %0d tsel %0d\n", nframe, $time, dut.u_core.u_raster.cyc,
            dut.u_core.g_geom.u_geom.cycles, dut.u_core.table_sel_cur); $fflush(fd);
    nframe = nframe + 1;
    if (nframe == NFRAMES) begin
      $fwrite(fd, "pal %024x\n", dut.u_core.u_disp.u_pal.pal);
      $fwrite(fd, "ctrl %08x\n", dut.u_core.ctrl);
      $fwrite(fd, "underruns %0d\n", dut.u_core.underrun_count);
      if (STAGE >= 3) $fwrite(fd, "perf %0d %0d %0d %0d\n", perf_tap[0], perf_tap[1], perf_tap[2], perf_tap[3]);
      $fwrite(fd, "geom_busy %0d\n", dut.u_core.geom_busy || dut.u_core.walker_busy); $fclose(fd); $fflush(fw);
      $finish;
    end
  end
  // perf counters (PERF_EN on from Stage C): raster cycles, geom cycles, texel stall, shader busy
  logic [23:0] perf_tap [0:3];
  generate if (STAGE >= 3) begin : g_perf_tap
    for (genvar i = 0; i < 4; i++) begin : g_c
      assign perf_tap[i] = dut.u_core.g_perf.u_perf.cnt[i];
    end
  end else begin : g_no_perf_tap
    for (genvar i = 0; i < 4; i++) begin : g_c
      assign perf_tap[i] = 24'd0;
    end
  end endgenerate
  // every word the raster takes from its FIFO (record-stream check)
  integer fw;
  initial fw = $fopen("raster_words.txt", "w");
  always @(posedge clk_core) if (dut.u_core.rf_pop && !dut.u_core.rf_empty) $fwrite(fw, "%08x\n", dut.u_core.rf_rdata);
  initial begin #200 rst_n = 1'b1; end
  initial begin #900_000_000; $fwrite(fd, "TIMEOUT\n"); $fclose(fd); $finish; end
endmodule
`default_nettype wire
