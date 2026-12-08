/* story_e: Stage E build of story.c ("Compute & AI", crac_pkg::STAGE_E): the overlay captions use
 * the 1 bpp font of the Stage D/E overlay, and every compute dispatch runs with 2-thread latency
 * hiding (COMP_CTRL[3], sw/demos/Makefile XFLAGS_story_e). Same results as story.c.
 */
#define DEMO_OVL_BPP 1u
#include "story.c"
