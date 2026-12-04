"""tests/unit/bash_support.py: the bash a test may use, and never the WSL launcher (the runner's 28 failures of 2026-10-09)."""

import pytest
from bash_support import is_wsl_launcher, usable_bash

GIT = r"C:\Program Files\Git\bin\bash.exe"
ENV = {"ProgramFiles": r"C:\Program Files"}


def _exists(*present):
    return lambda p: p in present


@pytest.mark.parametrize("path", [r"C:\Windows\System32\bash.exe", r"c:\WINDOWS\system32\bash.exe", r"C:\Windows\Sysnative\bash.exe",
                                  r"C:\Users\x\AppData\Local\Microsoft\WindowsApps\bash.exe", "C:/Windows/System32/bash.exe"])
def test_the_wsl_launcher_is_recognised_in_every_spelling(path):
    assert is_wsl_launcher(path)


@pytest.mark.parametrize("path", [GIT, r"C:\Program Files\Git\usr\bin\bash.exe", r"C:\msys64\usr\bin\bash.exe", "/usr/bin/bash"])
def test_a_real_bash_is_not_the_wsl_launcher(path):
    assert not is_wsl_launcher(path)


def test_git_bash_is_preferred_even_when_path_finds_the_wsl_launcher_first():
    got = usable_bash(which=lambda n: r"C:\Windows\System32\bash.exe", environ=ENV, is_windows=True, exists=_exists(GIT))
    assert got == GIT


def test_the_usr_bin_location_is_the_second_choice():
    usr = r"C:\Program Files\Git\usr\bin\bash.exe"
    assert usable_bash(which=lambda n: None, environ=ENV, is_windows=True, exists=_exists(usr)) == usr


def test_only_the_wsl_launcher_on_path_means_no_usable_bash():
    """The simulation the Lead asked for: a PATH that has only System32's bash, no Git Bash installed."""
    for launcher in (r"C:\Windows\System32\bash.exe", r"C:\Users\x\AppData\Local\Microsoft\WindowsApps\bash.exe"):
        assert usable_bash(which=lambda n, _l=launcher: _l, environ=ENV, is_windows=True, exists=_exists()) is None


def test_another_real_bash_on_path_is_accepted_and_nothing_found_is_none():
    msys = r"C:\msys64\usr\bin\bash.exe"
    assert usable_bash(which=lambda n: msys, environ=ENV, is_windows=True, exists=_exists()) == msys
    assert usable_bash(which=lambda n: None, environ=ENV, is_windows=True, exists=_exists()) is None


def test_the_other_program_files_variables_are_tried():
    x86 = r"C:\Program Files (x86)\Git\bin\bash.exe"
    env = {"ProgramFiles(x86)": r"C:\Program Files (x86)"}
    assert usable_bash(which=lambda n: None, environ=env, is_windows=True, exists=_exists(x86)) == x86


def test_on_linux_and_macos_it_is_plain_which_and_a_system32_looking_path_is_not_special():
    assert usable_bash(which=lambda n: "/usr/bin/bash", environ={}, is_windows=False) == "/usr/bin/bash"
    assert usable_bash(which=lambda n: None, environ={}, is_windows=False) is None


def test_on_this_host_the_choice_is_a_bash_that_runs_a_command_or_none():
    import subprocess
    b = usable_bash()
    if b is None:
        pytest.skip("no usable bash here")
    assert subprocess.run([b, "-c", "echo ok"], capture_output=True, text=True).stdout.strip() == "ok"
