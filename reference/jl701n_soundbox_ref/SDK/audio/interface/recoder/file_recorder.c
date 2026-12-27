#include "file_recorder.h"
#include "media/includes.h"
#include "app_config.h"



static struct file_recorder *g_file_recorder = NULL;


static void file_recorder_callback(void *private_data, int event)
{

    printf("file_recorder_callback: %x \n", event);
}

struct file_recorder *file_recorder_open(int pipeline_uuid, int snode_uuid)
{
    int err;
    struct file_recorder *recorder;
    struct jlstream *stream;

    stream = jlstream_pipeline_parse(pipeline_uuid, snode_uuid);
    if (!stream) {
        return NULL;
    }
    jlstream_node_ioctl(stream, NODE_UUID_SOURCE, NODE_IOC_SET_PRIV_FMT, 256);
    jlstream_set_callback(stream, stream, file_recorder_callback);
    jlstream_set_scene(stream, STREAM_SCENE_RECODER);
    recorder = zalloc(sizeof(*recorder));
    if (!recorder) {
        jlstream_release(stream);
        return NULL;
    }
    recorder->stream = stream;

    return recorder;
}

static int recorder_fread(void *_recorder, u8 *buf, int len)
{
    struct file_recorder *recorder = (struct file_recorder *)_recorder;

    if (recorder->fops) {
        return recorder->fops->read(recorder->file, buf, len);
    }
    return fread(buf, len, 1, (FILE *)recorder->file);
}

static int recorder_fseek(void *_recorder, int offset, int from)
{
    struct file_recorder *recorder = (struct file_recorder *)_recorder;
    if (recorder->fops) {
        return recorder->fops->seek(recorder->file, offset, from);
    }
    return fseek((FILE *)recorder->file, offset, from);
}

static int recorder_fwrite(void *_recorder, u8 *buf, int len)
{
    int wlen;
    struct file_recorder *recorder = (struct file_recorder *)_recorder;
    if (recorder->fops) {
        wlen = recorder->fops->write(recorder->file, buf, len);
    } else {
        wlen = fwrite(buf, len, 1, (FILE *)recorder->file);
    }
    return wlen;
}

static int recorder_fclose(void *_recorder)
{
    struct file_recorder *recorder = (struct file_recorder *)_recorder;
    if (recorder->fops) {
        if (!recorder->fops->close) {
            return -EINVAL;
        }
        return recorder->fops->close(recorder->file);
    }
    return fclose((FILE *)recorder->file);
}

static const struct stream_file_ops recorder_fops = {
    .read = recorder_fread,
    .seek = recorder_fseek,
    .write = recorder_fwrite,
};

FILE *file_recorder_open_file(struct file_recorder *recorder, const char *fname)
{
    recorder->file = fopen(fname, "w+");
    if (!recorder->file) {
        printf("open file %s faild\n", fname);
        return NULL;
    }
    jlstream_set_enc_file(recorder->stream, recorder, &recorder_fops);
    printf("open file %s suss\n", fname);

    return (FILE *)recorder->file;
}

int file_recorder_set_file(struct file_recorder *recorder, void *file,
                           const struct stream_file_ops *fops)
{
    recorder->file = file;
    recorder->fops = fops;
    jlstream_set_enc_file(recorder->stream, recorder, &recorder_fops);
    return 0;
}

int file_recorder_get_fmt(struct file_recorder *recorder, struct stream_enc_fmt *fmt)
{
    return jlstream_ioctl(recorder->stream, NODE_IOC_GET_ENC_FMT, (int)fmt);
}

int file_recorder_set_fmt(struct file_recorder *recorder, struct stream_enc_fmt *fmt)
{
    return jlstream_ioctl(recorder->stream, NODE_IOC_SET_ENC_FMT, (int)fmt);
}

void file_recorder_set_callback(struct file_recorder *recorder, void *priv,
                                void (*callback)(void *, enum stream_state state))
{

}

int file_recorder_start(struct file_recorder *recorder)
{
    int err = jlstream_start(recorder->stream);
    return err;
}

int file_recorder_close(struct file_recorder *recorder, bool close_file)
{
    int err = 0;

    if (!recorder) {
        return -EINVAL;
    }
    jlstream_stop(recorder->stream, 50);
    jlstream_release(recorder->stream);

    if (close_file) {
        err = recorder_fclose(recorder);
    }

    free(recorder);
    jlstream_event_notify(STREAM_EVENT_CLOSE_RECODER, (int)"recorder");
    return err;
}

int file_recorder_get_enc_time(struct file_recorder *recorder)
{
    int ret = 0;
    if (recorder && recorder->file) {
        ret = jlstream_ioctl(recorder->stream, NODE_IOC_GET_ENC_FMT, AUDIO_ENCODER_IOCTRL_CMD_GET_TIME);
    }
    return ret;
}



