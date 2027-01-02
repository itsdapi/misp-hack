"""Switch a single Sound Party to BR28 UBOOT over its normal Windows COM port."""
import time

from tools import cfg_tool_probe as cfg

# JL701N visual cfg_tool, ONLINE_SUB_OP_ENTER_UPGRADE_MODE (USB CDC).
ENTER_UPGRADE_MODE = 0x26


def _exchange(switch: bool) -> None:
    ports = cfg.find_speaker_ports()
    if len(ports) != 1:
        raise RuntimeError('Connect exactly one normal-mode Sound Party speaker (3654:4655).')
    read, write, close = cfg.open_port(ports[0], read_available=True)
    try:
        query = cfg.frame(cfg.cmd_payload(cfg.OP_QUERY_BASIC_INFO), sq=1)
        if write(query) != len(query):
            raise RuntimeError('Incomplete speaker identification request.')
        deadline = time.monotonic() + 1.2
        raw = bytearray()
        while time.monotonic() < deadline and len(raw) < 65536:
            chunk = read(4096)
            if not chunk:
                continue
            raw.extend(chunk)
            for channel, seq, payload in cfg.parse_reply(raw):
                if channel != 0 or seq != 1:
                    continue
                info = cfg.decode_basic_info(payload)
                if not info or info['pid'] != 'JL701N' or not info['sdkName'].startswith('jl701n_'):
                    raise RuntimeError('Unexpected speaker identity. USB mode was not changed.')
                if switch:
                    request = cfg.frame(cfg.cmd_payload(ENTER_UPGRADE_MODE), sq=2)
                    if write(request) != len(request):
                        raise RuntimeError('Incomplete UBOOT request. Check device mode before retrying.')
                    # Do not resend. The caller verifies the new disk and SCSI identity.
                return
        raise RuntimeError('No valid JL701N response. Power on the speaker and check the COM port.')
    finally:
        close()


def ready() -> None:
    _exchange(False)


def request_uboot() -> str:
    _exchange(True)
    return 'Waiting for BR28 UBOOT after USB serial request'
