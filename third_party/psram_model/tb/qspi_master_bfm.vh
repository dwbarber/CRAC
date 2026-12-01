// ============================================================================
// qspi_master_bfm.vh -- behavioral QSPI/QPI master with ps-accurate timing,
// `include'd inside a testbench module. Drives m_sck / m_cs / m_o / m_oe,
// samples m_i at a programmable offset S after each launching SCK fall.
// Every timing knob can be pushed out of spec to provoke a model checker.
// ============================================================================
    reg        m_sck;
    reg  [2:0] m_cs;
    reg  [3:0] m_o, m_oe;

    // knobs (ns); <0 means "use the normal value"
    real    k_tcsp, k_tchd, k_high, k_lead, k_lag;
    reg     k_oe_in_read, k_x_in_addr, k_drop_last_nibble;

    // per-cycle drive table
    reg [3:0]  cyc_o  [0:8191];
    reg [3:0]  cyc_oe [0:8191];
    reg [7:0]  wbuf   [0:4095];
    reg [7:0]  rbuf   [0:4095];
    reg [3:0]  cap    [0:8191];
    integer    ncyc, cap_idx, cap_sched, cap_cnt, launch_lo, launch_hi;
    reg        cap_quad;
    real       S_cur;

    initial begin
        m_sck = 0; m_cs = 3'b111; m_o = 0; m_oe = 0;
        cap_idx = 0; cap_sched = 0; cap_cnt = 0;
        bfm_defaults;
    end

    task bfm_defaults;
        begin
            k_tcsp = -1; k_tchd = -1; k_high = -1; k_lead = -1; k_lag = -1;
            k_oe_in_read = 0; k_x_in_addr = 0; k_drop_last_nibble = 0;
        end
    endtask

    // capture S after each launching fall (transport, so S may exceed P)
    always @(cap_cnt) begin
        cap[cap_idx] = m_i;
        cap_idx = cap_idx + 1;
    end

    task put_serial(input [7:0] b);         // 8 cycles on SD0
        integer j;
        begin
            for (j = 7; j >= 0; j = j - 1) begin
                cyc_o[ncyc] = {3'b000, b[j]}; cyc_oe[ncyc] = 4'b0001; ncyc = ncyc + 1;
            end
        end
    endtask
    task put_quad(input [7:0] b);           // 2 cycles on SD[3:0]
        begin
            cyc_o[ncyc] = b[7:4]; cyc_oe[ncyc] = 4'hF; ncyc = ncyc + 1;
            cyc_o[ncyc] = b[3:0]; cyc_oe[ncyc] = 4'hF; ncyc = ncyc + 1;
        end
    endtask
    task put_idle(input integer n);
        integer j;
        begin
            for (j = 0; j < n; j = j + 1) begin
                cyc_o[ncyc] = 4'h0; cyc_oe[ncyc] = k_oe_in_read ? 4'hF : 4'h0; ncyc = ncyc + 1;
            end
        end
    endtask

    // ------------------------------------------------------------------------
    // txn: one CE#-low transaction.
    //   tgt       1 = RAM A (CS1), 2 = RAM B (CS2)
    //   cmd_q     opcode sent on 4 lines (QPI) instead of SD0
    //   naddr     0 or 24; addr_q: address on 4 lines
    //   waitc     dummy cycles
    //   dir       0 none, 1 read, 2 write; nbytes; data_q quad data
    //   P         SCK period (ns); S sample offset after launching fall (ns)
    // ------------------------------------------------------------------------
    task txn(input integer tgt, input [7:0] cmd, input cmd_q, input integer naddr,
             input [23:0] addr, input addr_q, input integer waitc, input integer dir,
             input integer nbytes, input data_q, input real P, input real S);
        integer j, c, npre, nnib;
        real H, L, tcsp, tchd;
        begin
            ncyc = 0;
            if (cmd_q) put_quad(cmd); else put_serial(cmd);
            if (naddr == 24) begin
                if (addr_q) begin put_quad(addr[23:16]); put_quad(addr[15:8]); put_quad(addr[7:0]); end
                else begin put_serial(addr[23:16]); put_serial(addr[15:8]); put_serial(addr[7:0]); end
                if (k_x_in_addr) cyc_o[ncyc-3] = 4'bxxxx;
            end
            npre = ncyc + waitc;
            put_idle(waitc);
            nnib = data_q ? 2 * nbytes : 8 * nbytes;
            if (dir == 2) begin
                for (j = 0; j < nbytes; j = j + 1)
                    if (data_q) put_quad(wbuf[j]); else put_serial(wbuf[j]);
                if (k_drop_last_nibble) ncyc = ncyc - 1;
            end else if (dir == 1) begin
                put_idle(nnib);
            end
            cyc_o[ncyc] = 4'h0; cyc_oe[ncyc] = 4'h0;   // after the last cycle
            launch_lo = (dir == 1) ? npre - 1 : -1;
            launch_hi = (dir == 1) ? npre + nnib - 2 : -2;
            cap_quad  = data_q;
            cap_idx   = 0;
            S_cur     = S;

            H    = (k_high > 0) ? k_high : P / 2.0;
            L    = P - H;
            tcsp = (k_tcsp > 0) ? k_tcsp : L;
            // --- run it
            m_cs[tgt] = 1'b0;
            m_o = cyc_o[0]; m_oe = cyc_oe[0];
            for (c = 0; c < ncyc; c = c + 1) begin
                if (c == 0) begin
                    if (k_lead > 0) begin #(tcsp - k_lead); m_o = cyc_o[0]; #(k_lead); end
                    else #(tcsp);
                end else if (k_lead > 0) begin
                    #(L - k_lead); m_o = cyc_o[c]; m_oe = cyc_oe[c]; #(k_lead);
                end else #(L);
                m_sck = 1'b1;
                if (c == ncyc - 1 && k_tchd > 0) begin
                    #(k_tchd); m_cs[tgt] = 1'b1; #(H - k_tchd); m_sck = 1'b0;
                end else begin
                    if (k_lag > 0) begin #(k_lag); m_o = cyc_o[c+1]; m_oe = cyc_oe[c+1]; #(H - k_lag); end
                    else #(H);
                    m_sck = 1'b0;
                    if (c >= launch_lo && c <= launch_hi) begin
                        cap_sched = cap_sched + 1;
                        cap_cnt <= #(S_cur) cap_sched;
                    end
                    if (k_lead <= 0 && k_lag <= 0) begin m_o = cyc_o[c+1]; m_oe = cyc_oe[c+1]; end
                end
            end
            if (!(k_tchd > 0)) begin
                // wait for the last capture and for tCHD, then deselect
                if (dir == 1) #((S > L ? S : L) + 0.5); else #(L);
                m_cs[tgt] = 1'b1;
            end
            m_oe = 4'h0;
            // unpack captured nibbles / bits
            if (dir == 1) for (j = 0; j < nbytes; j = j + 1) begin
                if (data_q) rbuf[j] = {cap[2*j], cap[2*j+1]};
                else rbuf[j] = {cap[8*j][1], cap[8*j+1][1], cap[8*j+2][1], cap[8*j+3][1],
                                cap[8*j+4][1], cap[8*j+5][1], cap[8*j+6][1], cap[8*j+7][1]};
            end
            #(40.0);    // CE# high time between transactions (> tCPH, > tRST)
        end
    endtask

    // convenience wrappers ----------------------------------------------------
    task spi_cmd(input integer tgt, input [7:0] c);  begin txn(tgt, c, 0, 0, 0, 0, 0, 0, 0, 0, 20.0, 10.0); end endtask
    task qpi_cmd(input integer tgt, input [7:0] c);  begin txn(tgt, c, 1, 0, 0, 0, 0, 0, 0, 0, 20.0, 10.0); end endtask
    task reset_seq(input integer tgt, input in_qpi);
        begin
            if (in_qpi) begin qpi_cmd(tgt, 8'h66); qpi_cmd(tgt, 8'h99); end
            else        begin spi_cmd(tgt, 8'h66); spi_cmd(tgt, 8'h99); end
            #(60.0);
        end
    endtask
    // QPI EBh read / 38h write at period P, sample S
    task qpi_read (input integer tgt, input [23:0] a, input integer n, input real P, input real S);
        begin txn(tgt, 8'hEB, 1, 24, a, 1, 6, 1, n, 1, P, S); end endtask
    task qpi_write(input integer tgt, input [23:0] a, input integer n, input real P);
        begin txn(tgt, 8'h38, 1, 24, a, 1, 0, 2, n, 1, P, P/2.0); end endtask
