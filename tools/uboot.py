"""Sound Party UBOOT discovery, backup and verified sector writes."""
import argparse
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.hardware.core import (
    ROOT, UBOOT_TOOL, dump_flash, flash_sectors, load_flash_plan_details,
    open_uboot_loader, read_flash_image, verify_device_matches_target,
    verify_inquiry, wait_for_uboot,
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('devices', help='list present matching disk interfaces without opening them')
    commands.add_parser('ready', help='check normal-mode USB readiness without rebooting (macOS/Linux)')
    commands.add_parser('enter', help='request UBOOT using the host backend')
    commands.add_parser('probe', help='perform a standard SCSI INQUIRY on a matching interface')
    dump = commands.add_parser('dump', help='read flash twice, save one verified image and reset the speaker')
    transport = dump.add_mutually_exclusive_group()
    transport.add_argument('--detach', action='store_true', help='macOS: use libusb takeover from Terminal')
    transport.add_argument('--capture', action='store_true', help='macOS: temporarily capture the UBOOT interface for backup')
    dump.add_argument('output', type=Path, help='new .bin file or new output directory')
    dump.add_argument('--switch', action='store_true', help='request UBOOT if the speaker is in normal mode')
    flash = commands.add_parser('flash', help='apply a sector plan after checking the baseline and verify readback')
    flash.add_argument('plan', type=Path, help='JSON plan naming the baseline, target, hashes and offsets')
    flash.add_argument('--switch', action='store_true', help='request UBOOT if the speaker is in normal mode')
    args = parser.parse_args(argv)

    sys.path[:0] = [str(UBOOT_TOOL), str(ROOT / 'tools' / '_vendored')]
    from scsiio.common import SCSIException
    from tools.hardware.backend import select_backend

    try:
        backend = select_backend()
        find_uboot_paths = backend.find_paths
        open_device = backend.opener(detach=args.detach, capture=args.capture) if args.command == 'dump' else backend.open_device
        if args.command == 'flash' and not backend.allow_flash:
            raise RuntimeError('Flash writes are disabled on this experimental backend.')
        if args.command == 'ready':
            if backend.check_ready is None:
                raise RuntimeError('Standalone readiness check unavailable on this platform.')
            backend.check_ready()
            print('Normal-mode readiness verified (3654:4655)')
            return 0
        if args.command == 'devices':
            if backend.normal_paths:
                for path in backend.normal_paths():
                    print(f'{path} normal (3654:4655)')
            for path in find_uboot_paths():
                print(path)
            return 0
        if args.command == 'dump' and args.output.exists():
            raise FileExistsError(f'Output path already exists: {args.output}')
        if args.command == 'flash':
            sectors, target_image, target_layout = load_flash_plan_details(args.plan)
            captures = args.plan.with_name(f'{args.plan.stem}-captures')
            if captures.exists():
                raise FileExistsError(f'Flash captures already exist: {captures}')
        switch = args.command == 'enter' or (args.command in ('dump', 'flash') and args.switch)
        if switch and not find_uboot_paths():
            print(backend.request_uboot(), flush=True)
        path = wait_for_uboot(find_uboot_paths, 8 if switch else 0)
        print(path, flush=True)
        if args.command == 'enter':
            return 0
        if args.command == 'probe':
            with backend.open_device(path) as device:
                verify_inquiry(device)
            return 0
        with open_uboot_loader(path, find_uboot_paths, open_device) as (loader, block_size):
            if args.command == 'dump':
                dump_flash(loader, block_size, args.output.absolute())
            else:
                device_image = read_flash_image(loader, block_size)
                verify_device_matches_target(
                    device_image,
                    target_image,
                    target_layout,
                    tuning_start=target_layout.resource_start,
                    tuning_end=target_layout.resource_end,
                )
                flash_sectors(loader, block_size, sectors, captures)
            try:
                print('[status] Requesting device reset', flush=True)
                loader.run_app(1)
            except OSError as exc:
                if getattr(exc, 'backend_error_code', None) not in backend.reset_disconnect_codes:
                    raise
                print(f'USB disconnected during reset ({exc})', flush=True)
            except (SCSIException, AssertionError) as exc:
                print(f'Reset did not return a confirmation; check for normal USB mode. ({exc})', flush=True)
        if backend.normal_paths:
            import time
            for _ in range(50):
                if len(backend.normal_paths()) == 1 and not find_uboot_paths():
                    print('Normal USB mode restored')
                    break
                time.sleep(0.2)
            else:
                raise RuntimeError('Backup saved, but normal USB mode was not confirmed.')
    except PermissionError as exc:
        parser.exit(1, f'Access denied opening the USB device. ({exc})\n')
    except (ImportError, EOFError, KeyError, OSError, RuntimeError, SCSIException, ValueError) as exc:
        parser.exit(1, f'{exc}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
