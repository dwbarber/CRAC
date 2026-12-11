// tb_directed.v -- every command (positive) and every checker (negative).
// Build: iverilog -g2012 -I rtl -o build/dir rtl/*.v tb/tb_directed.v
`timescale 1ns/1ps
`include "aps6404l_defs.vh"
`ifndef DMODE
`define DMODE 2
`endif
`ifndef IMODE
`define IMODE 0
`endif

module tb_directed;
    wire [3:0] m_i;
    `include "qspi_master_bfm.vh"

    qspi_pmod #(.DELAY_MODE(`DMODE), .INVALID_MODE(`IMODE), .SEED(11), .VERBOSE(1)) pmod (
        .sck(m_sck), .cs_n(m_cs), .sd_o(m_o), .sd_oe(m_oe), .sd_i(m_i));

    integer fails, checks, j;
    integer snapA [0:`E_NCLASSES-1];
    integer snapB [0:`E_NCLASSES-1];

    task snap; integer k; begin
        for (k = 0; k < `E_NCLASSES; k = k + 1) begin snapA[k] = pmod.ram_a.errc[k]; snapB[k] = pmod.ram_b.errc[k]; end
    end endtask

    // expect exactly the listed classes to have increased (mask), nothing else
    task expect_err(input [8*48-1:0] name, input [`E_NCLASSES-1:0] mask);
        integer k, d; reg ok; begin
            ok = 1; checks = checks + 1;
            for (k = 0; k < `E_NCLASSES; k = k + 1) begin
                d = (pmod.ram_a.errc[k] - snapA[k]) + (pmod.ram_b.errc[k] - snapB[k]);
                if (mask[k] && d == 0) begin ok = 0; $display("   missing error class %0d", k); end
                if (!mask[k] && d != 0) begin ok = 0; $display("   unexpected error class %0d (+%0d)", k, d); end
            end
            if (ok) $display("PASS  %0s", name);
            else begin $display("FAIL  %0s", name); fails = fails + 1; end
            snap;
        end
    endtask

    task fill(input integer n, input integer s); integer k; begin
        for (k = 0; k < n; k = k + 1) wbuf[k] = (k * 37 + s * 11 + 5) & 8'hFF;
    end endtask

    task cmp(input [8*48-1:0] name, input integer n, input integer s); integer k; reg ok; begin
        ok = 1; checks = checks + 1;
        for (k = 0; k < n; k = k + 1)
            if (rbuf[k] !== ((k * 37 + s * 11 + 5) & 8'hFF)) begin
                if (ok) $display("   byte %0d: got %02h want %02h", k, rbuf[k], (k * 37 + s * 11 + 5) & 8'hFF);
                ok = 0;
            end
        if (ok) $display("PASS  %0s", name); else begin $display("FAIL  %0s", name); fails = fails + 1; end
    end endtask

    initial begin
        fails = 0; checks = 0;
        $display("=== tb_directed  DELAY_MODE=%0d INVALID_MODE=%0d ===", `DMODE, `IMODE);
        #1; snap;

        // ---------------- N: power-up / reset rules (RAM B, before tPU) -------
        #1000; spi_cmd(2, 8'h9F);
        expect_err("N  cmd before tPU and before reset", (1 << `E_PU) | (1 << `E_NORESET));

        #(150000);                                     // tPU
        reset_seq(1, 0); reset_seq(2, 0);
        expect_err("P  power-up reset 66h/99h on both RAMs", 0);

        // ---------------- P: SPI mode commands -------------------------------
        txn(1, 8'h9F, 0, 24, 0, 0, 0, 1, 2, 0, 40.0, 20.0);
        checks = checks + 1;
        if (rbuf[0] === 8'h0D && rbuf[1] === 8'h5D) $display("PASS  9Fh Read ID = 0D 5D (KGD pass)");
        else begin $display("FAIL  9Fh Read ID = %02h %02h", rbuf[0], rbuf[1]); fails = fails + 1; end

        fill(16, 1); txn(1, 8'h02, 0, 24, 24'h000100, 0, 0, 2, 16, 0, 20.0, 10.0);
        txn(1, 8'h03, 0, 24, 24'h000100, 0, 0, 1, 16, 0, 40.0, 20.0);   cmp("SPI 02h write / 03h read @25 MHz", 16, 1);
        txn(1, 8'h0B, 0, 24, 24'h000100, 0, 8, 1, 16, 0, 12.0, 6.0);    cmp("SPI 0Bh fast read (8 wait) @83 MHz", 16, 1);
        txn(1, 8'hEB, 0, 24, 24'h000100, 1, 6, 1, 16, 1, 12.0, 6.0);    cmp("SPI EBh quad read (6 wait) @83 MHz", 16, 1);
        fill(16, 2); txn(1, 8'h38, 0, 24, 24'h000200, 1, 0, 2, 16, 1, 12.0, 6.0);
        txn(1, 8'hEB, 0, 24, 24'h000200, 1, 6, 1, 16, 1, 12.0, 6.0);    cmp("SPI 38h quad write / EBh read", 16, 2);
        expect_err("P  no checker fired in SPI tests", 0);

        // ---------------- P: QPI mode ----------------------------------------
        spi_cmd(1, 8'h35); spi_cmd(2, 8'h35);
        fill(32, 3); txn(1, 8'h02, 1, 24, 24'h000300, 1, 0, 2, 32, 1, 12.0, 6.0);
        qpi_read(1, 24'h000300, 32, 12.0, 6.0);                          cmp("QPI 02h write / EBh read @83 MHz", 32, 3);
        txn(1, 8'h0B, 1, 24, 24'h000300, 1, 4, 1, 32, 1, 16.0, 8.0);    cmp("QPI 0Bh read (4 wait) @62.5 MHz", 32, 3);
        fill(32, 4); qpi_write(1, 24'h0003F0, 32, 12.0);
        qpi_read(1, 24'h0003F0, 32, 12.0, 6.0);                          cmp("QPI burst crossing one 1 KB page", 32, 4);
        fill(64, 5); qpi_write(2, 24'h000300, 64, 20.0);
        qpi_read(2, 24'h000300, 64, 20.0, 10.0);                         cmp("RAM B independent of RAM A", 64, 5);
        qpi_read(1, 24'h000300, 32, 20.0, 10.0);                         cmp("RAM A unchanged by RAM B write", 32, 3);
        // wrap 32
        fill(32, 6); qpi_write(1, 24'h000400, 32, 20.0);
        qpi_cmd(1, 8'hC0);
        qpi_read(1, 24'h00041C, 8, 20.0, 10.0);
        checks = checks + 1;
        if (rbuf[3] === wbuf[31] && rbuf[4] === wbuf[0] && rbuf[7] === wbuf[3])
             $display("PASS  C0h wrap-32 burst wraps 41F -> 400");
        else begin $display("FAIL  C0h wrap-32 (got %02h %02h)", rbuf[3], rbuf[4]); fails = fails + 1; end
        qpi_cmd(1, 8'hC0);
        qpi_read(1, 24'h00041C, 8, 20.0, 10.0);
        checks = checks + 1;
        if (rbuf[4] !== wbuf[0]) $display("PASS  second C0h restores linear burst");
        else begin $display("FAIL  second C0h"); fails = fails + 1; end
        expect_err("P  no checker fired in QPI tests", 0);
        // exit / reset from QPI
        qpi_cmd(1, 8'hF5);
        txn(1, 8'h9F, 0, 24, 0, 0, 0, 1, 2, 0, 40.0, 20.0);
        checks = checks + 1;
        if (rbuf[1] === 8'h5D) $display("PASS  F5h exits QPI (9Fh works again)");
        else begin $display("FAIL  F5h exit"); fails = fails + 1; end
        reset_seq(2, 1);
        txn(2, 8'h9F, 0, 24, 0, 0, 0, 1, 2, 0, 40.0, 20.0);
        checks = checks + 1;
        if (rbuf[1] === 8'h5D) $display("PASS  66h/99h in QPI returns to SPI");
        else begin $display("FAIL  reset from QPI"); fails = fails + 1; end
        expect_err("P  no checker fired in exit/reset tests", 0);
        spi_cmd(1, 8'h35); spi_cmd(2, 8'h35);           // both QPI from here

        // ---------------- N: each checker fires --------------------------------
        qpi_cmd(1, 8'h99);                                expect_err("N  99h without 66h", 1 << `E_RSTSEQ);
        qpi_cmd(1, 8'h66); qpi_cmd(1, 8'h99);
        // txn() leaves CE# high 40 ns: > tCPH (18) but < tRST (50)
        spi_cmd(1, 8'h66);                                expect_err("N  command < tRST after reset", 1 << `E_TRST);
        spi_cmd(1, 8'h35); #100; snap;                    // reset left RAM A in SPI

        fill(32, 7); qpi_write(1, 24'h001000, 32, 20.0);
        qpi_read(1, 24'h001000, 220, 20.0, 10.0);         expect_err("N  CE# low > tCEM (9 us burst)", 1 << `E_TCEM);
        qpi_read(1, 24'h001000, 4, 20.0, 10.0);
        checks = checks + 1;
        if (rbuf[0] === 8'hxx) $display("PASS  tCEM violation poisons the burst (reads X)");
        else begin $display("FAIL  tCEM poison: %02h", rbuf[0]); fails = fails + 1; end

        m_cs[1] = 0; #1; m_cs[1] = 1; #10;               // 1 ns CE# glitch, then 10 ns high
        qpi_cmd(1, 8'h66);              expect_err("N  CE# high < tCPH", 1 << `E_TCPH);

        k_tcsp = 1.0; qpi_cmd(1, 8'h66); bfm_defaults;    expect_err("N  SCK rise < tCSP after CE# (+setup)", (1 << `E_TCSP) | (1 << `E_SETUP));
        k_tchd = 1.0; qpi_cmd(1, 8'h66); bfm_defaults;    expect_err("N  CE# rise < tCHD after SCK", 1 << `E_TCHD);
        k_lead = 1.0; qpi_write(1, 24'h2000, 4, 20.0); bfm_defaults;
                                                          expect_err("N  input setup < tSP", 1 << `E_SETUP);
        k_lag = 1.0;  qpi_write(1, 24'h2000, 4, 20.0); bfm_defaults;
                                                          expect_err("N  input hold < tHD", 1 << `E_HOLD);
        txn(1, 8'h0B, 1, 24, 24'h0, 1, 4, 1, 4, 1, 12.0, 6.0);
                                                          expect_err("N  QPI 0Bh above 66 MHz", 1 << `E_TCLK);
        qpi_cmd(1, 8'hF5); #100; snap;
        txn(1, 8'h03, 0, 24, 24'h0, 0, 0, 1, 2, 0, 20.0, 10.0);
                                                          expect_err("N  SPI 03h above 33 MHz", 1 << `E_TCLK);
        spi_cmd(1, 8'h35); #100; snap;
        k_high = 3.0; qpi_read(1, 24'h0, 4, 12.0, 6.0); bfm_defaults;
                                                          expect_err("N  SCK high phase too short", 1 << `E_WIDTH);
        qpi_cmd(1, 8'h35);                                expect_err("N  35h (SPI-only) sent in QPI", 1 << `E_BADCMD);
        qpi_cmd(1, 8'hAB);                                expect_err("N  unknown opcode ABh", 1 << `E_BADCMD);
        txn(1, 8'h9F, 1, 24, 0, 1, 0, 1, 2, 1, 40.0, 20.0);
                                                          expect_err("N  9Fh in QPI", 1 << `E_BADCMD);
        k_oe_in_read = 1; qpi_read(1, 24'h300, 4, 20.0, 10.0); bfm_defaults;
                                                          expect_err("N  master drives during read data", 1 << `E_CONTEND);
        k_x_in_addr = 1; qpi_read(1, 24'h300, 4, 20.0, 10.0); bfm_defaults;
                                                          expect_err("N  X on SD during address", 1 << `E_XIN);
        k_drop_last_nibble = 1; qpi_write(1, 24'h3000, 4, 20.0); bfm_defaults;
                                                          expect_err("N  CE# rises mid-byte on write", 1 << `E_PARTIAL);
        qpi_read(1, 24'h0003F0, 32, 10.0, 5.0);           expect_err("N  page crossed at 100 MHz (>84)", 1 << `E_PAGE);
        qpi_read(1, 24'h0003F0, 1100, 12.0, 6.0);         expect_err("N  burst crossing 2 pages (+tCEM)", (1 << `E_PAGE) | (1 << `E_TCEM));

        $display("=== %0d checks, %0d failures ===", checks, fails);
        pmod.ram_a.report; pmod.ram_b.report;
        if (fails == 0) $display("TB_DIRECTED: ALL PASS"); else $display("TB_DIRECTED: FAILED");
        $finish;
    end
endmodule
