#ifndef _FILE_RECODER_H_
#define _FILE_RECODER_H_

#include "jlstream.h"
#include "fs/fs.h"


typedef int (*file_recorder_cb_t)(void *, int parm, enum stream_event);

struct file_recorder {
    void *file;
    file_recorder_cb_t callback;
    const struct stream_file_ops *fops;
    struct jlstream *stream;
};

struct file_recorder *file_recorder_open(int pipeline_uuid, int snode_uuid);

int file_recorder_get_fmt(struct file_recorder *recorder, struct stream_enc_fmt *fmt);

int file_recorder_set_fmt(struct file_recorder *recorder, struct stream_enc_fmt *fmt);

FILE *file_recorder_open_file(struct file_recorder *recorder, const char *fname);

int file_recorder_set_file(struct file_recorder *recorder, void *file,
                           const struct stream_file_ops *fops);

void file_recorder_set_callback(struct file_recorder *recorder, void *priv,
                                void (*callback)(void *, enum stream_state state));

int file_recorder_start(struct file_recorder *recorder);

int file_recorder_close(struct file_recorder *recorder, bool close_file);

int file_recorder_get_enc_time(struct file_recorder *recorder);
#endif

