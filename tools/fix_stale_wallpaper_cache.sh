#!/system/bin/sh
# RUI7 DSU X6851B - refresh stale cached live-wallpaper videos on old userdata.
#
# Product images now ship FULL-FRAME 1080x2400 8-bit HEVC videos named
# ColorOS15006.mp4 / Nature005.mp4 (no "_with_mask" suffix) and the group
# wallpaper_config.json points at them.  The picker then creates a normal
# live-photo wallpaper (depthField=false) and ColorfulEngine renders the full
# 1080x2400 frame correctly on the MTK decoder (portrait cap 1440x2560).
#
# Older userdata still has side-by-side "_with_mask" videos cached under
# /data/user/0/com.oplus.wallpapers/files/theme_resource/0|1 and in
# ColorfulEngine's DE files.  This script replaces those cached videos with the
# new full-frame product videos; afterwards re-apply the live wallpaper from the
# picker so the picker/ColorfulEngine regenerates depthField=false metadata.
#
# Run as root on the DSU (copy to /data/local/tmp and run with sh).

N=/my_product/decouping_wallpaper/common/wallpaper_group/01_Nature/Nature005.mp4
C=/my_product/decouping_wallpaper/common/wallpaper_group/00_ColorOS15/ColorOS15006.mp4

[ -f "$N" ] || { echo "missing $N (rebuild system.img with new wallpaper files)" >&2; exit 1; }
[ -f "$C" ] || { echo "missing $C (rebuild system.img with new wallpaper files)" >&2; exit 1; }

# Replace stale video files in the theme 0 (Nature) / theme 1 (ColorOS15) caches.
for f in $(find /data/user/0/com.oplus.wallpapers/files/theme_resource/0 \
                 /data/user/0/com.oplus.wallpapers/files/theme_resource/1 \
                 -type f \( -size 47666956c -o -size 27768757c -o -size 1537334c -o -size 296438c \) 2>/dev/null); do
    case "$f" in
        */theme_resource/1/*) cat "$C" > "$f" && echo "ColorOS15006 full-frame -> $f" ;;
        *)                    cat "$N" > "$f" && echo "Nature005 full-frame -> $f" ;;
    esac
done

# Also refresh ColorfulEngine's DE copy if it still holds the old file.
for f in $(find /data/user_de/0/com.heytap.colorfulengine/files \
                 -type f \( -size 47666956c -o -size 27768757c -o -size 1537334c -o -size 296438c \) 2>/dev/null); do
    cat "$N" > "$f" && echo "ColorfulEngine video_live_photo -> full-frame Nature005"
done

echo "Now re-apply the live wallpaper from the picker once (sets depthField=false)."
echo "If it still shows the old frame, reboot the DSU after re-applying."
