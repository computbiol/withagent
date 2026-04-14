#!/usr/bin/env bash

set -euo pipefail

usage() {
    printf '%s\n' \
        "Usage: $(basename "$0") --server_name <ssh-target> --tmux_target <session target>" \
        "" \
        "Arguments:" \
        "  --server_name   SSH target passed directly to ssh; using a ~/.ssh/config alias with key-based login is recommended" \
        "  --tmux_target   tmux target; session:window.pane is recommended; session, session:window, session:window:pane, and session.window.pane are also accepted" \
        "  -h, --help      Show this help message"
}

die() {
    printf 'Error: %s\n' "$1" >&2
    exit 1
}

shell_quote() {
    printf '%q' "$1"
}

join_command() {
    local parts=()
    local arg

    for arg in "$@"; do
        parts+=("$(shell_quote "$arg")")
    done

    local IFS=' '
    printf '%s' "${parts[*]}"
}

normalize_tmux_target() {
    local target="$1"

    if [[ "$target" =~ ^([^:]+):([^:.]+):([^:.]+)$ ]]; then
        printf '%s:%s.%s' "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}" "${BASH_REMATCH[3]}"
        return 0
    fi

    if [[ "$target" =~ ^([^.]+)\.([^.]+)\.([^.]+)$ ]]; then
        printf '%s:%s.%s' "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}" "${BASH_REMATCH[3]}"
        return 0
    fi

    if [[ "$target" =~ ^([^:]+):([^:.]+)\.([^:.]+)$ ]]; then
        printf '%s' "$target"
        return 0
    fi

    if [[ "$target" =~ ^([^:]+):([^:.]+)$ ]]; then
        printf '%s' "$target"
        return 0
    fi

    if [[ "$target" =~ ^([^:.]+)$ ]]; then
        printf '%s' "$target"
        return 0
    fi

    return 1
}

server_name=""
tmux_target=""

while (($# > 0)); do
    case "$1" in
        --server_name)
            (($# >= 2)) || die "--server_name requires a value"
            server_name="$2"
            shift 2
            ;;
        --tmux_target)
            (($# >= 2)) || die "--tmux_target requires a value"
            tmux_target="$2"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            die "Unknown argument: $1"
            ;;
    esac
done

[[ -n "$server_name" ]] || {
    usage >&2
    die "--server_name is required"
}

[[ -n "$tmux_target" ]] || {
    usage >&2
    die "--tmux_target is required"
}

if [[ "$(uname -s)" != "Darwin" ]]; then
    die "This script only supports macOS"
fi

command -v ssh >/dev/null 2>&1 || die "ssh was not found"
command -v osascript >/dev/null 2>&1 || die "osascript was not found; AppleScript execution is required"

normalized_tmux_target="$(normalize_tmux_target "$tmux_target")" || \
    die "--tmux_target only supports session, session:window, session:window.pane, session:window:pane, or session.window.pane"

remote_tmux_command="tmux attach -t $(shell_quote "$normalized_tmux_target")"

ssh_command="$(join_command ssh "$server_name" -t "$remote_tmux_command")"
osascript - "$ssh_command" <<'APPLESCRIPT'
on run argv
    set sshCommand to item 1 of argv

    tell application "iTerm"
        activate
        if (count of windows) = 0 then
            create window with default profile
        else
            tell current window
                create tab with default profile
            end tell
        end if

        tell current session of current window
            write text sshCommand
        end tell
    end tell
end run
APPLESCRIPT
