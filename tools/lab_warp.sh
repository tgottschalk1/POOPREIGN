# Only the latest requested arena counts. A trigger or physics reset alone
# can happen while the player is still at the old location.
lab_warp_confirmed() {
  awk -v arena="$1" -v start="${2:-1}" '
    NR < start { next }
    /lab: warping to |WARP DID NOT HAPPEN|Sparring Grounds warp arrival/ { ok=0 }
    /lab: warp to .* confirmed, player moved/ {
      sub(/^.*lab: warp to /, "")
      sub(/\047s arena /, " arena ")
      sub(/^Back to the /, "")
      ok=(index(tolower($0), tolower(arena) " ") == 1)
    }
    END { exit !ok }
  ' "${3:-logs/bosslab.log}"
}
