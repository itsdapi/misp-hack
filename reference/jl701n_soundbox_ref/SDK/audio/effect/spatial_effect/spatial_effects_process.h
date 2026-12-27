#ifndef _SPATIAL_EFFECTS_PROCESS_
#define _SPATIAL_EFFECTS_PROCESS_

#include "system/includes.h"

#define SPATIAL_EFFECTS_RUN         1
#define SPATIAL_EFFECTS_OPEN        2
#define SPATIAL_EFFECTS_CLOSE       3
#define SPATIAL_EFFECTS_TASK_KILL   4

/*资源初始化*/
int aud_spatial_sensor_init();
/*关闭资源*/
int aud_spatial_sensor_exit();
/*定时读取传感器数据到cbuf*/
int aud_spatial_sensor_run(void *priv, void *data, int len);
/*从cbuf读取传感器数据*/
int aud_spatial_sensor_data_read(s16 *data, int len);
/*当前传感器数据量*/
int aud_spatial_sensor_get_data_len();

void audio_spatial_open_msg_post();

void audio_spatial_close_msg_post();

void audio_spatial_effects_in_data(s16 *data, u16 len);

u8 get_spatial_effects_busy();

void set_a2dp_spatial_audio_mode(u8 mode);

u8 get_a2dp_spatial_audio_mode(void);

/*打开空间音频*/
int audio_effect_process_start(void);

/*关闭空间音频*/
int audio_effect_process_stop(void);

/*空间音频模式选择
 * 0 ：关闭
 * 1 ：固定模式
 * 2 ：跟踪模式*/
void audio_spatial_effects_mode_switch(u8 mode);

#endif
