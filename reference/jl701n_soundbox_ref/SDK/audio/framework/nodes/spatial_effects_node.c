#include "app_config.h"
#if ((defined TCFG_AUDIO_SPATIAL_EFFECT_ENABLE) && TCFG_AUDIO_SPATIAL_EFFECT_ENABLE)
#include "jlstream.h"
#include "media/audio_base.h"
#include "circular_buf.h"
#include "cvp_node.h"
#include "spatial_effects_process.h"
#include "spatial_effect.h"

struct spatial_effects_node_hdl {
    u8 mode;
    char name[16];
    u8 out_channel;
    struct stream_node *node;		//节点句柄
    struct stream_frame *in_frame;
    volatile u8 pend_frame;
};
static struct spatial_effects_node_hdl *spatial_effects_hdl = NULL;

int spatial_effects_node_output_handle(s16 *data, u16 len)
{
    struct stream_frame *frame;
    struct spatial_effects_node_hdl *hdl = spatial_effects_hdl;
    /* putchar('o'); */
    if (hdl) {
        hdl->in_frame->len = len;
        jlstream_push_frame(hdl->node->oport, hdl->in_frame);
        hdl->pend_frame = 0;
    }
    return len;
}

int spatial_effects_node_param_cfg_read(void *cfg, int size)
{
    int len = 0;
    struct spatial_effects_node_hdl *hdl = spatial_effects_hdl;

    /*
     *获取配置文件内的参数,及名字
     * */
    if (!jlstream_read_node_data_new(hdl->node->uuid, hdl->node->subid, (void *)cfg, hdl->name)) {
        log_error("%s, read node data err\n", __FUNCTION__);
        return 0 ;
    }

    /*
     *获取在线调试的临时参数
     * */
    if (hdl) {
        if (jlstream_read_effects_online_param(hdl->node->uuid, hdl->name, cfg, size)) {
            printf("get spatial effects online param\n");
        }
    }

    return len;
}

extern u8 get_a2dp_spatial_audio_mode(void);
extern void set_a2dp_spatial_audio_mode(u8 mode);
int spatial_effects_mode_switch(u8 mode)
{
    struct spatial_effects_node_hdl *hdl = spatial_effects_hdl;
    if (hdl) {
        hdl->mode = mode;
        set_a2dp_spatial_audio_mode(mode);
        printf("mode: %d", hdl->mode);
    }
    return 0;
}

int get_spatial_effects_mode(u8 mode)
{
    struct spatial_effects_node_hdl *hdl = spatial_effects_hdl;
    if (hdl) {
        printf("mode: %d", hdl->mode);
        return hdl->mode;
    }
    return 0;
}

u8 get_spatial_effects_node_out_channel(void)
{
    struct spatial_effects_node_hdl *hdl = spatial_effects_hdl;
    if (hdl) {
        return hdl->out_channel;
    }
    return 0;
}

u8 spatial_effect_node_is_running()
{
    return (spatial_effects_hdl ? 1 : 0);
}

/*节点输出回调处理，可处理数据或post信号量*/
static void spatial_effects_handle_frame(struct stream_iport *iport, struct stream_note *note)
{
    struct stream_node *node = iport->node;
    struct spatial_effects_node_hdl *hdl = (struct spatial_effects_node_hdl *)iport->private_data;
    s16 *dat;
    int wlen;
    struct stream_frame *in_frame;
    if (hdl == NULL) {
        return;
    }
    while (1) {
        if (hdl->pend_frame) {
            return;
        }
        in_frame = jlstream_pull_frame(iport, note);		//从iport读取数据
        if (!in_frame) {
            break;
        }
        /* putchar('q'); */
        if (!hdl->mode) {
            //双变单
            /* printf("%d", in_frame->len); */
            in_frame->len  = spatial_audio_remapping_data_handler(hdl->out_channel, in_frame->data, in_frame->len);
            jlstream_push_frame(node->oport, in_frame);
        } else {
            hdl->in_frame = in_frame;
            dat = (s16 *)in_frame->data;
            extern void audio_spatial_effects_in_data(s16 * data, u16 len);
            audio_spatial_effects_in_data(dat, in_frame->len);
            /* jlstream_free_frame(in_frame);	//释放iport资源 */
            hdl->pend_frame = 1;
#if (TCFG_AUDIO_SPATIAL_EFFECT_ENABLE && TCFG_SENSOR_DATA_READ_IN_DEC_TASK)
            extern int aud_spatial_sensor_run(void *priv, void *data, int len);
            aud_spatial_sensor_run(NULL, NULL, 0);
#endif
        }
    }
}

static int spatial_effects_adapter_bind(struct stream_node *node, u16 uuid)
{
    struct spatial_effects_node_hdl *hdl = zalloc(sizeof(struct spatial_effects_node_hdl));

    node->private_data = hdl;
    hdl->node = node;
    hdl->mode = get_a2dp_spatial_audio_mode();
    spatial_effects_hdl = hdl;
    return 0;
}

/*打开改节点输入接口*/
static void spatial_effects_ioc_open_iport(struct stream_iport *iport)
{
    iport->handle_frame = spatial_effects_handle_frame;
    iport->private_data = iport->node->private_data;
}

/*节点参数协商*/
static int spatial_effects_ioc_negotiate(struct stream_iport *iport)
{
    struct stream_oport *oport = iport->node->oport;
    struct stream_fmt *in_fmt = &iport->prev->fmt;
    struct spatial_effects_node_hdl *hdl = (struct spatial_effects_node_hdl *)iport->private_data;

    if (hdl) {
        hdl->out_channel = oport->fmt.channel_mode;
    }

    return 0;
}

/*节点start函数*/
static void spatial_effects_ioc_start(struct spatial_effects_node_hdl *hdl)
{
    if (hdl) {
        if (hdl->mode) {
            extern int audio_effect_process_start(void);
            audio_effect_process_start();
        }
    }
}

/*节点stop函数*/
static void spatial_effects_ioc_stop(struct spatial_effects_node_hdl *hdl)
{
    if (hdl) {
        if (hdl->mode) {
            extern int audio_effect_process_stop(void);
            audio_effect_process_stop();
        }
    }
}

static int spatial_effects_ioc_update_parm(struct spatial_effects_node_hdl *hdl, int parm)
{
    int ret = false;
    if (hdl) {
        spatial_effect_online_updata((void *)parm);
        ret = true;
    }
    return ret;
}

/*节点ioctl函数*/
static int spatial_effects_adapter_ioctl(struct stream_iport *iport, int cmd, int arg)
{
    int ret = 0;
    struct spatial_effects_node_hdl *hdl = (struct spatial_effects_node_hdl *)iport->private_data;

    switch (cmd) {
    case NODE_IOC_OPEN_IPORT:
        spatial_effects_ioc_open_iport(iport);
        break;
    case NODE_IOC_OPEN_OPORT:
        break;
    case NODE_IOC_CLOSE_IPORT:
        break;
    case NODE_IOC_NEGOTIATE:
        *(int *)arg |= spatial_effects_ioc_negotiate(iport);
        break;
    case NODE_IOC_SET_FMT:
        break;
    case NODE_IOC_START:
        spatial_effects_ioc_start(hdl);
        break;
    case NODE_IOC_SUSPEND:
    case NODE_IOC_STOP:
        spatial_effects_ioc_stop(hdl);
        break;
    case NODE_IOC_NAME_MATCH:
        if (!strcmp((const char *)arg, hdl->name)) {
            ret = 1;
        }
        break;
    case NODE_IOC_SET_PARAM:
        ret = spatial_effects_ioc_update_parm(hdl, arg);
        break;
    }

    return ret;
}

/*节点用完释放函数*/
static void spatial_effects_adapter_release(struct stream_node *node)
{
    if (spatial_effects_hdl) {
        spatial_effects_hdl->node = NULL;
        spatial_effects_hdl->in_frame = NULL;
        free(spatial_effects_hdl);
        spatial_effects_hdl = NULL;
    }
    if (node->private_data) {
        node->private_data = NULL;
    }
}

/*节点adapter 注意需要在sdk_used_list声明，否则会被优化*/
REGISTER_STREAM_NODE_ADAPTER(spatial_effects_node_adapter) = {
    .name       = "spatial_effects",
    .uuid       = NODE_UUID_SPATIAL_EFFECTS,
    .bind       = spatial_effects_adapter_bind,
    .ioctl      = spatial_effects_adapter_ioctl,
    .release    = spatial_effects_adapter_release,
    .ability_channel_in = 2, //输入只支持双声道
};


//注册工具在线调试
REGISTER_ONLINE_ADJUST_TARGET(spatial_effects) = {
    .uuid       = NODE_UUID_SPATIAL_EFFECTS,
};
#endif
