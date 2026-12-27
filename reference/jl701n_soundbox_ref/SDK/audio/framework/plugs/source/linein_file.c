#include "source_node.h"
#include "asm/audio_adc.h"
#include "media/audio_splicing.h"
#include "linein_file.h"
#include "effects/effects_adj.h"
#include "sync/audio_clk_sync.h"

#if 0
#define adc_file_log	printf
#else
#define adc_file_log(...)
#endif/*log_en*/

extern struct audio_adc_hdl adc_hdl;

#define LINEIN_ADC_BUF_NUM        2	//linein_adc采样buf个数

struct linein_file_hdl {
    void *source_node;
    enum stream_scene scene;
    u8 start;
    u8 dump_cnt;
    u8 ch_num;
    u8 mute_en;
    u16 sample_rate;
    u16 irq_points;
    struct adc_linein_ch linein_ch;
    struct audio_adc_output_hdl adc_output;
    s16 *adc_buf;
    u8 adc_seq;
    u16 output_fade_in_gain;
    u8 output_fade_in;
};

struct linein_file_common {
    char name[16];
    u8 read_flag;				//读取配置的标志
    struct linein_file_hdl *hdl;	//当前ADC节点的句柄
    struct linein_file_cfg cfg;	//ADC的参数信息
};

static struct linein_file_common adc_f;

int adc_file_linein_open(struct adc_linein_ch *linein, int ch)
{
    struct linein_open_param linein_param = {0};
    int linein_gain = 0;
    int linein_pre_gain = 0;
    int ch_index = 0;

    u32 i = 0;
    for (i = 0; i < AUDIO_ADC_LINEIN_MAX_NUM; i++) {
        if (ch == BIT(i)) {
            ch_index = i;
            break;
        }
    }
    linein_param.linein_mode      = adc_f.cfg.param[ch_index].linein_mode;
    linein_param.linein_ain_sel   = adc_f.cfg.param[ch_index].linein_ain_sel;
    linein_param.linein_dcc       = adc_f.cfg.param[ch_index].linein_dcc;
    linein_gain                   = adc_f.cfg.param[ch_index].linein_gain;
    linein_pre_gain               = adc_f.cfg.param[ch_index].linein_pre_gain;

    audio_adc_linein_open(linein, ch, &adc_hdl, &linein_param);
    audio_adc_linein_set_gain(linein, ch, linein_gain);
    audio_adc_linein_gain_boost(ch, linein_pre_gain);
    return 0;
}

#if TCFG_AUDIO_LINEIN_ENABLE

struct linein_file_cfg *audio_linein_file_get_cfg(void)
{
    return &adc_f.cfg;
}

void audio_linein_file_init(void)
{
    if (!adc_f.read_flag) {
        adc_f.hdl = NULL;
        /*
         *解析配置文件内效果配置
         * */
        int len = sizeof(adc_f.cfg);
        char mode_index = 0;
        char cfg_index = 0;//目标配置项序号
        struct cfg_info info = {0};
        int rlen = syscfg_read(CFG_LINEIN_CFG_ID, &adc_f.cfg, sizeof(adc_f.cfg));
        if (rlen <= 0) {
            printf("linein_file read cfg data null !!!\n");
            len = 0;
        }
        if (len != sizeof(struct linein_file_cfg)) {
            printf("linein_file read cfg data err !!!\n");
            while (1);
        }

        adc_file_log(" %s len %d, sizeof(cfg) %lu\n", __func__,  len, sizeof(struct linein_file_cfg));

        adc_file_log(" adc_f.cfg.linein_en_map = %x\n", adc_f.cfg.linein_en_map);
        adc_file_log(" adc_f.cfg.linein_det_en = %x\n", adc_f.cfg.linein_det_en);
        u32 i = 0;
        for (i = 0; i < AUDIO_ADC_LINEIN_MAX_NUM; i++) {
            adc_file_log(" adc_f.cfg.param[%d].linein_mode      = %d\n", i, adc_f.cfg.param[i].linein_mode);
            adc_file_log(" adc_f.cfg.param[%d].linein_gain      = %d\n", i, adc_f.cfg.param[i].linein_gain);
            adc_file_log(" adc_f.cfg.param[%d].linein_pre_gain  = %d\n", i, adc_f.cfg.param[i].linein_pre_gain);
            adc_file_log(" adc_f.cfg.param[%d].linein_ain_sel   = %d\n", i, adc_f.cfg.param[i].linein_ain_sel);
            adc_file_log(" adc_f.cfg.param[%d].linein_dcc       = %d\n", i, adc_f.cfg.param[i].linein_dcc);
        }

        adc_f.read_flag = 1;
        for (int i = 0; i < AUDIO_ADC_LINEIN_MAX_NUM; i++) {
            if (adc_f.cfg.linein_en_map & BIT(i)) {
                audio_adc_add_ch(&adc_hdl, i);
            }
        }
    }
}



/**
 * @brief       LINEIN 的中断回调函数
 *
 * @param _hdl  LINEIN 节点的操作句柄
 * @param data  LINEIN 中断采集到的数据地址
 * @param len   LINEIN 单个通道中断采集到的数据字节长度
 */
static void adc_linein_output_handler(void *_hdl, s16 *data, int len)
{

    struct linein_file_hdl *hdl = (struct linein_file_hdl *)_hdl;
    struct stream_frame *frame;

    if (hdl->dump_cnt < 10) {
        hdl->dump_cnt++;
        return;
    }
    frame = source_plug_get_output_frame(hdl->source_node, (len * hdl->ch_num));
    if (frame) {
        if (hdl->ch_num != adc_hdl.max_adc_num) {
            //printf("l:%d,%d,%d\n",hdl->adc_seq,hdl->ch_num,adc_hdl.max_adc_num);
            if (adc_hdl.bit_width != ADC_BIT_WIDTH_16) {
                s32 *s32_src = (s32 *)data;
                s32 *s32_dst = (s32 *)frame->data;
                for (int i = 0; i < len / 4; i++) {
                    for (int j = 0; j < hdl->ch_num; j++) {
                        s32_dst[hdl->ch_num * i + j] = s32_src[adc_hdl.max_adc_num * i + hdl->adc_seq + j];
                    }
                }
            } else {
                s16 *s16_src = data;
                s16 *s16_dst = (s16 *)frame->data;
                for (int i = 0; i < len / 2; i++) {
                    for (int j = 0; j < hdl->ch_num; j++) {
                        s16_dst[hdl->ch_num * i + j] = s16_src[adc_hdl.max_adc_num * i + hdl->adc_seq + j];
                    }
                }
            }
        } else {
            memcpy(frame->data, data, (len * hdl->ch_num));
        }
        len *= hdl->ch_num;
        if (hdl->mute_en) {	//mute ADC
            memset((u8 *)frame->data, 0x0, len);
        }
        if (hdl->output_fade_in) {
            if (adc_hdl.bit_width == ADC_BIT_WIDTH_16) {
                s16 tmp_data;
                s16 *tmp_data_ptr = (s16 *)frame->data;
                /* printf("fade:%d\n",hdl->output_fade_in_gain); */
                for (int i = 0; i < len / 2; i++) {
                    tmp_data = tmp_data_ptr[i];
                    tmp_data_ptr[i] = tmp_data * hdl->output_fade_in_gain >> 8;
                }
                hdl->output_fade_in_gain += 1;
                if (hdl->output_fade_in_gain >= 256) {
                    hdl->output_fade_in = 0;
                }
            } else {
                s32 tmp_data;
                s32 *tmp_data_ptr = (s32 *)frame->data;
                /* printf("fade:%d\n",hdl->output_fade_in_gain); */
                for (int i = 0; i < len / 4; i++) {
                    tmp_data = tmp_data_ptr[i];
                    tmp_data_ptr[i] = tmp_data * hdl->output_fade_in_gain >> 8;
                }
                hdl->output_fade_in_gain += 1;
                if (hdl->output_fade_in_gain >= 256) {
                    hdl->output_fade_in = 0;
                }
            }
        }
        frame->len          = len;
        frame->flags        = FRAME_FLAG_SYS_TIMESTAMP_ENABLE;
        frame->timestamp    = audio_jiffies_usec();
        source_plug_put_output_frame(hdl->source_node, frame);
    }
}

static void *linein_init(void *source_node, struct stream_node *node)
{
    struct linein_file_hdl *hdl = zalloc(sizeof(*hdl));
    adc_f.hdl = hdl;
    hdl->source_node = source_node;
    node->type |= NODE_TYPE_IRQ;

    u32 i = 0;
    for (i = 0; i < AUDIO_ADC_LINEIN_MAX_NUM; i++) {
        if (adc_f.cfg.linein_en_map & BIT(i)) {
            hdl->ch_num++;
        }
    }

    adc_file_log("adc ch_num %d\n", hdl->ch_num);
    return hdl;
}

static void adc_ioc_get_fmt(struct linein_file_hdl *hdl, struct stream_fmt *fmt)
{
    fmt->coding_type = AUDIO_CODING_PCM;
    switch (hdl->ch_num) {
    case 2:
        fmt->sample_rate    = 44100;
        fmt->channel_mode   = AUDIO_CH_LR;
        break;
    default:
        fmt->sample_rate    = 44100;
        fmt->channel_mode   = AUDIO_CH_L;
        break;
    }
    hdl->sample_rate = fmt->sample_rate;

    if (adc_hdl.bit_width == ADC_BIT_WIDTH_24) {
        fmt->bit_wide = DATA_BIT_WIDE_24BIT;
    } else {
        fmt->bit_wide = DATA_BIT_WIDE_16BIT;
    }
}

static int adc_ioc_set_fmt(struct linein_file_hdl *hdl, struct stream_fmt *fmt)
{
    hdl->sample_rate = fmt->sample_rate;
    return 0;
}

static int linein_ioctl(void *_hdl, int cmd, int arg)
{
    u32 i = 0;
    int ret = 0;
    struct linein_file_hdl *hdl = (struct linein_file_hdl *)_hdl;
    switch (cmd) {
    case NODE_IOC_GET_FMT:
        adc_ioc_get_fmt(hdl, (struct stream_fmt *)arg);
        break;
    case NODE_IOC_SET_FMT:
        ret = adc_ioc_set_fmt(hdl, (struct stream_fmt *)arg);
        break;
    case NODE_IOC_SET_SCENE:
        hdl->scene = arg;
        break;
    case NODE_IOC_SET_PRIV_FMT:
        hdl->irq_points = arg;
        if (!adc_hdl.hw_buf) {
            hdl->adc_buf = zalloc(LINEIN_ADC_BUF_NUM * hdl->irq_points * ((adc_hdl.bit_width == ADC_BIT_WIDTH_16) ? 2 : 4) * adc_hdl.max_adc_num);
        }
        if (!hdl->adc_buf) {
            ret = -1;
        }
        adc_file_log("adc_buf points %d\n", hdl->irq_points);
        break;
    case NODE_IOC_START:
        if (hdl->start == 0) {
            hdl->output_fade_in = 1;
            hdl->start = 1;
            hdl->dump_cnt = 0;
            hdl->adc_seq = get_adc_seq(&adc_hdl, adc_f.cfg.linein_en_map); //查询模拟linein对应的ADC通道
            for (i = 0; i < AUDIO_ADC_LINEIN_MAX_NUM; i++) {
                if (adc_f.cfg.linein_en_map & BIT(i)) {
                    adc_file_linein_open(&hdl->linein_ch, BIT(i));
                }
            }
            if (!hdl->adc_buf && !adc_hdl.hw_buf) {	//避免没有设置ADC的中断点数，以及数据流stop之后重新start申请buffer
                if (!hdl->irq_points) {
                    hdl->irq_points = 256;
                }
                hdl->adc_buf = zalloc(LINEIN_ADC_BUF_NUM  * hdl->irq_points * ((adc_hdl.bit_width == ADC_BIT_WIDTH_16) ? 2 : 4)  * (adc_hdl.max_adc_num));
                if (!hdl->adc_buf) {
                    ret = -1;
                }
            }
            int ret = audio_adc_linein_set_buffs(&hdl->linein_ch, hdl->adc_buf, hdl->irq_points * 2, LINEIN_ADC_BUF_NUM);
            if (ret && hdl->adc_buf) {
                free(hdl->adc_buf);
                hdl->adc_buf = NULL;
            }
            audio_adc_linein_set_sample_rate(&hdl->linein_ch, hdl->sample_rate);

            hdl->adc_output.priv    = hdl;
            hdl->adc_output.handler = adc_linein_output_handler;
            audio_adc_add_output_handler(&adc_hdl, &hdl->adc_output);

            audio_adc_linein_start(&hdl->linein_ch);
        }
        break;
    case NODE_IOC_SUSPEND:
    case NODE_IOC_STOP:
        if (hdl->start) {
            hdl->start = 0;
            audio_adc_linein_close(&hdl->linein_ch);
            if (!adc_hdl.hw_buf) {
                hdl->adc_buf = NULL; //在adc 驱动中释放了这个buffer
            }
            audio_adc_del_output_handler(&adc_hdl, &hdl->adc_output);
        }
        break;
    }

    return ret;
}

static void linein_release(void *_hdl)
{
    struct linein_file_hdl *hdl = (struct linein_file_hdl *)_hdl;
    if (hdl->adc_buf) {
        /* free(hdl->adc_buf);  */ //由adc 驱动释放buffer
    }
    free(hdl);
    adc_f.hdl = NULL;
}


REGISTER_SOURCE_NODE_PLUG(linein_file_plug) = {
    .uuid       = NODE_UUID_LINEIN,
    .init       = linein_init,
    .ioctl      = linein_ioctl,
    .release    = linein_release,
};
#endif/*TCFG_AUDIO_LINEIN_ENABLE*/
