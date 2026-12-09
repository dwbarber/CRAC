// tb_top_gpu.sv: Verilator simulation testbench for fpga/basys3/top_gpu.sv.
// Connects zero-delay QSPI fakes (Flash preloaded with image.mem) to JB[7:0], captures
// VGA scanout via vga_capture, exercises btn_to_snes (btnR), and dumps frame_0.mem / frame_1.mem.
`timescale 1ns/1ps
`default_nettype none
module tb_top_gpu #(
  parameter int NFRAMES = 2
);
  logic       clk = 1'b0;
  always #5 clk = ~clk;  // 100 MHz

  logic       btnC = 1'b1;
  logic       btnU = 1'b0, btnD = 1'b0, btnL = 1'b0, btnR = 1'b0;
  logic [15:0] sw  = 16'd0;
  logic [7:0] led;
  logic       RsRx = 1'b1, RsTx;
  wire  [7:0] JB;
  logic [3:0] vgaRed, vgaGreen, vgaBlue;
  logic       Hsync, Vsync;
  logic [6:0] seg;
  logic       dp;
  logic [3:0] an;

  top_gpu #(.BAUD_DIV(50), .T_PU_US(2), .PAD_HALF(8), .PAD_POLL(400)) dut (
    .clk, .btnC, .btnU, .btnD, .btnL, .btnR, .sw, .led, .RsRx, .RsTx,
    .JB, .vgaRed, .vgaGreen, .vgaBlue, .Hsync, .Vsync, .seg, .dp, .an);

  // ---------------- QSPI fakes on JB[7:0] = {CS2, CS1, SD3, SD2, SCK, SD1, SD0, CS0}
  logic [3:0] d_f, d_a, d_b, oe_f, oe_a, oe_b;
  assign JB[1] = oe_f[0] ? d_f[0] : (oe_a[0] ? d_a[0] : (oe_b[0] ? d_b[0] : 1'bz));
  assign JB[2] = oe_f[1] ? d_f[1] : (oe_a[1] ? d_a[1] : (oe_b[1] ? d_b[1] : 1'bz));
  assign JB[4] = oe_f[2] ? d_f[2] : (oe_a[2] ? d_a[2] : (oe_b[2] ? d_b[2] : 1'bz));
  assign JB[5] = oe_f[3] ? d_f[3] : (oe_a[3] ? d_a[3] : (oe_b[3] ? d_b[3] : 1'bz));
  wire [3:0] sd_to_fake = {JB[5], JB[4], JB[2], JB[1]};

  qspi_fake #(.KIND(1), .AW(19), .QE(1'b1)) u_flash (
    .clk(dut.clk_core), .sck(JB[3]), .cs_n(JB[0]), .din(sd_to_fake), .dout(d_f), .doe(oe_f));
  qspi_fake #(.KIND(0), .AW(19)) u_ram_a (
    .clk(dut.clk_core), .sck(JB[3]), .cs_n(JB[6]), .din(sd_to_fake), .dout(d_a), .doe(oe_a));
  qspi_fake #(.KIND(0), .AW(19)) u_ram_b (
    .clk(dut.clk_core), .sck(JB[3]), .cs_n(JB[7]), .din(sd_to_fake), .dout(d_b), .doe(oe_b));

  initial $readmemh("image.mem", u_flash.mem);

  // ---------------- VGA capture monitor
  logic cap_en = 1'b0;
  int   cap_frames, cap_errors;
  vga_capture #(.MAX_FRAMES(0), .FINISH_AT_MAX(1'b0)) u_cap (
    .clk(dut.clk_pix), .rst_n(dut.rst_pix_n), .enable(cap_en),
    .hs(Hsync), .vs(Vsync), .de(dut.de),
    .rgb({vgaRed[3:2], vgaGreen[3:2], vgaBlue[3:2]}),
    .frames(cap_frames), .errors(cap_errors));

  // ---------------- Log pose & dump rendered frames
  integer fd, gframe = 0, nframe = 0;
  initial fd = $fopen("log.txt", "w");

  always @(posedge dut.clk_core) begin
    if (dut.u_core.u_core.g_geom.u_geom.st == 4'd1) begin
      $fwrite(fd, "pose %0d %0d %03x\n", gframe, dut.u_core.pad_present, dut.u_core.pad_btn);
      $fflush(fd);
      gframe <= gframe + 1;
    end
  end

  logic boot_q = 1'b0;
  always @(posedge dut.clk_core) begin
    boot_q <= dut.boot_done;
    if (dut.boot_done && !boot_q) begin
      $fwrite(fd, "boot %02x at %0t\n", dut.u_core.boot_status, $time);
      $fflush(fd);
    end
  end

  // Hold btnR high after frame 0 is dumped so pose 1 exercises btn_to_snes -> snes_pad -> geom_engine
  always @(posedge dut.clk_core) if (dut.frame_done) begin
    if (dut.u_core.u_core.front)
      $writememh($sformatf("frame_%0d.mem", nframe), u_ram_a.mem, 32'h00000, 32'h0EFFF);
    else
      $writememh($sformatf("frame_%0d.mem", nframe), u_ram_a.mem, 32'h10000, 32'h1EFFF);
    $fwrite(fd, "frame %0d at %0t raster %0d geom %0d\n", nframe, $time,
            dut.u_core.u_core.u_raster.cyc, dut.u_core.u_core.g_geom.u_geom.cycles);
    $fflush(fd);
    if (nframe == 0) btnR <= 1'b1;
    nframe = nframe + 1;
  end

  initial begin
    repeat (20) @(posedge clk);
    btnC = 1'b0;

    wait (nframe == NFRAMES);
    // Frame (NFRAMES - 1) is now swap_pending; enable VGA capture so the next vsync swaps it in
    // and scans it out cleanly as frame_000.ppm.
    cap_en = 1'b1;
    wait (u_cap.capturing === 1'b1);
    cap_en = 1'b0;
    wait (cap_frames == 1);

    if (!led[1] || !led[2] || !led[3] || led[0]) begin
      $fwrite(fd, "FAIL led=%b\n", led);
      $fclose(fd);
      $fatal(1);
    end
    if (cap_errors != 0) begin
      $fwrite(fd, "FAIL cap_errors=%0d\n", cap_errors);
      $fclose(fd);
      $fatal(1);
    end
    $fwrite(fd, "TOP_GPU DONE frames=%0d cap_frames=%0d cap_errors=%0d\n", nframe, cap_frames, cap_errors);
    $fclose(fd);
    $finish;
  end

  initial begin
    #900_000_000;
    $fwrite(fd, "TIMEOUT led=%b nframe=%0d cap_frames=%0d\n", led, nframe, cap_frames);
    $fclose(fd);
    $fatal(1);
  end
endmodule
`default_nettype wire
