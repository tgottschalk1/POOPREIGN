#!/usr/bin/env bash
# one compile at a time for several workers (this tree has its own build_hk); prints errors only. $1 = target (default NightreignBossLab)
cd C:/GameMashups/PoopreignSolo_src || exit 1
for i in $(seq 1 110); do mkdir build_hk/.agent_lock 2>/dev/null && break; [ $i = 110 ] && { echo "still locked"; exit 9; }; sleep 5; done
trap 'rmdir build_hk/.agent_lock' EXIT
bash tools/streams/fresh_objects.sh; C="$(grep CMAKE_COMMAND:INTERNAL build_hk/CMakeCache.txt | cut -d= -f2)"
nice -n 10 "$C" --build build_hk --config RelWithDebInfo --target ${1:-NightreignBossLab} --parallel 4 -- -p:PostBuildEventUseInBuild=false -v:m > logs/build_terra_$$.log 2>&1; r=$?
grep -E "error|LNK" logs/build_terra_$$.log | sort -u | cut -c1-260 | head -15; rm -f logs/build_terra_$$.log; echo "compile $r"; exit $r
