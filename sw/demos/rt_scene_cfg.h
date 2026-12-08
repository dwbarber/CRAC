/* rt_scene demo configuration (read by tb/fw_rt and tb/libcrac to build the matching model run). */
#ifndef RT_SCENE_CFG_H
#define RT_SCENE_CFG_H

#ifndef RTS_X0
#define RTS_X0            128      /* region origin, even */
#endif
#ifndef RTS_Y0
#define RTS_Y0            86
#endif
#ifndef RTS_W
#define RTS_W             16       /* even, <= 510 */
#endif
#ifndef RTS_H
#define RTS_H             8
#endif
#ifndef RTS_SPAN_ROWS
#define RTS_SPAN_ROWS     4        /* rows per raygen -> shadow -> shade span */
#endif
#define RTS_CAPTION       "RT 16x8"
#define RTS_CAPTION_COL   1
#define RTS_CAPTION_ROW   1
#define RTS_RING_OFF      0xB8000u /* ring buffer (RAM A offset), clear of Z8 */
#define RTS_RING_LOG2     13       /* 8 KiB */

#endif
