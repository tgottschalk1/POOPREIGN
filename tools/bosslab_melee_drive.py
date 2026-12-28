"""Bounded real-input melee test; pair with the read-only timeline probe.

Uses the existing local universal-modder input adapter. No HP/state writes,
invincibility, kill shortcuts, healing, or automatic success certification.
"""
import argparse
import ctypes
import os
from pathlib import Path
import sys
import time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--cycles', type=int, default=20)
parser.add_argument('--advance-ms', type=int, default=300)
parser.add_argument('--shot', required=True)
args = parser.parse_args()
if not 1 <= args.cycles <= 25:
    parser.error('cycles must be between 1 and 25')
if not 0 <= args.advance_ms <= 1000:
    parser.error('advance-ms must be between 0 and 1000')
sys.path.insert(0, os.environ.get('UM_PLUGIN', str(Path.home() / '.claude/plugins/cache/universal-modder/universal-modder/0.2.0')))
from um.win import Drive, shot

driver = Drive('nightreign')
driver.cmd('focus')
driver.cmd('scanmode on')
try:
    for _ in range(args.cycles):
        if args.advance_ms:
            driver.cmd(f'hold 0x57 {args.advance_ms}')
        ctypes.windll.user32.mouse_event(2, 0, 0, 0, 0)
        time.sleep(.1)
        ctypes.windll.user32.mouse_event(4, 0, 0, 0, 0)
        time.sleep(.6)
finally:
    ctypes.windll.user32.mouse_event(4, 0, 0, 0, 0)
    driver.p.stdin.close()
    driver.p.wait(timeout=10)
print(shot(str(Path(args.shot).resolve()), exe='nightreign.exe'))
