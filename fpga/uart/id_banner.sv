// id_banner.sv: prints "CRAC F=<jedec> S=<sr> A=<ram_a> B=<ram_b>\r\n" over UART once on mem_ready unless silenced by host traffic.
`default_nettype none
module id_banner (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        start,          // mem_ready
  input  wire logic        quiet,
  input  wire logic [23:0] jedec,
  input  wire logic [15:0] sr,
  input  wire logic [15:0] ida,
  input  wire logic [15:0] idb,
  output logic             tx_valid,
  output logic [7:0]       tx_data,
  input  wire logic        tx_ready,
  output logic             busy
);
  logic [5:0] i;
  logic       done_q;
  function automatic logic [7:0] hex(input logic [3:0] v);
    hex = (v < 4'd10) ? 8'h30 + {4'd0, v} : 8'h37 + {4'd0, v};
  endfunction
  logic [7:0] ch;
  always @(*) begin
    case (i)
      6'd0: ch = "C"; 6'd1: ch = "R"; 6'd2: ch = "A"; 6'd3: ch = "C"; 6'd4: ch = " ";
      6'd5: ch = "F"; 6'd6: ch = "=";
      6'd7: ch = hex(jedec[23:20]); 6'd8: ch = hex(jedec[19:16]); 6'd9: ch = hex(jedec[15:12]);
      6'd10: ch = hex(jedec[11:8]); 6'd11: ch = hex(jedec[7:4]); 6'd12: ch = hex(jedec[3:0]);
      6'd13: ch = " "; 6'd14: ch = "S"; 6'd15: ch = "=";
      6'd16: ch = hex(sr[15:12]); 6'd17: ch = hex(sr[11:8]); 6'd18: ch = hex(sr[7:4]); 6'd19: ch = hex(sr[3:0]);
      6'd20: ch = " "; 6'd21: ch = "A"; 6'd22: ch = "=";
      6'd23: ch = hex(ida[15:12]); 6'd24: ch = hex(ida[11:8]); 6'd25: ch = hex(ida[7:4]); 6'd26: ch = hex(ida[3:0]);
      6'd27: ch = " "; 6'd28: ch = "B"; 6'd29: ch = "=";
      6'd30: ch = hex(idb[15:12]); 6'd31: ch = hex(idb[11:8]); 6'd32: ch = hex(idb[7:4]); 6'd33: ch = hex(idb[3:0]);
      6'd34: ch = 8'h0D; default: ch = 8'h0A;
    endcase
  end
  assign busy = start && !done_q && !quiet;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin i <= '0; done_q <= 1'b0; tx_valid <= 1'b0; tx_data <= '0; end
    else begin
      if (tx_valid && tx_ready) begin
        tx_valid <= 1'b0;
        if (i == 6'd35) done_q <= 1'b1; else i <= i + 1'b1;
      end else if (busy && !tx_valid) begin
        tx_valid <= 1'b1; tx_data <= ch;
      end
    end
endmodule
`default_nettype wire
