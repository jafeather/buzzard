"""provision/files/buzzard-system: two copies of the system on one card (docs/deploy.md §5b).
The parts that touch a real card were tried in virtual machines; these are the calculations."""
import importlib.machinery
import importlib.util
import re
from pathlib import Path

import pytest

FILE = Path(__file__).parents[2] / "provision/files/buzzard-system"
loader = importlib.machinery.SourceFileLoader("buzzard_system", str(FILE))
bs = importlib.util.module_from_spec(importlib.util.spec_from_loader("buzzard_system", loader))
loader.exec_module(bs)

BOOT, ROOT = 16384, 1064960                     # where Raspberry Pi OS has them, in sectors


def card(gb: float) -> dict:
    size = int(gb * 1e9) // 512
    return {"disk": "/dev/mmcblk0", "label": "dos", "size": size, "root": 2, "parts": {
        1: {"node": "/dev/mmcblk0p1", "start": BOOT, "size": 1048576},
        2: {"node": "/dev/mmcblk0p2", "start": ROOT, "size": size - ROOT}}}


@pytest.mark.parametrize("gb", [29.5, 31.9, 64, 256])
def test_new_table_fits_and_moves_nothing(gb):
    d = card(gb)
    table, where = bs.new_table(d)
    assert where[2] == (BOOT, 1048576) and where[4][0] == ROOT
    spans = sorted(where.values())
    for (start, size), (after, _) in zip(spans, spans[1:]):
        assert start + size == after            # no overlap, and no gap that something could grow into
    assert sum(spans[-1]) <= d["size"] - 34     # room for the backup table
    assert where[5][1] >= where[4][1] - 2048 and where[3][1] >= where[2][1]
    numbers = [int(n) for n in re.findall(r"^(\d) :", table, re.M)]
    assert numbers == [1, 2, 3, 4, 5, 6]


@pytest.mark.parametrize("change", [
    lambda d: d.update(size=int(16e9) // 512),
    lambda d: d.update(label="gpt"),
    lambda d: d["parts"].update({3: {"node": "x", "start": 1, "size": 1}}),
    lambda d: d.update(root=1),
])
def test_leaves_other_cards_alone(change):
    d = card(31.9)
    change(d)
    with pytest.raises(bs.Stop):
        bs.new_table(d)


def test_trial_start_uses_the_other_copy():
    normal, trial = bs.autoboot(2, 3).split("[tryboot]")
    assert "tryboot_a_b=1" in normal and "boot_partition=2" in normal and "boot_partition=3" in trial


def test_a_trial_that_hangs_ends_by_itself(tmp_path):
    config = tmp_path / "boot/firmware/config.txt"
    config.parent.mkdir(parents=True)
    config.write_text("[all]\ndtparam=spi=on\n")
    bs.guard_trial(tmp_path)
    assert "watchdog" not in config.read_text()         # systemd wouldn't answer it: it would end good trials too
    d = tmp_path / "usr/lib/systemd/system.conf.d"
    d.mkdir(parents=True)
    (d / "40-rpi.conf").write_text("[Manager]\nRuntimeWatchdogSec=1m\n")
    bs.guard_trial(tmp_path)
    bs.guard_trial(tmp_path)
    assert config.read_text() == "[all]\ndtparam=spi=on\n\n[tryboot]\nkernel_watchdog_timeout=90\n[all]\n"
    assert "tryboot" in (tmp_path / "etc/systemd/system/emergency.service.d/buzzard-trial.conf").read_text()


def test_fstab_shares_the_data_once():
    once = bs.fstab_with_data("UUID=a / ext4 defaults 0 1\n", "dddd")
    assert bs.fstab_with_data(once, "dddd") == once
    assert once.count(" /var/lib/buzzard ") == 1 and "nofail" in once


def test_swap_ids_points_the_copy_at_itself():
    text = "root=UUID=aaaa rootwait"
    assert bs.swap_ids(text, {"aaaa": "bbbb"}) == "root=UUID=bbbb rootwait"
    assert bs.swap_ids(bs.swap_ids(text, {"aaaa": "bbbb"}), {"aaaa": "bbbb"}) == "root=UUID=bbbb rootwait"


@pytest.mark.parametrize("stamp,old", [("1640995200", True), ("1794947999", False), (None, False)])
def test_old_bootloader_is_updated_once(monkeypatch, tmp_path, stamp, old):
    ran = []
    monkeypatch.setattr(bs, "BOOTLOADER_TRIED", tmp_path / "tried")
    monkeypatch.setattr(bs.shutil, "which", lambda _: "/usr/bin/vcgencmd" if stamp else None)
    monkeypatch.setattr(bs, "sh", lambda *c, **k: ran.append(c[0]) or f"2022/01/01\ntimestamp {stamp}\n")
    assert bs.old_bootloader() is old
    assert ("rpi-eeprom-update" in ran) is old
    if old:                                     # it didn't help: say so rather than restart forever
        with pytest.raises(bs.Stop):
            bs.old_bootloader()
