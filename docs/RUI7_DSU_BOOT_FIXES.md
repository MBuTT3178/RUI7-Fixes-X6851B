# RUI7 DSU Boot Fixes — Infinix X6851B (MT6855)

Port: Realme UI 7 (Android 16) system / system_ext / product on stock Infinix XOS 16.3.0.130SP09 vendor + odm via DSU Extended (root, multi-partition `out.zip`).

After initial DSU installation, booting the DSU hung at the Realme/Infinix boot logo. Capturing `/sys/fs/pstore/console-ramoops-0` from OrangeFox recovery revealed two separate blockers.

---

## Blocker 1 — SELinux denial breaks VINTF, `keystore2` never starts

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

## Blocker 2 — Duplicate HIDL radio declarations in ODM VINTF fragments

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
- Fixed file: 5,700 bytes, md5 `f0a1b3ca10026921228ac29f1015c67d` (copy in [`odm/etc/vintf/manifest/telephony_manifest_dsds.xml`](../odm/etc/vintf/manifest/telephony_manifest_dsds.xml))

A backup of the original on-device file is kept at `/data/DNA/DNA_16/config/telephony_manifest_dsds.xml.orig`.

### Rebuilding the ODM image

The DSU stores installed images encrypted via `gsid` (`/data/gsi/dsu/dsu/*.img.0000`, metadata encryption under `/metadata/vold/metadata_encryption/dsu`), so images cannot be `dd`-patched directly. Rebuild `odm.img` from the fixed source tree using the exact options recorded in `/data/DNA/DNA_16/config/odm_fs_options`:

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
- Verify the rebuilt image mounts and contains the fixed XML before installing: `mount -t erofs -o ro,loop odm_repack.img /mnt` and confirm `manifest/telephony_manifest_dsds.xml` no longer declares `android.hardware.radio`.

---

## Verification checklist

- pstore after DSU boot no longer shows `VINTF parse error` / `NULL VINTF MANIFEST!`.
- `keystore2` starts and `zygote` / `surfaceflinger` / `bootanim` follow.
- Recovery `/tmp/recovery.log` has no `E:` lines; `/data` decrypts normally.
- `vbmeta` and `/data` are untouched; only `boot_a` (permissive boot) and the DSU ODM image are changed.
