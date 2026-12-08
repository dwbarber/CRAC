/* stage_d: Stage D demo ("Driven GPU"). The Croc firmware plays Pong through the command ring (cmd_proc),
 * draws a score / frame HUD on the 1 bpp text overlay with the copy engine, and reads the raster cycle
 * count of the last frame from the perf counters. Runs on crac_croc_top with STAGE = crac_pkg::STAGE_D.
 * Same game and frames as pong.c; see PONG_HUD there.
 */
#define PONG_HUD 1
#include "pong.c"
