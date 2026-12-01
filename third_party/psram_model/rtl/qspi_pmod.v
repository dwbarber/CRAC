// ============================================================================
// qspi_pmod.v -- Tiny Tapeout QSPI Pmod (mole99/qspi-pmod) as seen from the
//                controller's flip-flops, with per-net delays.
//
// Controller side uses split out / oe / in signals (what an FPGA IOBUF or an
// ASIC bidirectional pad gives you), so the delays can be applied per
// direction without bidirectional-delay tricks:
//
//   ctrl FF --T_SCK_OUT--> SCK pin of every chip
//   ctrl FF --T_CS_OUT---> CE# pins
//   ctrl FF --T_SD_OUT---> SD[3:0] pins (data and output-enable)
//   SD[3:0] pins --T_SD_IN--> ctrl input FF
//
// Each T_* is the *total* of: controller clock-to-pad (FPGA OBUF / ASIC pad),
// board series resistor + load RC (50 % point), and trace. Use
// tools/qspi_timing.py to compute min/max corners; run the testbench at both.
//
// Delays are transport delays (pulses are never swallowed), which is right
// for an RC-dominated net viewed at its 50 % threshold. Edge rate, ringing and
// incomplete swing are NOT modelled -- see the README.
//
// Pmod pins: 1 CS0 flash, 2 SD0, 3 SD1, 4 SCK, 7 SD2, 8 SD3, 9 CS1 RAM A, 10 CS2 RAM B
// The flash (CS0) is not modelled here; plug a W25Q model onto bus/sck_p/cs_p[0].
// ============================================================================
`timescale 1ns/1ps

module qspi_pmod #(
    parameter real    T_SCK_OUT  = 0.0,
    parameter real    T_CS_OUT   = 0.0,
    parameter real    T_SD_OUT   = 0.0,
    parameter real    T_SD_IN    = 0.0,
    parameter integer DELAY_MODE = 2,
    parameter integer INVALID_MODE = 0,
    parameter integer SEED       = 1,
    parameter integer CHECK_PU   = 1,
    parameter integer VERBOSE    = 1
)(
    input        sck,
    input  [2:0] cs_n,      // [0]=flash CS0, [1]=RAM A CS1, [2]=RAM B CS2
    input  [3:0] sd_o,
    input  [3:0] sd_oe,
    output [3:0] sd_i
);
    reg        sck_p;
    reg  [2:0] cs_p;
    reg  [3:0] o_p, oe_p, i_c;
    wire [3:0] bus;

    initial begin sck_p = 1'b0; cs_p = 3'b111; o_p = 4'h0; oe_p = 4'h0; end

    always @(sck)   sck_p <= #(T_SCK_OUT) sck;
    always @(cs_n)  cs_p  <= #(T_CS_OUT)  cs_n;
    always @(sd_o)  o_p   <= #(T_SD_OUT)  sd_o;
    always @(sd_oe) oe_p  <= #(T_SD_OUT)  sd_oe;
    always @(bus)   i_c   <= #(T_SD_IN)   bus;
    assign sd_i = i_c;

    genvar gi;
    generate for (gi = 0; gi < 4; gi = gi + 1) begin : g_bus
        assign bus[gi] = oe_p[gi] ? o_p[gi] : 1'bz;
    end endgenerate

    aps6404l #(.NAME("ramA"), .DELAY_MODE(DELAY_MODE), .INVALID_MODE(INVALID_MODE),
               .SEED(SEED), .CHECK_PU(CHECK_PU), .VERBOSE(VERBOSE))
        ram_a (.ce_n(cs_p[1]), .sclk(sck_p), .sio(bus));
    aps6404l #(.NAME("ramB"), .DELAY_MODE(DELAY_MODE), .INVALID_MODE(INVALID_MODE),
               .SEED(SEED + 7), .CHECK_PU(CHECK_PU), .VERBOSE(VERBOSE))
        ram_b (.ce_n(cs_p[2]), .sclk(sck_p), .sio(bus));

    // two chips selected at once would short the bus
    always @(cs_p) if (cs_p[1] === 1'b0 && cs_p[2] === 1'b0)
        $display("[%0.3f ns] qspi_pmod ERROR: RAM A and RAM B selected together", $realtime);
endmodule
