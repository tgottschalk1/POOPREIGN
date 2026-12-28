# MSBuild does not notice changed headers here (2026-12-27: game.obj from the day before was linked against a changed struct: the game
# crashed while loading). Every compiled file of ours that is older than the newest header is removed, so that it is compiled again.
cd C:/GameMashups/NightreignBossMashup || exit 1
h=$(find src -name "*.hpp" -printf "%T@ %p\n" | sort -n | tail -1 | cut -d' ' -f2-)
n=$(find build_hk/NightreignBossLab.dir build_hk/Poopreign.dir -name "*.obj" ! -newer "$h" -print -delete | wc -l); echo "compiled again because of ${h#src/}: $n files"
