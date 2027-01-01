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
| ODM VINTF duplicate radio fix | `odm/etc/vintf/manifest/telephony_manifest_dsds.xml` | Removes the duplicate HIDL `android.hardware.radio` block (`@1.5::IRadio/*` and `@1.2::ISap/slot1,slot2`) that conflicts with `manifest_dsds.xml`. Fixes `Cannot add manifest fragment .../telephony_manifest_dsds.xml: HAL "android.hardware.radio" has a conflict: Conflicting FqInstance: @1.2::ISap/slot1`. |

Full root-cause notes, logs, hashes and rebuild/reinstall steps are in [`docs/RUI7_DSU_BOOT_FIXES.md`](docs/RUI7_DSU_BOOT_FIXES.md).

## Repository Layout

```
docs/RUI7_DSU_BOOT_FIXES.md                     detailed notes and commands
odm/etc/vintf/manifest/telephony_manifest_dsds.xml  fixed manifest (replace in DNA_16 ODM source)
tools/build_permissive_boot.py                  reference script to build the permissive boot_a image
```

## Quick Apply

1. **ODM VINTF fix:** replace `/data/DNA/DNA_16/odm/etc/vintf/manifest/telephony_manifest_dsds.xml` with the fixed copy from this repo, then rebuild `odm.img` with the original `mkfs.erofs` options recorded in `/data/DNA/DNA_16/config/odm_fs_options` and reinstall the DSU (see docs).
2. **Permissive boot:** run `tools/build_permissive_boot.py` against the backed-up A16 `boot_a` image and flash the result to `boot_a` (never touch `vbmeta` or wipe `/data`).
