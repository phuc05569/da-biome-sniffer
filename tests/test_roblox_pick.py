"""Offline checks for picking the Microsoft Store Roblox from the running processes. Launches nothing.

Run: python tests/test_roblox_pick.py
"""
import ast
import logging
import re
import subprocess
import sys
from pathlib import Path
from unittest import mock

SRC = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
WANTED = {"ROBLOX_PROCESS_NAMES", "STORE_PACKAGE_PATTERN", "store_roblox_family", "roblox_process_kind",
          "pick_store_roblox", "STORE_LAUNCH_SCRIPT", "launch_uri_in_store_app"}
tree = ast.parse(SRC)
nodes = [n for n in tree.body
         if (isinstance(n, ast.FunctionDef) and n.name in WANTED)
         or (isinstance(n, ast.Assign) and any(getattr(t, "id", None) in WANTED for t in n.targets))]
assert {getattr(n, "name", None) or n.targets[0].id for n in nodes} == WANTED
fake_subprocess = mock.MagicMock(CREATE_NO_WINDOW=0x08000000)
ns = {"re": re, "logging": logging, "subprocess": fake_subprocess, "RUNNING_AS_ADMIN": False}  # not admin: plain PowerShell
exec(compile(ast.Module(body=nodes, type_ignores=[]), "main.py", "exec"), ns)
family, kind, pick, launch = (ns[k] for k in ("store_roblox_family", "roblox_process_kind", "pick_store_roblox",
                                               "launch_uri_in_store_app"))

UWP = r"C:\Program Files\WindowsApps\ROBLOXCORPORATION.ROBLOX_2.650.1.0_x64__55nm5eh3cm0pr\Windows10Universal.exe"
STORE_PLAYER = r"C:\Program Files\WindowsApps\ROBLOXCORPORATION.ROBLOX_2.700.0.0_x64__55nm5eh3cm0pr\RobloxPlayerBeta.exe"
PLAYER = r"C:\Users\u\AppData\Local\Roblox\Versions\version-abc\RobloxPlayerBeta.exe"
BLOXSTRAP = r"C:\Users\u\AppData\Local\Bloxstrap\Versions\version-abc\RobloxPlayerBeta.exe"
OTHER_UWP = r"C:\Program Files\WindowsApps\Microsoft.WindowsCalculator_11.0.0.0_x64__8wekyb3d8bbwe\Windows10Universal.exe"
FAMILY = "ROBLOXCORPORATION.ROBLOX_55nm5eh3cm0pr"

assert family(UWP) == FAMILY and family(STORE_PLAYER) == FAMILY
assert family(PLAYER) is None and family(OTHER_UWP) is None and family("") is None and family(None) is None

assert kind("Windows10Universal.exe", UWP) == "store"
assert kind("RobloxPlayerBeta.exe", STORE_PLAYER) == "store"
assert kind("RobloxPlayerBeta.exe", PLAYER) == "player" and kind("RobloxPlayerBeta.exe", BLOXSTRAP) == "player"
assert kind("RobloxPlayerBeta.exe", "") == "player"  # path hidden: assume the normal player
assert kind("Windows10Universal.exe", OTHER_UWP) is None and kind("Windows10Universal.exe", "") is None
assert kind("chrome.exe", PLAYER) is None

# Store only when it's the only Roblox open.
assert pick([("explorer.exe", ""), ("Windows10Universal.exe", UWP)]) == FAMILY
assert pick([("RobloxPlayerBeta.exe", STORE_PLAYER)]) == FAMILY
assert pick([("Windows10Universal.exe", UWP), ("RobloxPlayerBeta.exe", PLAYER)]) is None
assert pick([("RobloxPlayerBeta.exe", PLAYER)]) is None
assert pick([]) is None
assert pick([("Windows10Universal.exe", OTHER_UWP)]) is None

# Launch: unsafe input never reaches PowerShell; success depends on the exit code.
for bad_family, bad_uri in [("x'; calc", "roblox://placeId=1"), (FAMILY, "roblox://x'; calc"),
                            (FAMILY, "roblox://a b"), (FAMILY, "not a uri"), ("", "roblox://x"), (FAMILY, None)]:
    fake_subprocess.run.reset_mock()
    assert launch(bad_family, bad_uri) is False and not fake_subprocess.run.called, (bad_family, bad_uri)
fake_subprocess.run.return_value.returncode = 0
assert launch(FAMILY, "roblox://placeId=15532962292&linkCode=123") is True
args, kwargs = fake_subprocess.run.call_args
assert args[0][:4] == ["powershell", "-NoProfile", "-NonInteractive", "-Command"]
assert args[0][4].endswith(f"}} '{FAMILY}' 'roblox://placeId=15532962292&linkCode=123'")
assert kwargs["timeout"] == 20 and kwargs["creationflags"] == 0x08000000
fake_subprocess.run.return_value.returncode = 1
assert launch(FAMILY, "roblox://navigation/share_links?code=abc&type=Server") is False
fake_subprocess.run.side_effect = TimeoutError()
assert launch(FAMILY, "roblox://x") is False
fake_subprocess.run.side_effect = None

# The real PowerShell script parses, and its WinRT types and AsTask helper load (nothing is launched).
if sys.platform == "win32":
    script = ns["STORE_LAUNCH_SCRIPT"]
    probe = script.split("$operation =")[0].replace("param($family, $uri)", "") + r"""
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
if ($asTask -and $options) { 'ok' } else { 'missing' }
"""
    parse = ("$e=$null;$null=[System.Management.Automation.Language.Parser]::ParseInput($env:SCRIPT,[ref]$null,[ref]$e);"
             "if($e.Count){$e|%{$_.Message}}else{'parsed'}")
    env = {**__import__("os").environ, "SCRIPT": script}
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", parse],
                         capture_output=True, text=True, env=env).stdout.strip()
    assert out == "parsed", out
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", probe],
                         capture_output=True, text=True).stdout.strip()
    assert out == "ok", out

print("All Roblox version picking checks passed.")
