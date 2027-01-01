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
| NFC crash loop (`com.android.nfc`) | `DNA_RUI/config/system_fs_config`, `DNA_RUI/config/system_file_contexts`; kitchen tree files under `DNA_RUI/system/system/priv-app/NfcNci/`, `system/lib64/`, `system/etc/permissions/` | Replaces RUI `NfcNci.apk`/`NfcNci.xml` and adds universal Transsion NCI libraries from `OplusNFC.zip` (module by `xiayap`, `id=nfcoplus`). RUI's original APK loads chipset-specific JNI names (`sn100nfc_nci`/`thn31nfc_nci`/`st54nfc_nci`/`nq330nfc_nci`); the module APK always loads `nfc_nci_jni` (sha256 `40eaeb6dda19b9c89e36d57c39c4487730428452c1bd2546da0190c1f96460b0`) and its libs use standard AIDL `android.hardware.nfc.INfc/default` (stock ST HAL) while trying AIDL `vendor.oplus.hardware.nfc.IOplusNfc/default` first. Not yet DSU-tested; requires rebuilding `system.img`. |
| Xia-s-Projekt Oplus HAL feature batch | `DNA_16/config/odm_fs_config`, `DNA_16/config/odm_file_contexts`; `DNA_16/odm/etc/init/*` and `DNA_16/odm/etc/vintf/manifest/*` | Adds Xia-s-Projekt `prod-20261128` (rpmh `v1.0.0`) binaries/rc/manifests and config entries for `sensorfeature`, `gameopt`, `urcc`, `rpmh`, `touch` V2, newer `orms`, `charger` V6 (Rust), and newer `nfc` AIDL/Extns. Keeps stock charger/orms rc actions while repointing services to the new binaries, adds the RUI touch V2 manifest, relabels Oplus HAL binaries and rc/VINTF files with their `*_exec` / `vendor_configs_file` contexts, and keeps the stock `/odm/bin/hw/...` NFC rc paths (the Xia zip rc uses invalid `/vendor/bin/hw/...`). Caveats: RUI ODM expects charger V11 and gameopt V1; Xia provides charger V6 / gameopt V2. Not yet DSU-tested together; requires repacking `odm.img`. |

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
DNA_16/odm/etc/init/vendor-oplus-hardware-oplusSensor-V1-service.rc
DNA_16/odm/etc/init/vendor.oplus.hardware.gameopt-service.rc
DNA_16/odm/etc/init/vendor.oplus.hardware.urcc-service.rc
DNA_16/odm/etc/init/vendor.oplus.hardware.rpmh-V1-service.rc
DNA_16/odm/etc/init/vendor.oplus.hardware.touch-V2-service.rc
DNA_16/odm/etc/init/vendor.oplus.hardware.charger-V6-service.rc
DNA_16/odm/etc/init/ormsHalService-default.rc
DNA_16/odm/etc/init/vendor.oplus.hardware.nfc_aidl-service.rc
DNA_16/odm/etc/init/vendor.oplus.hardware.nfcExtns-service.rc
DNA_16/odm/etc/vintf/manifest/manifest_oplus_displaycolorfeature_aidl.xml
DNA_16/odm/etc/vintf/manifest/manifest_oplusSensor_aidl.xml
DNA_16/odm/etc/vintf/manifest/manifest_oplus_gameopt.xml
DNA_16/odm/etc/vintf/manifest/manifest_oplus_urcc_aidl.xml
DNA_16/odm/etc/vintf/manifest/manifest_rpmh_aidl.xml
DNA_16/odm/etc/vintf/manifest/manifest_touch_aidl.xml
DNA_16/odm/etc/vintf/manifest/manifest_oplus_charger_aidl.xml
DNA_16/odm/etc/vintf/manifest/telephony_manifest_dsds.xml
DNA_RUI/config/system_fs_config                       updated A16 system image ownership/mode table
DNA_RUI/config/system_file_contexts                   updated A16 system image file contexts
DNA_RUI/system_ext/etc/init/self_init_theia_screen_monitor.rc
odm/etc/vintf/manifest/telephony_manifest_dsds.xml    original fixed manifest path (compat)
tools/build_permissive_boot.py                           reference script for permissive boot_a
```

## Quick Apply

1. **ODM + vendor fixes (`DNA_16`):** copy the `DNA_16/` files into `/data/DNA/DNA_16/` preserving paths, and copy the prebuilt `vendor.oplus.hardware.displaycolorfeature-service` (from the Xia-s-Projekt release below) to `/data/DNA/DNA_16/odm/bin/hw/` (`0:2000`, `0755`), the Xia-s-Projekt performance binary `vendor-oplus-hardware-performance-V1-service` (sha256 `ba224cde9f2b805279ef7c7b3a53d96f7cc42255be845990ec54a89a420ff64d`) over `/data/DNA/DNA_16/odm/bin/hw/vendor-oplus-hardware-performance-V1-service` (`0:2000`, `0755`), and `vendor.oplus.hardware.displaycolorfeature-V1-ndk.so` (from `DNA_RUI/vendor/lib64`, sha256 `d611d7777e148dcadb763b39dc43c84a6fdeef6f930e79f720017f42cd03f170`) to `/data/DNA/DNA_16/vendor/lib64/` (`0:0`, `0644`). For the feature HAL batch, place the release binaries listed in [`docs/RUI7_DSU_BOOT_FIXES.md`](docs/RUI7_DSU_BOOT_FIXES.md) (`sensorfeature`, `gameopt`, `urcc`, `rpmh`, `touch` V2, `orms`, `charger` V6, `nfc` AIDL/Extns) in `/data/DNA/DNA_16/odm/bin/hw/` (`0:2000`, `0755`); they are already staged in the device `DNA_16` tree. Then rebuild `odm.img` and `vendor.img` with the original `mkfs.erofs` options recorded in `/data/DNA/DNA_16/config/odm_fs_options` and the vendor fs options.
2. **System_ext fix (`DNA_RUI`):** copy `DNA_RUI/system_ext/etc/init/self_init_theia_screen_monitor.rc` to `/data/DNA/DNA_RUI/system_ext/etc/init/`, then rebuild `system_ext.img`.
3. **NFC fix (`DNA_RUI` system tree + config):** extract `OplusNFC.zip` (by `xiayap`) and copy its files into the kitchen, preserving the RUI system-image layout:
   - `system/priv-app/NfcNci/NfcNci.apk` -> `/data/DNA/DNA_RUI/system/system/priv-app/NfcNci/NfcNci.apk` (sha256 `efad6a5116d3d648490c3aec96e3d4c007dc8a7b8bfc3bd24dccc817096b8418`)
   - `system/lib64/libnfc-nci.so` -> `/data/DNA/DNA_RUI/system/system/lib64/libnfc-nci.so` (sha256 `c71341d1678b548ca0432df6ce50a1fc7257083dbce799a4d0033165d5e2d02e`)
   - `system/lib64/libnfc_nci_jni.so` -> `/data/DNA/DNA_RUI/system/system/lib64/libnfc_nci_jni.so` (sha256 `40eaeb6dda19b9c89e36d57c39c4487730428452c1bd2546da0190c1f96460b0`)
   - `system/etc/permissions/NfcNci.xml` -> `/data/DNA/DNA_RUI/system/system/etc/permissions/NfcNci.xml` (sha256 `ffa6135b68cff8957004e98f4b49cd86e529af2002d31a4acb72645d5435f4c3`)
   - Copy this repo's `DNA_RUI/config/system_fs_config` and `DNA_RUI/config/system_file_contexts` into `/data/DNA/DNA_RUI/config/` (adds the two new `libnfc` entries, lines 12041-12043). Then rebuild `system.img` (not just `system_ext.img`).
4. **Permissive boot:** run `tools/build_permissive_boot.py` against the backed-up A16 `boot_a` image and flash the result to `boot_a` (never touch `vbmeta` or wipe `/data`).
5. Reinstall the DSU through DSU Extended and retest boot.

## Credits / Sources

- **Xia-s-Projekt** (`https://github.com/orgs/Xia-s-Projekt/repositories?q=oplus`):
  - [`oplus-displaycolorfeature-hal`](https://github.com/Xia-s-Projekt/oplus-displaycolorfeature-hal) - release `prod-20261128` (`oplus-displaycolorfeature-odm.zip`), used for the missing `IDisplayColorFeature` AIDL V1 service. Deployed binary sha256 `b05035c46137e67b36909c1b7f1ab97db9ed4f8ec39a9b49840bd710d489c279`; rc/manifest shipped in this repo.
  - [`oplus-performance-hal`](https://github.com/Xia-s-Projekt/oplus-performance-hal) - release `prod-20261128` (`oplus-performance-odm.zip`), used for `IPerformance/default`: the binary `vendor-oplus-hardware-performance-V1-service` (sha256 `ba224cde9f2b805279ef7c7b3a53d96f7cc42255be845990ec54a89a420ff64d`) replaces the stock ODM binary that fails to link `CgroupGetControllerPath` on the RUI7 system `libprocessgroup.so`. Keep the DNA_16 version-2 manifest and existing rc; do not overwrite them with the release's version-1 manifest.
  - [`oplus-stability-hal`](https://github.com/Xia-s-Projekt/oplus-stability-hal) - evaluated (`prod-20261128`) but **not** used: the stock `oplus_project` binary already links `vendor.oplus.hardware.stability.oplus_project-V2-ndk_platform.so` matching the version-2 manifest and runs without issues.
  - [`oplus-sensorfeature-hal`](https://github.com/Xia-s-Projekt/oplus-sensorfeature-hal) `prod-20261128` (`oplus-sensorfeature-odm.zip`), [`oplus-gameopt-hal`](https://github.com/Xia-s-Projekt/oplus-gameopt-hal) `prod-20261128` (`oplus-gameopt-odm.zip`), [`oplus-urcc-hal`](https://github.com/Xia-s-Projekt/oplus-urcc-hal) `prod-20261128` (`oplus-urcc-odm.zip`), [`oplus-rpmh-hal`](https://github.com/Xia-s-Projekt/oplus-rpmh-hal) `v1.0.0` (`oplus-rpmh-odm.zip`), [`oplus-touch-hal`](https://github.com/Xia-s-Projekt/oplus-touch-hal) `prod-20261128` (`oplus-touch-odm.zip`), [`oplus-orms-hal`](https://github.com/Xia-s-Projekt/oplus-orms-hal) `prod-20261128` (`oplus-orms-odm.zip`), [`oplus-charger-hal`](https://github.com/Xia-s-Projekt/oplus-charger-hal) `prod-20261128` (`oplus-charger-rust-odm.zip`, V6), [`oplus-nfc-hal`](https://github.com/Xia-s-Projekt/oplus-nfc-hal) `prod-20261128` (`oplus-nfc-odm.zip`). Asset hashes, binary hashes and integration notes are in the HAL batch section of the docs.
- **xiayap** for the `OplusNFC` KernelSU/Magisk module (`OplusNFC.zip`, `module.prop`: `id=nfcoplus`, `author=xiayap`, `version=V1`; "Fixes NFC For NXP, ST, And TMS NFC Hardware using universal NfcNci libs from Transsion"). The module zip is not redistributed in this repo; the four files and hashes are listed above.
- RUI7 `DNA_RUI` tree supplied the existing `vendor.oplus.hardware.displaycolorfeature-V1-ndk.so` NDK interface library, the displaycolorfeature VINTF fragment, and the touch V2 VINTF manifest (`manifest_touch_aidl.xml`; the Xia touch release does not ship one).
- [`OplusAudioxPort`](https://github.com/Xia-s-Projekt/OplusAudioxPort) (`v1.0.0`) has not been downloaded or integrated yet; it remains a candidate for a later audio parity pass. No Xia face HAL exists in the Xia-s-Projekt repos.
