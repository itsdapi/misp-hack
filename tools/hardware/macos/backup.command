#!/bin/zsh
set -eu -o pipefail
cd "${0:A:h:h:h:h}"
umask 077
source tools/hardware/macos/task.zsh
task_main() {
  output="builds/mac-backup-$(date +%Y%m%d-%H%M%S).bin" || return $?
  mkdir -p builds || return $?
  echo 'BR28 USB backup reads the flash twice and compares the results. The reader runs temporarily in RAM. No flash data is erased or written.' || return $?
  sudo -- "$PWD/.venv/bin/python" -B -u tools/uboot.py dump "$output" --switch --detach 2>&1 | tee "${output%.bin}.log" || return $?
  shasum -a 256 "$output" || return $?
}
run_mac_task task_main
