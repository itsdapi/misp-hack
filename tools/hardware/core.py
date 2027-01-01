#!/usr/bin/env python3
"""Sound Party UBOOT discovery, mode switch, flash backup and verified sector writes."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[2]
UBOOT_TOOL = ROOT / 'jl-uboot-tool'
FLASH_SIZE = 0x200000
SECTOR_SIZE = 4096


def wait_for_uboot(find_paths, seconds):
    deadline = time.monotonic() + seconds
    while True:
        paths = find_paths()
        if len(paths) > 1:
            raise RuntimeError('Multiple Sound Party UBOOT interfaces were found. Connect only the target speaker.')
        if paths:
            return paths[0]
        if time.monotonic() >= deadline:
            raise RuntimeError('Could not find a Sound Party UBOOT disk interface (4c4a:3442).')
        time.sleep(0.1)


def verify_inquiry(device):
    response = bytearray(36)
    residue = device.execute(bytes([0x12, 0, 0, 0, len(response), 0]), None, response)
    vendor = response[8:16].decode('ascii', errors='replace').strip()
    product = response[16:32].decode('ascii', errors='replace').strip()
    if (vendor, product, residue) != ('BR28', 'UBOOT1.00', 0):
        raise RuntimeError(f'Unexpected SCSI INQUIRY: {vendor!r} {product!r}, residue {residue}')
    print('INQUIRY verified: BR28 UBOOT1.00', flush=True)


def _upload_loader(device):
    import yaml
    from jltech.uboot import JL_UBOOT

    data = UBOOT_TOOL / 'data'
    spec = yaml.safe_load((data / 'usb-loaders.yaml').read_text(encoding='utf-8'))['br28']
    chip = yaml.safe_load((data / 'chips.yaml').read_text(encoding='utf-8'))['br28']['uboot1.00']
    # Use the BR28 loader supplied by jl-uboot-tool in its native format.
    if (spec.get('encryption') != 'MengLi' or not chip.get('quirks', {}).get('memory-rw-mengli-crypt')
            or spec.get('info', {}).get('protocol-version') != 'v2'):
        raise RuntimeError('The supplied BR28 loader is incompatible with this workflow.')
    rom = JL_UBOOT(device)
    loader_data = (data / spec['file']).read_bytes()
    block_size = spec['block-size']
    print('Uploading BR28 loader to RAM.', flush=True)
    for offset in range(0, len(loader_data), block_size):
        rom.mem_write(spec['address'] + offset, loader_data[offset:offset + block_size])
    return rom, spec['address']


def _activate_loader(device, rom, address):
    from jltech.uboot import JL_LoaderV2
    from scsiio.common import SCSIException

    print('Starting BR28 loader.', flush=True)
    rom.mem_jump(address, 1)  # SPI NOR flash
    loader = JL_LoaderV2(device)
    online = loader.online_device()
    if online['type'] != 0x03:
        raise RuntimeError(f'Expected SPI NOR flash, found loader device type {online["type"]:#x}')
    try:
        block_size = loader.usb_buffer_size()
    except (SCSIException, AssertionError):
        block_size = 512
    if not 0 < block_size <= 0xffff:
        raise RuntimeError(f'Invalid loader transfer size: {block_size}')
    print(f'BR28 loader ready. Flash ID {online["id"]:#08x}.', flush=True)
    return loader, block_size


@contextmanager
def open_uboot_loader(path, find_paths, open_device):
    """Reopen a transiently unavailable UBOOT disk before starting the loader."""
    retries = (0.25, 0.5, 1.0, 1.5)
    with ExitStack() as stack:
        for attempt in range(len(retries) + 1):
            try:
                device = stack.enter_context(open_device(path))
                verify_inquiry(device)
                uploaded = _upload_loader(device)
            except Exception as error:
                stack.close()
                if getattr(error, 'winerror', None) not in (21, 31, 1167) or attempt == len(retries):
                    raise
                print(
                    f'UBOOT disk not ready (WinError {error.winerror}); '
                    f'reopening before loader activation ({attempt + 1}/{len(retries)}).',
                    flush=True,
                )
                time.sleep(retries[attempt])
                path = wait_for_uboot(find_paths, 1)
            else:
                break
        yield _activate_loader(device, *uploaded)


def read_flash(loader, start, length, block_size):
    from scsiio.common import SCSIException

    for offset in range(start, start + length, block_size):
        size = min(start + length - offset, block_size)
        for attempt in range(3):
            try:
                block = loader.flash_read(offset, size)
                if loader.dev.residue or len(block) != size:
                    raise SCSIException(f'Short flash read at {offset:#x}: {size} bytes requested')
                break
            except SCSIException:
                if attempt == 2:
                    raise
                time.sleep(0.05)
        yield block


def read_flash_image(loader, block_size):
    reads = []
    for index in (1, 2):
        print(f'Reading flash ({index}/2)', flush=True)
        reads.append(b''.join(read_flash(loader, 0, FLASH_SIZE, min(512, block_size))))
    if any(len(data) != FLASH_SIZE for data in reads) or reads[0] != reads[1]:
        raise RuntimeError('The two flash reads are incomplete or differ.')
    return reads[0]


def dump_flash(loader, block_size, output):
    image = read_flash_image(loader, block_size)

    if output.suffix.lower() != '.bin':
        output.mkdir(parents=True, exist_ok=False)
        timestamp = time.strftime('%Y%m%d-%H%M%S')
        output = output / f'misp-firmware-{timestamp}-{secrets.token_hex(4)}.bin'
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=output.parent, prefix='.misp-firmware-', delete=False) as stream:
            temp = Path(stream.name)
            stream.write(image)
            stream.flush()
            os.fsync(stream.fileno())
            from .backend import platform_module
            platform = platform_module()
            if prepare := getattr(platform, "prepare_backup", None):
                prepare(stream.fileno())
        platform.publish_backup(temp, output)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    print(f'Flash reads match. SHA-256 {hashlib.sha256(image).hexdigest()}')
    print(f'Saved firmware: {output}', flush=True)


def _firmware_layout_module():
    tools_dir = str(ROOT / 'tools')
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    try:
        from tools import firmware_layout
    except ImportError:
        import firmware_layout
    return firmware_layout


def _validate_plan_scope(baseline, target):
    return _firmware_layout_module().validate_change_scope(baseline, target)


def verify_device_matches_target(device, target, layout, *, tuning_start=None, tuning_end=None):
    print('Comparing extracted device firmware with the target outside the tuning region...', flush=True)
    _firmware_layout_module().validate_device_matches_target(
        device,
        target,
        layout,
        tuning_start=tuning_start,
        tuning_end=tuning_end,
    )
    print('Extracted device firmware matches the target outside the tuning region.', flush=True)


def load_flash_plan_details(plan_path):
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    baseline = (plan_path.parent / plan['baseline']).read_bytes()
    target = (plan_path.parent / plan['target']).read_bytes()
    for name, image in [('baseline', baseline), ('target', target)]:
        if len(image) != FLASH_SIZE or hashlib.sha256(image).hexdigest() != plan[f'{name}_sha256']:
            raise ValueError(f'Invalid {name} image size or checksum')
    baseline_info, _target_info = _validate_plan_scope(baseline, target)
    layout = baseline_info.layout

    sectors = []
    for offset in range(0, FLASH_SIZE, SECTOR_SIZE):
        before = baseline[offset:offset + SECTOR_SIZE]
        after = target[offset:offset + SECTOR_SIZE]
        if before != after:
            sectors.append((offset, before, after))
    if not sectors or [offset for offset, _, _ in sectors] != plan['offsets']:
        raise ValueError('Image differences do not match the planned sectors')
    return sectors, target, layout


def load_flash_plan(plan_path):
    return load_flash_plan_details(plan_path)[0]


def flash_sectors(loader, block_size, sectors, captures):
    from scsiio.common import SCSIException

    captures.mkdir(exist_ok=False)
    read_size = min(512, block_size)
    for offset, expected, _ in sectors:
        data = b''.join(read_flash(loader, offset, SECTOR_SIZE, read_size))
        (captures / f'baseline-{offset:06x}.bin').write_bytes(data)
        if data != expected:
            raise RuntimeError(f'Device baseline differs at {offset:#x}; no sectors written')
        print(f'Baseline verified at {offset:#x}', flush=True)

    for offset, _, expected in sectors:
        print(f'Writing sector at {offset:#x}', flush=True)
        loader.flash_erase_sector(offset)
        for page in range(0, SECTOR_SIZE, block_size):
            loader.flash_write(offset + page, expected[page:page + block_size])
            if loader.dev.residue:
                raise SCSIException(f'Short flash write at {offset + page:#x}; stopping')
        data = b''.join(read_flash(loader, offset, SECTOR_SIZE, read_size))
        (captures / f'readback-{offset:06x}.bin').write_bytes(data)
        if data != expected:
            raise RuntimeError(f'Sector readback differs at {offset:#x}; stopping')
        print(f'Readback verified at {offset:#x}: SHA-256 {hashlib.sha256(data).hexdigest()}', flush=True)

    print('PASS: baseline and readback verified for every planned sector.', flush=True)
