# ZX279131 / F7610U port

This target imports the ZX279131 board support from Chiloy/ZteF7610UPonwrt
(source revision `25b6adf65a`, 2026-12-09). It is a separate Linux 7.3 target;
the ZWRT `zte/zx279133` PON driver cannot directly bind to ZX279131 hardware.

The import includes the F7610U/F4610U and F7610M0 device trees, flash layouts,
FIT/UBI image rules, board scripts, SoC drivers, 7.3 target patches/configuration,
and the ZX279131 xPON kernel module. The original 6.18 files remain for reference.
The source
tree's snapshot APK signing key and localhost-only kmods repository default
were intentionally excluded.

To select F7610U, copy `configs/zte-f7610u.config` to `.config` and run
`make defconfig`.
Install the regular ZWRT feeds; the `pon_drivers` and `pon_userspace` feeds are
no longer required for this image profile. It selects ZWRT's `zte-pon-tools`
and `luci-app-zte-pon` with the ZX279131 xPON module, which exposes
`/dev/zte-pon` ABI v2. The source target emits `factory-ubi.bin` for the
`kernel2` UBI partition and `sysupgrade.bin` for upgrades. Confirm the NAND
partition map on the actual device before writing either image.

ZX279133's in-tree PON module binds to ZX279133/ZX279132 hardware. ZX279131
retains its Ethernet/packet-processor backend and exposes ZWRT's `/dev/zte-pon`
ioctl and OMCI stream alongside its `xpon` Generic Netlink interface. The
adapter handles XG-PON/XGS-PON, serial and registration credentials, OMCI MIC
and delayed key switching, and transparent tagged flow rules. EPON, GPON,
VLAN translation/push/untagged rules, and upstream AES flow programming are
not implemented by this backend and return errors where applicable. LOID is
handled by ZWRT OMCI userspace; it is not programmed into the PON MAC.

ZX279133-PON reuse assessment (source inspection, no ZX279131 hardware test):

| Resource | ZX279131 F7610U | ZWRT ZX279133-PON |
| --- | --- | --- |
| PON wrapper | `0x17000000`; interrupt status/mask `+0x40/+0x44` | `0x17000000`; interrupt status/mask `+0x40/+0x44` |
| Optical SerDes | `0x10e40000` | hard-coded `0x16000000` (ZX279131 USB region) |
| PON interrupt | SPI 37 | SPI 6 in ZX279133 board DT |
| Packet path | `zx279131_eth_pon_*` exports and callbacks | `zx279133_eth` parent `lan_service`, NPPT hooks and state |
| Userspace | `xpon` Generic Netlink plus `/dev/zte-pon` adapter for `zte-pon-tools` | `/dev/zte-pon` ioctl, `zte-pon-tools` |

The matching wrapper address suggests parts of the hardware may be related,
but adding a ZX279131 compatible string to `npu-pon` cannot make it work:
its probe requires a ZX279133 Ethernet `lan_service` parent and its PON
transmit/receive paths use ZX279133 NPPT internals. F7610U uses
`kmod-zx279131-xpon` and shares the ZWRT management tools at the ABI boundary;
it does not select `kmod-zte-npu-pon`.

Validation as of 2026-12-16: `make defconfig` recognizes the F7610U profile and
selects `kmod-zx279131-xpon`, `zte-core`, `zte-pon-tools`, and
`luci-app-zte-pon`. The Linux 7.3.8 target kernel and modules compile, including
ZX279131 Ethernet, DWC2/DWC3 glue, and the PON module. The PON module passes
modpost and produces `kmod-zx279131-xpon-7.3.8-r3.apk`. ZWRT `zte-core`
produces an AArch64 ELF binary and APK, `zte-pon-tools` produces an APK, and
`luci-app-zte-pon` plus its Chinese translation compile into APKs.

The target integration also adds the generic ZTE firmware uevent patch required
by the existing GPIO button module. The PL011 patch uses ZX279131-specific
symbols because Linux 7.3 already defines generic ZTE UART support. The
remaining validation is a complete image build and F7610U hardware testing.
NAND geometry, factory partition handling, optical registration, and subscriber
data traffic have not been verified on-device. The produced package artifacts
are build checks, not a tested flashable firmware.
