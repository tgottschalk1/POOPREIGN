"""Long Sword gauge take in the running lab (quest loaded, monster targeted): hmem_ls.py <label>. The hunter is put
back in front of the slowed monster all the time, so every swing hits."""
import sys, threading, time
sys.path.insert(0, 'tools/mhw/reflab')
import hmem as H, mhwlab as M
M.cmd(['speed', '0.01']); time.sleep(.4); M.cmd(['front', '420']); time.sleep(1)
L = ['wait 0.6']
for lap in range(4):   # fill, Spirit Blade I-III + Roundslash (one aura level per lap), then the same slash for its damage
    for _ in range(4 if lap == 0 else 3):
        L += ['8000 0 0 0 0 0.05', 'wait 1.0', '2000 0 0 0 0 0.05', 'wait 0.9']
    L += ['wait 0.8']
    for g in (1.65, 1.75, 2.3, 3.6):
        L += ['0000 0 255 0 0 0.08', f'wait {g}']
done = []
def keep():
    time.sleep(2)
    while not done:
        (M.LAB / 'reflab_cmd.txt').write_text('front 420\n'); time.sleep(1.1)
real = M.cmd
threading.Thread(target=keep, daemon=True).start()
def cmd(w):
    if w[:2] == ['hmem', '0']:
        done.append(1); time.sleep(1.5)
    real(w)
M.cmd = cmd
M.cmd(['record', 'on', sys.argv[1]]); time.sleep(.5)
H.play(sys.argv[1], L + ['wait 3'])
