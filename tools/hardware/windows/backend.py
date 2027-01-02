from ..backend import Backend


def publish_backup(temp, output):
    temp.rename(output)


def create():
    from tools.cfg_tool_probe import find_speaker_ports
    from .cdc import ready, request_uboot
    from .devices import find_uboot_paths
    from .scsi import WindowsSCSI

    return Backend(find_uboot_paths, WindowsSCSI, request_uboot,
                   normal_paths=find_speaker_ports, check_ready=ready,
                   allow_flash=True, sound_flash=True)
