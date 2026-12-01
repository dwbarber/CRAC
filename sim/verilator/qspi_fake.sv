// qspi_fake.sv: zero-delay, 2-state QSPI memory fakes for Verilator full-chip runs.
// NOT timing models: use third_party/psram_model with Icarus for timing (Ref §5).
// Oversamples SCK / CS# on the core clock (SCK <= clk/2), samples inputs at SCK rises and
// changes outputs one core clock after SCK falls (inside the default SAMPLE_DLY = 3 tap).
//   KIND 0 = APS6404L: SPI 66/99/9F(+24 addr bits)/35, then QPI EBh (6 wait) / 38h
//   KIND 1 = W25Q128:  SPI 9F/05/35/66/99/0B (8 dummy), EBh (addr+mode quad, 4 dummy)
`default_nettype none
module qspi_fake #(
  parameter int KIND = 0,
  parameter int AW   = 20,          // modelled bytes = 2^AW
  parameter bit QE   = 1'b1
) (
  input  wire logic       clk,
  input  wire logic       sck,
  input  wire logic       cs_n,
  input  wire logic [3:0] din,
  output logic [3:0]      dout,
  output logic [3:0]      doe
);
  logic [7:0] mem [0:(1<<AW)-1];
  localparam logic [3:0] CMD = 0, ADR = 1, MODE = 2, DUM = 3, RD = 4, WR = 5, ID = 6, STS = 7, IDLE = 8;
  logic        qpi = 1'b0, sck_q = 1'b0, quad = 1'b0;
  logic [3:0]  st = IDLE;
  logic [7:0]  cmd = '0, sr = '0, ob = '0;
  logic [23:0] addr = '0;
  logic [6:0]  cnt = '0;
  logic [47:0] id = '0;
  initial begin dout = 4'h0; doe = 4'h0; end

  logic [7:0] c;
  always @(posedge clk) begin
    sck_q <= sck;
    if (cs_n) begin
      st <= CMD; cnt <= '0; cmd <= '0; doe <= 4'h0;
    end else if (sck && !sck_q) begin                                 // ---- SCK rise: sample
      case (st)
        CMD: begin
          c = qpi ? {cmd[3:0], din} : {cmd[6:0], din[0]};
          cmd <= c;
          if (cnt == (qpi ? 7'd1 : 7'd7)) begin
            cnt <= '0;
            if (KIND == 0) case (c)
              8'h9F:        begin st <= ADR; quad <= 1'b0; end
              8'h35:        begin qpi <= 1'b1; st <= IDLE; end
              8'hEB, 8'h38: begin st <= ADR; quad <= 1'b1; end
              default:      st <= IDLE;
            endcase
            else case (c)
              8'h9F:   begin st <= ID;  id <= {24'hEF4018, 24'hEF4018}; end
              8'h05:   begin st <= STS; sr <= 8'h00; end
              8'h35:   begin st <= STS; sr <= {6'd0, QE, 1'b0}; end
              8'h0B:   begin st <= ADR; quad <= 1'b0; end
              8'hEB:   begin st <= ADR; quad <= 1'b1; end
              default: st <= IDLE;
            endcase
          end else cnt <= cnt + 1'b1;
        end
        ADR: begin
          addr <= quad ? {addr[19:0], din} : {addr[22:0], din[0]};
          if (cnt == (quad ? 7'd5 : 7'd23)) begin
            cnt <= '0;
            if (KIND == 0) begin
              if (cmd == 8'h9F)      begin st <= ID; id <= {8'h0D, 8'h5D, 32'h5A5A_5A5A}; end
              else if (cmd == 8'h38) st <= WR;
              else                   st <= DUM;
            end else st <= (cmd == 8'hEB) ? MODE : DUM;
          end else cnt <= cnt + 1'b1;
        end
        MODE: if (cnt == 7'd1) begin cnt <= '0; st <= DUM; end else cnt <= cnt + 1'b1;
        DUM:  if (cnt == ((KIND == 0) ? 7'd5 : ((cmd == 8'hEB) ? 7'd3 : 7'd7))) begin cnt <= '0; st <= RD; end
              else cnt <= cnt + 1'b1;
        WR: begin
          ob <= {ob[3:0], din};
          if (cnt[0]) begin mem[addr[AW-1:0]] <= {ob[3:0], din}; addr <= addr + 1'b1; end
          cnt <= cnt + 1'b1;
        end
        default: ;
      endcase
    end else if (!sck && sck_q) begin                                 // ---- SCK fall: drive
      case (st)
        RD: begin
          if (quad) begin
            dout <= cnt[0] ? mem[addr[AW-1:0]][3:0] : mem[addr[AW-1:0]][7:4];
            doe  <= 4'hF;
            if (cnt[0]) addr <= addr + 1'b1;
          end else begin
            dout <= {2'b00, mem[addr[AW-1:0]][3'd7 - cnt[2:0]], 1'b0};
            doe  <= 4'b0010;
            if (cnt[2:0] == 3'd7) addr <= addr + 1'b1;
          end
          cnt <= cnt + 1'b1;
        end
        ID:  begin dout <= {2'b00, id[47], 1'b0}; doe <= 4'b0010; id <= {id[46:0], id[47]}; end
        STS: begin dout <= {2'b00, sr[7], 1'b0}; doe <= 4'b0010; sr <= {sr[6:0], sr[7]}; end
        default: ;
      endcase
    end
  end
endmodule
`default_nettype wire
