# Source from a .command launcher after changing to the project directory.
misp_project_root="$PWD"
misp_launcher_name="${ZSH_ARGZERO:t}"
run_mac_task() {
  local dir="$HOME/MISPStudio/flash-work/jobs"
  local tty_name="$(tty)" window_id="" rc=0
  mkdir -p "$dir" || return 1
  local job
  job=$(mktemp -d "$dir/task.XXXXXXXX") || return 1
  local log="$job/progress.log"
  if [[ ${TERM_PROGRAM:-} == Apple_Terminal && "$tty_name" == /dev/ttys* ]]; then
    window_id=$(osascript - "$tty_name" "$misp_launcher_name" <<'APPLESCRIPT' 2>/dev/null || true
on run argv
  set targetTTY to item 1 of argv
  set scriptName to item 2 of argv
  tell application "Terminal"
    repeat with w in windows
      if (count of tabs of w) is 1 and (tty of selected tab of w is targetTTY) then
        if (history of selected tab of w contains scriptName) then return id of w
      end if
    end repeat
  end tell
end run
APPLESCRIPT
)
  fi
  print -r -- "$misp_launcher_name $(date '+%F %T')" > "$log"
  "$@" 2>&1 | tee -a "$log" || rc=$?
  "$misp_project_root/.venv/bin/python" "$misp_project_root/tools/hardware/task_result.py" "$log" "$rc" "$misp_launcher_name" || return 1
  if [[ "$window_id" == <-> ]]; then
    nohup osascript - "$window_id" "$tty_name" <<'APPLESCRIPT' >/dev/null 2>&1 &!
on run argv
  set wid to (item 1 of argv) as integer
  set targetTTY to item 2 of argv
  repeat 20 times
    delay 0.25
    tell application "Terminal"
      if not (exists window id wid) then return
      set w to window id wid
      if (count of tabs of w) is not 1 then return
      if tty of selected tab of w is not targetTTY then return
      if not busy of selected tab of w then
        close w
        return
      end if
    end tell
  end repeat
end run
APPLESCRIPT
  fi
  return "$rc"
}
