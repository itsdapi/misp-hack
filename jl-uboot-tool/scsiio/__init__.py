import sys

if sys.platform == 'win32':
    from scsiio.win32port import SCSIDev

elif sys.platform == 'linux':
    from scsiio.linuxport import SCSIDev

elif sys.platform != 'darwin':
    # macOS callers inject a USB transport and only need scsiio.common.
    raise ImportError("Platform '%s' is not supported (yet)" % sys.platform)
