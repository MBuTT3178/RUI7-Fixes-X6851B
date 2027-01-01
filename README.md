# RUI7-Fixes-X6851B

Device-specific fixes for porting **Realme UI 7 (RUI7, Android 16)** onto the **Infinix Note 40 Pro+ 5G (`X6851B` / MT6855)** using stock XOS 16 vendor/ODM and the DSU Extended multi-partition installer.

## Target

| Component | Details |
|---|---|
| Device | Infinix Note 40 Pro+ 5G (`X6851B`, MediaTek MT6855 / Dimensity 7020) |
| Base vendor/ODM | Infinix XOS 16.3.0.130SP09 (Android 16) |
| Ported ROM | Realme UI 7 (Android 16) system / system_ext / product images |
| Install method | DSU Extended (root) with multi-image `out.zip` (system, system_ext, product, vendor, odm) |

## Fixes

| Fix | Files | Summary |
|---|---|---|
| Kernel-level permissive boot | `tools/build_permissive_boot.py` | Patches the `sel_write_enforce` handler in the A16 `boot_a` kernel (2 AArch64 instructions) so user-build init cannot switch SELinux back to enforcing. Fixes the `manifest_rianixia_displaypanelfeature_aidl.xml: Permission denied` -> `NULL VINTF MANIFEST!` -> `keystore2`/`vold` hang during first-stage DSU boot. |
| ODM VINTF duplicate radio fix | `DNA_16/odm/etc/vintf/manifest/telephony_manifest_dsds.xml` (mirror of `odm/etc/vintf/manifest/telephony_manifest_dsds.xml`) | Removes the duplicate HIDL `android.hardware.radio` block (`@1.5::IRadio/*` and `@1.2::ISap/slot1,slot2`) that conflicts with `manifest_dsds.xml`. Fixes `Cannot add manifest fragment .../telephony_manifest_dsds.xml: HAL "android.hardware.radio" has a conflict: Conflicting FqInstance: @1.2::ISap/slot1`. |
| Missing `IDisplayColorFeature` HAL (SurfaceFlinger deadlock / `system_server` watchdog loop) | `DNA_16/odm/bin/hw/vendor.oplus.hardware.displaycolorfeature-service`, `DNA_16/odm/etc/init/vendor.oplus.hardware.displaycolorfeature-service.rc`, `DNA_16/odm/etc/vintf/manifest/manifest_oplus_displaycolorfeature_aidl.xml`, `DNA_16/vendor/lib64/vendor.oplus.hardware.displaycolorfeature-V1-ndk.so` | Adds the Xia-s-Projekt `oplus-displaycolorfeature-hal` (`prod-20261128`) AIDL V1 service and NDK lib. `surfaceflinger` in RUI7 calls `IDisplayColorFeature` during `updateColorSpaceValue()`/display init and blocks `createConnection`; `system_server` then blocks ~18 s in `BpSurfaceComposer::createConnection` until its watchdog kills it. Also fixes the repeated pstore `ctl.interface_start` failure for `vendor.oplus.hardware.displaycolorfeature.IDisplayColorFeature/default`. |
| Oplus HAL SELinux labels / rc paths | `DNA_16/config/odm_file_contexts`, `DNA_16/config/odm_fs_config`, `DNA_16/config/vendor_file_contexts`, `DNA_16/config/vendor_fs_config`, `DNA_16/vendor/etc/selinux/vendor_file_contexts`, `DNA_16/odm/etc/init/vendor-oplus-hardware-performance-V1-service.rc`, `DNA_16/odm/etc/init/vendor.oplus.hardware.stability.oplus_project-V1-service.rc` | Labels performance/project binaries with their exec domains (instead of `vendor_file`), labels rc/VINTF files `vendor_configs_file`, labels the Xia display-adaptor binary `mtk_hal_light_exec` and the displaypanelfeature manifest `vendor_configs_file`, and fixes the performance/project rc binary paths from `/vendor/odm/bin/hw/...` to `/odm/bin/hw/...`. |
| Performance HAL link failure on RUI system | `DNA_16/odm/bin/hw/vendor-oplus-hardware-performance-V1-service` (from Xia-s-Projekt `oplus-performance-hal`) | Stock ODM performance binary fails to load against RUI system `libprocessgroup.so`: `CANNOT LINK EXECUTABLE ... cannot locate symbol "CgroupGetControllerPath"`, so `init.svc.oplus.performance.hal.service-1-0` loops in `restarting`. Replaced with Xia-s-Projekt Rust `IPerformance/default` (sha256 `ba224cde9f2b805279ef7c7b3a53d96f7cc42255be845990ec54a89a420ff64d`), which only needs `libdl`/`liblog`/`libc`/`libbinder_ndk` and reads the existing version-2 ODM manifest to report interface version 2. Keep the DNA_16 `manifest_performance_aidl.xml` (version 2) and existing rc; do not copy the release's version-1 manifest. Stock `oplus_project` (V2) is kept. |
| Disable `theia_screen_monitor` CWB polling | `DNA_RUI/system_ext/etc/init/self_init_theia_screen_monitor.rc` | Comments out the `sys.boot_completed=1` start action so the monitor no longer polls the missing `vendor.oplus.hardware.cwb.ICwbService/default` every second on the stock XOS 16 vendor (no CWB HAL / SDM nodes). |

Full root-cause notes, logs, hashes, SELinux label details and rebuild/reinstall steps are in [`docs/RUI7_DSU_BOOT_FIXES.md`](docs/RUI7_DSU_BOOT_FIXES.md).

## Repository Layout

```
docs/RUI7_DSU_BOOT_FIXES.md                              detailed notes and commands
DNA_16/config/odm_file_contexts                          updated ODM file contexts
DNA_16/config/odm_fs_config                              updated ODM ownership/mode table
DNA_16/config/vendor_file_contexts                       updated vendor file contexts
DNA_16/config/vendor_fs_config                           updated vendor ownership/mode table
DNA_16/vendor/etc/selinux/vendor_file_contexts           runtime/combined vendor file contexts
DNA_16/odm/etc/init/vendor-oplus-hardware-performance-V1-service.rc
DNA_16/odm/etc/init/vendor.oplus.hardware.stability.oplus_project-V1-service.rc
DNA_16/odm/etc/init/vendor.oplus.hardware.displaycolorfeature-service.rc
DNA_16/odm/etc/vintf/manifest/manifest_oplus_displaycolorfeature_aidl.xml
DNA_16/odm/etc/vintf/manifest/telephony_manifest_dsds.xml
DNA_RUI/system_ext/etc/init/self_init_theia_screen_monitor.rc
odm/etc/vintf/manifest/telephony_manifest_dsds.xml    original fixed manifest path (compat)
tools/build_permissive_boot.py                           reference script for permissive boot_a
```

## Quick Apply

1. **ODM + vendor fixes (`DNA_16`):** copy the `DNA_16/` files into `/data/DNA/DNA_16/` preserving paths, and copy the prebuilt `vendor.oplus.hardware.displaycolorfeature-service` (from the Xia-s-Projekt release below) to `/data/DNA/DNA_16/odm/bin/hw/` (`0:2000`, `0755`), the Xia-s-Projekt performance binary `vendor-oplus-hardware-performance-V1-service` (sha256 `ba224cde9f2b805279ef7c7b3a53d96f7cc42255be845990ec54a89a420ff64d`) over `/data/DNA/DNA_16/odm/bin/hw/vendor-oplus-hardware-performance-V1-service` (`0:2000`, `0755`), and `vendor.oplus.hardware.displaycolorfeature-V1-ndk.so` (from `DNA_RUI/vendor/lib64`, sha256 `d611d7777e148dcadb763b39dc43c84a6fdeef6f930e79f720017f42cd03f170`) to `/data/DNA/DNA_16/vendor/lib64/` (`0:0`, `0644`). Then rebuild `odm.img` and `vendor.img` with the original `mkfs.erofs` options recorded in `/data/DNA/DNA_16/config/odm_fs_options` and the vendor fs options.
2. **System_ext fix (`DNA_RUI`):** copy `DNA_RUI/system_ext/etc/init/self_init_theia_screen_monitor.rc` to `/data/DNA/DNA_RUI/system_ext/etc/init/`, then rebuild `system_ext.img`.
3. **Permissive boot:** run `tools/build_permissive_boot.py` against the backed-up A16 `boot_a` image and flash the result to `boot_a` (never touch `vbmeta` or wipe `/data`).
4. Reinstall the DSU through DSU Extended and retest boot.

## Credits / Sources

- **Xia-s-Projekt** (`https://github.com/orgs/Xia-s-Projekt/repositories?q=oplus`):
  - [`oplus-displaycolorfeature-hal`](https://github.com/Xia-s-Projekt/oplus-displaycolorfeature-hal) - release `prod-20261128` (`oplus-displaycolorfeature-odm.zip`), used for the missing `IDisplayColorFeature` AIDL V1 service. Deployed binary sha256 `b05035c46137e67b36909c1b7f1ab97db9ed4f8ec39a9b49840bd710d489c279`; rc/manifest shipped in this repo.
  - [`oplus-performance-hal`](https://github.com/Xia-s-Projekt/oplus-performance-hal) - release `prod-20261128` (`oplus-performance-odm.zip`), used for `IPerformance/default`: the binary `vendor-oplus-hardware-performance-V1-service` (sha256 `ba224cde9f2b805279ef7c7b3a53d96f7cc42255be845990ec54a89a420ff64d`) replaces the stock ODM binary that fails to link `CgroupGetControllerPath` on the RUI7 system `libprocessgroup.so`. Keep the DNA_16 version-2 manifest and existing rc; do not overwrite them with the release's version-1 manifest.
  - [`oplus-stability-hal`](https://github.com/Xia-s-Projekt/oplus-stability-hal) - evaluated (`prod-20261128`) but **not** used: the stock `oplus_project` binary already links `vendor.oplus.hardware.stability.oplus_project-V2-ndk_platform.so` matching the version-2 manifest and runs without issues.
- RUI7 `DNA_RUI` tree supplied the existing `vendor.oplus.hardware.displaycolorfeature-V1-ndk.so` NDK interface library and the original displaycolorfeature VINTF manifest.
