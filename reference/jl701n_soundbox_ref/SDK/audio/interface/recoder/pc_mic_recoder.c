#include "pc_mic_recoder.h"
#include "sdk_config.h"
#include "media/includes.h"
#include "jlstream.h"
#include "uac_stream.h"

#if TCFG_USB_SLAVE_AUDIO_MIC_ENABLE

typedef enum {
    PC_MIC_STA_CLOSE,
    PC_MIC_STA_WAIT_CLOSE,
    PC_MIC_STA_OPEN,
    PC_MIC_STA_WAIT_OPEN,
} pc_mic_state_t;
pc_mic_state_t g_pc_mic_state;

struct pc_mic_recoder {
    struct jlstream *stream;
};
static struct pc_mic_recoder *g_pc_mic_recoder = NULL;


static void pc_mic_recoder_callback(void *private_data, int event)
{
    struct pc_mic_recoder *recoder = g_pc_mic_recoder;
    struct jlstream *stream = (struct jlstream *)private_data;

    switch (event) {
    case STREAM_EVENT_START:
        break;
    }
}

int pc_mic_recoder_open(void)
{
    int err;
    struct pc_mic_recoder *recoder = NULL;
    if (g_pc_mic_recoder) {
        r_printf("## %s, pc mic recoder is busy!\n", __func__);
        return -EBUSY;
    }
    u16 uuid = jlstream_event_notify(STREAM_EVENT_GET_PIPELINE_UUID, (int)"pc_mic");
    if (uuid == 0) {
        return -EFAULT;
    }
    recoder = zalloc(sizeof(*recoder));
    if (!recoder) {
        return -ENOMEM;
    }
    recoder->stream = jlstream_pipeline_parse(uuid, NODE_UUID_ADC);

    if (!recoder->stream) {
        err = -ENOMEM;
        goto __exit0;
    }

    //设置ADC的中断点数
    err = jlstream_node_ioctl(recoder->stream, NODE_UUID_SOURCE, NODE_IOC_SET_PRIV_FMT, 256);
    if (err) {
        goto __exit1;
    }
    jlstream_set_callback(recoder->stream, recoder->stream, pc_mic_recoder_callback);
    jlstream_set_scene(recoder->stream, STREAM_SCENE_PC_MIC);
    err = jlstream_start(recoder->stream);
    if (err) {
        goto __exit1;
    }

    g_pc_mic_state = PC_MIC_STA_OPEN;
    g_pc_mic_recoder = recoder;

    return 0;

__exit1:
    jlstream_release(recoder->stream);
__exit0:
    free(recoder);
    return err;
}


void pc_mic_recoder_close(void)
{
    struct pc_mic_recoder *recoder = g_pc_mic_recoder;

    if (!recoder) {
        return;
    }
    //pc_mic_get_node_state 返回1代表有收到数据
    jlstream_stop(recoder->stream, 0);
    jlstream_release(recoder->stream);

    free(recoder);
    g_pc_mic_recoder = NULL;

    jlstream_event_notify(STREAM_EVENT_CLOSE_RECODER, (int)"pc_mic");

    g_pc_mic_state = PC_MIC_STA_CLOSE;
}

//重启pc mic
static void pc_mic_recoder_restart(void)
{
    if (g_pc_mic_state == PC_MIC_STA_OPEN) {
        pc_mic_recoder_close();
        pc_mic_recoder_open();
    }
}

bool pc_mic_recoder_runing()
{
    return g_pc_mic_recoder != NULL;
}

int pc_mic_recoder_open_by_taskq(void)
{
    int msg[2];
    int ret = 0;
    if (g_pc_mic_state == PC_MIC_STA_CLOSE ||
        g_pc_mic_state == PC_MIC_STA_WAIT_CLOSE) {

        g_pc_mic_state = PC_MIC_STA_WAIT_OPEN;
        msg[0] = (int)pc_mic_recoder_open;
        msg[1] = 0;
        ret = os_taskq_post_type("app_core", Q_CALLBACK, 2, msg);
    }
    return ret;
}

int pc_mic_recoder_close_by_taskq(void)
{
    int msg[2];
    int ret = 0;
    if (g_pc_mic_state == PC_MIC_STA_OPEN ||
        g_pc_mic_state == PC_MIC_STA_WAIT_OPEN) {

        g_pc_mic_state = PC_MIC_STA_WAIT_CLOSE;
        msg[0] = (int)pc_mic_recoder_close;
        msg[1] = 0;
        ret = os_taskq_post_type("app_core", Q_CALLBACK, 2, msg);
    }
    return ret;
}

int pc_mic_recoder_restart_by_taskq(void)
{
    int msg[2];
    int ret = 0;
    msg[0] = (int)pc_mic_recoder_restart;
    msg[1] = 0;
    ret = os_taskq_post_type("app_core", Q_CALLBACK, 2, msg);
    return ret;
}

#endif


