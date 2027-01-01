from ..backend import Backend


def publish_backup(temp, output):
    temp.rename(output)


def create():
    from .devices import find_uboot_paths
    from .scsi import WindowsSCSI
    from .usbip import request_uboot
    return Backend(find_uboot_paths, WindowsSCSI, request_uboot,
                   shared_preflight=shared_preflight, allow_flash=True, sound_flash=True)


def shared_preflight():
    try:
        from .usbip import find_shared_speaker
    except Exception as error:  # pragma: no cover - platform specific
        raise ValueError(f"Failed to load USB/IP detection module: {error}") from None
    try:
        busid = find_shared_speaker()
    except Exception as error:
        message = str(error)
        if "Expected one shared" in message or "found 0" in message:
            raise ValueError(
                "No shared normal-mode speaker found (3654:4655). Make sure the speaker is connected directly to this PC with a USB data cable. "
                "If Windows already detects the speaker, run usbipd bind --busid <BUSID> in an administrator PowerShell and retry detection."
            ) from None
        if "connect" in message.lower() or "refused" in message.lower() or "timed out" in message.lower():
            raise ValueError(
                "Cannot reach the local usbipd-win service (127.0.0.1:3240). Check that the usbipd service is running.\n"
                f"{type(error).__name__}: {message}"
            ) from None
        raise ValueError(f"Device connection preflight failed: {message}") from None
    return {"ok": True, "state": "normal-shared", "busid": busid.rstrip(b"\0").decode("ascii")}
