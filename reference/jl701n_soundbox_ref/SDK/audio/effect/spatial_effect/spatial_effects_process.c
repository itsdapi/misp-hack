#include "app_config.h"

#if ((defined TCFG_AUDIO_SPATIAL_EFFECT_ENABLE) && TCFG_AUDIO_SPATIAL_EFFECT_ENABLE)
#include "spatial_effects_process.h"
#include "task.h"
#include "spatial_effect.h"
#include "circular_buf.h"
#include "jlstream.h"

#define DATA_BULK_MAX		(1)
#define BULK_DATA_LEN       (4096)
struct data_bulk {
    struct list_head entry;
    s16 *buf;
    u16 len;
    volatile u16 used;
};

typedef struct {
    volatile u8 busy;
    u16 run_len;
    s16 *run_buff;
    void *priv;
    void *spatial_audio;
    struct data_bulk bulk[DATA_BULK_MAX];
    struct list_head in_head;
} aud_effect_t;
static aud_effect_t *aud_effect = NULL;

extern int spatial_effects_mode_switch(u8 mode);
static u8 spatial_audio_mode = 0;

void audio_spatial_open_msg_post()
{
    printf("%s", __func__);
    int err = 0;
    if (aud_effect) {
        err = os_taskq_post_msg("aud_effect", 2, SPATIAL_EFFECTS_OPEN, (int)aud_effect);
        printf("err %d", err);
        spatial_effects_mode_switch(spatial_audio_mode);
    }
}
void audio_spatial_close_msg_post()
{
    printf("%s", __func__);
    int err = 0;
    if (aud_effect) {
        err = os_taskq_post_msg("aud_effect", 2, SPATIAL_EFFECTS_CLOSE, (int)aud_effect);
        printf("err %d", err);
    }
}

void audio_spatial_effects_in_data(s16 *data, u16 len)
{
    aud_effect_t *effect = (aud_effect_t *)aud_effect;
    if (effect) {

        s16 *dat = data;
        int i = 0;
        for (i = 0; i < DATA_BULK_MAX; i++) {
            if (effect->bulk[i].used == 0) {
                break;
            } else {
            }
        }
        if (i < DATA_BULK_MAX) {
            effect->bulk[i].buf = data;
            effect->bulk[i].used = 0x55;
            effect->bulk[i].len = len;
            list_add_tail(&effect->bulk[i].entry, &effect->in_head);
        } else {
            printf(">>>data buf_in_full\n");
            /*align reset*/
            struct data_bulk *bulk;
            list_for_each_entry(bulk, &effect->in_head, entry) {
                bulk->used = 0;
                __list_del_entry(&bulk->entry);
            }
            return;
        }
        os_taskq_post_msg("aud_effect", 3, SPATIAL_EFFECTS_RUN, (int)dat, (int)len);
    }
}

static void *audio_spatial_effects_open()
{
    printf("%s", __func__);
    return spatial_audio_open();
}

static void audio_spatial_effects_close(void *spatial_audio)
{
    printf("%s", __func__);
    spatial_audio_close(spatial_audio);
    spatial_audio = NULL;
}

u8 get_spatial_effects_node_out_channel(void);
static void audio_spatial_effects_data_handler(s16 *data, u16 len)
{
    aud_effect_t *effect = (aud_effect_t *)aud_effect;
    struct data_bulk *bulk;

    if (!list_empty(&effect->in_head)) {
        bulk = list_first_entry(&effect->in_head, struct data_bulk, entry);
        list_del(&bulk->entry);
        data = bulk->buf;
        len = bulk->len;
        int wlen = len;
        if (effect->spatial_audio) {
            /* printf("s"); */
            /*设置输出声道*/
            spatial_audio_set_mapping_channel(effect->spatial_audio, get_spatial_effects_node_out_channel());
            /*音效处理*/
            wlen = spatial_audio_filter(effect->spatial_audio, data, len);
        } else {
            /* printf("y");  */
            wlen = spatial_audio_remapping_data_handler(get_spatial_effects_node_out_channel(), data, len);
        }
        extern int spatial_effects_node_output_handle(s16 * data, u16 len);
        spatial_effects_node_output_handle(data, wlen);
        bulk->used = 0;
    }

}

u8 get_spatial_effects_busy()
{
    aud_effect_t *effect = (aud_effect_t *)aud_effect;
    if (effect) {
        /* printf("busy %d,", effect->busy); */
        return effect->busy;
    }
    return 0;
}

static void aud_effect_task(void *p)
{
    printf("===Audio Effect Task===\n");
    aud_effect_t *effect = (aud_effect_t *)p;
    int wlen = 0;
    u8 pend = 1;
    int msg[16];
    int res;

    while (1) {
        if (pend) {
            res = os_taskq_pend("taskq", msg, ARRAY_SIZE(msg));
        } else {
            res = os_taskq_accept(ARRAY_SIZE(msg), msg);
        }
        effect->busy = 1;
        if (res == OS_TASKQ) {
            switch (msg[1]) {
            case SPATIAL_EFFECTS_OPEN:
                effect->spatial_audio = audio_spatial_effects_open();
                break;
            case SPATIAL_EFFECTS_CLOSE:
                audio_spatial_effects_close(effect->spatial_audio);
                effect->spatial_audio = NULL;
                break;
            case SPATIAL_EFFECTS_RUN:
                audio_spatial_effects_data_handler((s16 *)msg[2], msg[3]);
                break;
            case SPATIAL_EFFECTS_TASK_KILL:
                os_taskq_flush();
                os_sem_post((OS_SEM *)msg[2]);
                break;
            default:
                break;
            }
        }
        effect->busy = 0;
    }
}

u8 spatial_effect_node_is_running();
int audio_effect_process_start(void)
{
    int err = 0;

    if (spatial_effect_node_is_running() == 0) {
        printf("spatial_effect_node_is_running : %d", spatial_effect_node_is_running());
        return 0;
    }
    if (aud_effect) {
        printf("aud_effect is already open !!!");
        return -1;
    }
    aud_effect = zalloc(sizeof(aud_effect_t));
    printf("audio_dec_effect_process_start,need bufsize:%d\n", (int)sizeof(aud_effect_t));
    if (aud_effect == NULL) {
        printf("aud_effect malloc fail !!!");
        return -1;
    }

    INIT_LIST_HEAD(&aud_effect->in_head);
    err = task_create(aud_effect_task, aud_effect, "aud_effect");
    audio_spatial_open_msg_post();

    return err;
}

int audio_effect_process_stop(void)
{
    if (spatial_effect_node_is_running() == 0) {
        printf("spatial_effect_node_is_running : %d", spatial_effect_node_is_running());
        return 0;
    }
    int err = 0;
    printf("audio_effect_process_stop\n");
    if (aud_effect) {
        audio_spatial_close_msg_post();
        OS_SEM *sem = (OS_SEM *)zalloc(sizeof(OS_SEM));
        os_sem_create(sem, 0);
        /*处理消息队列满了的情况*/
        while (os_taskq_post_msg("aud_effect", 2, SPATIAL_EFFECTS_TASK_KILL, (int)sem)) {
            os_time_dly(1);
        }
        os_sem_pend(sem, 0);
        free(sem);
        task_kill("aud_effect");
        free(aud_effect);
        aud_effect = NULL;
    }
    return err;
}

void set_a2dp_spatial_audio_mode(u8 mode)
{
    aud_effect_t *effect = (aud_effect_t *)aud_effect;
    spatial_audio_mode = mode;
}

u8 get_a2dp_spatial_audio_mode(void)
{
    aud_effect_t *effect = (aud_effect_t *)aud_effect;
    return spatial_audio_mode;
}

int spatial_effects_mode_switch(u8 mode);
void spatial_audio_sensor_sleep(u8 en);
void spatial_audio_head_tracked_en(struct spatial_audio_context *ctx, u8 en);
void clock_refurbish(void);
/*空间音频模式选择
 * 0 ：关闭
 * 1 ：固定模式
 * 2 ：跟踪模式*/
void audio_spatial_effects_mode_switch(u8 mode)
{
    aud_effect_t *effect = (aud_effect_t *)aud_effect;
    clock_refurbish();
    set_a2dp_spatial_audio_mode(mode);
    if (mode == 0) {
        spatial_effects_mode_switch(mode);
        audio_effect_process_stop();
    } else if (mode == 1) {
        audio_effect_process_start();
        if (effect) {
            spatial_audio_head_tracked_en(effect->spatial_audio, 0);
            spatial_audio_sensor_sleep(1);
            spatial_effects_mode_switch(mode);
        }
    } else if (mode == 2) {
        audio_effect_process_start();
        if (effect) {
            spatial_audio_sensor_sleep(0);
            spatial_audio_head_tracked_en(effect->spatial_audio, 1);
            spatial_effects_mode_switch(mode);
        }
    }
}
#endif


