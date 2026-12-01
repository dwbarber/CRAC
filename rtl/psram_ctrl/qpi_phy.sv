// qpi_phy.sv: QSPI/QPI Mode-0 transaction engine (CMD -> ADDR -> MODE -> DUMMY -> DATA).
// SCK = clk / (2*max(sck_div, 1)); captures sd_i on both edges via sample_dly tap and releases CS# >=1 cycle after final capture.
`default_nettype none
module qpi_phy (
  input  wire logic        clk,
  input  wire logic        rst_n,
  // config: latched at the start of each descriptor
  input  wire logic [3:0]  sck_div,
  input  wire logic [3:0]  sample_dly,
  input  wire logic [3:0]  cs_gap,
  // descriptor
  input  wire logic        d_valid,
  output logic             d_ready,
  input  wire logic [1:0]  d_cs,          // 0 flash (CS0), 1 RAM A (CS1), 2 RAM B (CS2)
  input  wire logic [7:0]  d_cmd,
  input  wire logic        d_cmd_q,
  input  wire logic        d_addr_en,
  input  wire logic [23:0] d_addr,
  input  wire logic        d_addr_q,
  input  wire logic        d_mode_en,
  input  wire logic [7:0]  d_mode,
  input  wire logic [3:0]  d_dummy,
  input  wire logic        d_data_q,
  input  wire logic        d_we,
  input  wire logic [8:0]  d_nbytes,      // 0..256
  // data
  input  wire logic [7:0]  wdata,
  output logic             w_take,
  output logic [7:0]       rdata,
  output logic             rvalid,
  output logic             done,          // pulse when CS# rises
  // pins (split, as an IOBUF / bidirectional pad gives them)
  output logic             sck,
  output logic [2:0]       cs_n,          // [0] flash, [1] RAM A, [2] RAM B
  output logic [3:0]       sd_o,
  output logic [3:0]       sd_oe,
  input  wire logic [3:0]  sd_i
);
  localparam logic [2:0] P_CMD = 3'd0, P_ADDR = 3'd1, P_MODE = 3'd2, P_DUMMY = 3'd3,
                         P_DATA = 3'd4, P_END = 3'd5;
  localparam logic [1:0] S_IDLE = 2'd0, S_LOAD = 2'd1, S_RUN = 2'd2, S_FINISH = 2'd3;

  logic [1:0]  st;
  logic [2:0]  ph;
  logic [3:0]  n_div, k_dly;
  logic [1:0]  cs_sel;
  logic        q_cmd, q_addr, q_data, we, addr_en, mode_en;
  logic [3:0]  dummy;
  logic [8:0]  nbytes;
  logic [11:0] left;          // units left in the current phase (max 256*8 = 2048)
  logic [7:0]  sr_cmd, sr_mode, sr_tx;
  logic [23:0] sr_addr;
  logic [2:0]  byte_units;    // units left in the current data byte (1-bit: 8, quad: 2)
  logic [3:0]  hcnt;
  logic        high;          // SCK high half
  logic [3:0]  gap;

  // ------------------------------------------------------------------ unit generator
  // Given the current registers (state before presenting), what is the next unit?
  logic [3:0]  u_out, u_oe;
  logic        u_rd, u_take, u_last;
  logic [2:0]  ph_n;
  logic [11:0] left_n;
  logic [11:0] n_addr, n_mode, n_dummy, n_data;     // unit counts of the later phases
  assign n_addr  = !addr_en ? 12'd0 : (q_addr ? 12'd6 : 12'd24);
  assign n_mode  = mode_en ? 12'd2 : 12'd0;
  assign n_dummy = {8'd0, dummy};
  assign n_data  = q_data ? {2'b0, nbytes, 1'b0} : {nbytes, 3'b0};

  always @(*) begin   // not always_comb: Icarus 12 can't do constant selects there
    u_out = 4'h0; u_oe = 4'h0; u_rd = 1'b0; u_take = 1'b0;
    case (ph)
      P_CMD:   begin u_out = q_cmd  ? sr_cmd[7:4]  : {3'b0, sr_cmd[7]};  u_oe = q_cmd  ? 4'hF : 4'h1; end
      P_ADDR:  begin u_out = q_addr ? sr_addr[23:20] : {3'b0, sr_addr[23]}; u_oe = q_addr ? 4'hF : 4'h1; end
      P_MODE:  begin u_out = sr_mode[7:4]; u_oe = 4'hF; end
      P_DUMMY: begin u_out = 4'h0; u_oe = 4'h0; end
      P_DATA:  begin
        if (we) begin
          u_take = (byte_units == 3'd0);              // first unit of a byte: latch wdata
          if (q_data) u_out = u_take ? wdata[7:4] : sr_tx[7:4];
          else        u_out = {3'b0, u_take ? wdata[7] : sr_tx[7]};
          u_oe = q_data ? 4'hF : 4'h1;
        end else begin
          u_rd = 1'b1;
        end
      end
      default: ;
    endcase
    // advance: next unit stays in this phase, or moves to the next non-empty phase
    ph_n = ph; left_n = left - 1'b1;
    if (left == 12'd1) begin
      if      (ph == P_CMD  && n_addr  != 0) begin ph_n = P_ADDR;  left_n = n_addr;  end
      else if (ph <= P_ADDR && n_mode  != 0) begin ph_n = P_MODE;  left_n = n_mode;  end
      else if (ph <= P_MODE && n_dummy != 0) begin ph_n = P_DUMMY; left_n = n_dummy; end
      else if (ph <= P_DUMMY && n_data != 0) begin ph_n = P_DATA;  left_n = n_data;  end
      else                                   begin ph_n = P_END;   left_n = 12'd0;   end
    end
    u_last = (ph_n == P_END);
  end

  // ------------------------------------------------------------------ input capture
  logic [3:0] in_p, in_n;
  always_ff @(posedge clk) in_p <= sd_i;
  always_ff @(negedge clk) in_n <= sd_i;

  logic [8:0] mk;              // capture marks, mk[j] = "launch fall was j+1 edges ago"
  logic       mark_now;        // a read unit is presented at this edge
  logic       cap;
  logic [3:0] cap_v;
  assign cap   = mk[{1'b0, k_dly[3:1]}];
  assign cap_v = k_dly[0] ? in_n : in_p;
  // Marks at or below the capture tap are still to be taken; marks above it are done.
  logic [8:0] mk_live_mask;
  logic       cap_pending;
  assign mk_live_mask = (9'd2 << k_dly[3:1]) - 9'd1;
  assign cap_pending  = |(mk & mk_live_mask);

  logic [6:0] rx;
  logic [3:0] rx_units;      // units left in the byte being received (8 or 2)

  // ------------------------------------------------------------------ sequencer
  logic present;               // present the next unit at this edge
  assign d_ready = (st == S_IDLE) && (gap == 4'd0);

  always_comb begin
    present  = 1'b0;
    mark_now = 1'b0;
    if (st == S_LOAD) present = 1'b1;
    else if (st == S_RUN && hcnt == 4'd0 && high && ph != P_END) present = 1'b1;
    mark_now = present && u_rd;
  end
  assign w_take = present && u_take;

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      st <= S_IDLE; ph <= P_END; sck <= 1'b0; cs_n <= 3'b111; sd_o <= 4'h0; sd_oe <= 4'h0;
      n_div <= 4'd1; k_dly <= 4'd3; cs_sel <= 2'd0; q_cmd <= 1'b0; q_addr <= 1'b0; q_data <= 1'b0;
      we <= 1'b0; addr_en <= 1'b0; mode_en <= 1'b0; dummy <= '0; nbytes <= '0; left <= '0;
      sr_cmd <= '0; sr_mode <= '0; sr_tx <= '0; sr_addr <= '0; byte_units <= '0;
      hcnt <= '0; high <= 1'b0; gap <= '0; done <= 1'b0;
      mk <= '0; rx <= '0; rx_units <= '0; rvalid <= 1'b0; rdata <= '0;
    end else begin
      done   <= 1'b0;
      rvalid <= 1'b0;
      if (gap != 4'd0 && st == S_IDLE) gap <= gap - 1'b1;

      // capture pipeline (independent of the state machine)
      mk <= {mk[7:0], mark_now};
      if (cap) begin
        if (q_data) begin
          rx <= {3'b0, cap_v};
          if (rx_units == 4'd1) begin rvalid <= 1'b1; rdata <= {rx[3:0], cap_v}; rx_units <= 4'd2; end
          else rx_units <= rx_units - 1'b1;
        end else begin
          rx <= {rx[5:0], cap_v[1]};
          if (rx_units == 4'd1) begin rvalid <= 1'b1; rdata <= {rx[6:0], cap_v[1]}; rx_units <= 4'd8; end
          else rx_units <= rx_units - 1'b1;
        end
      end

      case (st)
        S_IDLE: if (d_valid && d_ready) begin
          st <= S_LOAD;
          n_div   <= (sck_div == 4'd0) ? 4'd1 : sck_div;
          k_dly   <= sample_dly;
          cs_sel  <= d_cs;
          q_cmd   <= d_cmd_q; q_addr <= d_addr_q; q_data <= d_data_q; we <= d_we;
          addr_en <= d_addr_en; mode_en <= d_mode_en; dummy <= d_dummy; nbytes <= d_nbytes;
          sr_cmd  <= d_cmd; sr_addr <= d_addr; sr_mode <= d_mode;
          ph      <= P_CMD;
          left    <= d_cmd_q ? 12'd2 : 12'd8;
          byte_units <= 3'd0;
          rx_units   <= d_data_q ? 4'd2 : 4'd8;
        end
        S_LOAD, S_RUN: begin
          if (st == S_LOAD) begin
            cs_n         <= ~(3'b001 << cs_sel);
            st           <= S_RUN;
            high         <= 1'b0;
            hcnt         <= n_div - 1'b1;
          end else if (hcnt != 4'd0) begin
            hcnt <= hcnt - 1'b1;
          end else if (!high) begin
            sck  <= 1'b1; high <= 1'b1; hcnt <= n_div - 1'b1;          // rise
          end else begin
            sck  <= 1'b0; high <= 1'b0; hcnt <= n_div - 1'b1;          // fall
            if (ph == P_END) st <= S_FINISH;
          end
          if (present) begin
            sd_o  <= u_out;
            sd_oe <= u_oe;
            // shift the phase register that produced this unit
            case (ph)
              P_CMD:  sr_cmd  <= q_cmd  ? {sr_cmd[3:0], 4'h0}   : {sr_cmd[6:0], 1'b0};
              P_ADDR: sr_addr <= q_addr ? {sr_addr[19:0], 4'h0} : {sr_addr[22:0], 1'b0};
              P_MODE: sr_mode <= {sr_mode[3:0], 4'h0};
              P_DATA: if (we) begin
                        if (u_take) sr_tx <= q_data ? {wdata[3:0], 4'h0} : {wdata[6:0], 1'b0};
                        else        sr_tx <= q_data ? {sr_tx[3:0], 4'h0} : {sr_tx[6:0], 1'b0};
                      end
              default: ;
            endcase
            if (ph == P_DATA) byte_units <= (byte_units == 3'd0) ? (q_data ? 3'd1 : 3'd7) : byte_units - 1'b1;
            ph   <= ph_n;
            left <= left_n;
            if (ph_n != P_DATA && ph == P_DATA) byte_units <= 3'd0;
          end
        end
        S_FINISH: begin
          // >= 1 core clock after the last fall, and after the last capture
          if (!cap_pending) begin
            cs_n  <= 3'b111;
            sd_oe <= 4'h0;
            done  <= 1'b1;
            gap   <= (cs_gap == 4'd0) ? 4'd1 : cs_gap;
            st    <= S_IDLE;
          end
        end
        default: st <= S_IDLE;
      endcase
    end

  logic unused;
  assign unused = u_last;
endmodule
`default_nettype wire
