# RUI7 DSU Boot Fixes - Infinix X6851B (MT6855)

Port: Realme UI 7 (Android 16) system / system_ext / product on stock Infinix XOS 16.3.0.130SP09 vendor + odm via DSU Extended (root, multi-partition `out.zip`).

After initial DSU installation, booting the DSU hung at the Realme/Infinix boot logo. Capturing `/sys/fs/pstore/console-ramoops-0` from OrangeFox recovery revealed two separate blockers. Later boots reached `sys.boot_completed=1` but hit a SurfaceFlinger / `system_server` deadlock caused by a missing Oplus HAL. The four blockers and the subsequent Xia-s-Projekt Oplus HAL feature batch are documented below.

---

## Blocker 1 - SELinux denial breaks VINTF, `keystore2` never starts

### Symptoms (pstore)

```
servicemanager: getDeviceHalManifest: VINTF parse error: Cannot read /vendor/etc/vintf/manifest/manifest_rianixia_displaypanelfeature_aidl.xml: Permission denied
...
servicemanager: NULL VINTF MANIFEST!: device
init: interface_start for aidl/android.system.keystore2.IKeystoreService/default failed
vold: retrying every second
vdc: binder hung 50 s ...
```

`zygote`, `surfaceflinger`, `bootanim` and `system_server` never start because `keystore2` cannot start without a valid device VINTF manifest.

### Cause

The DSU boot uses the stock user-build vendor/init, which resets SELinux to enforcing even if `androidboot.selinux=permissive` is passed (`ALLOW_PERMISSIVE_SELINUX=0` in user builds). The RUI7 system expects access to files (e.g. its ODM/AIDL XML fragments) that the A16 vendor policy denies.

### Fix

Patch the kernel's `sel_write_enforce()` handler so the SELinux enforcing boolean is forced to `0` (permissive) and cannot be changed back. This is the same approach used in the earlier known-working permissive boot image.

Current A16 boot image (`boot_a` backup sha256 `7d0255cbd701aacd175e5eb4eadb2f9293fbf3d0c6c9f511e174dd413d3cee22`):

- Kernel: LZ4 legacy framing (`02 21 4c 18` magic, 8 MiB blocks), raw size 40,024,576 bytes, compressed size 18,885,902 bytes.
- Patched AArch64 instructions at raw-kernel offsets:

| Offset | Original | Patched | Meaning |
|---|---|---|---|
| `0x6d5b08` | `1a9f07f3` (`cset w19, ne`) | `2a1f03f3` (`mov w19, wzr`) | force enforcing bool = 0 (branch 1) |
| `0x6d5bbc` | `1a9f07f9` (`cset w25, ne`) | `2a1f03f9` (`mov w25, wzr`) | force enforcing bool = 0 (followed by `strb w25, [x24, #0x4d0]`) |

- Recompress the patched kernel with LZ4 legacy framing (8 MiB blocks, high compression), rebuild the boot v4 image with updated `kernel_size`, unchanged ramdisk (KernelSU), unchanged tail/AVB footer, 64 MiB output.
- Resulting image: `boot_a_permissive_current.img`, 67,108,864 bytes, sha256 `ae75c84d6beb41c07522656bf66e6e220a4a7a483fea1beb90691276f7b9107e`.
- Flash only `boot_a`; never flash `vbmeta` or wipe `/data`.

Reference script: [`tools/build_permissive_boot.py`](../tools/build_permissive_boot.py).

After this fix, the `Permission denied` on `manifest_rianixia_displaypanelfeature_aidl.xml` disappears and VINTF parsing gets further.

---

## Blocker 2 - Duplicate HIDL radio declarations in ODM VINTF fragments

### Symptoms (pstore)

```
servicemanager: getDeviceHalManifest: VINTF parse error: Cannot add manifest fragment /odm/etc/vintf/manifest/telephony_manifest_dsds.xml:
HAL "android.hardware.radio" has a conflict: Conflicting FqInstance: @1.2::ISap/slot1
(from /odm/etc/vintf/manifest_dsds.xml) vs. @1.2::ISap/slot1
(from /odm/etc/vintf/manifest/telephony_manifest_dsds.xml).
Check whether or not multiple modules providing the same HAL are installed.
```

The same error repeats every second; `servicemanager` falls back to `NULL VINTF MANIFEST!: device`, so `keystore2` still never starts and boot hangs.

### Cause

The ODM source tree at `/data/DNA/DNA_16/odm` contains two active VINTF fragments that both declare HIDL HAL `android.hardware.radio` with the same fqnames:

- `/odm/etc/vintf/manifest_dsds.xml` (MTK): HIDL radio `override="true"`, versions 1.2/1.6, `@1.2::ISap/slot1` and `@1.2::ISap/slot2` (from the `<interface>` list).
- `/odm/etc/vintf/manifest/telephony_manifest_dsds.xml` (QTI/oplus fragment copied from RUI): non-override HIDL radio block with `@1.5::IRadio/slot1,slot2` and `@1.2::ISap/slot1,slot2`.

A full scan of all active ODM + vendor fragments found exactly these two conflicts (`@1.2::ISap/slot1` and `@1.2::ISap/slot2`); no other duplicates exist.

### Fix

Edit `/data/DNA/DNA_16/odm/etc/vintf/manifest/telephony_manifest_dsds.xml` and remove the complete `<hal format="hidl">` block whose `<name>` is `android.hardware.radio`:

```xml
    <hal format="hidl">
        <name>android.hardware.radio</name>
        <transport>hwbinder</transport>
        <fqname>@1.5::IRadio/slot1</fqname>
        <fqname>@1.5::IRadio/slot2</fqname>
        <fqname>@1.2::ISap/slot1</fqname>
        <fqname>@1.2::ISap/slot2</fqname>
    </hal>
```

The HIDL radio declaration remains in `manifest_dsds.xml`; AIDL radio HALs are declared by the vendor manifest (`/vendor/etc/vintf/manifest.xml`). All other entries in `telephony_manifest_dsds.xml` (QTI/oplus HALs) are kept.

- Original file: 5,991 bytes, md5 `9e838e851a12ad1bf00fada46d56a6bb`
- Fixed file: 5,700 bytes, md5 `f0a1b3ca10026921228ac29f1015c67d` (copy in [`DNA_16/odm/etc/vintf/manifest/telephony_manifest_dsds.xml`](../DNA_16/odm/etc/vintf/manifest/telephony_manifest_dsds.xml) and legacy [`odm/etc/vintf/manifest/telephony_manifest_dsds.xml`](../odm/etc/vintf/manifest/telephony_manifest_dsds.xml))

A backup of the original on-device file is kept at `/data/DNA/DNA_16/config/telephony_manifest_dsds.xml.orig`.

---

## Blocker 3 - Missing `IDisplayColorFeature` HAL deadlocks SurfaceFlinger and crashes `system_server`

### Symptoms

After the VINTF fixes, the DSU reaches `sys.boot_completed=1` (Android 16 / SDK 36) but `system_server` repeatedly trips its watchdog and restarts. Stack trace / binder state shows:

- `system_server` main thread blocked ~18 s in `BpSurfaceComposer::createConnection` (binder code 3) to SurfaceFlinger PID 1271, during `SystemServer.startBootstrapServices` -> `OplusActivityTaskManagerService` -> `FlexibleWindowManagerService.init` -> `FlexibleAppInnerSplitScreenAnimationMgr.<init>` -> `new SurfaceSession()`.
- SurfaceFlinger main thread idle in `__epoll_pwait`, but binder threads `binder:1271_1` / `binder:1271_2` stuck in `OplusSurfaceFlinger::updateColorSpaceValue(int, std::vector<int>)`.
- `/sys/fs/pstore/console-ramoops-0` repeatedly shows SF attempting lazy start of `vendor.oplus.hardware.displaycolorfeature.IDisplayColorFeature/default`, and `init` replying `Could not find 'aidl/vendor.oplus.hardware.displaycolorfeature.IDisplayColorFeature/default' for ctl.interface_start`.
- `theia_screen_monitor` PID 5809 similarly polls the missing `vendor.oplus.hardware.cwb.ICwbService/default` every ~1 s.

SF disassembly (from `.gnu_debugdata` symbols) confirms `OplusSurfaceFlinger::updateColorSpaceValue` calls `AServiceManager_waitForService` for `IDisplayColorFeature` and waits/blocks when no service is registered. The SF binary also imports `vendor.oplus.hardware.displaycolorfeature-V1-ndk.so`, and the RUI tree already has the interface manifest (`DNA_RUI/odm/etc/vintf/manifest/vintf_manifest_displaycolorfeature_aidl.xml`) and NDK lib, but **no service binary or rc** in either `DNA_16` or `DNA_RUI`.

### Fix

Add the Xia-s-Projekt `oplus-displaycolorfeature-hal` AIDL V1 implementation (release `prod-20261128`):

- Upstream repo: <https://github.com/Xia-s-Projekt/oplus-displaycolorfeature-hal>
- Release asset: <https://github.com/Xia-s-Projekt/oplus-displaycolorfeature-hal/releases/download/prod-20261128/oplus-displaycolorfeature-odm.zip>
- Deployed binary: `/data/DNA/DNA_16/odm/bin/hw/vendor.oplus.hardware.displaycolorfeature-service` (87,656 bytes, `0:2000`, `0755`), sha256 `b05035c46137e67b36909c1b7f1ab97db9ed4f8ec39a9b49840bd710d489c279`
- Deployed rc: `/data/DNA/DNA_16/odm/etc/init/vendor.oplus.hardware.displaycolorfeature-service.rc` (copy in repo), sha256 `1d46462e89664c3565cedd9c0d47a847209c5966406b7b980f82bb99728af8b5`
- Deployed VINTF manifest: `/data/DNA/DNA_16/odm/etc/vintf/manifest/manifest_oplus_displaycolorfeature_aidl.xml` (copy in repo), sha256 `d32e0ed4baa5fac36f45b191c7ee73db4e0645cf55ad64588865271d96e0642f`
- NDK interface lib: `/data/DNA/DNA_16/vendor/lib64/vendor.oplus.hardware.displaycolorfeature-V1-ndk.so` (33,344 bytes, `0:0`, `0644`), copied from the existing `/data/DNA/DNA_RUI/vendor/lib64/vendor.oplus.hardware.displaycolorfeature-V1-ndk.so`, sha256 `d611d7777e148dcadb763b39dc43c84a6fdeef6f930e79f720017f42cd03f170`. Service `DT_NEEDED`: `vendor.oplus.hardware.displaycolorfeature-V1-ndk.so`, standard NDK libs.

SELinux / fs_config entries added:

| Path | Context | fs_config |
|---|---|---|
| `odm/bin/hw/vendor.oplus.hardware.displaycolorfeature-service` | `hal_graphics_composer_default_exec` | `0 2000 0755` |
| `odm/etc/init/vendor.oplus.hardware.displaycolorfeature-service.rc` | `vendor_configs_file` | `0 0 0644` |
| `odm/etc/vintf/manifest/manifest_oplus_displaycolorfeature_aidl.xml` | `vendor_configs_file` | `0 0 0644` |
| `vendor/lib64/vendor.oplus.hardware.displaycolorfeature-V1-ndk.so` | `vendor_file` | `0 0 0644` |

Why `hal_graphics_composer_default_exec` and not a new domain: the existing vendor policy defines `hal_displaycolorfeature_server = hal_graphics_composer_default`, service type `oplus_hal_displaycolor_service`, client `surfaceflinger`, and typetransition `init -> hal_graphics_composer_default`; there is no dedicated `hal_displaycolorfeature_default_exec` type in the stock policy. Labeling the binary with the existing composer exec type lets it run in a domain that already has `add`/`find` permission for `oplus_hal_displaycolor_service`. The rc and manifest use `vendor_configs_file` so init and servicemanager can read them.

### Performance HAL replacement (stock binary link failure) and stability HAL evaluation

After the displaycolorfeature fix, the DSU boot reaches a stable `system_server` / SurfaceFlinger / launcher, but the stock ODM performance HAL (`vendor-oplus-hardware-performance-V1-service`, 212,248 bytes, sha256 `88167c9b24c0db4a93be451575c2991fe8780f6df31521b410f509aed14ca047`) cannot run against the RUI7 system libraries:

```
F linker : CANNOT LINK EXECUTABLE "/odm/bin/hw/vendor-oplus-hardware-performance-V1-service": cannot locate symbol "CgroupGetControllerPath" referenced by "/odm/bin/hw/vendor-oplus-hardware-performance-V1-service"...
E PerformanceManager: Failed to get performance hal service
```

`init.svc.oplus.performance.hal.service-1-0` loops in `restarting` every ~5 s. The stock binary's `DT_NEEDED` includes `libprocessgroup.so`; the RUI7 `/system/lib64/libprocessgroup.so` no longer exports `CgroupGetControllerPath`, which the stock XOS 16 binary expects.

#### Fix: Xia-s-Projekt `oplus-performance-hal` (`prod-20261128`)

- Upstream repo: <https://github.com/Xia-s-Projekt/oplus-performance-hal>
- Release asset: <https://github.com/Xia-s-Projekt/oplus-performance-hal/releases/download/prod-20261128/oplus-performance-odm.zip>
- Deployed binary: `/data/DNA/DNA_16/odm/bin/hw/vendor-oplus-hardware-performance-V1-service` (428,120 bytes, `0:2000`, `0755`), sha256 `ba224cde9f2b805279ef7c7b3a53d96f7cc42255be845990ec54a89a420ff64d`
- `DT_NEEDED`: only `libdl.so`, `liblog.so`, `libc.so`, `libbinder_ndk.so` (no `libprocessgroup.so`).
- Keep the existing DNA_16 rc (`vendor-oplus-hardware-performance-V1-service.rc`, `/odm/bin/hw/...` path) and **keep the existing version-2 manifest** (`manifest_performance_aidl.xml` declares `<version>2</version>`). Do **not** overwrite them with the release's manifest (which declares version 1) or rc.
- The Rust service resolves its interface profile from the filesystem manifest: `perf_profile.rs` reads `/odm/etc/vintf/manifest/manifest_performance_aidl.xml` (version 2) and answers `getInterfaceVersion` = 2 with the V2 hash `acb8b4f9dbecfc3818e1b9e0e203b191d2ba7648`, matching the manifest. No V4 backend library is present in `DNA_16`, so appended V4 transactions stay disabled.
- Live verification during DSU boot (bind-mounted the Xia binary over `/odm/bin/hw/...` in permissive root shell): `init.svc.oplus.performance.hal.service-1-0=running`, process `vendor-oplus-hardware-performance-V1-service` alive, and `service list` shows `vendor.oplus.hardware.performance.IPerformance/default`.

The update must be copied into `/data/DNA/DNA_16/odm/bin/hw/` from the Xia release (or the temp extract) and `odm.img` repacked. The backup of the original stock binary is at `/data/local/tmp/fix_backup_20270101/hals/vendor-oplus-hardware-performance-V1-service`.

#### Stability HAL kept stock

Xia-s-Projekt [`oplus-stability-hal`](https://github.com/Xia-s-Projekt/oplus-stability-hal) (`prod-20261128`) was downloaded/inspected but not installed. The stock `oplus_project` binary (`vendor.oplus.hardware.stability.oplus_project-V1-service`, 51,648 bytes, sha256 `1ef38a44c904c948e2d5162a41cbc851a0be2302f63f6fb2947009046bc16078`) links `vendor.oplus.hardware.stability.oplus_project-V2-ndk_platform.so`, matches the DNA_16 version-2 manifest, and runs correctly (`init.svc.oplus.oplus_project-1=running`, `IOplusProject/default` registered).

---

## Blocker 4 - Oplus HAL labels and mispathed rc services

The stock ODM `file_contexts` labels several Oplus service binaries as generic `vendor_file`, and the stock performance / oplus_project rc files point at `/vendor/odm/bin/hw/...` (the ODM partition is mounted at `/odm`, not `/vendor/odm`). This prevents init from launching/identifying the services as their intended HAL domains.

### Changes applied (all mirrored in repo)

- `DNA_16/config/odm_file_contexts` and `DNA_16/config/odm_fs_config`:
  - `vendor-oplus-hardware-performance-V1-service` -> `hal_oplus_performance_default_exec`
  - `vendor.oplus.hardware.stability.oplus_project-V1-service` -> `hal_project_oplus_aidl_exec`
  - performance + stability rc files and VINTF manifests -> `vendor_configs_file`
  - added displaycolorfeature entries (Blocker 3)
- `DNA_16/odm/etc/init/vendor-oplus-hardware-performance-V1-service.rc`:
  - `/vendor/odm/bin/hw/vendor-oplus-hardware-performance-V1-service` -> `/odm/bin/hw/vendor-oplus-hardware-performance-V1-service`
- `DNA_16/odm/etc/init/vendor.oplus.hardware.stability.oplus_project-V1-service.rc`:
  - `/vendor/odm/bin/hw/vendor.oplus.hardware.stability.oplus_project-V1-service` -> `/odm/bin/hw/vendor.oplus.hardware.stability.oplus_project-V1-service`
- `DNA_16/config/vendor_file_contexts`:
  - Xia display-adaptor binary `vendor.xia.display.adaptor-V7@1.2-service` -> `mtk_hal_light_exec`
  - Xia display-adaptor rc `init.xia.display.adaptor.rc` -> `vendor_configs_file`
  - `manifest_rianixia_displaypanelfeature_aidl.xml` -> `vendor_configs_file`
  - added `vendor.oplus.hardware.displaycolorfeature-V1-ndk.so` -> `vendor_file`
- `DNA_16/vendor/etc/selinux/vendor_file_contexts` (runtime/combined contexts): matching entries for displaycolorfeature, Xia display-adaptor, and the existing Oplus performance/project/displaypanelfeature labels.

### Disable `theia_screen_monitor` CWB polling

`DNA_RUI/system_ext/etc/init/self_init_theia_screen_monitor.rc` starts a `oneshot` service on `sys.boot_completed=1` when `ro.debuggable=1` (`DNA_RUI/system_ext/etc/build.prop` has `ro.debuggable=1`) and `ro.vendor.oplus.display.cwb.display_id=0` (`DNA_16/odm/build.prop`). The stock XOS 16 vendor has no CWB HAL binary, so the monitor polls `vendor.oplus.hardware.cwb.ICwbService/default` every second forever. The `start theia_screen_monitor` action is commented out in the repo copy; the service definition remains.

### NFC crash loop (`com.android.nfc`) and `OplusNFC` module integration (reverted after DSU test)

Initial DSU boot crash loop (before the Oplus AIDL NFC HAL was added to `DNA_16`):

```
NfcChipManager.getChipVersion -> vendor.oplus.hardware.nfc.V1_0.IOplusNfc.getService -> NoSuchElementException
```

The RUI `NfcNci.apk` (v16.0.0.250924, 13,595,926 bytes, sha256 `0d83edc3a946898fd13cd1dc73b01daf6aee15f08b1c40fcedee656a439dbee9`) first looks up the AIDL service `vendor.oplus.hardware.nfc.IOplusNfc/default`; only if that is null does it call HIDL `vendor.oplus.hardware.nfc@1.0::IOplusNfc.getService()`. The try/catch around the HIDL call only catches `RemoteException`, not the `NoSuchElementException` thrown when the HIDL service is absent. It selects chipset-specific JNI library names in `getLibraryName()` (`sn100nfc_nci`, `thn31nfc_nci`, `st54nfc_nci`, `nq330nfc_nci`). Its `com/oplus/nfc/ndkhelper/*` classes (including `ST54HalHelper`) are already present in the original APK, and `libst54nfc_nci.so` is self-contained (exports `JNI_OnLoad` and the JNI helpers; `DT_NEEDED` only platform libs).

`DNA_16` ODM ships the Oplus AIDL service (`/odm/bin/hw/vendor.oplus.hardware.nfc_aidl-service`, rc service `oplusnfc_aidl_hal_service`, manifest `manifest_oplus_nfc_aidl.xml`: `vendor.oplus.hardware.nfc` / `IOplusNfc` / version 2 / `default`), which was confirmed running/registered on DSU; `NfcChipManager.getChipVersion` returned `5` from it.

#### Attempted change: `OplusNFC.zip` module files in `DNA_RUI` (reverted)

The four files from `OplusNFC.zip` (by `xiayap`; `module.prop`: `id=nfcoplus`, `author=xiayap`, `version=V1`, "Fixes NFC For NXP, ST, And TMS NFC Hardware using universal NfcNci libs from Transsion") were integrated into the `DNA_RUI` system tree and DSU-tested:

| Module file | Kitchen destination | Size | sha256 |
|---|---|---|---|
| `system/priv-app/NfcNci/NfcNci.apk` | `/data/DNA/DNA_RUI/system/system/priv-app/NfcNci/NfcNci.apk` | 13,698,284 | `efad6a5116d3d648490c3aec96e3d4c007dc8a7b8bfc3bd24dccc817096b8418` |
| `system/lib64/libnfc-nci.so` | `/data/DNA/DNA_RUI/system/system/lib64/libnfc-nci.so` | 2,002,432 | `c71341d1678b548ca0432df6ce50a1fc7257083dbce799a4d0033165d5e2d02e` |
| `system/lib64/libnfc_nci_jni.so` | `/data/DNA/DNA_RUI/system/system/lib64/libnfc_nci_jni.so` | 2,424,496 | `40eaeb6dda19b9c89e36d57c39c4487730428452c1bd2546da0190c1f96460b0` |
| `system/etc/permissions/NfcNci.xml` | `/data/DNA/DNA_RUI/system/system/etc/permissions/NfcNci.xml` | 2,507 | `ffa6135b68cff8957004e98f4b49cd86e529af2002d31a4acb72645d5435f4c3` |

- All four files are `0:0`, `0644`.
- The module APK keeps the same package/version (`com.android.nfc`, `16.0.0.250924`), but `NfcChipManager.getLibraryName()` always returns `nfc_nci_jni` instead of the chipset-specific names. Its JNI/NCI libraries only need standard platform libraries and talk to the standard AIDL HAL `android.hardware.nfc.INfc/default` (provided by the stock/DNA_16 ST HAL `android.hardware.nfc-service-st`; device NFC chip is ST, `persist.vendor.tr_nfc_chip_manufacturer=st`).
- `NfcNci.xml` adds three privapp permissions (`SECURE_ELEMENT_PRIVILEGED_OPERATION`, `WRITE_MEDIA_STORAGE`, `INTERACT_ACROSS_USERS`).
- Config updates mirrored in repo:
  - `DNA_RUI/config/system_fs_config`:
    - `system/system/lib64/libnfc-nci.so 0 0 0644`
    - `system/system/lib64/libnfc_nci_jni.so 0 0 0644`
  - `DNA_RUI/config/system_file_contexts`:
    - `/system/system/lib64/libnfc-nci\.so u:object_r:system_lib_file:s0`
    - `/system/system/lib64/libnfc_nci_jni\.so u:object_r:system_lib_file:s0`
  - The existing entries for `system/system/priv-app/NfcNci/NfcNci.apk` and `system/system/etc/permissions/NfcNci.xml` are reused unchanged.
- Originals backed up on device at `/data/local/tmp/fix_backup_20270101/nfc_rui/` (`NfcNci.apk.orig`, `NfcNci.xml.orig`, `system_fs_config.orig`, `system_file_contexts.orig`).
- Because this is baked into the DSU system image rather than installed as a global KernelSU module, it does not affect stock boot.

**DSU test result (failed, reverted):** every ~3.4 s the module APK started, `NfcChipManager` logged `getChipVersion: 5`, loaded its universal `libnfc_nci_jni.so`, entered `nfcManager_getProprietaryCaps: enter` and 1.001 s later failed with `nfcManager_getProprietaryCaps: Timed out waiting for a response to get caps`. The ST stack then logged `nfc_ncif_cmd_timeout` -> `nfaDeviceManagementCallback: NFA_DM_NFCC_TIMEOUT_EVT; abort` -> `nfaDeviceManagementCallback: crash NFC service` -> `NativeNfcManager.notifyCommandTimeout` -> `NfcService.storeNativeCrashLogs(NfcService.java:6985)` throwing:

```
java.lang.AbstractMethodError: abstract method "void com.android.nfc.DeviceHost.dump(java.io.PrintWriter, java.io.FileDescriptor)"
  on receiver java.lang.Class<com.android.nfc.dhimpl.StNativeNfcManager>
```

The module APK's refactored `StNativeNfcManager extends NativeNfcManager implements StDeviceHost` lacks the two-argument `dump(PrintWriter, FileDescriptor)`, while `DeviceHost` (from the newer module APK/framework) declares it. The RUI original APK's `StNativeNfcManager extends Object implements StDeviceHost` implements it. The module libraries are also Transsion/SN100-derived (timeout string above) and do not talk to the ST54 AIDL HAL the way the RUI chip library does.

#### Revert applied to `DNA_RUI` (kitchen + repo)

- Restored original RUI `system/system/priv-app/NfcNci/NfcNci.apk`: 13,595,926 bytes, `0:0`, `0644`, sha256 `0d83edc3a946898fd13cd1dc73b01daf6aee15f08b1c40fcedee656a439dbee9`.
- Restored original RUI `system/system/etc/permissions/NfcNci.xml`: 2,277 bytes, `0:0`, `0644`, sha256 `64f269c83841debf702b41330784447edea74ba2baa71100c3c78bc6576df497`.
- Deleted the two module-only libraries (they were never in the original RUI tree): `system/system/lib64/libnfc-nci.so` and `system/system/lib64/libnfc_nci_jni.so`.
- Restored `DNA_RUI/config/system_fs_config` (961,768 bytes, sha256 `a42eee308b347c54156eb8465a0cb07ddd7a9175df071183e0fd51fb4d78dc09`) and `DNA_RUI/config/system_file_contexts` (1,213,650 bytes, sha256 `05fe81c9fd5088e6c85b92de47d6c3e5902014f547fd816cead3969a349fa9d8`) to originals (removes the two inserted `libnfc` entries; all NfcNci entries unchanged). Repo copies were pulled back from the restored device files.
- Kept all RUI chip-specific libraries untouched: `libst54nfc_nci.so` (`fc19480c6040725f9e3c2b165c0c0f95751907467ce9c94f82da564c4e4d53cd`), `libsn100nfc_nci.so` (`6b870fee82f92501f55f6c66d6f056fe9aab261bf46b535cf031b6a76f2b423f`), `libnq330nfc_nci.so` (`145b40624bad4108050db2c783b2770fdb4dc1b6f25ef78312d523b33e2063d7`), `libthn31nfc_nci.so` (`070eadaa79a99d614017abe0d5afdf5e7a21d69497753e9822d79c043468b903`), `vendor.oplus.hardware.nfcExtns-V1-ndk.so` (`32d93ac4fb71a3979f2394d0d26da0506e9112af0d4c700599b8ec60c317b49b`), and all `DNA_16` Xia NFC AIDL/Extns HAL files.
- **Not yet re-tested in DSU**; requires rebuilding `system.img` from `/data/DNA/DNA_RUI/system` with the restored config/contexts. On the next DSU boot verify `com.android.nfc` stays alive, loads `libst54nfc_nci.so`, and has no `AbstractMethodError` / `nfc_ncif_cmd_timeout` lines.

## Xia-s-Projekt Oplus HAL feature batch (sensorfeature, gameopt, urcc, rpmh, touch, orms, charger, NFC)

Beyond the boot blockers above, the stock XOS 16 ODM ships older Oplus HALs (or none at all) and the RUI7 system/framework expects the newer Oplus feature interfaces. This batch adds/replaces the remaining useful Oplus HALs in `DNA_16` using Xia-s-Projekt prebuilt ODM releases. It is **not yet DSU-tested as a batch**; it requires repacking `odm.img`.

### Release assets used

All release zips were downloaded and SHA-256 verified before extraction:

| HAL | Release asset | Asset SHA-256 | Deployed change |
|---|---|---|---|
| sensorfeature | [`oplus-sensorfeature-odm.zip`](https://github.com/Xia-s-Projekt/oplus-sensorfeature-hal/releases/download/prod-20261128/oplus-sensorfeature-odm.zip) (`prod-20261128`) | `e36d9e7ac6ade8938d7d149b4c772e801dc85ae19034dae47c44318f65965d8f` | new binary, rc, manifest |
| gameopt | [`oplus-gameopt-odm.zip`](https://github.com/Xia-s-Projekt/oplus-gameopt-hal/releases/download/prod-20261128/oplus-gameopt-odm.zip) (`prod-20261128`) | `8ac1309484de63c18288b20c88d10190c999737e3f717fca6a2553f2d4bd8349` | new binary, rc, manifest (V2) |
| urcc | [`oplus-urcc-odm.zip`](https://github.com/Xia-s-Projekt/oplus-urcc-hal/releases/download/prod-20261128/oplus-urcc-odm.zip) (`prod-20261128`) | `720f715d49f8965a40d3f2b3bcbb5ff60f24547917767cf1b3e0f262183c0b23` | new binary, rc, manifest |
| rpmh | [`oplus-rpmh-odm.zip`](https://github.com/Xia-s-Projekt/oplus-rpmh-hal/releases/download/v1.0.0/oplus-rpmh-odm.zip) (`v1.0.0`) | `9f937baa77078c8f25d1a173e72c776fd31ffc1f49f868f5fb0cc829449bdc6b` | new binary, rc, manifest |
| touch | [`oplus-touch-odm.zip`](https://github.com/Xia-s-Projekt/oplus-touch-hal/releases/download/prod-20261128/oplus-touch-odm.zip) (`prod-20261128`) | `88def08d476e19a9ee93c1440e438e2b236cc895329ebf77257a6cb38feb9d95` | new V2 binary, rc; manifest taken from RUI ODM |
| orms | [`oplus-orms-odm.zip`](https://github.com/Xia-s-Projekt/oplus-orms-hal/releases/download/prod-20261128/oplus-orms-odm.zip) (`prod-20261128`) | `02734948bea1ce2a4647fdd785b6720a0f42298fec3e8a75afb4a08258d9cdc3` | replaces stock binary; stock rc actions + stock manifest kept |
| charger (Rust V6) | [`oplus-charger-rust-odm.zip`](https://github.com/Xia-s-Projekt/oplus-charger-hal/releases/download/prod-20261128/oplus-charger-rust-odm.zip) (`prod-20261128`) | `e54ffe80d8930e061752cedfb74b3e39ed77805f93e0b2da6bb3ddc89f0d9e68` | replaces charger service with Rust V6 binary, merged rc, V6 manifest |
| NFC AIDL + Extns | [`oplus-nfc-odm.zip`](https://github.com/Xia-s-Projekt/oplus-nfc-hal/releases/download/prod-20261128/oplus-nfc-odm.zip) (`prod-20261128`) | `7236c1b50207fe90131dbc5395a3625e562c6bea31a34f992220a03f8bc5510c` | replaces both stock binaries; stock rc + stock manifests kept |
| charger (C++ V3) | `oplus-charger-cpp-odm.zip` (`prod-20261128`) | `6d4c77e0bd25c4779b2d397e0a3314a30b7c729a0848cecf50800bef170d8a9b` | downloaded/verified but **not used**; Rust V6 chosen instead |

Upstream repos: [`oplus-sensorfeature-hal`](https://github.com/Xia-s-Projekt/oplus-sensorfeature-hal), [`oplus-gameopt-hal`](https://github.com/Xia-s-Projekt/oplus-gameopt-hal), [`oplus-urcc-hal`](https://github.com/Xia-s-Projekt/oplus-urcc-hal), [`oplus-rpmh-hal`](https://github.com/Xia-s-Projekt/oplus-rpmh-hal), [`oplus-touch-hal`](https://github.com/Xia-s-Projekt/oplus-touch-hal), [`oplus-orms-hal`](https://github.com/Xia-s-Projekt/oplus-orms-hal), [`oplus-charger-hal`](https://github.com/Xia-s-Projekt/oplus-charger-hal), [`oplus-nfc-hal`](https://github.com/Xia-s-Projekt/oplus-nfc-hal).

### Deployed binaries (`/data/DNA/DNA_16/odm/bin/hw/`, `0:2000`, `0755`)

| HAL | Binary | Size | SHA-256 |
|---|---|---|---|
| sensorfeature | `vendor-oplus-hardware-oplusSensor-V1-service` | 842,152 | `d34ffa497faf531703b3e9b067042ca0d53b580be36660dcac4ca720c0aac6c8` |
| gameopt | `vendor.oplus.hardware.gameopt-service` | 406,592 | `c375621db2187c4d7a8c0e117bf99792896cebd933ab1d6b9882d860ce2bb63c` |
| urcc | `vendor.oplus.hardware.urcc-service` | 442,376 | `b607611589692e6455f35e62c120048114c8315a8a5c7da8a65c4acd94996b3f` |
| rpmh | `vendor.oplus.hardware.rpmh-V1-service` | 364,256 | `3cbd65dc6f2dea8a34d2244103f793d5f5dd57f289eab009f6354000a9a97a64` |
| touch V2 | `vendor.oplus.hardware.touch-V2-service` | 1,776,240 | `dd8508b82e86a1527f5426204a2ce344e4acebff5dcc8b0178b2080838a871d3` |
| charger V6 (Rust) | `vendor.oplus.hardware.charger-V6-service` | 417,952 | `411c016812a817aeb0a58c73c671f426670908c43d2d95a7f90d4577a4cbe904` |
| orms (newer) | `vendor.oplus.hardware.ormsHalService-aidl-service` | 430,504 | `63c32285c80949af15309dea51796551d5e7792d9781795593d0994c48fc44a4` |
| NFC AIDL (newer) | `vendor.oplus.hardware.nfc_aidl-service` | 360,368 | `2a4417d0d2a43c45dd70b938dcadfb4335b2b1dc2fd43f4a541b24b1a62c1ec7` |
| NFC Extns (newer) | `vendor.oplus.hardware.nfcExtns-service` | 336,096 | `5f3240598b917b294d2f315ae3defdcd3c7d4456d4d9e4ee78e2c13972ca3149` |

The stock charger V1 binary `vendor.oplus.hardware.charger-V1-service` is left in place as a fallback, but is no longer referenced by an rc file (`vendor.oplus.hardware.charger-V1-service.rc` was removed from `DNA_16`).

### rc / VINTF integration

- **sensorfeature** (`vendor-oplus-hardware-oplusSensor-V1-service.rc`, `manifest_oplusSensor_aidl.xml`): service `vendor.oplusSensor-aidl-1`, AIDL `vendor.oplus.hardware.oplusSensor.ISensorFeature/default` (manifest version 1).
- **gameopt** (`vendor.oplus.hardware.gameopt-service.rc`, `manifest_oplus_gameopt.xml`): service `gameopt_hal_service-1-0`, AIDL `vendor.oplus.hardware.gameopt.IGameOptHalService/default`, manifest declares version 2.
- **urcc** (`vendor.oplus.hardware.urcc-service.rc`, `manifest_oplus_urcc_aidl.xml`): service `vendor.urcc-hal-aidl`, AIDL `vendor.oplus.hardware.urcc.IUrcc/default`; rc also pre-creates `/data/vendor/urcc` and `/data/vendor/uah`.
- **rpmh** (`vendor.oplus.hardware.rpmh-V1-service.rc`, `manifest_rpmh_aidl.xml`): service `oplus.rpmh.hal.service-1-0`, AIDL `vendor.oplus.hardware.rpmh.IRpmh/default`; release manifest is unversioned (AIDL version 1 default).
- **touch** (`vendor.oplus.hardware.touch-V2-service.rc`, `manifest_touch_aidl.xml`): service `vendor.touch-aidl-1`, AIDL `vendor.oplus.hardware.touch.IOplusTouch/default`. The Xia touch release does not ship a VINTF manifest, so `manifest_touch_aidl.xml` (version 2) was copied from the RUI ODM tree (`DNA_RUI/odm/etc/vintf/manifest/manifest_touch_aidl.xml`, now in repo).
- **orms** (`ormsHalService-default.rc`): kept the large stock rc file (~8.9 KB of `post-fs-data`/`on boot` sysfs `chown`/`chmod` actions) and merged the Xia service line (`/odm/bin/hw/vendor.oplus.hardware.ormsHalService-aidl-service`), `interface aidl vendor.oplus.hardware.ormsHalService.IOrmsAidlHalService/default`, class/user/group into it. Kept the stock `ormsHalService-default.xml` manifest (Xia's manifest differs only in XML declaration/whitespace).
- **charger** (`vendor.oplus.hardware.charger-V6-service.rc`, `manifest_oplus_charger_aidl.xml`): used the Xia Rust V6 binary over the C++ V3 build. Merged the Xia service definition (`oplus_charger_hal_service /odm/bin/hw/vendor.oplus.hardware.charger-V6-service` + `interface aidl vendor.oplus.hardware.charger.ICharger/default`) into the stock `charger-V1-service.rc` content so the stock `wlschgd`, `ufcsd`, `on boot`, `on charger`, and `sys.boot_completed=1` actions are preserved. Installed Xia's V6 manifest (version 6) and removed the old V1 rc entry/tree file.
- **NFC** (`vendor.oplus.hardware.nfc_aidl-service.rc`, `vendor.oplus.hardware.nfcExtns-service.rc`): replaced both stock binaries with the newer Xia Rust builds. Kept the stock rc files because they already use the correct `/odm/bin/hw/...` paths (`oplusnfc_aidl_hal_service`, `nfcExtnsService`). The Xia zip rc files point at `/vendor/bin/hw/...` (wrong for the ODM partition) and were intentionally not installed. Stock manifests are identical to Xia's and were kept unchanged.

All rc and VINTF manifest files are `0:0`, `0644`. Copies are in the repo under `DNA_16/odm/etc/init/` and `DNA_16/odm/etc/vintf/manifest/`.

### Config updates and SELinux labels

- `DNA_16/config/odm_fs_config` (4328 lines, 303,802 bytes, sha256 `f2b40f0dae611f0024a4e3374df8cfa7bc15f4660530e37781bccd0383503c5c`): added the new binaries/rcs/manifests and replaced the charger V1 rc entry with the V6 rc entry.
- `DNA_16/config/odm_file_contexts` (4329 lines, 396,367 bytes, sha256 `1be4fc6f09d717c34fdc7fada7b01c7afef3c2b2c82ae39b33c25a235e449110`): added the new paths and relabeled the ODM HAL binaries from `vendor_file` to their dedicated exec types, and rc/manifest files to `vendor_configs_file`:

| Context | Files |
|---|---|
| `hal_oplus_sensor_aidl_default_exec` | `vendor-oplus-hardware-oplusSensor-V1-service` |
| `hal_gameopt_oplus_aidl_exec` | `vendor.oplus.hardware.gameopt-service` |
| `hal_urcc_default_exec` | `vendor.oplus.hardware.urcc-service` |
| `hal_oplus_rpmh_aidl_default_exec` | `vendor.oplus.hardware.rpmh-V1-service` |
| `hal_oplus_touch_aidl_default_exec` | `vendor.oplus.hardware.touch-V2-service` |
| `hal_charger_oplus_exec` | `vendor.oplus.hardware.charger-V6-service` |
| `oplus_orms_aidl_service_exec` | `vendor.oplus.hardware.ormsHalService-aidl-service` |
| `hal_oplus_nfc_default_exec` | `vendor.oplus.hardware.nfc_aidl-service` |
| `hal_nfcextns_default_exec` | `vendor.oplus.hardware.nfcExtns-service` |
| `vendor_configs_file` | new/changed rc files and `manifest_oplusSensor_aidl.xml`, `manifest_oplus_gameopt.xml`, `manifest_oplus_urcc_aidl.xml`, `manifest_rpmh_aidl.xml`, `manifest_touch_aidl.xml`, `manifest_oplus_charger_aidl.xml` (Xia V6 manifest replaces stock V1); also relabeled previously stock `ormsHalService-default.rc/xml`, `manifest_oplus_nfc_aidl.xml`, `manifest_oplus_nfcExtns.xml` |

The RUI7 combined policy captured from an earlier DSU boot (`policy.bin`) contains these dedicated exec types (`hal_oplus_sensor_aidl_default_exec`, `hal_gameopt_oplus_aidl_exec`, `hal_urcc_default_exec`, `hal_oplus_rpmh_aidl_default_exec`, `hal_oplus_touch_aidl_default_exec`, `hal_charger_oplus_exec`, `oplus_orms_aidl_service_exec`, `hal_oplus_nfc_default_exec`, `hal_nfcextns_default_exec`). The stock XOS 16 vendor policy alone does not define all of them, but DSU is permissive, so these labels do not block service startup on the DSU build. They are only applied to files inside the rebuilt DSU `odm.img`; the stock `/odm` partition is untouched.

Backups of the pre-batch `DNA_16` files were taken at `/data/local/tmp/fix_backup_20270101/hal_pass2/` (`init_orig/`, `manifest_orig/`, `bin_hw_orig/`, `odm_fs_config.orig`, `odm_file_contexts.orig`). The repo files and the device tree at `/data/DNA/DNA_16` were verified byte-identical.

### Caveats to test on the next DSU boot

- **Charger V6 vs RUI expecting V11**: RUI's own ODM declares the Oplus charger AIDL interface at version 11; Xia provides V6. The service should start and basic charging should work, but RUI framework/app features that call V11-only transactions may fail or degrade. Test charging, battery UI, wireless charging notifications, and `oplus_charger_hal_service`.
- **gameopt V2 vs RUI expecting V1**: Xia's manifest declares `IGameOptHalService` version 2 while RUI's ODM manifest expected version 1. AIDL clients compiled against V1 should interoperate with a V2 service, but test game mode/performance features.
- **touch V2 + RUI manifest**: device touch drivers are `focaltech_ft3683g` + `adaptive_ts`; test touch, gestures, screen-off gestures, and face unlock. The stock XOS 16 vendor/ODM gesture stack and RUI face unlock may still have limitations unrelated to the HAL.
- **sensorfeature config path**: stock `DNA_16` has `/odm/etc/vconfig/sensor/sensor_config.json` but no `/odm/etc/sensor/`, while RUI has `/odm/etc/sensor/sensor_config.json`. The service may start but RUI sensor feature configuration may need a follow-up path/file.
- **NFC**: Xia AIDL/Extns HALs verified running/registered on DSU; system side reverted to the original RUI `NfcNci.apk` + `libst54nfc_nci.so` (see the NFC section). Re-test together after rebuilding `system.img`; verify `oplusnfc_aidl_hal_service` and `nfcExtnsService` start and that `com.android.nfc` stays alive without native crashes.
- **OplusAudioxPort** has not been downloaded or integrated; it remains an optional later audio parity step.
- Recovery/OTA safety unchanged: do not flash `vbmeta`, do not wipe `/data`; rebuild `odm.img` only for this batch (plus `system.img`/`system_ext.img` for the NFC and theia fixes).

---

## DSU runtime lag / periodic "shutter" investigation

After the feature HAL batch booted, the DSU UI showed app-animation lag and a periodic ~3 s "shutter"/stutter. Screen-on probes on DSU found:

- Load average ~18-19; `kworker/u32:0+SCP_RESET_WQ` spiked to ~148% CPU; memory 11,289M/11,535M used (~246M free); thermal ~36-43 C; CPU frequencies little 500 MHz / big ~2.0 GHz; 120 Hz display mode active; animator scale unset, window/transition 1.0.
- Logcat spikes of ~600-720 lines every ~3 s aligned with two repeating sources:

### 1. NFC crash/restart loop every ~3.4 s (fixed system-side by the NFC revert above)

Each cycle spawned a new `com.android.nfc` PID (`9989`, `10047`, `10113`, ...), burst hundreds of lines from the ST HAL PID (`android.hardware.nfc-service-st`, 1,430 lines in 10 s), and aborted with `nfc_ncif_cmd_timeout` -> `NFA_DM_NFCC_TIMEOUT_EVT` -> `AbstractMethodError` on `DeviceHost.dump`. The module-side fix and revert are documented in the NFC section; the collision with the ST HAL's `getProprietaryCaps` timeout was the system-side cause.

### 2. SCP VoW crash loop every ~1.67 s (root cause of stutter + audio lag - fixed)

DSU logcat showed, every ~1.67-1.68 s:

```
UltrasoundRecovery: readUsndScpCallbakThread, ultra scp ready
UltrasoundRecovery: ultra scp stop
AudioALSAUltrasoundOutOfCallController startInternal()
AudioALSAHardwareResourceManager +startOutputDevice new_devices=0x2
AudioSmartPaController +dspOnBoardSpeakerOn
rt_extamp rt_extamp_speakerOn
```

The audio HAL PID (1190, thread 2111) toggled the speaker amplifier and mic on and off for ~45 ms per pulse. The framework-side `Elliptic Proximity` register/unregister from RUI SystemUI (`com.oplus.systemui.preventmode.ProximitySensorEventListener` / `ThresholdSensorImpl$1`) turned out to be a **symptom**, not the trigger. Stock XOS 16 comparison: an 8 s screen-on logcat capture on stock had **0** `UltrasoundRecovery` lines and no NFC restart lines, even though stock and DSU share the same ODM props (`ro.tr_audio.ultrasound.support=1`, `ro.vendor.audio.usndantitouch=true`, `ro.vendor.tran.midtest.ultrasound_proximity=1`, `ro.odm.tr_audio.midtest_ultrasound.support=1`, `vendor.sensors.dynamic_sensor_op_timeout_ms=1600`).

**Actual root cause (SCP last log):** `cat /sys/devices/virtual/misc/scp/scp_A_get_last_log` showed the SCP dying inside the VoW Google model load:

```
vow GOOGLE model load, align 16, ver 1bd1bfab
exception: CAUSE_FAULT_LOAD
exception pc: 0x0006b414
fault load address: 0x4c53aad0
mcause: 0x00000005
```

RUI7's `com.google.android.googlequicksearchbox` attaches to SoundTrigger at boot and loads its "Hey Google" phrase sound model through the stock MTK SoundTrigger HAL (`vendor/lib64/hw/sound_trigger.primary.default.so` -> `/dev/vow`). The model is incompatible with the stock XOS 16 SCP firmware, so the SCP faults on every load. The kernel `vow_scp_recover_event()` re-sends the stored model after each recovery, and the MTK watchdog reset worker retries up to `scp_reset_counts = 100000` (observed ~98,745 and decreasing once per ~1.65-1.67 s). Each reset fires the SCP notifier chain (`UltrasoundRecovery`, `AudioALSAVoiceWakeUpController`, audio path re-init), burns CPU in `kworker/u32:*+SCP_RESET_WQ` (~30-50%, spikes to ~148%), and tears down/rebuilds audio paths every cycle -> UI frame drops and audio lag. Live proof: disabling `com.google.android.googlequicksearchbox` stopped the model load; `scp_A_status` became `SCP A is ready`, `scp_reset_counts` froze at `98745`, and the `UltrasoundRecovery` / `VOW_SCP` spam stopped.

**Fix applied (vendor side, `DNA_16`):** delete `vendor/lib64/hw/sound_trigger.primary.default.so` from the `DNA_16` vendor tree and remove its entries from `DNA_16/config/vendor_fs_config` and `DNA_16/config/vendor_file_contexts`. Keep `vendor/lib64/hw/android.hardware.soundtrigger3-impl.so`, `android.hardware.soundtrigger3-V3-ndk.so` and the `android.hardware.soundtrigger3` VINTF manifest entry. With the primary HAL absent, the audio HAL still starts and registers `android.hardware.soundtrigger3.ISoundTriggerHw/default`, but Google app's `loadPhraseModel` fails with `UnsupportedOperationException` (code 5) / `SoundTriggerHelper: prepareForRecognition: loadSoundModel failed with status ...`, so no model ever reaches `/dev/vow`. Live DSU test with the primary lib bind-mounted over with a dummy file, audio HAL restarted and Google app re-enabled: `init.svc.vendor.audio-hal-aidl` stayed `running` with a stable PID (`11167`), `service list` still showed `android.hardware.soundtrigger3.ISoundTriggerHw/default`, `SCP A is ready`, `scp_reset_counts` stayed frozen at `98745`, and there was no `UltrasoundRecovery` / `VOW_SCP` spam or `scp_sys_reset_ws` dmesg output. Google app remains enabled and usable (search/Assistant work); only "Hey Google" hotword / Voice Match is unavailable. This is version-proof and survives Play Store updates of the Google app.

**Do not remove `android.hardware.soundtrigger3-impl.so`:** the audio HAL binary links/dlopens it at startup; with both primary and impl libs masked, `init.svc.vendor.audio-hal-aidl` stayed `restarting` (crash loop) and `audioserver` did not run. Do not use `MTK_VOW_SUPPORT=no` in `AudioParamOptions_{vext,mgvi}.xml` either: tested live (bind-mounted `MTK_VOW_SUPPORT=no` in both `/vendor/etc/audio_param` and `/odm/etc/vconfig/audio/audio_param`) and the SCP still crash-looped as soon as Google app loaded the model.

- Removed file: `vendor/lib64/hw/sound_trigger.primary.default.so` (101,816 B, sha256 `18ba309e5c6976576895265847bcaba8dcf53b3c6242eb37e259e2ebf0498851`).
- Updated configs (device + repo match): `DNA_16/config/vendor_fs_config` (223,767 B, sha256 `22cbc47668132cf6c6b8e431bdeb98d4634b41e391e19c6436c88afd10f3d05d`), `DNA_16/config/vendor_file_contexts` (314,304 B, sha256 `2140f3d0dc497409919fba8bee62e5ba164b09a0651a7b80839366f4a386937e`). Rebuild `vendor.img` after the deletion (other images only if they changed too).
- Credits: **@KanaWesleyYamada** and **https://t.me/UniversityKanagawaPort** (Telegram).

---

## Round 2 fixes (props, vibrator, nandswap, LowCallVol, OReality, stock NFC stack, GT soft-reboot patch)

All changes below are staged in the device kitchen (`/data/DNA/DNA_RUI`, `/data/DNA/DNA_16`), mirrored into this repo (except the >100 MB `ORealityAudio.apk`), and reflected in the corresponding `*_fs_config` / `*_file_contexts` tables. Credits: **@KanaWesleyYamada** and **https://t.me/UniversityKanagawaPort** (Telegram); LowCallVol by **xia**; OReality patch original credit **@Reiryuki**, bringup by **Kanagawa Yamada**; GT fix by **@TheGrayInMyFeathers** (Telegram), original credits **Saan / Xendr40**.

### Device identity / CPU / battery

- `DNA_RUI/system/my_manifest/build.prop` (sha256 `c660a04a7bc07ba9e043e3d7b61a6435b6f0a0c58d1e62d3fd5ead7058987134`, 4,945 B): `ro.product.model=TECNO LH8n` (was `RMX5061`), added `ro.vendor.oplus.market.name=Infinix NOTE 40 Pro+ 5G`.
- `DNA_RUI/system/my_product/build.prop` (sha256 `2d8151971b25dedead2251097eb54449ae0b829220ea57a6948043a64d0acbfc`, 9,543 B): `ro.product.oplus.cpuinfo=MT6855` at both occurrences (was `MT6989T_CAYMAN`), added `ro.mediatek.platform=MT6855`.
- `DNA_RUI/system/my_stock/etc/extension/config_processor_com.android.settings.xml` (sha256 `7f233d799df73327c44999ac210ba207066043fdc910b5c9ccca882200810271`, 8,476 B): added `<processor model_name="MT6855" name_cn="MediaTek Dimensity 7020" name_en="MediaTek Dimensity 7020"/>` before the final `</settings_device_processor_config>` (XML validated; the first attempted insertion inside the header comment example was removed).
- `DNA_16/odm/etc/power_profile/power_profile.xml` (sha256 `c44254e5c24c173080ab1c5148c47ac3878afa43b40f8851b4ce6430e38e26ff`): `<item name="battery.capacity">` changed from `5000` to `4600`.

### Vibrator feature fix

- `DNA_RUI/system/my_product/etc/permissions/oplus.feature.android.xml` (sha256 `8d546f01674b45c8cfdceca5f5f591682cbe8c39055dd946391a471cb9b63e3b`, 2,361 B, mode fixed `0666` -> `0644`): removed `<oplus-feature name="oplus.software.vibrator_lmvibrator"/>`. RUI then uses stock `vendor.vibrator-default` (`android.hardware.vibrator-service.mediatek`) instead of the absent `vendor.oplus.hardware.lmvibrator` HAL. Original file backed up on device at `/data/local/tmp/fix_backup_20270101/round2/oplus.feature.android.xml` (sha256 `28273957...`).

### nandswap / swap patch (`swap.zip`)

- Deleted `DNA_RUI/product/etc/init/init.oplus.nandswap.rc`; removed its entries from `DNA_RUI/config/product_fs_config` and `product_file_contexts`.
- Replaced `DNA_RUI/product/bin/init.oplus.nandswap.sh` with `swap.zip`'s script (10,207 B, sha256 `f4695d6fdfec3d0d842ffe5af955f6b82f7b8b1616625f244f37d8493c982be3`; original 37,539 B), `0:2000`, `0755`.
- Added `DNA_16/vendor/etc/init/oplus_swap.rc` (1,155 B, sha256 `86761dc23189f3a95fb6c5b27cc226f8bf19f7f7022671d849f6396f925c2739`, `0:0`, `0644`), with entries in `DNA_16/config/vendor_fs_config` and `vendor_file_contexts` (`vendor_configs_file`).
- Added `sys.oplus.nandswap.enabled=1` to `DNA_16/vendor/build.prop` (sha256 `e93680117c35cfcd7bd133818aeb57e4cb8e4f033ddfdf3d8c7c542568bc43da`).

### Low call volume fix (`LowCallVol.zip`, credit xia)

- Replaced `DNA_16/vendor/etc/audio_param/SpeechVol_AudioParam.xml` (3,396 B -> 7,628 B, sha256 `4b2bec5b0f388a9bf97f927c5950800c25565f652cf49c48176b57a40354908a`) with the module file (`module.prop`: `id=fixlowcalvolum`, `name=Fix low call volume`, `author=xia`, `version=rin`). Added config entries to `DNA_16/config/vendor_fs_config` and `vendor_file_contexts`.

### OReality / AudioX audio patch (`OReality Patch.zip`)

Mapping: zip `system/` -> `DNA_RUI/system/system/`; zip `vendor/odm/` -> `DNA_16/odm/`.

- Added system files (all `0:0`, `0644`): `system/system/etc/permissions/{oplus.xml, oplus.software.audio.audioeffect_support.xml, oplus.software.audio.audiox_support.xml, oplus.software.audio.dolby_support.xml, oplus.software.audio.dualspk_support.xml, privapp-com.oplus.audiox.xml, privapp-com.oplus.oreality.audio.xml}`; `system/system/etc/sysconfig/{config-com.oplus.audiox.xml, config-com.oplus.oreality.audio.xml, config-com.oplus.xml}`; `system/system/etc/default-permissions/{default-com.oplus.audiox.xml, default-com.oplus.oreality.audio.xml}`; `system/system/framework/oplus-framework-res.apk` (14,137,329 B, sha256 `394c467d246f41b1812102c089a01d69021432a4ce05268502051468d0fafb6b`); `system/system/priv-app/AudioX/AudioX.apk` (2,864,842 B, sha256 `dcd3b8b04ada8b8c50b9f14337134a241134af80757a944527cb8bd52cb3abf6`); `system/system/priv-app/ORealityAudio/ORealityAudio.apk` (186,871,901 B, sha256 `ca392bdf5c6abf4d99c0bed108b55f8e4f88e0e3e00ea218430bb2f2dc16cc2d`; **not committed** due to GitHub 100 MB limit - copy from the zip/kitchen).
- Added ODM files: `odm/etc/audio/audiox_param/*.bin` (36 files, overwrote the existing 36 bins) + `dump_pcm_data_config.txt`; `odm/lib/liboppo_audiox.so` (2,774,992 B, sha256 `0ebdf10db89bfc7b...`), `odm/lib/soundfx/liboppo_audiox_sw_effects.so` (319,860 B, `914991d1...`), `odm/lib64/liboppo_audiox.so` (2,623,120 B, `771fa4fb...`), `odm/lib64/soundfx/liboppo_audiox_sw_effects.so` (224,160 B, `f6bc5a08...`).
- Merged `DNA_16/vendor/etc/audio_effects.xml` (sha256 `0846e4fc54e5a7c6f99e1bc39262bcb0f7bc20a9f8d2d57e5e9726be6fcf3e25`): added `<library name="oppo_audiox_sw_effects" path="liboppo_audiox_sw_effects.so"/>`, `<effect name="oppo_audiox_sw_effects" library="oppo_audiox_sw_effects" uuid="41f6c0f4-5d8f-11ec-bf63-0242ac130002"/>`, and a `<postprocess>` block applying the effect to `patch` and `rerouting` streams (all existing stock libraries/effects/preprocess kept). XML validated.
- Updated `DNA_RUI/config/system_{fs_config,file_contexts}` and `DNA_16/config/odm_{fs_config,file_contexts}` for all added files/directories.
- **Not staged:** the zip's `system/system/lib{,64}/{liboplusgraphic.so, libSchedAssistExtImpl.so, libSchedAssistJni.so}`. These ABI-incompatible libs caused the Round 2 blank-screen regression documented below; the original RUI libs in `DNA_RUI/system_ext/lib64/` are kept.
- Credits: original **@Reiryuki**; bringup to ROM by **Kanagawa Yamada** (`README.txt` in the zip).

### Blank-screen regression after Round 2 - incompatible OReality SchedAssist libraries (fixed)

After the Round 2 + GT rebuild, DSU booted (`ro.gsid.image_running=1`) but the screen stayed blank: `init.svc.zygote` / `init.svc.surfaceflinger` were `restarting`, no `system_server`/SystemUI, `sys.boot_completed` empty. `logcat -b crash` showed two crash loops inside the OReality libs added by the patch:

- `surfaceflinger`: `SIGSEGV` (`SEGV_ACCERR`, "trying to execute non-executable memory") at `#00 pc 0x9128 /system/lib64/libSchedAssistExtImpl.so` (BuildId `35014b61597b818c43c4248f2a5b7a44`), via `libgui.so` `Surface::connect` -> `Surface::hook_perform` -> `RenderSurface::initialize`.
- `audioserver`: `SIGBUS` (`BUS_ADRALN`) at `#00 pc 0x2b09 /system/lib64/libSchedAssistExtImpl.so`, via `libaudioflingerextimpl.so` `AudioBoost::setAudioSchedBoostEnable(bool)` <- `AudioBoost::init()`.
- Also `zygote64`/`main` `SIGABRT` during the restart cycle.

Cause: OReality placed 32/64-bit `libSchedAssistExtImpl.so` (41,800 B / 29,072 B), `libSchedAssistJni.so` (16,536 B / 9,268 B) and `liboplusgraphic.so` (24,008 B / 13,468 B) under `DNA_RUI/system/system/lib{,64}/`. Those paths are earlier in the linker search order than the base RUI libs in `/system_ext/lib64/` and shadowed them. The OReality builds are ABI-incompatible with RUI7's Android 16 `libgui` / `libaudioflingerextimpl`: virtual dispatch landed on non-executable `.data.rel.ro`/`.rodata` (`_ZTISt11logic_error` at `0x9128`, `_ZTSSt9exception` at `0x2b09`), not code.

Fix applied on device (`/data/DNA/DNA_RUI`) and mirrored in the repo:

- Deleted the 6 OReality libs from `DNA_RUI/system/system/lib/` and `DNA_RUI/system/system/lib64/` and removed their 6 entries from `DNA_RUI/config/system_fs_config` (`system/system/lib{,64}/lib{SchedAssistExtImpl,SchedAssistJni,oplusgraphic}.so 0 0 0644`) and 6 lines from `DNA_RUI/config/system_file_contexts` (`u:object_r:system_lib_file:s0`).
- Kept the original RUI libs, which were already present and untouched in `DNA_RUI/system_ext/lib64/`: `libSchedAssistExtImpl.so` (169,296 B, sha256 `4f2f2f296c180a7939358208ae7840625af21dc64859f4069807f67ccf4de171`), `libSchedAssistJni.so` (52,720 B, sha256 `ba3d935229cec509a79db79b52cecad22ac2165ce750540f74a781bdf148e50e`), `liboplusgraphic.so` (52,104 B, sha256 `8f9b9ea48c51f71615cf64c0950dfc2856863827d5409b56860a7bec12c15c57`). Verified byte-identical to the pre-Round-2 `system_ext.img` extracted from `/sdcard/DNA/DNA_16/out/out.zip`.
- Kept the rest of the OReality patch: permissions/sysconfig XMLs, `AudioX.apk`, `ORealityAudio.apk`, ODM AudioX params/libs, merged `audio_effects.xml`, and `system/system/framework/oplus-framework-res.apk`. The framework-res file is package `com.oplus` (versionName `8.0_reiryuki`, compileSdk 34), while the base RUI file in `system_ext/framework/` is package `oplus` (versionName `8.0`, compileSdk 36, sha256 `2fd08f77...`), so the two are different resource packages and do not shadow each other.
- Updated config hashes: `DNA_RUI/config/system_fs_config` sha256 `58cfe2af147c3e3d510ed778161d8a792502490215b0cd0cee441d9b62f4d247` (was `a506c153...`), `DNA_RUI/config/system_file_contexts` sha256 `ad24554ca8649df54e3af0c975d184b06223504e501ba72995162b8e82a16362` (was `de486706...`). Note the device config files keep the Round 2/NFC/GT entries sorted in place; the repo now matches the device copies.
- Only `system.img` must be rebuilt (system_ext/product unchanged). Credits: **@KanaWesleyYamada** and **https://t.me/UniversityKanagawaPort** (Telegram).

### NFC crash loop fix - stock XOS 16 NfcNci stack (supersedes the reverted OplusNFC module)

RUI `NfcChipManager` only supports ST54 via HIDL `android.hardware.nfc@1.2::INfc` (absent on stock XOS 16, which provides AIDL `android.hardware.nfc-service-st`), so the RUI `NfcNci` APK crashed with `NoSuchElementException` -> `SIGABRT` in a ~3.4 s loop. The stock XOS 16 `NfcNci` is Transsion-customized and matches the stock ST AIDL HAL. Staged files:

- `DNA_RUI/system/system/priv-app/NfcNci/NfcNci.apk`: stock XOS 16 `/system_ext/priv-app/NfcNci/NfcNci.apk`, 8,569,066 B, sha256 `960966f5f5ed3518567de0e5f9a1f9e8bfc95e216cba172430cf37d73ba48ef9` (replaces original RUI APK 13,595,926 B sha256 `0d83edc3...`; backup at `/data/local/tmp/fix_backup_20270101/round2/NfcNci_rui_orig.apk`). Manifest uses `com.transsion.nfc` library and `System.loadLibrary("nfc_nci_jni")`.
- `DNA_RUI/system/system/lib64/libnfc-nci.so`: stock `/system_ext/lib64/libnfc-nci.so`, 1,935,616 B, sha256 `715dc322c66f34f90cd6e891da3c8e11b6f97f55b0fe647bcd8d315a3a6a9999`.
- `DNA_RUI/system/system/lib64/libnfc_nci_jni.so`: stock `/system_ext/lib64/libnfc_nci_jni.so`, 2,635,880 B, sha256 `d89058627d08e877e72928b74cef5a3196c678c2fdcdbea06f73554e62cd365d`.
- `DNA_RUI/system_ext/framework/com.transsion.nfc.jar`: stock `/system_ext/framework/com.transsion.nfc.jar`, 34,614 B, sha256 `0cb7e2c29e1c14ac4ae3d6f67cf1481533f7f7230ebae4c1f76836e79454ca2a`.
- `DNA_RUI/system_ext/etc/permissions/com.transsion.nfc.xml`: stock `/system_ext/etc/permissions/com.transsion.nfc.xml`, 305 B, sha256 `a5ac29e65bdc00452872afd45b42ab0cae2ec05e51055e06b54558a71534b295` (`<library name="com.transsion.nfc" file="/system_ext/framework/com.transsion.nfc.jar"/>`).
- RUI `system/system/etc/permissions/NfcNci.xml` is byte-identical to stock, so it was left unchanged.
- Native libs depend on `libstatssocket.so` and `libnativehelper.so`, provided by the Android 16 APEXes (`com.android.os.statsd`, `com.android.art`) present on RUI. Added config entries in `system_fs_config`/`system_file_contexts` (`lib/system_lib_file`) and `system_ext_fs_config`/`system_ext_file_contexts`.
- Keep the DNA_16 Xia NFC AIDL/Extns HALs and the stock `android.hardware.nfc-service-st` ST HAL. Needs `system.img` + `system_ext.img` rebuild and DSU retest.

### GT soft-reboot fix (`GT Fix PT1.md` / `GT Fix PT2.md`, credit @TheGrayInMyFeathers + Saan / Xendr40)

The RUI7 base (`RMX5061`) `system/system/framework/oplus-services.jar` contains the exact port soft-reboot targets:

- `com/android/server/app/features/GameGpuControlPanel.smali`:
  - `private setGpuCtrlPanelProfileFile(ZLjava/lang/String;[B)Z` replaced with `const/4 v0, 0x0` + `return v0` (original wrote `/data/system/gms_ext/gpu_ctrl_panel/<pkg>-gpu`).
  - `static synthetic lambda$getPreloadPrivateDataAndSync$0(Ljava/lang/String;Ljava/lang/String;)V` replaced with `return-void` (original called `nativeDeleteGpuControlPanelProfile`).
- `com/android/server/display/color/ColorDisplayServiceExtImpl.smali`:
  - `public onSetUp(I)V` replaced with `return-void` (original set up `IOplusEyeProtectManager`, `IOplusVisionCorrectionManager`, and MEMC/AISR callback registration).

Steps applied on device and mirrored in repo:

- Original jar backed up at `/data/local/tmp/fix_backup_20270101/round2/gtfix/oplus-services.jar.orig` (28,194,082 B, sha256 `1371d25d885ea58b1710bc90c0a7485e899575b8d64905c563e1281e9a810f40`).
- Disassembled `classes.dex` with baksmali 3.0.10 (dex 039, 11,230,736 B), patched the three methods, reassembled with smali 3.0.10 `-a 28` (dex 039, 11,243,836 B), and repacked the jar preserving entry order/compression (`classes.dex` stored; `classes2.dex`, `classes3.dex`, `META-INF/MANIFEST.MF`, `OplusRemoteDisplay.uau` byte-identical). Patched jar: 28,207,146 B, sha256 `3d56fe751c11fe8d2b509117c7f5c3e993d7cb8bf5c473c3a3ea10f8eb113981`, `0:0`, `0644`.
- Removed stale `oplus-services.jar.fsv_meta` and `system/system/framework/oat/arm64/oplus-services.{art,odex,vdex}` + `.fsv_meta` (backed up in `/data/local/tmp/fix_backup_20270101/round2/gtfix/`) and removed their entries from `DNA_RUI/config/system_fs_config` / `system_file_contexts`, so ART does not attempt to use oat built from the old dex; it compiles from the patched dex on boot. (`oplus-services.jar.prof` and its `.fsv_meta` are kept.)
- Patch source credit: provided by **@TheGrayInMyFeathers** (Telegram); original smali patches credited to **Saan / Xendr40**.

### DSU lag / ultrasound status after Round 2

The NFC crash-loop source is addressed by the stock XOS 16 NFC stack; OReality audio adds the AudioX/OReality apps/libs. The ~1.68 s `UltrasoundRecovery` pulsing was traced to the SCP VoW Google model crash loop and is fixed by removing `vendor/lib64/hw/sound_trigger.primary.default.so` from `DNA_16` (see the lag/shutter section above). Rebuild the images and re-measure swipe jank/GPU/audio after reinstalling the DSU.

---

## Rebuilding the images

The DSU stores installed images encrypted via `gsid` (`/data/gsi/dsu/dsu/*.img.0000`, metadata encryption under `/metadata/vold/metadata_encryption/dsu`), so images cannot be `dd`-patched directly. Rebuild the affected images from the fixed source trees using the exact options recorded in each tree's `config/*_fs_options`:

### `odm.img` (DNA_16)

```sh
cd /data/DNA/DNA_16
mkfs.erofs -zlz4hc -T 1230768000 -U 2d0d34dd-8db6-59d1-a340-c2a028f6edec \
  --mount-point=/odm \
  --fs-config-file=/data/DNA/DNA_16/config/odm_fs_config \
  --file-contexts=/data/DNA/DNA_16/config/odm_file_contexts \
  odm_repack.img /data/DNA/DNA_16/odm
```

Notes:

- Original `odm.img` / ODM partition size: 981,975,040 bytes. Rebuilt image is 981,757,952 bytes; pad with zeros to 981,975,040 bytes if the installer/partition expects the original size.
- Keep the same UUID (`2d0d34dd-8db6-59d1-a340-c2a028f6edec`), timestamp (`-T 1230768000`), fs_config and file_contexts so permissions/SELinux labels are unchanged.
- Update `/data/media/0/DNA/DNA_16/out/odm.img` and the `odm.img` member of `out.zip` (stored entry; size preserved after padding), then reinstall the DSU through DSU Extended.
- Verify the rebuilt image mounts and contains the fixed files before installing: `mount -t erofs -o ro,loop odm_repack.img /mnt` and confirm `manifest/telephony_manifest_dsds.xml` no longer declares `android.hardware.radio`, `bin/hw/vendor.oplus.hardware.displaycolorfeature-service` exists, `etc/vintf/manifest/manifest_oplus_displaycolorfeature_aidl.xml` is present, and the feature HAL batch files are present (`bin/hw/vendor-oplus-hardware-oplusSensor-V1-service`, `vendor.oplus.hardware.gameopt-service`, `vendor.oplus.hardware.urcc-service`, `vendor.oplus.hardware.rpmh-V1-service`, `vendor.oplus.hardware.touch-V2-service`, `vendor.oplus.hardware.charger-V6-service`, `vendor.oplus.hardware.ormsHalService-aidl-service`, `vendor.oplus.hardware.nfc_aidl-service`, `vendor.oplus.hardware.nfcExtns-service`; corresponding `etc/init/*.rc` and `etc/vintf/manifest/*.xml`).

### `vendor.img` (DNA_16)

Rebuild from the updated `/data/DNA/DNA_16/vendor` tree (adds `lib64/vendor.oplus.hardware.displaycolorfeature-V1-ndk.so` and updated `etc/selinux/vendor_file_contexts`; removes `lib64/hw/sound_trigger.primary.default.so` while keeping `lib64/hw/android.hardware.soundtrigger3-impl.so` and `lib64/android.hardware.soundtrigger3-V3-ndk.so`; updated `DNA_16/config/vendor_fs_config` / `vendor_file_contexts`) using the vendor fs options already recorded in `DNA_16/config` (`--fs-config-file=/data/DNA/DNA_16/config/vendor_fs_config --file-contexts=/data/DNA/DNA_16/config/vendor_file_contexts --mount-point=/vendor`, UUID `cde79e1a-b511-53bf-ae8f-163be1184c94`, `-zlz4hc -T 1230768000`). Verify the rebuilt `vendor.img` does not contain `lib64/hw/sound_trigger.primary.default.so` but still contains `lib64/hw/android.hardware.soundtrigger3-impl.so`.

### `system.img` (DNA_RUI)

Rebuild from `/data/DNA/DNA_RUI/system` with the Round 2 files staged: stock XOS 16 `system/system/priv-app/NfcNci/NfcNci.apk`, `system/system/lib64/libnfc-nci.so`, `system/system/lib64/libnfc_nci_jni.so`, patched `system/system/framework/oplus-services.jar` (stale `.fsv_meta` and `oat/arm64/oplus-services.*` removed), OReality system files/APKs (including `priv-app/ORealityAudio/ORealityAudio.apk`) **without** the OReality `system/system/lib{,64}/{libSchedAssistExtImpl,libSchedAssistJni,liboplusgraphic}.so` (the base RUI copies in `system_ext/lib64` are used; the OReality copies crash `surfaceflinger`/`audioserver`), updated `my_manifest/build.prop`, `my_product/build.prop`, `oplus.feature.android.xml`, `config_processor_com.android.settings.xml`, and updated `DNA_RUI/config/system_fs_config` / `system_file_contexts` (sha256 `58cfe2af...` / `ad24554c...`). Use the exact `mkfs.erofs` options recorded in `DNA_RUI/config/system_fs_options` (UUID `933a9d29-c08b-5797-a997-65c4dc532f1a`, `-zlz4hc -C 16384 -T 1789040499`, `--fs-config-file=.../system_fs_config`, `--file-contexts=.../system_file_contexts`).

### `system_ext.img` (DNA_RUI)

Rebuild from the updated `/data/DNA/DNA_RUI/system_ext` tree (updated `etc/init/self_init_theia_screen_monitor.rc`, added `framework/com.transsion.nfc.jar` and `etc/permissions/com.transsion.nfc.xml`, updated `DNA_RUI/config/system_ext_fs_config` / `system_ext_file_contexts`) using the `DNA_RUI` image build options already used for the RUI7 port.

### `product.img` (DNA_RUI)

Rebuild from the updated `/data/DNA/DNA_RUI/product` tree (replaced `bin/init.oplus.nandswap.sh`, deleted `etc/init/init.oplus.nandswap.rc`, updated `DNA_RUI/config/product_fs_config` / `product_file_contexts`) using the exact `mkfs.erofs` options recorded in `DNA_RUI/config/product_fs_options`.

After rebuilding `odm.img`/`vendor.img` and `system.img`/`system_ext.img`/`product.img`, update `/data/media/0/DNA/DNA_RUI/out` and `/data/media/0/DNA/DNA_16/out` (and `out.zip`) and reinstall the DSU via DSU Extended (same install method as before; do not flash `vbmeta` or wipe `/data`).

---

## Verification checklist

- pstore after DSU boot no longer shows `VINTF parse error` / `NULL VINTF MANIFEST!`.
- `keystore2` starts and `zygote` / `surfaceflinger` / `bootanim` follow.
- pstore no longer shows `Could not find 'aidl/vendor.oplus.hardware.displaycolorfeature.IDisplayColorFeature/default'` and no `ICwbService` polling from `theia_screen_monitor`.
- `system_server` no longer blocks in `BpSurfaceComposer::createConnection` / watchdog-restarts after boot.
- After the OReality SchedAssist lib fix: `getprop sys.boot_completed` = `1`, `init.svc.zygote` / `init.svc.surfaceflinger` = `running`, SystemUI is visible, and `logcat -b crash` has no `libSchedAssistExtImpl.so` SIGSEGV/SIGBUS entries.
- `getprop sys.boot_completed` = `1` stays stable, and `service list` includes `vendor.oplus.hardware.displaycolorfeature.IDisplayColorFeature/default`.
- `getprop init.svc.oplus.performance.hal.service-1-0` = `running`, no `CgroupGetControllerPath` linker errors, and `service list` includes `vendor.oplus.hardware.performance.IPerformance/default` (after installing the Xia performance binary and repacking `odm.img`).
- NFC test (after rebuilding `system.img` + `system_ext.img` with the stock XOS 16 `NfcNci.apk`, `libnfc-nci.so`, `libnfc_nci_jni.so`, `com.transsion.nfc.jar`/`.xml`): `service list | grep -E 'vendor.oplus.hardware.nfc|android.hardware.nfc'` shows the Oplus NFC HAL and `android.hardware.nfc.INfc/default` (ST AIDL); `ps -A | grep com.android.nfc` shows a stable PID (no ~3.4 s churn); `logcat` has no `NoSuchElementException`, no `SIGABRT`/`crash NFC service`, no `nfc_ncif_cmd_timeout`, no `AbstractMethodError`, and `/proc/<pid>/maps` of `com.android.nfc` includes `libnfc-nci.so`/`libnfc_nci_jni.so`; `getprop ro.product.model` = `TECNO LH8n`, `ro.vendor.oplus.market.name` = `Infinix NOTE 40 Pro+ 5G`, `ro.product.oplus.cpuinfo` = `MT6855`, `ro.mediatek.platform` = `MT6855`; Settings shows Dimensity 7020 and battery capacity 4600 mAh; haptics work (no `vendor.oplus.hardware.lmvibrator` errors); `getprop sys.oplus.nandswap.enabled` = `1` and `init.svc.*swap*`/`oplus_swap` behaves as expected; in-call volume increased; `dumpsys package com.oplus.oreality.audio` / `com.oplus.audiox` installed and audio effects load without `oppo_audiox_sw_effects` errors; `getprop init.svc.zygote` / system_server PID stable with no GT-related watchdog soft-reboot; `dmesg`/`logcat` has no `oplus-services` checksum/oat errors.
- Lag/shutter + audio test (after rebuilding `vendor.img` with `sound_trigger.primary.default.so` removed): `getprop init.svc.vendor.audio-hal-aidl` = `running` (stable PID), `cat /sys/devices/virtual/misc/scp/scp_A_status` = `SCP A is ready`, `cat /sys/devices/virtual/misc/scp/scp_reset_counts` stays constant over 30+ s (no `scp_sys_reset_ws` lines in `dmesg`), no `UltrasoundRecovery` / `AudioALSAVoiceWakeUpController` `VOW_SCP_EVENT_READY` spam, `dumpsys soundtrigger` shows `LOAD_PHRASE_MODEL` failing gracefully (code 5) instead of reaching `/dev/vow`, `com.google.android.googlequicksearchbox` stays installed/enabled and usable, and UI swipe jank + audio playback are smooth. Confirm no `com.android.nfc` PID churn either.
- Feature HAL batch (after rebuilding `odm.img`): check `getprop` for `init.svc.vendor.oplusSensor-aidl-1`, `init.svc.gameopt_hal_service-1-0`, `init.svc.vendor.urcc-hal-aidl`, `init.svc.oplus.rpmh.hal.service-1-0`, `init.svc.vendor.touch-aidl-1`, `init.svc.vendor.oplus.ormsHalService-aidl-default`, `init.svc.oplus_charger_hal_service`, `init.svc.oplusnfc_aidl_hal_service`, `init.svc.nfcExtnsService` = `running`; `service list` includes `vendor.oplus.hardware.oplusSensor.ISensorFeature/default`, `vendor.oplus.hardware.gameopt.IGameOptHalService/default`, `vendor.oplus.hardware.urcc.IUrcc/default`, `vendor.oplus.hardware.rpmh.IRpmh/default`, `vendor.oplus.hardware.touch.IOplusTouch/default`, `vendor.oplus.hardware.ormsHalService.IOrmsAidlHalService/default`, `vendor.oplus.hardware.charger.ICharger/default`. Confirm `dmesg`/pstore has no `Could not find` / VINTF conflict for the new fragments and `sys.boot_completed` stays `1`.
- Recovery `/tmp/recovery.log` has no `E:` lines; `/data` decrypts normally.
- `vbmeta` and `/data` are untouched; only `boot_a` (permissive boot) and the DSU ODM/vendor/system_ext images are changed.

## Credits

- **Xia-s-Projekt** (<https://github.com/orgs/Xia-s-Projekt/repositories?q=oplus>) for the prebuilt Oplus HAL implementations used here:
  - [`oplus-displaycolorfeature-hal`](https://github.com/Xia-s-Projekt/oplus-displaycolorfeature-hal) release `prod-20261128` (missing `IDisplayColorFeature` HAL).
  - [`oplus-performance-hal`](https://github.com/Xia-s-Projekt/oplus-performance-hal) release `prod-20261128` (stock ODM performance binary fails to link on RUI7 `libprocessgroup.so`; its manifest-version-aware profile resolver reports V2 for the existing version-2 ODM manifest).
  - [`oplus-stability-hal`](https://github.com/Xia-s-Projekt/oplus-stability-hal) was reviewed but intentionally not installed; the stock version-2 `oplus_project` binary works.
- **xiayap** for the `OplusNFC` module (`OplusNFC.zip`; `module.prop`: `id=nfcoplus`, `author=xiayap`, `version=V1`; universal Transsion NfcNci libs for NXP/ST/TMS). It was integrated and DSU-tested, then reverted because the module APK's `StNativeNfcManager` lacks the two-arg `DeviceHost.dump` and its universal NCI library times out `getProprietaryCaps` against the ST HAL; credited for the reference/investigation. Not redistributed here; see the file hashes in the NFC section.
- Original RUI7 port trees (`DNA_RUI`) for the existing `vendor.oplus.hardware.displaycolorfeature-V1-ndk.so` interface library and displaycolorfeature VINTF fragment.
- **Xia-s-Projekt feature HAL batch** (all release assets SHA-256 verified; full asset/binary hashes in the feature batch section):
  - [`oplus-sensorfeature-hal`](https://github.com/Xia-s-Projekt/oplus-sensorfeature-hal) `prod-20261128` (`oplus-sensorfeature-odm.zip`) - new `ISensorFeature/default` binary/rc/manifest.
  - [`oplus-gameopt-hal`](https://github.com/Xia-s-Projekt/oplus-gameopt-hal) `prod-20261128` (`oplus-gameopt-odm.zip`) - new `IGameOptHalService/default` V2 binary/rc/manifest.
  - [`oplus-urcc-hal`](https://github.com/Xia-s-Projekt/oplus-urcc-hal) `prod-20261128` (`oplus-urcc-odm.zip`) - new `IUrcc/default` binary/rc/manifest.
  - [`oplus-rpmh-hal`](https://github.com/Xia-s-Projekt/oplus-rpmh-hal) `v1.0.0` (`oplus-rpmh-odm.zip`) - new `IRpmh/default` binary/rc/manifest.
  - [`oplus-touch-hal`](https://github.com/Xia-s-Projekt/oplus-touch-hal) `prod-20261128` (`oplus-touch-odm.zip`) - new touch V2 binary/rc; V2 manifest supplied by RUI ODM.
  - [`oplus-orms-hal`](https://github.com/Xia-s-Projekt/oplus-orms-hal) `prod-20261128` (`oplus-orms-odm.zip`) - newer ORMS binary merged into the stock rc actions; stock manifest kept.
  - [`oplus-charger-hal`](https://github.com/Xia-s-Projekt/oplus-charger-hal) `prod-20261128` (`oplus-charger-rust-odm.zip`, V6) - Rust charger binary with stock `wlschgd`/`ufcsd` rc actions preserved; V6 manifest installed. The C++ V3 zip was verified but not used.
  - [`oplus-nfc-hal`](https://github.com/Xia-s-Projekt/oplus-nfc-hal) `prod-20261128` (`oplus-nfc-odm.zip`) - newer AIDL + Extns binaries; stock rc paths and manifests kept.
- **@KanaWesleyYamada** and **https://t.me/UniversityKanagawaPort** (Telegram) - new round of fixes: vibrator feature fix, device identity/CPU/battery props, nandswap swap patch, LowCallVol, OReality audio integration, stock XOS 16 NFC stack integration, and the SCP VoW hotword crash-loop (stutter/audio-lag) root-cause fix in `DNA_16`.
- **xia** (`module.prop`: `id=fixlowcalvolum`, `name=Fix low call volume`, `author=xia`, `version=rin`) for `LowCallVol.zip` (`SpeechVol_AudioParam.xml`).
- **OReality Patch** (`OReality Patch.zip`): original credit **@Reiryuki**; bringup to ROM by **Kanagawa Yamada** (`https://t.me/UniversityKanagawaPort`).
- **GT Fix PT1/PT2** (`oplus-services.jar` smali patches): provided by **@TheGrayInMyFeathers** (Telegram); original credits **Saan / Xendr40**.
- **xiayap** for the `OplusNFC` module (`OplusNFC.zip`), integrated and DSU-tested then reverted; credited for the reference/investigation. The stock XOS 16 `NfcNci` stack above replaces that approach.
- [`OplusAudioxPort`](https://github.com/Xia-s-Projekt/OplusAudioxPort) (`v1.0.0`, asset SHA-256 `ba8aadd34268e8ec24ff0d8ddfd943b8f564cdce5448369ba29d8a04092e9af9`) has not been downloaded or integrated yet; it remains a candidate for a later audio parity pass. No Xia face HAL exists in the Xia-s-Projekt repos.


## Fix 5 - NFC smali patches: cross-user broadcast + INTERACT_ACROSS_USERS_FULL

**Kitchen files:** `DNA_RUI/system/system/priv-app/NfcNci/NfcNci.apk` (testkey-signed smali-patched)

After replacing the RUI `NfcNci.apk` with the stock XOS 16 Transsion `NfcNci.apk` (Fix 4 above), the re-signed testkey APK passes the hidden-API `NfcFrameworkInitializer.getNfcServiceManager()` check via the `hidden_api_blacklist_exemptions="Landroid/nfc/"` global setting, but then crashes at:

```
java.lang.SecurityException: Permission Denial: broadcast from com.android.nfc asks to run as user -2
but is calling from uid 1027; this requires android.permission.INTERACT_ACROSS_USERS_FULL
```

Three `sendBroadcastAsUser` call sites in `NfcServiceHandler` pass `UserHandle.of(...)` where the integer argument can be `USER_ALL` (-1) or invalid (-2), triggering the cross-user permission check:

| File | Line | Before | After |
|---|---|---|---|
| `NfcService\$NfcServiceHandler.smali` | 1054 | `invoke-static {v3}, UserHandle;->of(I)` / `move-result-object v5` | `sget-object v5, UserHandle;->CURRENT` |
| `NfcService\$NfcServiceHandler.smali` | 1716 | `invoke-static {v2}, UserHandle;->of(I)` / `move-result-object v2` | `sget-object v2, UserHandle;->CURRENT` |

**Fix:** Replaced all `UserHandle.of(I)` calls immediately preceding `sendBroadcastAsUser` with `sget-object UserHandle.CURRENT`, so broadcasts target the current user only and don't require `INTERACT_ACROSS_USERS_FULL`. Also AXML-patched `AndroidManifest.xml` to add `<uses-permission android:name="android.permission.INTERACT_ACROSS_USERS"/>` (the APK already declares `INTERACT_ACROSS_USERS_FULL` from the stock manifest). Granted `INTERACT_ACROSS_USERS_FULL` via `pm grant` on stock as belt-and-suspenders.

**Verification (stock):** `service list | grep -i nfc` shows `247 nfc: [android.nfc.INfcAdapter]`; `dumpsys nfc` shows `mState=on`; no `Permission Denial` or `NoSuchMethodError` in crash logcat.

**Credits:** Debugging + smali patch by Kanagawa Yamada; cross-user permission root cause from AOSP `ActivityManagerService`/`UserController.handleIncomingUser` analysis.

## Fix 6 - AudioX / OReality retry loop: OplusAudioxPort AIDL integration

**Root cause:** Android 16 uses the AIDL effect HAL (`android.hardware.audio.effect.IFactory/default`, in `audioserver`). Its config `vendor/etc/audio_effects_config.xml` has NO `oppo_audiox` entry, so `com.oplus.audiox` (pid 27343) retries creating effect uuid `41f6c0f4-5d8f-11ec-bf63-0242ac130002` every ~3.02 s:

```
EffectsFactoryHalAidl: getHalDescriptorWithImplUuid UUID not found in HAL and proxy list
 41f6c0f4-5d8f-11ec-bf63-0242ac130002
AudioEffect: set(): AudioFlinger could not create effect ... status: -2
AEC.AudioxService: Failed to recreate AudioxEffect: ... Error: -3
```

The legacy `vendor/etc/audio_effects.xml` (HIDL format) contains `oppo_audiox_sw_effects` -> `liboppo_audiox_sw_effects.so`, but the legacy library is not AIDL-compatible and no `libOplusAudioxAidl.so` / `liboplus_audiox_aidl_shim.so` shim is installed.

**Fix:** Deployed OplusAudioxPort prebuilt AIDL libs and added matching AIDL config entries:

| File | Source | Purpose |
|---|---|---|
| `DNA_16/vendor/lib64/soundfx/libOplusAudioxAidl.so` | OplusAudioxPort prebuilt | AIDL effect implementation; contains uuid `41f6c0f4-5d8f-11ec-bf63-0242ac130002` |
| `DNA_16/vendor/lib64/soundfx/liboplus_audiox_aidl_shim.so` | OplusAudioxPort prebuilt | AIDL shim wrapping `libOplusAudioxAidl.so` (RynxVolumeLeveler + RynxModeDsp) |
| `DNA_16/vendor/lib64/liboplus_audiox.so` | OplusAudioxPort prebuilt | Core AudioX library (depends on `libMNN.so`) |
| `DNA_16/vendor/lib64/libMNN.so` | OplusAudioxPort prebuilt | Alibaba MNN inference (Apache 2.0) |
| `DNA_16/vendor/lib64/libc++_shared_oplus.so` | OplusAudioxPort prebuilt | LLVM libc++ (Apache-2.0 + LLVM Exception) |
| `DNA_16/vendor/etc/audio_effects_config.xml` | Created from stock device config + insert | Adds `<library name="oppo_audiox_aidl" path="liboplus_audiox_aidl_shim.so"/>` and `<effect name="oppo_audiox" library="oppo_audiox_aidl" uuid="41f6c0f4-5d8f-11ec-bf63-0242ac130002"/>` |

The legacy `vendor/etc/audio_effects.xml` entry is kept (applies to `patch`/`rerouting` postprocess streams). Existing stock AIDL effects are unchanged.

**Credits:** OplusAudioxPort prebuilt libs/shim from **Xia-s-Projekt/OplusAudioxPort** (MIT-licensed shims/scripts; OPPO Find X9 blobs are OPPO/OPlus proprietary). Root-cause analysis + integration by Kanagawa Yamada.

## Fix 7 - Nandswap disabled (err=-6 on stock)

**Root cause:** Stock XOS 16 does not ship `/product/bin/nandswap_tool` or `/odm/etc/nandswap.cfg`. The `init.oplus.nandswap.sh` script calls `$nandswap_tool -r /odm/etc/nandswap.cfg` which fails, setting `persist.sys.oplus.nandswap.err=-6` and `condition=false`. The script then falls back to zram-only, but the failed nandswap attempt logs errors every boot.

**Fix:** Set `sys.oplus.nandswap.enabled=0` in `DNA_16/vendor/build.prop`. The `oplus_swap.rc` trigger `on property:sys.boot_completed=1 && property:sys.oplus.nandswap.enabled=1 && property:sys.oplus.nandswap.init=false` never fires, so `my_nandswap` (which runs `/product/bin/init.oplus.nandswap.sh`) never starts. Zram swap (`/dev/block/zram0`, ~11.8 GB) remains the only swap device and works normally.

**Credits:** Analysis + fix by Kanagawa Yamada.

## Fix 8 - Live wallpapers: 10-bit HEVC transcoded to 8-bit HEVC

**Root cause:** Bundled live wallpaper videos (`realme_wallpaper_a{1..5}.mp4`, ~159 MB total) are HEVC Main 10 (10-bit) `yuv420p10le`, 1080x2352@60fps, 2.85 s each. The vendor `c2.mtk.hevc.decoder` advertises max level 24835 (~2560x1440, 8-bit only) and rejects Main 10 profile. `ColorfulEngine` falls back to FFmpeg software decode (~10 s per 2.9 s clip) and renders blank. Static wallpapers and `PatternGlassWallpaperService` work fine.

**Fix:** Transcoded all 5 `realme_wallpaper_a{1..5}.mp4` to HEVC Main profile (8-bit) `yuv420p` at the same 1080x2352@60fps resolution:

```
ffmpeg -y -i realme_wallpaper_aN.mp4 -c:v libx265 -pix_fmt yuv420p -preset fast -crf 20 -vf "scale=1080:2352" -an realme_wallpaper_aN.mp4
```

Result: ~258-306 KB each (vs 3-10 MB originals), ~13x smaller, 8-bit HEVC Main profile compatible with `c2.mtk.hevc.decoder`. Staged into `DNA_RUI/system/my_product/decouping_wallpaper/default/liveWallpaper/`. Rebuild `product.img` to apply.

**Credits:** Analysis + transcode by Kanagawa Yamada.

## Verification checklist (all fixes)

- NFC: `service list | grep -i nfc` -> `247 nfc: [android.nfc.INfcAdapter]`; `dumpsys nfc` -> `mState=on`; no `Permission Denial`/`NoSuchMethodError` in logcat crash buffer.
- Audiox: `logcat -b main -s EffectsFactoryHalAidl` shows no `UUID not found` loop after `audioserver` restart; audio playback normal; `com.oplus.audiox` does not crash-loop.
- Nandswap: `getprop sys.oplus.nandswap.enabled` = `0`; `persist.sys.oplus.nandswap.err` not `-6`; `/proc/swaps` shows only `/dev/block/zram0`.
- Live wallpapers: `ffprobe` shows HEVC Main (not Main 10), `yuv420p` (not `yuv420p10le`), 1080x2352@60; `ColorfulWallpaperService` applies live wallpaper without blank screen.
- SCP VoW (existing): `scp_reset_counts` stable; `SCP A is ready`; Google app fails gracefully on `loadPhraseModel`.
- `vbmeta` and `/data` untouched; only `boot_a` (permissive) and DSU images changed.


## Fix 9 - NFC final smali patches + hidden-API whitelist (testkey APK)

After the stock XOS 16 NFC stack was integrated, the testkey-signed `NfcNci.apk` still hit platform-signature permission and hidden-API failures on RUI7. Root causes and fixes in the final APK (`NfcNci_patched6.apk`, md5 `54216ee9fe18f429685b5021f124e2e6`, 6,129,497 B):

- `WalletRoleObserver.<init>` calls `RoleManager.addOnRoleHoldersChangedListenerAsUser`, requiring signature-only `OBSERVE_ROLE_HOLDERS`. Patch: remove that call; make `isWalletRoleFeatureEnabled()` return `false`; make `getDefaultWalletRoleHolder(int)` return `null`; stub `NfcService$NfcAdapterService.getWalletRoleHolder(UserHandle)` to return `null` (it called `RoleManager.getRoleHolders`, requiring signature `MANAGE_ROLE_HOLDERS`).
- `PreferredServices.<init>` uses hidden `ContentResolver.registerContentObserverAsUser(Uri,Z,ContentObserver,UserHandle)` (`NoSuchMethodError` on targetSdk 36). Patch: replaced both calls with the public 3-arg `registerContentObserver(Uri,Z,ContentObserver)`.
- `CardEmulationManager` reads hidden `Build$VERSION.DEVICE_INITIAL_SDK_INT` and `WalletRoleObserver` calls hidden `com.android.permission.flags.Flags.crossUserRoleEnabled()`; `RegisteredComponentCache`/`NfcDispatcher` call `ActivityManager.getCurrentUser()` (needs `INTERACT_ACROSS_USERS`). Fix: add `com.android.nfc` to `/system/etc/sysconfig/hiddenapi-package-whitelist.xml` so these hidden APIs resolve; the manifest already requests `INTERACT_ACROSS_USERS` (granted to privileged apps by `privapp-permissions-oplus.xml`), and the existing cross-user broadcast smali patches use `UserHandle.CURRENT` with `INTERACT_ACROSS_USERS_FULL` (granted in the current DSU test via `pm grant`; on a fresh image `INTERACT_ACROSS_USERS` from the whitelist is sufficient for the permission check that requires FULL or INTERACT_ACROSS_USERS).
- `NfcApplication.checkAndHandleNfcRestart` self-disables NFC after 20 restarts (`persist.nfc.restart.times=20` -> `nfc restart disable, return and set adapter state to off!`). With the APK no longer crashing, reset the prop (`setprop persist.nfc.restart.times 0`) or reinstall the DSU with fresh userdata.

Verified live on DSU: `service list` shows `nfc: [android.nfc.INfcAdapter]`, `dumpsys nfc` shows `mState=on`, process stable, no crash entries after the fix. Known limitation: HCE service binding logs `Permission Denial: ... requires android.permission.BIND_NFC_SERVICE` because that permission is `signature|module` and cannot be granted to a testkey-signed APK; NFC toggle/tag reading works, but tap-to-pay/HCE binding is not available.

## Fix 10 - AudioX/OReality AIDL effect: correct ODM config path + model bins

Root cause: MTK AIDL audio HAL logs `createIEffectMTK: start factory with configFile:/odm/etc/vconfig/audio/audio_effects_config.xml`; it does **not** read `/vendor/etc/audio_effects_config.xml`. Earlier integration edited only the vendor file with entries named `oppo_audiox_aidl`/`oppo_audiox` and no `type=` UUID, so the HAL factory parsed only the stock 19 effects and `com.oplus.audiox` kept retrying `41f6c0f4-5d8f-11ec-bf63-0242ac130002` every ~3 s.

Fix (mirrors OplusAudioxPort `scripts/port_audiox.sh` AIDL mode):
- Added to `DNA_16/odm/etc/vconfig/audio/audio_effects_config.xml` (and corrected `DNA_16/vendor/etc/audio_effects_config.xml`):
  - `<library name="oplus_audiox_sw" path="liboplus_audiox_aidl_shim.so"/>`
  - `<effect name="oplusaudiox" library="oplus_audiox_sw" uuid="41f6c0f4-5d8f-11ec-bf63-0242ac130002" type="41f6c0f4-5d8f-11ec-bf63-0242ac130002"/>`
- Deployed all 47 `audiox_param` bins from OplusAudioxPort to `DNA_16/odm/etc/audio/audiox_param/` (including missing `HP_MOVIE2.bin`, `SPK_MOVIE2_lvl1..5`, `SPK_MOVIE3_lvl1..5`) and all 22 `spatializer` bins to `DNA_16/odm/etc/spatializer/`; updated `odm_fs_config`/`odm_file_contexts` and `vendor_fs_config`/`vendor_file_contexts` for new files.
- Result in logcat: `AHAL_EffectConfig` parses ODM config, `AHAL_EffectFactory` loads `/vendor/lib64/soundfx/liboplus_audiox_aidl_shim.so` (`OplusAudioxAidlShim Initialized`), `EffectsFactoryHalAidl with 20 nonProxyEffects`; `createEffect: UUID 41f6c0f4...`; `AudioEffect set() OK effect: OplusAudioX`; no retry loop and no `-999` model-load failures. `dumpsys media.audio_flinger` shows the `OplusAudioX` effect chain attached to `AudioOut_15`.

## Fix 11 - Live wallpapers: ColorfulEngine hidden-API crash + decoder size limit

Two root causes for blank live wallpapers (static wallpapers were unaffected):

1. `com.heytap.colorfulengine` crash loop: `FATAL EXCEPTION ... NoSuchMethodError: No static method asInterface(Landroid/os/IBinder;)Landroid/app/IActivityManager; in class Landroid/app/IActivityManager$Stub` at `rd.b.h` <- `ColorfulWallpaperService.onCreate`. Caused by hidden-API restriction on the platform-signed? app. Fix: add `com.heytap.colorfulengine` to `/system/etc/sysconfig/hiddenapi-package-whitelist.xml` (also `com.android.nfc`).
2. Decoder capability: `dumpsys media.player` reports `c2.mtk.hevc.decoder` `size-range = "16x16-2560x1440"` (portrait allowed up to 1440x2560, 1080p60 performance point). The ColorOS15 and Nature live wallpapers are 2160x2400@60 Main10 side-by-side color+mask videos (`ColorOS15006_with_mask.mp4`, `Nature005_with_mask.mp4`); MediaCodec logs `NoSupport [sizeAndRate.support, 2160x2400x59.98612976074219]` and `Decoder init failed: c2.mtk.hevc.decoder`. Fix: transcoded both to 1296x1440@60 8-bit HEVC Main (`yuv420p`, `libx265`, CRF 20, `-an`, preserve 9:10 aspect so both color/mask halves stay aligned):
   - `ColorOS15006_with_mask.mp4`: 27,768,757 B -> 296,438 B
   - `Nature005_with_mask.mp4`: 47,666,956 B -> 1,537,334 B
   `realme_wallpaper_a1..a5.mp4` are 1080x2352@60 8-bit Main (fits portrait 1440x2560 cap) from the earlier transcode.
   Verified live: with hidden-API exemption + 1296x1440 video, ColorfulEngine logs `onDownstreamSizeChanged [1296,1440]`, `onRenderedFirstFrame`, `onPlayerStateChanged ... READY`, no `NoSupport`/decoder error; screenshot shows the live wallpaper rendered on lock and home screens. Note live wallpapers play once on lock-screen/AOD entry and hold the last frame; repeated video swaps during testing caused transient wallpaper changes.

## Fix 12 - Speaker audio silent: ODM audio tuning path fallback (I2S3 / rt_extamp instead of ADDA_DL)

Symptoms: media plays (BitChord shows `PLAYING`, AudioFlinger runs `AudioOut_15`, `OplusAudioX` processes frames) but no sound from the speaker; stock XOS 16 audio works. DSU logcat showed the HAL selecting `ApplyDeviceTurnonSequenceByName() DeviceName = PLAYBACK3_TO_I2S3` and `rt_extamp_speakerOn: set Volume_Ctrl fail`, with no MT6369/ADDA playback events in dmesg.

Root cause: the stock ODM prop file `/odm/etc/build.prop` line 47 contains a **relative** path:

```
persist.vendor.audio.tuning.def_path=odm/etc/vconfig/audio/audio_param/.
```

(missing the leading `/`). On a fresh DSU userdata the MTK `libaudio_param_parser-vnd.so` rejects/falls back from that path and stores `/vendor/etc/audio_param/.` in `persist.vendor.audio.tuning.def_path`. The vendor default tuning file `/vendor/etc/audio_param/AudioParamOptions_vext.xml` has `MTK_AUDIO_SPEAKER_PATH=smartpa_richtek_rt5512`, whereas the device-specific ODM tuning `/odm/etc/vconfig/audio/audio_param/AudioParamOptions_vext.xml` has `MTK_AUDIO_SPEAKER_PATH=int_lo_buf` (and ~30 other tuning files differ). With the wrong value the HAL loads the Richtek `rt_extamp` path (not the AW87390 on this board), picks `PLAYBACK3_TO_I2S3` and never enables the MT6369 codec/speaker path, so the speaker is silent.

Fix:
- `DNA_16/odm/etc/build.prop`: corrected to `persist.vendor.audio.tuning.def_path=/odm/etc/vconfig/audio/audio_param/.` (absolute path).
- `DNA_RUI/system/system/etc/init/audio_tuning_path.rc`: `on post-fs-data` sets `persist.vendor.audio.tuning.def_path /odm/etc/vconfig/audio/audio_param/.` before the audio HAL starts, so existing DSU userdata that already persisted the fallback value is also fixed. Added entries to `DNA_RUI/config/system_fs_config` and `DNA_RUI/config/system_file_contexts`.
- Rebuild `system.img` (`DNA_RUI`) and `odm.img` (`DNA_16`). Immediate test on current DSU (no rebuild): `setprop persist.vendor.audio.tuning.def_path /odm/etc/vconfig/audio/audio_param/.` then `setprop ctl.restart vendor.audio-hal-aidl`.

Verified live on DSU after the prop change + HAL restart:
- logcat: `ApplyDeviceTurnonSequenceByName() DeviceName = PLAYBACK3_TO_ADDA_DL`, then `dual_speaker_output` and `ext_speaker_output`; `rt_extamp` errors gone.
- dmesg: `mtk_adda_dl_event(), name ADDA Playback Enable`, `mt6855_mt6369_spk_amp_event(), event 2`, `tran_audio_pa_switch g_audio_pa_type(2), pa_open_value(1)`, AW87xxx `aw_profile: Music` (both `[3-0058]` and `[3-0059]` regs `0x01=0x07`, `0x0A=0x2b/0x43`).
- `OplusAudioX` effect chain (`OplusAudioxEffect_AIDL: process()`) still processes every 2048-frame buffer; OReality/AudioX is not the cause of the silent speaker. User confirmed audible sound (`I CAN HEAR IT`).
- `LowCallVol.zip` is unrelated (only call `SpeechVol_AudioParam.xml`; already present in `/vendor`).

Credits: **@KanaWesleyYamada** and **https://t.me/UniversityKanagawaPort**.

## Fix 13 - Live wallpapers mirrored / blank on re-apply: full-frame 1080x2400 non-mask re-encode

Follow-up to Fix 11. After rebuilding with the 1296x1440 `_with_mask` transcodes, live wallpapers still failed in two ways: (a) on older userdata, the wallpaper picker/ColorfulEngine had cached the original 47,666,956 B (`Nature005_with_mask.mp4`) / 27,768,757 B (`ColorOS15006_with_mask.mp4`) files under `/data/user/0/com.oplus.wallpapers/files/theme_resource/0|1` and `/data/user_de/0/com.heytap.colorfulengine/files/live_photo_wallpaper/...`, so ColorfulEngine still tried to decode the old 2160x2400 Main10 video (`MediaCodecVideoRenderer error 301000`, `lastTblError:301000, STATE_ERROR`); (b) once the stale cache was replaced and the user re-applied the wallpaper, the live wallpaper rendered as a mirrored/tiled 2x2 image.

Root cause of the mirroring: `com.oplus.wallpapers` checks the video filename suffix `_with_mask` (`StaticWallpaperPreviewItem.WITH_MASK_SUFFIX`); with it the picker creates a depth-mask live photo (`depthField=true`). ColorfulEngine then halves the FFmpeg-reported video width (`w7/a`: `div-int/lit8` after `LiveRetrieverData`; width=648, height=1440 for the 1296x1440 re-encode) and stores that in `sp_live_photo_process_type_all.xml` (`video_retriever_info`, `matrix_content`). The depth shader/pipeline needs the logical content size 1080x2400; feeding 648x1440 makes its UVs exceed the texture bounds and the mirrored-repeat wrap tiles the mountain image. Manually editing `video_retriever_info`/`matrix_content` to 1080x2400 with `bitDepth=8` (or 10) fixed rendering, but re-applying reset it.

Permanent fix: convert the two mask videos to **full-frame 1080x2400@60 8-bit HEVC Main** by cropping the left (color) 1080x2400 half of the original 2160x2400 frame, and drop the `_with_mask` suffix from the filename and `wallpaper_config.json`:
- `DNA_RUI/system/my_product/decouping_wallpaper/common/wallpaper_group/00_ColorOS15/ColorOS15006.mp4` (377,377 B; `videoPath` updated in `wallpaper_config.json`)
- `DNA_RUI/system/my_product/decouping_wallpaper/common/wallpaper_group/01_Nature/Nature005.mp4` (3,524,649 B; `videoPath` updated in `wallpaper_config.json`)
- old `*_with_mask.mp4` files removed from the repo tree; added new entries in `DNA_RUI/config/system_fs_config` / `system_file_contexts`.

Why this works: `c2.mtk.hevc.decoder` `size-range` is `16x16-2560x1440`, and portrait 1080x2400 fits the same way realme a1-a5 (1080x2352) do; ExoPlayer reports `onVideoSizeChanged [1080,2400]`; without `_with_mask` the picker sets `depthField=false`, ColorfulEngine does **not** halve the width and stores `videoWidth=1080`, `videoHeight=2400`; the plain live-photo renderer shows the full frame with no mirroring. Live verification: logcat `onVideoSizeChanged [1080,2400]`, `onRenderedFirstFrame`, no `NoSupport`; lockscreen/home screenshot shows the normal single-peak Nature005 wallpaper filling 1080x2436. `realme_wallpaper_a1..a5` are already full-frame 1080x2352 8-bit and stay as-is.

Stale userdata: `tools/fix_stale_wallpaper_cache.sh` replaces the old cached videos in `theme_resource/0|1` and ColorfulEngine's DE files with the new full-frame product videos; re-apply the live wallpaper once afterwards so the picker/engine regenerate `depthField=false` metadata. Current device test was verified with `depth_field=false` + full-frame video + `video_retriever_info={videoWidth:1080,videoHeight:2400,bitDepth:8}`.

Credits: **@KanaWesleyYamada** and **https://t.me/UniversityKanagawaPort**.


---

## Face Unlock — OPlusFace / Rianixia patch (a.k.a. "Xia's face patch")

RUI7 has no Transsion face stack. The stock XOS 16 vendor face HAL (`/vendor/lib64/hw/face.default.so` + vendor `android.hardware.biometrics.face-service`) does not open its own camera during enrollment; it expects the stock `com.transsion.faceid` app to open the front camera, render preview and write raw YUV frames to `/data/vendor_de/0/facedata/faceIdEnroll.yuv`. On RUI7 the generic AIDL `FaceEnrollClient` passes a preview Surface and calls `IFace.enroll` directly, so the vendor HAL only logged `trigger face_enroll_timer no yuv` forever. It also requires the MTK `-faceid` camera ID (`1-faceid`), which RUI7's AOSP cameraserver rejects (`No camera device with ID "1-faceid"`), and the Transsion `trancamserver` + `tneengine` services. Those services cannot start on RUI7 because the loaded policy lacks `trancamserver_exec`/`tnev_exec` (`init: Could not get process context`); without them the MTK camera provider hangs in `configureStreams` retrying `ITne/default` and `ITrancamserver`.

A native vendor-HAL patch (call `initCamera` from enroll, force camera ID `1`, write callback YUV to the enroll file) made the ST algorithm process frames, but the stock vendor face HAL has no preview-surface renderer (face-service only calls `ANativeWindow_readFromParcel`/`release`), so RUI7's `FaceEnrollNewActivity` preview stayed blank. We therefore use **OPlusFace / Rianixia** (the patch the user calls Xia's face patch): it adds a framework bridge to `services.jar` and drives Camera1 (`android.hardware.Camera`) with the preview Surface directly, which gives a working preview and enrollment/authentication without the vendor face HAL.

### Integrated files

- **`DNA_RUI/system/system/framework/services.jar`** (40,385,504 B, sha256 `fa72f39cca0b238c2db70897efaf96dba914f805aa0f42226ddb68ce6c93452d`) — RUI7 services.jar patched and repacked with OPlusFace `classes5.dex` (83 classes, `ax.nd.faceunlock.*`):
  - `FaceService.getDeclaredInstances()` replaced to return `["default"]`.
  - `FaceProvider` methods replaced with OPlusFace smali bridges to `ax.nd.faceunlock.FaceAuthBridge`: `initSensors`, `cancelAuthentication`, `cancelEnrollment`, `getAuthenticatorId`, `getEnrolledFaces`, `isHardwareDetected`, `scheduleEnroll`, `scheduleGenerateChallenge`, `scheduleRemove`, `scheduleRevokeChallenge`, plus RUI7's newer 9-arg `scheduleAuthenticate(..., FaceAuthenticateOptions, long, boolean, int, boolean)` and `scheduleRemoveAll(...)` (not in the upstream guide, which only covers the older 8-arg overload). `FaceProvider.lambda$new$2` was left as stock RUI7 because vendor `IFace/default` is present at boot.
  - Stale `services.jar.fsv_meta` and `oat/arm64/services.{art,odex,vdex}` (+ `.fsv_meta`) removed from the tree/config so ART recompiles the patched jar.
- **`DNA_RUI/system/system/etc/init/init.universal-face.rc`** — creates `/data/system/face_unlock_data` (`0700 system system`) on `post-fs-data`; also starts `vendor.trancamserver-aidl` and `tnevservice` on `late-init` for the MTK camera provider.
- **`DNA_RUI/system/system/lib64/`** — OPlusFace native libs: `libFaceDetectCA.so` (256,088 B), `libmegface.so` (7,213,272 B), `libMegviiUnlock-jni-1.2.so` (260,176 B), `libMegviiUnlock.so` (1,066,008 B).
- **`DNA_RUI/system/system/etc/face/`** — `model_file` (21,470,346 B, Megvii FacePP model) and `panorama_mgb` (0 B).
- **`DNA_16/config/vendor_file_contexts`** (and `DNA_16/vendor/etc/selinux/vendor_file_contexts`) — `/vendor/bin/hw/trancamserver` and `/vendor/bin/hw/vendor.tne@1.0-service` changed from missing `trancamserver_exec` / `tnev_exec` to existing `hal_camera_default_exec` so init can compute their process context on RUI7 (DSU is permissive; runtime service list then shows `ITrancamserver` and `ITne`).
- **`DNA_RUI/config/system_fs_config` / `system_file_contexts`** — entries for the new libs, models, rc, and `face` dir; entries for removed services oat/fsv_meta removed.

### Verification status / notes

- Patched `services.jar` rebuilt and dex-validated (classes.dex has `FaceProvider` with no duplicate methods; classes5.dex contains `ax.nd.faceunlock.FaceAuthBridge`).
- System files staged in the repo tree; final DSU boot/enroll/auth verification requires rebuilding `system.img` + `vendor.img` and reinstalling the DSU. OPlusFace is intentionally slower than the stock vendor ST HAL (Megvii FacePP + Java Camera1 callbacks), as noted by the user.
- SystemUI patch (`AuthController.isFaceAuthEnrolled` -> `persist.sys.oplus.isFaceEnrolled`) is optional and only needed for the lockscreen to refresh immediately after enrollment without a reboot; without it, reboot once after enrolling. It is not staged in the system_ext tree pending DSU acceptance testing because repacking SystemUI keeps the original (now-invalid) v1/v2 signatures.

Credits: **ryanistr / OPlusFace / Rianixia** ([https://github.com/ryanistr/OPlusFace](https://github.com/ryanistr/OPlusFace), release 2 `OPlucUniversalFace.zip`); original project credits **Danda420**, **LazyBones**, **Motorola**, **[UniversalAuth](https://github.com/null-dev/UniversalAuth)**, Megvii FacePP SDK. Required port credits: **@KanaWesleyYamada** and **https://t.me/UniversityKanagawaPort**.

## Fix 14 - Missing status bar clock + shifted lockscreen face-scan ring: wrong stable display resolution (1264x2780 instead of 1080x2436)

Symptoms: on the unlocked home/settings status bar the top-left clock was missing; on the lockscreen the circular face-scan animation ring (`FaceAnimationSet`, `faceunlock_detecting_anim_*`) appeared shifted to the left of the face icon instead of circling it. (The ring was not visible in `screencap` output while active, but the view hierarchy showed `com.android.keyguard.OplusLockIconView` / `EffectiveAnimationView` at the centered 144x144 bounds.)

Root cause: RUI7's static runtime resource overlay `/my_product/overlay/android_framework_res_overlay.display.product.24749.apk` (package `android.frameworkres.overlay.display.product`, priority 700, `isStatic=true`, signed with the Oplus platform cert `fc98dae6...`) overrides Android framework resources:

```
config_stableDeviceDisplayWidth  = 1264
config_stableDeviceDisplayHeight = 2780
```

Those are the Realme base device's 1.5K panel dimensions, not the Infinix X6851B 1080x2436 panel. `framework-res.apk` itself has the AOSP default `-1`; the wrong values come entirely from this immutable static overlay. Because the overlay is signed with Oplus' private platform key it cannot be patched and re-signed with testkey (framework-res has no `<overlayable>` groups, and even a data-installed testkey overlay is rejected during scan with `Overlay ... and target android signed with different certificates, and the overlay lacks <overlay android:targetName>`); it must simply be removed from the system image.

Effects:

- `DisplayManagerService` read 1264x2780 from the overlay and persisted it in `/data/system/display-manager-state.xml` (`stable-device-values`, ABX: `stable-display-width=1264`, `stable-display-height=2780`). `dumpsys display` showed `mStableDisplaySize=Point(1264, 2780)`.
- SystemUI `ScreenSizeHelper.updateStableDisplayWidthSize()` reads `android:integer/config_stableDeviceDisplayWidth` directly: 1264. `StatusBarPaddingProvider` then computed `percentScreen = baseScreenWidth / stableDisplayWidth = 1080 / 1264 = 0.8544304` and scaled the screen-hole rect `503,18:579,94` to `RectF(430, 15, 494, 80)` (dumpsys: `screenHoleHeight: 64 screenHoleTop: 15 screenHoleBottom: 80`). More importantly `OplusStatusBarUtils.isHoleType()` compares the hole against `stableDisplayWidth / 2`: with 1264 it used 632 instead of 540, so the center hole `503..579` failed the center test (`503 < 632 && 579 > 632` false) and was misclassified as `HOLE_LEFT_TYPE`.
- For `HOLE_LEFT_TYPE` in portrait, `StatusBarPaddingProvider.updatePaddingLeftRight()` picks `CutoutHolePadding(holeRect.right)` + 12dp cutout distance for the start side, yielding `homePaddingRect = Rect(529, 3 - 71, 48)` and start-container padding `529 - 10 = 519 px`. The start container is only 490 px wide (the cutout starts at x=490), so `status_bar_start_side_content` was laid out at `x=519` with width 0 and the `StatClock` (`0,0-127,89` inside it) was clipped away, even though `StatClock` itself reported `visibility=0`, `alpha=1.0`, `hidden=false`, `transXForCoord=0.0`.
- The same 1264 vs 1080/stable-width scaling is used by the keyguard face animation layout (`ScreenSizeHelper`/`ScreenResolutionHelper`); the detecting ring was positioned relative to the wrong logical width, so it sat left of the face icon.

Fix:

- Delete `/data/DNA/DNA_RUI/system/my_product/overlay/android_framework_res_overlay.display.product.24749.apk` from the kitchen tree and remove its `system/my_product/overlay/android_framework_res_overlay.display.product.24749.apk` entry from `DNA_RUI/config/system_fs_config` and `/system/my_product/overlay/android_framework_res_overlay\.display\.product\.24749\.apk` from `DNA_RUI/config/system_file_contexts`.
- With the overlay gone, framework-res defaults `config_stableDeviceDisplayWidth/Height` to `-1`; `DisplayManagerService.loadStableDisplayValuesLocked()` skips setting a size, and `recordStableDisplayStatsIfNeededLocked()` records the real default display natural size `1080x2436` via `setStableDisplaySizeLocked()`.
- Add `DNA_RUI/system/system/etc/init/reset_stable_display.rc` + `DNA_RUI/system/system/etc/reset_stable_display.sh` (`0755`, started on `post-fs-data`): if an existing DSU userdata still has the wrong `1264` + `2780` in `/data/system/display-manager-state.xml`, remove that file before `system_server` starts so the correct 1080x2436 size is recorded; a clean userdata needs no action.
- Rebuild `system.img` (`DNA_RUI`).

Live verification (using equivalent runtime overlays on the current DSU without rebuilding, since `cmd overlay fabricate` works as root):

```
cmd overlay fabricate --target android --name FixStableW android:integer/config_stableDeviceDisplayWidth 0x10 1080
cmd overlay fabricate --target android --name FixStableH android:integer/config_stableDeviceDisplayHeight 0x10 2436
cmd overlay enable --user 0 com.android.shell:FixStableW
cmd overlay enable --user 0 com.android.shell:FixStableH
kill $(pidof com.android.systemui)
```

After SystemUI restarted (PID 29446):

- `cmd overlay lookup android android:integer/config_stableDeviceDisplayWidth/Height` = `1080` / `2436`.
- logcat: `StableDisplayWidthSize = config_stableDeviceDisplayWidth: 1080`, `updateDisplaySize, baseScreenWidth=1080, baseScreenHeight=2436, stableScreenWidth=1080, stableScreenHeight=2436`, `percentScreen:1.0 baseScreenWidth:1080 stableDisplayWidth:1080 holeRect: RectF(503.0, 18.0, 579.0, 94.0)`.
- `dumpsys activity service com.android.systemui/.SystemUIService`: `homePaddingRect:Rect(66, 12 - 66, 40)`, `statusBarContents padding: [0 ,12 ,0 ,40]`, `StatClock` visible at the top-left; user confirmed the clock and the face-scan ring are normal.
- Note: `dumpsys display` still reported the persisted `1264x2780` on the current instance because `PersistentDataStore` takes priority over resources; the `reset_stable_display.sh` init script (or removing `/data/system/display-manager-state.xml` once before reboot) handles that on existing userdata, and fresh DSU userdata will record 1080x2436 after the overlay APK is removed.

Credits: **@KanaWesleyYamada** and **https://t.me/UniversityKanagawaPort**.

## Fix 15 - Old A15 OReality/AudioX apps removed; native A16 AudioEffectCenter restored

The OReality patch originally imported old A15-era `AudioX.apk` (`com.oplus.audiox`, 13.1.70_reiryuki) and `ORealityAudio.apk` (`com.oplus.oreality.audio`, 14.0.0_reiryuki) on top of RUI7's native A16 audio-effect stack. That caused two separate problems:

1. **OReality UI crash:** the old OReality UI binds to `com.oplus.audio.effectcenter/.service.AudioxService`; the native `com.oplus.audio.effectcenter` app (version 16.1.26, shared uid `android.uid.system`) declares that service `exported="false"`, while `com.oplus.audiox` declared the same class/action `exported="true"`. A patched `ORealityAudio.apk` (classes5.dex `DolbyServiceManager.bindDolbyService()` changed to pick the first `ResolveInfo` with `serviceInfo.exported == true`, re-signed with the original AOSP platform testkey) made the old UI open by binding to `com.oplus.audiox`, but it was still the old A15 menu/UI and running a duplicate effect controller. The user identified the menu as the old A15 menu; RUI7's native A16 menu is the `com.oplus.audio.effectcenter` stack.

2. **Duplicate `OplusAudioX` controllers:** with both `com.oplus.audio.effectcenter` and `com.oplus.audiox` enabled, the `OplusAudioX` effect had two clients. `com.oplus.audio.effectcenter` held `Ctrl=yes` while `com.oplus.audiox` had `Ctrl=no` (`AEC.AudioxService: Audiox effect is out of control`), so changes made through the old OReality app did not control the active effect. Disabling the old A15 apps and using only the native A16 `com.oplus.audio.effectcenter` makes the A16 equaliser work: the custom-EQ screen now sends `setEQGains()` to the effect and persists `system_audiox_preset_eq_spk` across reopen (verified live: UI drag logged `AEC.a: setEQGains(...)`, `OplusAudioxEffect_AIDL: doEqGainsSwitchforSpeaker`, and the setting stayed changed after reopening). Note: with `AudioEffectCenter` disabled, the RUI equaliser cannot bind and appears to reset; that was a temporary diagnostic state, not the fix.

Final fix (staged in the kitchen and repo):

- Removed `DNA_RUI/system/system/priv-app/AudioX/AudioX.apk` from git/kitchen and deleted both old A15 app directories (`AudioX`, `ORealityAudio`) from `/data/DNA/DNA_RUI/system/system/priv-app/` on the stock kitchen device.
- Removed the `AudioX` and `ORealityAudio` directory/APK entries from `DNA_RUI/config/system_fs_config` and `DNA_RUI/config/system_file_contexts`.
- Keep the native A16 `com.oplus.audio.effectcenter` 16.1.26 app in the system image (it is the RUI7 base app; version 16.1.26) as the sole controller of `OplusAudioX`.
- Keep the OReality/AudioX ODM/vendor effect config + OplusAudioxPort libs and tuning bins that make the native A16 effect stack load (`DNA_16/odm/etc/vconfig/audio/audio_effects_config.xml` with `oplus_audiox_sw`/`oplusaudiox`, `audiox_param` 47 bins, `spatializer` 22 bins, vendor libs) - removing them makes the native A16 controller fail to create the effect.
- Do not ship or patch the old A15 `ORealityAudio.apk`; it is not part of the build anymore (the earlier patched copy stays only as a temporary data/app update on the current DSU userdata).

Known limitation - thin/no-bass speaker sound: even with the correct native A16 controller and the equaliser working (custom curve up to +6 dB on 31-500 Hz), the X6851B speaker still sounds thin because the `OplusAudioX` effect loads cross-device OPPO Find X9 speaker parameters from `DNA_16/odm/etc/audio/audiox_param/SPK_COMMON_lvl*.bin` / `SPK_MUSIC_lvl*.bin` (from OplusAudioxPort) over the stock Infinix `int_lo_buf` tuning. The stock XOS 16 ODM has no `audiox_param` directory and no `oplusaudiox` AIDL config at all, so a true stock sound requires bypassing/removing `OplusAudioX` entirely (which also removes the RUI equaliser). Tested and rejected: bind-mounting the old OReality Patch 19,948 B bins over `/odm/etc/audio/audiox_param` is incompatible with the current OplusAudioxPort libs; while media played, the MTK audio HAL deadlocked (`audioserver`/`android.hardware.audio.service-aidl.mediatek` `TimeCheck timeout` crash loop every ~15-60 s, system load ~20, playback lag/no audio). Unmounting and rebooting restored stable audio. Do not use those old bins.

Credits: OReality patch original **@Reiryuki**, bringup by **Kanagawa Yamada** (`https://t.me/UniversityKanagawaPort`); OplusAudioxPort libs/shim by **Xia-s-Projekt/OplusAudioxPort**; required credits **@KanaWesleyYamada** and **https://t.me/UniversityKanagawaPort**.
