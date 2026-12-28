# Imported reaction ownership and source audio

Claude's October 5 work restored original DS1 sound playback and controller
poise reactions. Codex reviewed HEAD `0ebb95b` and preserved that implementation.

## Stagger recovery

Imported non-looping clips requested through scripted Event slots can hold
their final pose indefinitely. The old controller returned on every frame whose
current clip was listed as a reaction, including reactions it requested itself.
That skipped its completion clock and permanently prevented AI decisions.
Smough's 21:19 log records this failure after source clip 2004.

The controller now adopts ordinary interruptions once, cancels the interrupted
attack/combo, yields orientation during the reaction, and releases the held pose
with its imported idle request at animation completion. A retained completed
pose is not adopted a second time while that request is pending. A different
observed animation transfers control back without overwriting it. Completion
also runs while AI is paused or the player is unavailable. The configured
duration bounds an unobserved/rejected request. Death wins over ordinary stun.

Native parry and paired critical receivers have separate ownership: their graph
controls alignment, vulnerability and recovery, including lethal corpse poses.
The controller never forces idle over those receivers. Native exit cancels the
old attack and resumes ordinary AI recovery.

`BossControllerTests` exercises the actual controller with a mock graph that
deliberately retains finished poses: 30 damage-triggered cycles, attack
reacquisition, critical preemption, pause and death. Build with
`tools/build_driver.py`; run `ctest --preset release` in the VS environment.
`data/import_system_status.json` contains focused gameplay evidence: three
Smough cycles, three Gwyn cycles with front/back reactions, and two Taurus cycles
across paused and active AI. This certifies this shared fix, not whole enemies.

The poise threshold itself remains Claude's explicitly documented HP-damage
approximation (DS1 poise times four), not a transfer of native posture damage.

## Original source audio

`tools/audio/build_boss_audio.py` reads source TAE sound timings and FMOD FEV/FSB4
banks, resolves shared/character events, and extracts actual MP3 samples from the
user's DSR installation into ignored `mod/audio/<model>/`. Assets are not committed.
`src/lab/audio.cpp` decodes each sample once with vendored miniaudio and plays
crossed animation events with source-relative gains and player-distance
attenuation. Spawn replaces the previous bank; despawn stops/frees playback.
This avoids requiring a DS1 FMOD bank to work as a Nightreign Wwise bank.

Source audio currently uses an independent output engine, so Nightreign's own
sound sliders do not control it. Playback is distance-attenuated, not full 3D
spatialization, and attenuation is sampled when each event starts.

`data/import_audio.json` controls the imported-source master bus at startup.
Default `master_gain: 0.8` reduces amplitude by 20% (about -1.94 dB) without
changing any source event timing, sample, relative gain, or native game audio.
Supported gains are finite values in `(0, 1]`; invalid configuration falls back
to 0.8 with a warning. Restart after changing it. This bus also applies to future
source-game imports using the shared playback engine.
