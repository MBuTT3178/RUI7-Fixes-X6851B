#!/system/bin/sh
# RUI7 DSU X6851B display resolution fix helper.
# The port's static RRO android.frameworkres.overlay.display.product set
# config_stableDeviceDisplayWidth/Height to the Realme base 1264x2780.
# DisplayManagerService persists that size in display-manager-state.xml
# (ABX).  On an existing DSU userdata the stale value would survive even
# after the wrong overlay APK is removed, so drop the persisted file once
# when it still contains the wrong 1264x2780 pair.  A clean boot then
# records the real 1080x2436 panel size instead.
f=/data/system/display-manager-state.xml
if [ -f "$f" ]; then
    if grep -q 1264 "$f" 2>/dev/null && grep -q 2780 "$f" 2>/dev/null; then
        rm -f "$f"
    fi
fi
