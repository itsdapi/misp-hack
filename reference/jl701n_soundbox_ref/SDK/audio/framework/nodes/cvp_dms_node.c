#include "jlstream.h"
#include "media/audio_base.h"
#include "circular_buf.h"
#include "cvp_node.h"
#include "app_config.h"

#if TCFG_AUDIO_DUT_ENABLE
#include "audio_dut_control.h"
#endif

/*(双MIC+ANS通话) || (双MIC+DNS通话)*/
#if ((defined TCFG_AUDIO_CVP_DMS_ANS_MODE) || (defined TCFG_AUDIO_CVP_DMS_DNS_MODE) \
 || (defined TCFG_AUDIO_CVP_DMS_FLEXIBLE_ANS_MODE) || (defined TCFG_AUDIO_CVP_DMS_FLEXIBLE_DNS_MODE))

#define CVP_INPUT_SIZE		256*3	//CVP输入缓存，short

//------------------stream.bin CVP参数文件解析结构-START---------------//
struct CVP_MIC_SEL_CONFIG {
    u8 talk_mic;		//主MIC通道选择
    u8 talk_ref_mic;	//副MIC通道选择
} __attribute__((packed));

struct CVP_REF_MIC_CONFIG {
    u8 en;          //ref 回采硬使能
    u8 ref_mic_ch;	//ref 硬回采MIC通道选择
} __attribute__((packed));

struct CVP_PRE_GAIN_CONFIG {
    u8 en;
    float talk_mic_gain;	//主MIC前级数字增益，default:0dB(-90 ~ 40dB)
    float talk_ref_mic_gain;	//副MIC前级数字增益，default:0dB(-90 ~ 40dB)
} __attribute__((packed));

struct CVP_AEC_CONFIG {
    u8 en;
    int aec_process_maxfrequency;	//default:8000,range[3000:8000]
    int aec_process_minfrequency;	//default:0,range[0:1000]
    int af_length;					//default:128 range[128:256]
} __attribute__((packed));

struct CVP_NLP_CONFIG {
    u8 en;
    int nlp_process_maxfrequency;	//default:8000,range[3000:8000]
    int nlp_process_minfrequency;	//default:0,range[0:1000]
    float overdrive;				//default:1,range[0:30]
} __attribute__((packed));

struct CVP_ENC_CONFIG {
    u8 en;
    int enc_process_maxfreq;		//default:8000,range[3000:8000]
    int enc_process_minfreq;		//default:0,range[0:1000]
    int sir_maxfreq;				//default:3000,range[1000:8000]
    float mic_distance;				//default:0.015,range[0.035:0.015]
    float target_signal_degradation;//default:1,range[0:1]
    float enc_aggressfactor;		//default:4.f,range[0:4]
    float enc_minsuppress;			//default:0.09f,range[0:0.1]
} __attribute__((packed));

struct CVP_ENC_FLEXIBLE_CONFIG {
    u8 en;
    float enc_suppress_pre;		//ENC前级压制，越大越强 default:0.6f,range[0:1]
    float enc_suppress_post;	//ENC后级压制，越大越强 default:0.15f,range[0:1]
    float enc_minsuppress;		//ENC后级压制下限 default:0.09f,range[0:1]
    float enc_disconverge_erle_thr;	//滤波器发散控制阈值，越大控制越强 default:-6.f,range[-20:5]
} __attribute__((packed));

struct CVP_ANS_CONFIG {
    u8 en;
    float aggressfactor;			//default:1.25,range[1:2]
    float minsuppress;				//default:0.04,range[0.01:0.1]
    float init_noise_lvl;			//default:-75dB,range[-100:-30]
} __attribute__((packed));

struct CVP_GLOBAL_CONFIG {
    float global_minsuppress;		//default:0.4,range[0.0:0.09]
} __attribute__((packed));

struct CVP_AGC_CONFIG {
    u8 en;
    float ndt_fade_in;  	//单端讲话淡入步进default: 1.3f(0.1 ~ 5 dB)
    float ndt_fade_out;  	//单端讲话淡出步进default: 0.7f(0.1 ~ 5 dB)
    float dt_fade_in;  		//双端讲话淡入步进default: 1.3f(0.1 ~ 5 dB)
    float dt_fade_out;  	//双端讲话淡出步进default: 0.7f(0.1 ~ 5 dB)
    float ndt_max_gain;   	//单端讲话放大上限,default: 12.f(0 ~ 24 dB)
    float ndt_min_gain;   	//单端讲话放大下限,default: 0.f(-20 ~ 24 dB)
    float ndt_speech_thr;   //单端讲话放大阈值,default: -50.f(-70 ~ -40 dB)
    float dt_max_gain;   	//双端讲话放大上限,default: 12.f(0 ~ 24 dB)
    float dt_min_gain;   	//双端讲话放大下限,default: 0.f(-20 ~ 24 dB)
    float dt_speech_thr;    //双端讲话放大阈值,default: -40.f(-70 ~ -40 dB)
    float echo_present_thr; //单端双端讲话阈值,default:-70.f(-70 ~ -40 dB)
} __attribute__((packed));

/*MFDT Parameters*/
struct CVP_MFDT_CONFIG {
    u8 en;
    float detect_time;           // // 检测时间s，影响状态切换的速度
    float detect_eng_diff_thr;   // 0~-90 dB 两个mic能量差异持续大于此阈值超过检测时间则会检测为故障
    float detect_eng_lowerbound; // 0~-90 dB 当处于故障状态时，正常的mic能量大于此阈值才会检测能量差异，避免安静环境下误判切回正常状态
    int MalfuncDet_MaxFrequency;// 检测信号的最大频率成分
    int MalfuncDet_MinFrequency;// 检测信号的最小频率成分
    int OnlyDetect;// 0 -> 故障切换到单mic模式， 1-> 只检测不切换
}  __attribute__((packed));

struct CVP_DEBUG_CONFIG {
    u8 output_sel; //输出数据选择
}  __attribute__((packed));

struct cvp_cfg_t {
    struct CVP_MIC_SEL_CONFIG mic_sel;
    struct CVP_REF_MIC_CONFIG ref_mic;
    struct CVP_PRE_GAIN_CONFIG pre_gain;
    struct CVP_AEC_CONFIG aec;
    struct CVP_NLP_CONFIG nlp;
#if (defined TCFG_AUDIO_CVP_DMS_ANS_MODE) || (defined TCFG_AUDIO_CVP_DMS_DNS_MODE)
    struct CVP_ENC_CONFIG enc;
#else
    struct CVP_ENC_FLEXIBLE_CONFIG enc;
#endif
    struct CVP_ANS_CONFIG ans;
#if (defined TCFG_AUDIO_CVP_DMS_ANS_MODE) || (defined TCFG_AUDIO_CVP_DMS_DNS_MODE)
    struct CVP_GLOBAL_CONFIG global;
#endif
    struct CVP_AGC_CONFIG agc;
#if (defined TCFG_AUDIO_CVP_DMS_ANS_MODE) || (defined TCFG_AUDIO_CVP_DMS_DNS_MODE)
    struct CVP_MFDT_CONFIG mfdt;
#endif
    struct CVP_DEBUG_CONFIG debug;
} __attribute__((packed));
//------------------stream.bin CVP参数文件解析结构-END---------------//

struct cvp_node_hdl {
    char name[16];
#if (defined TCFG_AUDIO_CVP_DMS_ANS_MODE) || (defined TCFG_AUDIO_CVP_DMS_DNS_MODE)
    AEC_DMS_CONFIG online_cfg;
#else
    DMS_FLEXIBLE_CONFIG online_cfg;
#endif
    struct stream_frame *frame[3];	//输入frame存储，算法输入缓存使用
    struct stream_node *node;		//节点句柄
    u8 buf_cnt;						//循环输入buffer位置
    u8 mic_swap;					//主副MIC顺序交换标志
    s16 buf[CVP_INPUT_SIZE];
    s16 buf_1[CVP_INPUT_SIZE];
    s16 *buf_2;
    u16 ref_sr;
    u16 source_uuid; //源节点uuid
    struct CVP_MIC_SEL_CONFIG mic_sel;
    struct CVP_REF_MIC_CONFIG ref_mic;
};

static struct cvp_node_hdl *g_cvp_hdl;

int cvp_node_output_handle(s16 *data, u16 len)
{
    struct stream_frame *frame;
    frame = jlstream_get_frame(g_cvp_hdl->node->oport, len);
    if (!frame) {
        return 0;
    }
    frame->len = len;
    memcpy(frame->data, data, len);
    jlstream_push_frame(g_cvp_hdl->node->oport, frame);
    return len;
}

extern float eq_db2mag(float x);
void cvp_node_param_cfg_update(struct cvp_cfg_t *cfg, void *priv)
{
#if (defined TCFG_AUDIO_CVP_DMS_ANS_MODE) || (defined TCFG_AUDIO_CVP_DMS_DNS_MODE)
    AEC_DMS_CONFIG *p = (AEC_DMS_CONFIG *)priv;
#else
    DMS_FLEXIBLE_CONFIG *p = (DMS_FLEXIBLE_CONFIG *)priv;
#endif

    if (g_cvp_hdl) {
        g_cvp_hdl->mic_swap = (cfg->mic_sel.talk_mic > cfg->mic_sel.talk_ref_mic) ? 1 : 0;
        g_cvp_hdl->mic_sel.talk_mic = cfg->mic_sel.talk_mic;
        g_cvp_hdl->mic_sel.talk_ref_mic = cfg->mic_sel.talk_ref_mic;
        g_cvp_hdl->ref_mic.en = cfg->ref_mic.en;
        g_cvp_hdl->ref_mic.ref_mic_ch = cfg->ref_mic.ref_mic_ch;
        if (g_cvp_hdl->buf_2 == NULL) {
            g_cvp_hdl->buf_2 = zalloc(CVP_INPUT_SIZE * sizeof(short));
        }
        printf("talk_mic %d, talk_ref_mic %d, ref mic en %d, ref_mic_ch %d", g_cvp_hdl->mic_sel.talk_mic, g_cvp_hdl->mic_sel.talk_ref_mic, g_cvp_hdl->ref_mic.en, g_cvp_hdl->ref_mic.ref_mic_ch);
    }
    p->adc_ref_en = cfg->ref_mic.en;

    //更新预处理参数
    struct audio_cvp_pre_param_t pre_cfg;
    pre_cfg.pre_gain_en = cfg->pre_gain.en;
    pre_cfg.talk_mic_gain = eq_db2mag(cfg->pre_gain.talk_mic_gain);
    pre_cfg.talk_ref_mic_gain = eq_db2mag(cfg->pre_gain.talk_ref_mic_gain);
    audio_cvp_probe_param_update(&pre_cfg);

    //更新算法参数
#if (defined TCFG_AUDIO_CVP_DMS_ANS_MODE) || (defined TCFG_AUDIO_CVP_DMS_DNS_MODE)
    p->enable_module = cfg->aec.en | (cfg->nlp.en << 1) | (cfg->ans.en << 2) | (cfg->enc.en << 3) | (cfg->agc.en << 4) | (cfg->mfdt.en << 6);
#else
    p->enable_module = cfg->aec.en | (cfg->nlp.en << 1) | (cfg->ans.en << 2) | (cfg->enc.en << 3) | (cfg->agc.en << 4);
#endif

    p->aec_process_maxfrequency = cfg->aec.aec_process_maxfrequency;
    p->aec_process_minfrequency = cfg->aec.aec_process_minfrequency;
    p->af_length = cfg->aec.af_length;

    p->nlp_process_maxfrequency = cfg->nlp.nlp_process_maxfrequency;
    p->nlp_process_minfrequency = cfg->nlp.nlp_process_minfrequency;
    p->overdrive = cfg->nlp.overdrive;

#if (defined TCFG_AUDIO_CVP_DMS_ANS_MODE) || (defined TCFG_AUDIO_CVP_DMS_DNS_MODE)
    p->enc_process_maxfreq = cfg->enc.enc_process_maxfreq;
    p->enc_process_minfreq = cfg->enc.enc_process_minfreq;
    p->sir_maxfreq = cfg->enc.sir_maxfreq;
    p->mic_distance = cfg->enc.mic_distance / 1000.0f;	//mm换算成m
    p->target_signal_degradation = eq_db2mag(cfg->enc.target_signal_degradation);	//dB转浮点
    p->enc_aggressfactor = cfg->enc.enc_aggressfactor;
    p->enc_minsuppress = cfg->enc.enc_minsuppress;
#else
    p->enc_suppress_pre = cfg->enc.enc_suppress_pre;
    p->enc_suppress_post = cfg->enc.enc_suppress_post;
    p->enc_minsuppress = cfg->enc.enc_minsuppress;
    p->enc_disconverge_erle_thr = cfg->enc.enc_disconverge_erle_thr;
#endif

    p->aggressfactor = cfg->ans.aggressfactor;
    p->minsuppress = cfg->ans.minsuppress;
    p->init_noise_lvl = cfg->ans.init_noise_lvl;

#if (defined TCFG_AUDIO_CVP_DMS_ANS_MODE) || (defined TCFG_AUDIO_CVP_DMS_DNS_MODE)
    p->global_minsuppress = cfg->global.global_minsuppress;
#endif

    p->ndt_fade_in = cfg->agc.ndt_fade_in;
    p->ndt_fade_out = cfg->agc.ndt_fade_out;
    p->dt_fade_in = cfg->agc.dt_fade_in;
    p->dt_fade_out = cfg->agc.dt_fade_out;
    p->ndt_max_gain = cfg->agc.ndt_max_gain;
    p->ndt_min_gain = cfg->agc.ndt_min_gain;
    p->ndt_speech_thr = cfg->agc.ndt_speech_thr;
    p->dt_max_gain = cfg->agc.dt_max_gain;
    p->dt_min_gain = cfg->agc.dt_min_gain;
    p->dt_speech_thr = cfg->agc.dt_speech_thr;
    p->echo_present_thr = cfg->agc.echo_present_thr;

#if (defined TCFG_AUDIO_CVP_DMS_ANS_MODE) || (defined TCFG_AUDIO_CVP_DMS_DNS_MODE)
    p->detect_time = cfg->mfdt.detect_time;            // in second
    p->detect_eng_diff_thr = cfg->mfdt.detect_eng_diff_thr;     //  dB
    p->detect_eng_lowerbound = cfg->mfdt.detect_eng_lowerbound; // 0~-90 dB start detect when mic energy lower than this
    p->MalfuncDet_MaxFrequency = cfg->mfdt.MalfuncDet_MaxFrequency;  //检测频率上限
    p->MalfuncDet_MinFrequency = cfg->mfdt.MalfuncDet_MinFrequency;   //检测频率下限
    p->OnlyDetect = cfg->mfdt.OnlyDetect;// 0 -> 故障切换到单mic模式， 1-> 只检测不切换
#endif
    p->output_sel = cfg->debug.output_sel;
}

struct cvp_cfg_t global_cvp_cfg;
int cvp_param_cfg_read(void)
{
    /*
     *解析配置文件内效果配置
     * */
    int len = 0;
    struct node_param ncfg = {0};
#if (defined TCFG_AUDIO_CVP_DMS_ANS_MODE)
    len = jlstream_read_node_data(NODE_UUID_CVP_DMS_ANS, 0XFF, (u8 *)&ncfg);
#elif (defined TCFG_AUDIO_CVP_DMS_DNS_MODE)
    len = jlstream_read_node_data(NODE_UUID_CVP_DMS_DNS, 0XFF, (u8 *)&ncfg);
#elif (defined TCFG_AUDIO_CVP_DMS_FLEXIBLE_ANS_MODE)
    len = jlstream_read_node_data(NODE_UUID_CVP_DMS_FLEXIBLE_ANS, 0XFF, (u8 *)&ncfg);
#else /*TCFG_AUDIO_CVP_DMS_FLEXIBLE_DNS_MODE*/
    len = jlstream_read_node_data(NODE_UUID_CVP_DMS_FLEXIBLE_DNS, 0XFF, (u8 *)&ncfg);
#endif
    if (len != sizeof(ncfg)) {
        printf("cvp_dms_name read ncfg err\n");
        return -2;
    }
    char mode_index = 0;
    char cfg_index = 0;//目标配置项序号
    struct cfg_info info = {0};
    if (!jlstream_read_form_node_info_base(mode_index, ncfg.name, cfg_index, &info)) {
        len = jlstream_read_form_cfg_data(&info, &global_cvp_cfg);
    }

    printf(" %s len %d, sizeof(global_cvp_cfg) %ld\n", __func__,  len, sizeof(global_cvp_cfg));
    if (len != sizeof(global_cvp_cfg)) {
        printf("cvp_dms_param read ncfg err\n");
        return -1 ;
    }
    return 0;
}

u8 cvp_get_talk_mic_ch(void)
{
    return global_cvp_cfg.mic_sel.talk_mic;
}

u8 cvp_get_talk_ref_mic_ch(void)
{
    return global_cvp_cfg.mic_sel.talk_ref_mic;
}

int cvp_node_param_cfg_read(void *priv, u8 ignore_subid)
{
#if (defined TCFG_AUDIO_CVP_DMS_ANS_MODE) || (defined TCFG_AUDIO_CVP_DMS_DNS_MODE)
    AEC_DMS_CONFIG *p = (AEC_DMS_CONFIG *)priv;
#else
    DMS_FLEXIBLE_CONFIG *p = (DMS_FLEXIBLE_CONFIG *)priv;
#endif
    struct cvp_cfg_t cfg;
    /*
     *解析配置文件内效果配置
     * */
    int len = 0;
    struct node_param ncfg = {0};
#if (defined TCFG_AUDIO_CVP_DMS_ANS_MODE)
    len = jlstream_read_node_data(NODE_UUID_CVP_DMS_ANS, 0XFF, (u8 *)&ncfg);
#elif (defined TCFG_AUDIO_CVP_DMS_DNS_MODE)
    len = jlstream_read_node_data(NODE_UUID_CVP_DMS_DNS, 0XFF, (u8 *)&ncfg);
#elif (defined TCFG_AUDIO_CVP_DMS_FLEXIBLE_ANS_MODE)
    len = jlstream_read_node_data(NODE_UUID_CVP_DMS_FLEXIBLE_ANS, 0XFF, (u8 *)&ncfg);
#else /*TCFG_AUDIO_CVP_DMS_FLEXIBLE_DNS_MODE*/
    len = jlstream_read_node_data(NODE_UUID_CVP_DMS_FLEXIBLE_DNS, 0XFF, (u8 *)&ncfg);
#endif
    if (len != sizeof(ncfg)) {
        printf("cvp_dms_node read ncfg err\n");
        return 0;
    }

    char mode_index = 0;
    char cfg_index = 0;//目标配置项序号
    struct cfg_info info = {0};
    if (!jlstream_read_form_node_info_base(mode_index, ncfg.name, cfg_index, &info)) {
        len = jlstream_read_form_cfg_data(&info, &cfg);
    }
    printf(" %s len %d, sizeof(cfg) %ld\n", __func__,  len, sizeof(cfg));
    if (len != sizeof(cfg)) {
        return 0 ;
    }

    /*
     *获取在线调试的临时参数
     * */
    if (g_cvp_hdl) {
        memcpy(g_cvp_hdl->name, ncfg.name, sizeof(ncfg.name));
        if (jlstream_read_effects_online_param(g_cvp_hdl->node->uuid, g_cvp_hdl->name, &cfg, sizeof(cfg))) {
            printf("get cvp online param\n");
        }
    }
    cvp_node_param_cfg_update(&cfg, p);

#if (defined TCFG_AUDIO_CVP_DMS_ANS_MODE) || (defined TCFG_AUDIO_CVP_DMS_DNS_MODE)
    return sizeof(AEC_DMS_CONFIG);
#else
    return sizeof(DMS_FLEXIBLE_CONFIG);
#endif
}

/*节点输出回调处理，可处理数据或post信号量*/
__STREAM_CACHE_CODE
static void cvp_handle_frame(struct stream_iport *iport, struct stream_note *note)
{
    struct cvp_node_hdl *hdl = (struct cvp_node_hdl *)iport->private_data;
    struct stream_node *node = iport->node;
    s16 *dat, *tbuf_0, *tbuf_1, *tbuf_2;
    int wlen;
    struct stream_frame *in_frame;
    u8 mic_ch = audio_adc_file_get_mic_en_map();

    while (1) {
        in_frame = jlstream_pull_frame(iport, note);		//从iport读取数据
        if (!in_frame) {
            break;
        }
#if TCFG_AUDIO_DUT_ENABLE
        //产测bypass 模式 不经过算法
        if (cvp_dut_mode_get() == CVP_DUT_MODE_BYPASS) {
            jlstream_push_frame(node->oport, in_frame);
            continue;
        }
#endif
        if (hdl->ref_mic.en) { //参考数据硬回采
            wlen = in_frame->len / 3 / 2;	//一个ADC的点数
            //模仿ADCbuff的存储方法
            tbuf_0 = hdl->buf + (wlen * hdl->buf_cnt);
            tbuf_1 = hdl->buf_1 + (wlen * hdl->buf_cnt);
            tbuf_2 = hdl->buf_2 + (wlen * hdl->buf_cnt);
            if (++hdl->buf_cnt > ((CVP_INPUT_SIZE / 256) - 1)) {
                hdl->buf_cnt = 0;
            }
            /*拆分mic数据*/
            dat = (s16 *)in_frame->data;
            for (int i = 0; i < wlen; i++) {
                tbuf_0[i] = dat[3 * i];
                tbuf_1[i] = dat[3 * i + 1];
                tbuf_2[i] = dat[3 * i + 2];
            }
            u8 cnt = 0;
            u8 talk_data_num = 0;//记录通话MIC数据位置
            s16 *mic_data[3];
            mic_data[0] = tbuf_0;
            mic_data[1] = tbuf_1;
            mic_data[2] = tbuf_2;
            for (int i = 0; i < 4; i++) {
                if ((mic_ch & BIT(i)) == hdl->ref_mic.ref_mic_ch) {
                    audio_aec_refbuf(mic_data[cnt++], NULL, wlen << 1);
                    continue;
                }
                if ((mic_ch & BIT(i)) == hdl->mic_sel.talk_mic) {
                    talk_data_num = cnt++;
                    continue;
                }
                if ((mic_ch & BIT(i)) == hdl->mic_sel.talk_ref_mic) {
                    audio_aec_inbuf_ref(mic_data[cnt++], wlen << 1);
                    continue;
                }
            }
            /*通话MIC数据需要最后传进算法*/
            audio_aec_inbuf(mic_data[talk_data_num], wlen << 1);

        } else {//参考数据软回采
            wlen = in_frame->len >> 2;	//一个ADC的点数
            //模仿ADCbuff的存储方法
            tbuf_0 = hdl->buf + (wlen * hdl->buf_cnt);
            tbuf_1 = hdl->buf_1 + (wlen * hdl->buf_cnt);
            if (++hdl->buf_cnt > ((CVP_INPUT_SIZE / 256) - 1)) {
                hdl->buf_cnt = 0;
            }
            dat = (s16 *)in_frame->data;
            for (int i = 0; i < wlen; i++) {
                tbuf_0[i]     = dat[2 * i];
                tbuf_1[i] = dat[2 * i + 1];
            }
            if (hdl->mic_swap) {
                audio_aec_inbuf_ref(tbuf_0, wlen << 1);
                audio_aec_inbuf(tbuf_1, wlen << 1);
            } else {
                audio_aec_inbuf_ref(tbuf_1, wlen << 1);
                audio_aec_inbuf(tbuf_0, wlen << 1);
            }
        }
        jlstream_free_frame(in_frame);	//释放iport资源
    }
}

/*节点预处理-在ioctl之前*/
static int cvp_adapter_bind(struct stream_node *node, u16 uuid)
{
    struct cvp_node_hdl *hdl = malloc(sizeof(*hdl));

    memset(hdl, 0, sizeof(*hdl));

    node->type = NODE_TYPE_ASYNC;

    hdl->node = node;
    node->private_data = hdl;	//保存私有信息
    hdl->buf_cnt = 0;
    g_cvp_hdl = hdl;

    return 0;
}

/*打开改节点输入接口*/
static void cvp_ioc_open_iport(struct stream_iport *iport)
{
    iport->handle_frame = cvp_handle_frame;				//注册输出回调
    iport->private_data = iport->node->private_data;	//保存节点私有句柄
}

/*节点参数协商*/
static int cvp_ioc_negotiate(struct stream_iport *iport)
{
    return 0;
}

/*节点start函数*/
static void cvp_ioc_start(struct cvp_node_hdl *hdl)
{
    struct stream_fmt *fmt = &hdl->node->oport->fmt;
    struct audio_aec_init_param_t init_param;
    init_param.sample_rate = fmt->sample_rate;
    init_param.ref_sr = hdl->ref_sr;
    u8 mic_num = 0; //算法需要使用的MIC个数

    audio_aec_init(&init_param);

    if (hdl->source_uuid == NODE_UUID_ADC) {
        if (hdl->ref_mic.en) {
            /*硬回采需要开3个MIC*/
            mic_num = 3;
        } else {
            /*硬回采需要开2个MIC*/
            mic_num = 2;
        }
        if (audio_adc_file_get_esco_mic_num() != mic_num) {
#if TCFG_AUDIO_DUT_ENABLE
            //使能产测时，只有算法模式才需判断
            if (cvp_dut_mode_get() == CVP_DUT_MODE_ALGORITHM) {
                ASSERT(0, "CVP_DMS, ESCO MIC num is %d != %d\n", audio_adc_file_get_esco_mic_num(), mic_num);
            }
#else
            ASSERT(0, "CVP_DMS, ESCO MIC num is %d != %d\n", audio_adc_file_get_esco_mic_num(), mic_num);
#endif
        }
    }
}

/*节点stop函数*/
static void cvp_ioc_stop(struct cvp_node_hdl *hdl)
{
    if (hdl) {
        audio_aec_close();
    }
}

static int cvp_ioc_update_parm(struct cvp_node_hdl *hdl, int parm)
{
    int ret = false;
    struct cvp_cfg_t *cfg = (struct cvp_cfg_t *)parm;
    if (hdl) {
        cvp_node_param_cfg_update(cfg, &hdl->online_cfg);
#if (defined TCFG_AUDIO_CVP_DMS_ANS_MODE) || (defined TCFG_AUDIO_CVP_DMS_DNS_MODE)
        aec_dms_cfg_update(&hdl->online_cfg);
#else
        aec_dms_flexible_cfg_update(&hdl->online_cfg);
#endif
        ret = true;
    }
    return ret;
}

/*节点ioctl函数*/
static int cvp_adapter_ioctl(struct stream_iport *iport, int cmd, int arg)
{
    int ret = 0;
    struct cvp_node_hdl *hdl = (struct cvp_node_hdl *)iport->private_data;

    switch (cmd) {
    case NODE_IOC_OPEN_IPORT:
        cvp_ioc_open_iport(iport);
        break;
    case NODE_IOC_OPEN_OPORT:
        break;
    case NODE_IOC_CLOSE_IPORT:
        break;
    case NODE_IOC_NEGOTIATE:
        *(int *)arg |= cvp_ioc_negotiate(iport);
        break;
    case NODE_IOC_SET_FMT:
        hdl->ref_sr = (u16)arg;
        break;
    case NODE_IOC_START:
        cvp_ioc_start(hdl);
        break;
    case NODE_IOC_SUSPEND:
    case NODE_IOC_STOP:
        cvp_ioc_stop(hdl);
        break;
    case NODE_IOC_NAME_MATCH:
        if (!strcmp((const char *)arg, hdl->name)) {
            ret = 1;
        }
        break;
    case NODE_IOC_SET_PARAM:
        ret = cvp_ioc_update_parm(hdl, arg);
        break;
    case NODE_IOC_SET_PRIV_FMT:
        hdl->source_uuid = (u16)arg;
        printf("source_uuid %x", (int)hdl->source_uuid);
        break;
    }

    return ret;
}

/*节点用完释放函数*/
static void cvp_adapter_release(struct stream_node *node)
{
    if (g_cvp_hdl->buf_2) {
        free(g_cvp_hdl->buf_2);
        g_cvp_hdl->buf_2 = NULL;
    }
    free(g_cvp_hdl);
    g_cvp_hdl = NULL;
}

/*节点adapter 注意需要在sdk_used_list声明，否则会被优化*/
REGISTER_STREAM_NODE_ADAPTER(cvp_node_adapter) = {
#if (defined TCFG_AUDIO_CVP_DMS_ANS_MODE)
    .name       = "cvp_dms_ans",
    .uuid       = NODE_UUID_CVP_DMS_ANS,
#elif (defined TCFG_AUDIO_CVP_DMS_DNS_MODE)
    .name       = "cvp_dms_dns",
    .uuid       = NODE_UUID_CVP_DMS_DNS,
#elif (defined TCFG_AUDIO_CVP_DMS_FLEXIBLE_ANS_MODE)
    .name       = "cvp_dms_flexible_ans",
    .uuid       = NODE_UUID_CVP_DMS_FLEXIBLE_ANS,
#else /*TCFG_AUDIO_CVP_DMS_FLEXIBLE_DNS_MODE*/
    .name       = "cvp_dms_flexible_dns",
    .uuid       = NODE_UUID_CVP_DMS_FLEXIBLE_DNS,
#endif
    .bind       = cvp_adapter_bind,
    .ioctl      = cvp_adapter_ioctl,
    .release    = cvp_adapter_release,
};

//注册工具在线调试
REGISTER_ONLINE_ADJUST_TARGET(cvp_dms) = {
#ifdef TCFG_AUDIO_CVP_DMS_ANS_MODE
    .uuid       = NODE_UUID_CVP_DMS_ANS,
#elif (defined TCFG_AUDIO_CVP_DMS_DNS_MODE)
    .uuid       = NODE_UUID_CVP_DMS_DNS,
#elif (defined TCFG_AUDIO_CVP_DMS_FLEXIBLE_ANS_MODE)
    .uuid       = NODE_UUID_CVP_DMS_FLEXIBLE_ANS,
#else /*TCFG_AUDIO_CVP_DMS_FLEXIBLE_DNS_MODE*/
    .uuid       = NODE_UUID_CVP_DMS_FLEXIBLE_DNS,
#endif
};

#endif/* TCFG_AUDIO_CVP_DMS_ANS_MODE || TCFG_AUDIO_CVP_DMS_DNS_MODE*/

