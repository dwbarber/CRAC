// Error class indices for aps6404l.errc[]. Shared by the model and the testbenches.
`ifndef APS6404L_DEFS_VH
`define APS6404L_DEFS_VH
`define E_PU        0   // command before tPU (150 us) after power-up
`define E_NORESET   1   // command other than 66h/99h before the first reset
`define E_RSTSEQ    2   // 99h not immediately preceded by 66h
`define E_TRST      3   // next command < tRST (50 ns) after reset
`define E_TCEM      4   // CE# low longer than tCEM (refresh starved, data loss)
`define E_TCPH      5   // CE# high shorter than tCPH between bursts
`define E_TCSP      6   // first SCK rise too soon after CE# fall
`define E_TCHD      7   // CE# rise too soon after last SCK rise
`define E_SETUP     8   // input changed < tSP before SCK rise
`define E_HOLD      9   // input changed < tHD after SCK rise
`define E_TCLK      10  // SCK period below the limit for this command / mode
`define E_WIDTH     11  // SCK high or low phase < 0.45 x tCLK(min)
`define E_BADCMD    12  // unknown opcode, or opcode not valid in current SPI/QPI mode
`define E_CONTEND   13  // bus contention: someone else drives a line the PSRAM is driving
`define E_XIN       14  // X/Z sampled on an input line (or on SCK / CE#)
`define E_PAGE      15  // linear burst crossed a 1 KB page more than allowed, or crossed above 84 MHz
`define E_PARTIAL   16  // CE# rose in the middle of a write byte (byte discarded)
`define E_NCLASSES  17
`endif
