from __future__ import annotations

from clients.macos_receiver import LAUNCH_TMUX_SCRIPT, build_execute_command


def test_build_execute_command_uses_server_name_and_tmux_target() -> None:
    command = build_execute_command(
        {"title": "Codex agent notification", "tmux_target": "exp:0.0"},
        "example-server",
    )

    expected = f"{LAUNCH_TMUX_SCRIPT} --server_name example-server --tmux_target exp:0.0"
    assert command == expected


def test_build_execute_command_returns_none_without_tmux_target() -> None:
    assert build_execute_command({"title": "Codex agent notification"}, "example-server") is None
    assert build_execute_command({"tmux_target": "exp:0.0"}, None) is None
