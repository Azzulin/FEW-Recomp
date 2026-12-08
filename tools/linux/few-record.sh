#!/bin/sh
# Plays the game while recording which graphics it prepares, to grow the list of graphics prepared on the loading
# screen (the pipeline catalog, docs/pipeline-cache.md). Optional, for people helping the project; metadata only:
# no shader code and nothing of the game goes into a recording.
#
# build-linux.sh puts this file in the game folder, next to "few". In Steam: the game's Properties > Launch Options:
#     "/path/to/the/game/folder/few-record.sh" %command%
# (without %command% it starts ./few). Remove the launch option to play normally again.
#
# - While recording, the shipped pipeline_catalog.bin is set aside (with it the game would import the list, and the
#   recording would overwrite it). First-time stutters are expected meanwhile.
# - When the game closes, the recording and the log go to recordings/ and the shipped catalog comes back.
# - If a session was killed (Steam's Exit game, battery), its recording is kept at the start of the next one.
# The game saves the recording every ~600 frames (10-20 s), so a sudden close loses only the last seconds.
cd "$(dirname -- "$0")" || exit 1
mkdir -p recordings

recover() {
    # The shipped catalog was left aside: the pipeline_catalog.bin here is a recording that was never moved.
    if [ -f pipeline_catalog.shipped.bin ]; then
        if [ -f pipeline_catalog.bin ]; then
            mv -f pipeline_catalog.bin \
                "recordings/recovered-$(date -r pipeline_catalog.bin +%Y%m%d-%H%M%S 2>/dev/null || date +%Y%m%d-%H%M%S).bin"
        fi
        mv -f pipeline_catalog.shipped.bin pipeline_catalog.bin
    fi
}

finish() {
    trap - EXIT INT TERM HUP
    if [ -f pipeline_catalog.bin ]; then
        mv -f pipeline_catalog.bin "recordings/$name.bin"
        echo "Recording saved: recordings/$name.bin"
    else
        echo "Nothing was recorded (the game closed too early?)"
    fi
    for log in few.log hwder.log; do  # hwder.log: builds up to v0.6.0
        [ -f "$log" ] && { cp -f "$log" "recordings/$name.log"; break; }
    done
    [ -f pipeline_catalog.shipped.bin ] && mv -f pipeline_catalog.shipped.bin pipeline_catalog.bin
}

recover
[ -f pipeline_catalog.bin ] && mv -f pipeline_catalog.bin pipeline_catalog.shipped.bin
case "$(cat /sys/class/dmi/id/board_name 2>/dev/null)" in Jupiter|Galileo) device=deck ;; *) device=linux ;; esac
name="$device-$(date +%Y%m%d-%H%M%S)"  # a recording made on AMD needs catalog.py from-amd before merging
export HWDER_PIPELINE_CATALOG_RECORD="$name"
trap finish EXIT
trap 'exit 1' INT TERM HUP
if [ "$#" -gt 0 ]; then "$@"; else ./few; fi
