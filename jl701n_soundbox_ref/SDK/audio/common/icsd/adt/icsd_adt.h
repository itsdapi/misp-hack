#ifndef _ICSD_ADT_H
#define _ICSD_ADT_H

#include "generic/typedef.h"
#include "os/os_type.h"
#include "os/os_api.h"
#include "classic/tws_api.h"

#if 0
#define _adt_printf printf                  //打开智能免摘库打印信息
#else
extern int printf_off(const char *format, ...);
#define _adt_printf printf_off
#endif/*log_en*/

#if 1
#define _wat_printf printf                  //打开广域点击库打印信息
#else
extern int printf_off(const char *format, ...);
#define _wat_printf printf_off
#endif/*log_en*/

#if 1
#define _wind_printf printf                 //打开风噪检测库打印信息
#else
extern int printf_off(const char *format, ...);
#define _wind_printf printf_off
#endif/*log_en*/

#define ADT_CALIBRATION_EN      0

#define ADT_USE_ADAPTIVE_SZ         0//使用自适应SZ


#define ADT_VOICE               BIT(0)
#define ADT_WIND                BIT(1)
#define ADT_WAT                 BIT(2)

#define ICSD_ADT_ON        	 	BIT(0)
#define ICSD_MIC_DATA_EN  	 	BIT(1)
#define ICSD_ANC_DATA_EN     	BIT(2)
#define ICSD_ANCDMA_START    	BIT(4)
#define ICSD_ADT_CLOSEING    	BIT(5)
#define ICSD_ADT_SUSPENDED    	BIT(6)
#define ICSD_EIN_ON        	 	BIT(7)


#define ICSD_WAT_ON        	 	BIT(0)
#define ICSD_WAT_GET_MAXRANGE  	BIT(1)
#define ICSD_WAT_SUSPENDED    	BIT(2)

#define ICSD_VWAT_ANCDMA_DEAL 	BIT(1)
#define ICSD_VWAT_RUNING      	BIT(2)


#define ANC_WIN_LEN    			128///512
#define ANC_WIN_STEP   			4
#define ANC_WIN_NUM    			16 //32 //ANC_WIN_LEN/ANC_WIN_STEP
#define ANC_DOV_THR    			700 //800
#define ICSD_WAT_TWS_TTIME      200
#define SZ_OUT_LEN    			28

struct icsd_acoustic_detector_infmt {
    u8 ff_gain;
    u8 fb_gain;
    u8 adt_mode;         // TWS: 0 HEADSET: 1
    u8 dac_mode;		 //低压0 高压1
    u8 mic0_type;        // MIC0 类型
    u8 mic1_type;        // MIC1 类型
    u8 mic2_type;        // MIC2 类型
    u8 mic3_type;        // MIC3 类型
    u8 sensitivity;      //智能免摘灵敏度设置
    void *lfb_coeff;
    void *lff_coeff;
    void *ltrans_coeff;
    void *ltransfb_coeff;
    float gains_l_fbgain;
    float gains_l_ffgain;
    float gains_l_transgain;
    float gains_l_transfbgain;
    u8    gain_sign;
    u8    lfb_yorder;
    u8    lff_yorder;
    u8    ltrans_yorder;
    u8    ltransfb_yorder;
    u32   trans_alogm;
    u32   alogm;

    void *alloc_ptr;    //外部申请的ram地址
    /*
        算法结果输出
        voice_state: 0 无讲话； 1 有讲话
        wind_lvl: 0-70 风噪等级
    */
    void (*output_hdl)(u8 voice_state, u8 wind_lvl);    //算法结果输出
    void (*anc_dma_post_msg)(void);     //ANC task dma 抄数回调接口
    void (*anc_dma_output_callback);    //ANC DMA下采样数据输出回调，用于写卡分析
};

struct icsd_acoustic_detector_libfmt {
    int adc_isr_len;     //ADC中断长度
    int adc_sr;           //ADC 采样率
    int lib_alloc_size;  //算法ram需求大小
};

enum {
    ICSD_ANC_LFF_MIC = 0,
    ICSD_ANC_LFB_MIC = 1,
    ICSD_ANC_RFF_MIC = 2,
    ICSD_ANC_RFB_MIC = 3,
    ICSD_ANC_MIC_NULL = 0XFF,   //对应的MIC没有数值,则表示这个MIC没有开启
};

#define ANC_DMA_POINTS      4096/2
#define DAC_READLEN 		400
#define ADT_DMA_BUF_LEN     512
#define ADT_FFT_LENS   		256
#define ADT_SUM_LEN    		28
#define WAT_BUF_LEN    		128*24
#define ANC_DMA_LOOPSIZE   	ANC_DMA_POINTS*4
#define OPLS_LEN            20

#define REF_L_MIC_LOOPBUF_SIZE  ADT_DMA_BUF_LEN*4*2
#define ERR_L_MIC_LOOPBUF_SIZE  ADT_DMA_BUF_LEN*4*2
#define REF_L_MIC_BUF_SIZE      ADT_DMA_BUF_LEN*2*2
#define ERR_L_MIC_BUF_SIZE      ADT_DMA_BUF_LEN*2*2
#define ERR_L_ANC_BUF_H_SIZE    ADT_DMA_BUF_LEN*2*2
#define ERR_L_ANC_BUF_L_SIZE    ADT_DMA_BUF_LEN*2*2
#define ANC_DMAH_LOOPBUF_SIZE   ANC_DMA_LOOPSIZE*2
#define ANC_DMAL_LOOPBUF_SIZE   ANC_DMA_LOOPSIZE*2
#define ANC_DMA_PPBUF_SIZE      ANC_DMA_POINTS*2*4
#define VDT_ERR_DATA_SIZE       ADT_DMA_BUF_LEN*2
#define VDT_ERR_DADC_SIZE       ADT_DMA_BUF_LEN*2
#define VDT_REF_DATA_SIZE       ADT_DMA_BUF_LEN*2
#define DSFBUF_H_SIZE           ANC_DMA_POINTS/32*2
#define DSFBUF_L_SIZE           ANC_DMA_POINTS/32*2
#define VDT_IN_CUR_SIZE 		(ADT_FFT_LENS+2)*4
#define VDT_DAC_INBUF_SIZE      DAC_READLEN*2
#define WAT_BUF_SIZE            WAT_BUF_LEN*2
#define WAT_DEC_BUF_SIZE        128*4
#define WAT_BUF_CAL_SIZE        128*2
#define WAT_DIT_OUT_SIZE        60
#define WAT_DEC_OUT_SIZE        20
#define WAT_O2PLS_SIZE          OPLS_LEN
#define WAT_O3PLS_SIZE          OPLS_LEN

#define V_W_RAM_SIZE 	REF_L_MIC_LOOPBUF_SIZE + \
                        ERR_L_MIC_LOOPBUF_SIZE + \
                        REF_L_MIC_BUF_SIZE     + \
                        ERR_L_MIC_BUF_SIZE     + \
                        ERR_L_ANC_BUF_H_SIZE   + \
						ANC_DMAH_LOOPBUF_SIZE  + \
						ANC_DMA_PPBUF_SIZE	   + \
						VDT_ERR_DATA_SIZE      + \
						VDT_ERR_DADC_SIZE      + \
						VDT_REF_DATA_SIZE	   + \
						DSFBUF_H_SIZE		   + \
						VDT_IN_CUR_SIZE*3      + \
						VDT_DAC_INBUF_SIZE     + \
						WAT_BUF_SIZE           + \
						WAT_DEC_BUF_SIZE	   + \
						WAT_BUF_CAL_SIZE	   + \
						WAT_DIT_OUT_SIZE       + \
						WAT_DEC_OUT_SIZE       + \
						WAT_O2PLS_SIZE         + \
						WAT_O3PLS_SIZE

#define V_RAM_SIZE 		REF_L_MIC_LOOPBUF_SIZE + \
                        ERR_L_MIC_LOOPBUF_SIZE + \
                        REF_L_MIC_BUF_SIZE     + \
                        ERR_L_MIC_BUF_SIZE     + \
                        ERR_L_ANC_BUF_H_SIZE   + \
						ANC_DMAH_LOOPBUF_SIZE  + \
						ANC_DMA_PPBUF_SIZE	   + \
						VDT_ERR_DATA_SIZE      + \
						VDT_ERR_DADC_SIZE      + \
						VDT_REF_DATA_SIZE	   + \
						DSFBUF_H_SIZE		   + \
						VDT_IN_CUR_SIZE*3      + \
						VDT_DAC_INBUF_SIZE



#define W_RAM_SIZE      ERR_L_ANC_BUF_H_SIZE   + \
						ANC_DMAH_LOOPBUF_SIZE  + \
						ANC_DMA_PPBUF_SIZE	   + \
						VDT_REF_DATA_SIZE	   + \
						DSFBUF_H_SIZE		   + \
						VDT_IN_CUR_SIZE*3      + \
						VDT_DAC_INBUF_SIZE     + \
						WAT_BUF_SIZE           + \
						WAT_DEC_BUF_SIZE	   + \
						WAT_BUF_CAL_SIZE	   + \
						WAT_DIT_OUT_SIZE       + \
						WAT_DEC_OUT_SIZE       + \
						WAT_O2PLS_SIZE         + \
						WAT_O3PLS_SIZE


#define V_W_EIN_RAM_SIZE V_W_RAM_SIZE          + \
						ERR_L_ANC_BUF_L_SIZE   + \
						ANC_DMAL_LOOPBUF_SIZE  + \
						DSFBUF_L_SIZE

#define V_EIN_RAM_SIZE  V_RAM_SIZE             + \
						ERR_L_ANC_BUF_L_SIZE   + \
						ANC_DMAL_LOOPBUF_SIZE  + \
						DSFBUF_L_SIZE

#define W_EIN_RAM_SIZE  W_RAM_SIZE             + \
						ERR_L_ANC_BUF_L_SIZE   + \
						ANC_DMAL_LOOPBUF_SIZE  + \
						DSFBUF_L_SIZE

typedef struct {
    s16 *ref_l_mic_loopbuf;
    s16 *err_l_mic_loopbuf;
    s16 *ref_l_mic_buf;
    s16 *err_l_mic_buf;
    s16 *err_l_anc_buf_h;
    s16 *err_l_anc_buf_l;
    s16 *anc_dmah_loopbuf;
    s16 *anc_dmal_loopbuf;
    s32 *anc_dma_ppbuf;
    s16 *vdt_err_data;
    s16 *vdt_err_dadc;
    s16 *vdt_ref_data;
    s16 *dsfbuf_h;
    s16 *dsfbuf_l;
    int *in_cur;
    int *in_cur0;
    int *in_cur1;
    s16 *dac_inbuf;
    s16 *WAT_BUF;
    int *dec_buf;
    s16 *buf_cal;
    u8  *dit_out;
    u8  *dec_out;
    u8  *o2pls;
    u8  *o3pls;
} __icsd_adt_ram;
extern __icsd_adt_ram   *ICSD_ADT_RAM;


typedef struct {
    u16 state;
    u8  adt_runing;
    //获取anc数据
    u16 anc_dma_loop_wptr;
    u16 anc_dma_loop_rptr;
    u16 anc_dma_loopremain;
    u8  anc_data_ppflag;
    u8  anc_data_idx;
    u16 anc_buf_ptr;
    u8  anc_done_flag;
    u8  anc_data_done;
    u8  adt_run_ancidx;
    //获取mic数据
    s16 *mic_loopbuf[2];
    u8  mic_num;
    u16 mic_loopbuf_wptr;
    u16 ref_mic_loopbuf_rptr;
    u16 err_mic_loopbuf_rptr;
    u16 ref_mic_loopbuf_remain;
    u16 err_mic_loopbuf_remain;
    u8  ref_mic_data_ppflag;
    u8  err_mic_data_ppflag;
    u8  ref_mic_data_idx;
    u8  err_mic_data_idx;
    u16 ref_mic_buf_ptr;
    u16 err_mic_buf_ptr;
    u8  ref_mic_data_done;
    u8  err_mic_data_done;
    u16 mic_data_len;
    u8  adt_run_micidx;
    void *src_hdl;
    void *err_src_hdl;
    //获取dac数据
    int   dac_sum;
    float dac_sum_flt;
    float dac_sum_flt2;
    //配置参数
    u8  anc_onoff;
    u8  resume_mode;
    u8  resume_cnt;
    u8  sensitivity;     //智能免摘灵敏度设置
    void *adt_float_data;
    //ANC参数
    u8   gain_sign;
    u8   lfb_yorder;
    u8   lff_yorder;
    u8   ltrans_yorder;
    u8   ltransfb_yorder;
    void *lfb_coeff;
    void *lff_coeff;
    void *ltrans_coeff;
    void *ltransfb_coeff;
    float gains_l_fbgain;
    float gains_l_ffgain;
    float gains_l_transgain;
    float gains_l_transfbgain;
    //结果
    u8  voice_state;
    u8  wind_lvl;
    //算法
    float out0_sum[ADT_SUM_LEN];
    float out1_sum[ADT_SUM_LEN];
    float hz_fb[ADT_SUM_LEN];
    float freq[ADT_SUM_LEN / 2];
    float target0[ADT_SUM_LEN / 2];
    float target_ref[ADT_SUM_LEN / 2];
    float target_err[ADT_SUM_LEN / 2];
    float sz_out[SZ_OUT_LEN];
    float pz_out[SZ_OUT_LEN];
    float fb_gain_vel;
    float ff_gain_vel;
    int   ref_pwr_flt;
    u32 win_sum[ANC_WIN_NUM];
    u8 wind_buf[10];
    u8 ind10;
    u8 anc0_score_buf[5];
    u8 spc0_score_buf[5];
    u8 spc1_score_buf[5];
    u8 inss_score_buf[5];
    u8 ind5;

    float dac_fft_pxx[4];
    float dac_fft_flt[5];
    float err_fft_flt[4];
    float coef_err[4];
    float coef_err2[4];
    float coef_ref[4];
    float pwr_midfreq;
    float env_spl_flt;

    OS_SEM adt_close_sem;
    struct icsd_acoustic_detector_infmt *adt_infmt;
} __icsd_acoustic_detector;
extern __icsd_acoustic_detector *ICSD_ADT;


typedef struct {
    u16 state;
    u32 wat_buf_ptr;
    u8  resume_mode;
    u8  anc_onoff;
    int wat_flt_reg[10];
    int wat_fltbuf[5];
    int wat_fltbuf2[6];
    int wat_fltbuf3[15];
    u8  wat_pind;
    u8  wat_pind2;
    u8  wat_pind3;
    int datacur;
    int datacur1;
    int datacur2;
    int dc_reg;
    u8  dec_ind_w;
    u8  dec_ind_r;
    u8  dec_init;
    u8  wat_timer;
    u8  wat_output;
    u8  wat_output_pre;
    int dither_thr;
    int thr_bin_updata;
    int max_range;
    int max_range_tws;
    float fb_gain_vel;
    float ff_gain_vel;
    void  *adt_float_data;
    OS_SEM wat_close_sem;
} __icsd_wide_area_tap;
extern __icsd_wide_area_tap *ICSD_WAT;

typedef struct {
    __icsd_acoustic_detector icsd_adt;
    __icsd_wide_area_tap     icsd_wat;
    __icsd_adt_ram           icsd_ram;
    u16 state;
} __icsd_voice_wat;
extern __icsd_voice_wat *ICSD_VWAT;

//ADT降噪状态
enum {
    RESUME_ANCMODE = 0,
    RESUME_BYPASSMODE,
};
//ANC TASK命令
enum {
    ADT_ANC_DATA_SRC_DOWN = 0,
    ADT_ANCTASK_SUSPEND,
    ADT_WAT_ANC_DATA_DOWN,
    ADT_VWAT_ANC_DATA_DOWN,
};
//ADT TASK命令
enum {
    ADT_RUN = 0,
    WAT_RUN,
    ADT_REST,
    ADT_DEBUG,
    ADT_TASK_SUSPEND,
};

//ICSD SRC TASK命令
enum {
    ICSD_MIC_REF_SRC_DOWN = 0,
    ICSD_MIC_ERR_SRC_DOWN,
    SRC_TASK_SUSPEND,
};

//DAC 高低压
enum {
    ADT_DACMODE_LOW = 0,
    ADT_DACMODE_HIGH,
};
//ADT 模式
enum {
    ADT_TWS = 0,
    ADT_HEADSET,
};

enum {
    ADT_ANC_ON = 0,
    ADT_ANC_OFF,
};

typedef struct {
    u8	cmd;
    u8  data;
} __wat_cmd;

typedef struct {
    u8	cmd;
    int max_range;
} __wat_max_range;

enum {
    WAT_DEBUG = 0,
    WAT_GET_MAX_RANGE,
    WAT_SEND_MAX_RANGE,
};

enum {
    ADT_VOICE_WIND_MODE,   //智能免摘 + 风噪
    ADT_WAT_MODE,          //广域点击
    ADT_VW_WAT_MODE,       //智能免摘 + 风噪检测 + 广域点击
};

extern const u8 ADT_DET_VER;
extern const u8 ADT_RUN_MODE;
extern const u8 ADT_TWS_MODE;
extern const u8 ADT_HEADSET_MODE;
extern float anc_trans_lfb_gain;
extern float anc_trans_rfb_gain;
extern const double anc_trans_lfb_coeff[];
extern const double anc_trans_rfb_coeff[];


extern int (*adt_printf)(const char *format, ...);


extern void icsd_adt_tws_m2s(u8 cmd);
extern void icsd_adt_tws_s2m(u8 cmd);
//LIB调用的算术函数
extern float sin_float(float x);
extern float cos_float(float x);
extern float cos_hq(float x);
extern float sin_hq(float x);
extern float log10_float(float x);
extern float exp_float(float x);
extern float root_float(float x);
//extern float pow10(float n);
extern float adt_pow10(float n);

//ADT调用的APP函数
extern int  tws_api_get_role(void);
extern int  tws_api_get_tws_state();
extern u8   anc_dma_done_ppflag();
extern void anc_core_dma_ie(u8 en);
extern void anc_core_dma_stop(void);
extern int  os_task_create(void (*task_func)(void *p_arg), void *p_arg, u8 prio, u32 stksize, int qsize, const char *name);
extern int  os_task_del(const char *name);
extern int  os_taskq_post_msg(const char *name, int argc, ...);
extern int  os_taskq_pend(const char *fmt, int *argv, int argc);
extern void anc_dma_on_double(u8 out_sel, int *buf, int len);
extern int  audio_resample_hw_push_data_out(void *resample);
extern void audio_resample_hw_close(void *resample);
extern void *audio_resample_hw_open(u8 channel, int in_rate, int out_rate, u8 type);
extern int  audio_resample_hw_set_output_handler(void *resample, void *priv, int (*handler)(void *, void *, int));
extern int  audio_resample_hw_write(void *resample, void *data, int len);
extern void audio_anc_post_msg_adt(u8 cmd);
extern void hw_fft_run(unsigned int fft_config, const int *in, int *out);
extern unsigned int hw_fft_config(int N, int log2N, int is_same_addr, int is_ifft, int is_real);
//APP调用的ADT函数
extern void icsd_adt_init();
extern void icsd_adt_start();
extern void icsd_adt_anctask_handle(u8 cmd);
//APP调用的LIB函数
extern void icsd_acoustic_detector_get_libfmt(struct icsd_acoustic_detector_libfmt *libfmt, u8 function);
extern void icsd_acoustic_detector_set_infmt(struct icsd_acoustic_detector_infmt *fmt);
extern void icsd_acoustic_detector_infmt_updata(struct icsd_acoustic_detector_infmt *fmt);
extern void icsd_acoustic_detector_open(void);
extern void icsd_acoustic_detector_close();
extern void icsd_acoustic_detector_resume(u8 mode, u8 anc_onoff);
extern void icsd_acoustic_detector_suspend();
extern void icsd_acoustic_detector_ancdma_done();//ancdma done回调
extern void icsd_acoustic_detector_mic_input_hdl(void *priv, s16 *buf, int len);
extern void icsd_adt_set_audio_sample_rate(u16 sample_rate);
//LIB调用的ADT函数
extern void icsd_adt_FFT_radix256(int *in_cur, int *out);
extern void icsd_adt_FFT_radix64(int *in_cur, int *out);
extern void icsd_adt_anc_dma_on(u8 out_sel, int *buf, int len);
extern void icsd_adt_hw_suspend();
extern void icsd_adt_hw_resume();
extern void icsd_post_adt_msg(u8 cmd);
extern void icsd_post_src_msg(u8 cmd);
extern void icsd_adt_ref_src_close();
extern void icsd_adt_err_src_close();
extern void icsd_adt_ref_src_init(int in_rate, int out_rate, int (*handler)(void *, void *, int));
extern void icsd_adt_err_src_init(int in_rate, int out_rate, int (*handler)(void *, void *, int));
extern void icsd_adt_ref_src_push();
extern void icsd_adt_err_src_push();
extern void icsd_adt_ref_src_write(void *data, int len);
extern void icsd_adt_err_src_write(void *data, int len);
extern void icsd_adt_run_output(u8 voice_state, u8 wind_lvl, u8 wat_result);
extern void icsd_adt_anctask_cmd(u8 cmd);
extern void icsd_adt_voice_board_data();
//ADT调用的LIB函数
extern void icsd_adttask_vdt_run();
extern void icsd_acoustic_detector_close_end();
extern void icsd_adt_version();

void icsd_adt_dma_done();
void icsd_adt_task_create();
void icsd_adt_task_kill();
void icsd_src_task_create();
void icsd_src_task_kill();
extern void icsd_vdt_ancdma_input_hdl();
extern void icsd_wat_ancdma_input_hdl();
extern void icsd_vwat_ancdma_input_hdl();
extern void icsd_vwat_ancdata_src_down();
extern void icsd_mic_ref_src_down();
extern void icsd_mic_err_src_down();
extern void icsd_adttask_wat_run();
extern void icsd_adt_m2s_cb(void *_data, u16 len, bool rx);
extern void icsd_adt_s2m_cb(void *_data, u16 len, bool rx);

extern __icsd_acoustic_detector *icsd_select_icsd_adt();
extern __icsd_wide_area_tap *icsd_select_icsd_wat();

extern u32 icsd_adt_get_master_slot();
extern u32 icsd_tws_get_master_slot();
extern void icsd_adt_szout_init();
extern void hz_frequency_point_shift(float *hz_in, float *hz_out, int len);

#endif
