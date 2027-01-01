# RUI7 DSU Boot Fixes - Infinix X6851B (MT6855)

Port: Realme UI 7 (Android 16) system / system_ext / product on stock Infinix XOS 16.3.0.130SP09 vendor + odm via DSU Extended (root, multi-partition `out.zip`).

After initial DSU installation, booting the DSU hung at the Realme/Infinix boot logo. Capturing `/sys/fs/pstore/console-ramoops-0` from OrangeFox recovery revealed two separate blockers. Later boots reached `sys.boot_completed=1` but hit a SurfaceFlinger / `system_server` deadlock caused by a missing Oplus HAL. All four areas are documented below.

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

### NFC crash loop (`com.android.nfc`) and `OplusNFC` module integration

After boot stabilises, the remaining repeating log noise is `com.android.nfc` restarting every ~1 s during DSU boot:

```
NfcChipManager.getChipVersion -> vendor.oplus.hardware.nfc.V1_0.IOplusNfc.getService -> NoSuchElementException
```

The RUI `NfcNci.apk` (v16.0.0.250924, 13,595,926 bytes, sha256 `0d83edc3a946898fd13cd1dc73b01daf6aee15f08b1c40fcedee656a439dbee9`) first looks up the AIDL service `vendor.oplus.hardware.nfc.IOplusNfc/default`; only if that is null does it call HIDL `vendor.oplus.hardware.nfc@1.0::IOplusNfc.getService()`. The try/catch around the HIDL call only catches `RemoteException`, not the `NoSuchElementException` thrown when the HIDL service is absent. It also selects chipset-specific JNI library names in `getLibraryName()` (`sn100nfc_nci`, `thn31nfc_nci`, `st54nfc_nci`, `nq330nfc_nci`).

`DNA_16` ODM ships the Oplus AIDL service (`/odm/bin/hw/vendor.oplus.hardware.nfc_aidl-service`, rc service `oplusnfc_aidl_hal_service`, manifest `manifest_oplus_nfc_aidl.xml`: `vendor.oplus.hardware.nfc` / `IOplusNfc` / version 2 / `default`), so on DSU the AIDL lookup should succeed before the HIDL path is reached - verify `service list | grep vendor.oplus.hardware.nfc` after boot.

#### Kitchen change: `DNA_RUI` system image (`system.img`)

Integrated the four files from the `OplusNFC.zip` module (by `xiayap`; `module.prop`: `id=nfcoplus`, `author=xiayap`, `version=V1`, "Fixes NFC For NXP, ST, And TMS NFC Hardware using universal NfcNci libs from Transsion") into the `DNA_RUI` kitchen tree. The kitchen's system image tree is rooted at `/data/DNA/DNA_RUI/system` and contains the Android `/system` directory as `system/system/...`:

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
- **Not yet tested in DSU**; requires rebuilding `system.img` from `/data/DNA/DNA_RUI/system`. If the AIDL `IOplusNfc/default` service is not actually registered in DSU, the APK's HIDL fallback can still throw `NoSuchElementException`; check that service first if the crash loop continues.
- Because this is baked into the DSU system image rather than installed as a global KernelSU module, it does not affect stock boot.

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
- Verify the rebuilt image mounts and contains the fixed XML before installing: `mount -t erofs -o ro,loop odm_repack.img /mnt` and confirm `manifest/telephony_manifest_dsds.xml` no longer declares `android.hardware.radio`, `bin/hw/vendor.oplus.hardware.displaycolorfeature-service` exists, and `etc/vintf/manifest/manifest_oplus_displaycolorfeature_aidl.xml` is present with `vendor_configs_file` context.

### `vendor.img` (DNA_16)

Rebuild from the updated `/data/DNA/DNA_16/vendor` tree (adds `lib64/vendor.oplus.hardware.displaycolorfeature-V1-ndk.so` and updated `etc/selinux/vendor_file_contexts`) using the vendor fs options already recorded in `DNA_16/config`.

### `system.img` (DNA_RUI)

Rebuild from the updated `/data/DNA/DNA_RUI/system` tree after adding the `OplusNFC` files (`system/system/priv-app/NfcNci/NfcNci.apk`, `system/system/lib64/libnfc-nci.so`, `system/system/lib64/libnfc_nci_jni.so`, `system/system/etc/permissions/NfcNci.xml`) and the updated config files (`DNA_RUI/config/system_fs_config`, `DNA_RUI/config/system_file_contexts`). Use the exact `mkfs.erofs` options recorded in `DNA_RUI/config/system_fs_options` (UUID `933a9d29-c08b-5797-a997-65c4dc532f1a`, `-zlz4hc -C 16384 -T 1789040499`, `--fs-config-file=.../system_fs_config`, `--file-contexts=.../system_file_contexts`).

### `system_ext.img` (DNA_RUI)

Rebuild from the updated `/data/DNA/DNA_RUI/system_ext` tree (updated `etc/init/self_init_theia_screen_monitor.rc`) using the `DNA_RUI` image build options already used for the RUI7 port.

After rebuilding `odm.img`/`vendor.img` and `system.img`/`system_ext.img`, reinstall the DSU via DSU Extended (same install method as before; do not flash `vbmeta` or wipe `/data`).

---

## Verification checklist

- pstore after DSU boot no longer shows `VINTF parse error` / `NULL VINTF MANIFEST!`.
- `keystore2` starts and `zygote` / `surfaceflinger` / `bootanim` follow.
- pstore no longer shows `Could not find 'aidl/vendor.oplus.hardware.displaycolorfeature.IDisplayColorFeature/default'` and no `ICwbService` polling from `theia_screen_monitor`.
- `system_server` no longer blocks in `BpSurfaceComposer::createConnection` / watchdog-restarts after boot.
- `getprop sys.boot_completed` = `1` stays stable, and `service list` includes `vendor.oplus.hardware.displaycolorfeature.IDisplayColorFeature/default`.
- `getprop init.svc.oplus.performance.hal.service-1-0` = `running`, no `CgroupGetControllerPath` linker errors, and `service list` includes `vendor.oplus.hardware.performance.IPerformance/default` (after installing the Xia performance binary and repacking `odm.img`).
- NFC test (after rebuilding `system.img` with the `OplusNFC` files): `service list | grep -E 'vendor.oplus.hardware.nfc|android.hardware.nfc'` shows both `vendor.oplus.hardware.nfc.IOplusNfc/default` and `android.hardware.nfc.INfc/default`; `ps -A | grep com.android.nfc` shows a stable PID; `logcat` has no `NfcChipManager.getChipVersion` / `NoSuchElementException` crash loop.
- Recovery `/tmp/recovery.log` has no `E:` lines; `/data` decrypts normally.
- `vbmeta` and `/data` are untouched; only `boot_a` (permissive boot) and the DSU ODM/vendor/system_ext images are changed.

## Credits

- **Xia-s-Projekt** (<https://github.com/orgs/Xia-s-Projekt/repositories?q=oplus>) for the prebuilt Oplus HAL implementations used here:
  - [`oplus-displaycolorfeature-hal`](https://github.com/Xia-s-Projekt/oplus-displaycolorfeature-hal) release `prod-20261128` (missing `IDisplayColorFeature` HAL).
  - [`oplus-performance-hal`](https://github.com/Xia-s-Projekt/oplus-performance-hal) release `prod-20261128` (stock ODM performance binary fails to link on RUI7 `libprocessgroup.so`; its manifest-version-aware profile resolver reports V2 for the existing version-2 ODM manifest).
  - [`oplus-stability-hal`](https://github.com/Xia-s-Projekt/oplus-stability-hal) was reviewed but intentionally not installed; the stock version-2 `oplus_project` binary works.
- **xiayap** for the `OplusNFC` module (`OplusNFC.zip`; `module.prop`: `id=nfcoplus`, `author=xiayap`, `version=V1`; universal Transsion NfcNci libs for NXP/ST/TMS). Not redistributed here; see the file hashes in the NFC section.
- Original RUI7 port trees (`DNA_RUI`) for the existing `vendor.oplus.hardware.displaycolorfeature-V1-ndk.so` interface library and displaycolorfeature VINTF fragment.
- Other Xia-s-Projekt repos (`oplus-urcc-hal`, `oplus-sensorfeature-hal`, `oplus-gameopt-hal`, `oplus-nfc-hal`, `oplus-orms-hal`, `oplus-touch-hal`, `OplusAudioxPort`, `oplus-rpmh-hal`) are feature/optimization HALs not needed for the fixes above; a full-ROM parity pass can evaluate them separately (camera/face, audio, touch, game optimizations).
