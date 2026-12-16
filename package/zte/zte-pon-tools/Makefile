# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_NAME:=zte-pon-tools
PKG_VERSION:=2.1
PKG_RELEASE:=34
PKG_FILE_DEPENDS:=$(CURDIR)/files
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/zte-pon-tools
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=ZTE ZX279133 Native PON v2.1 Daemon & Control Suite
  DEPENDS:=@(TARGET_zte||TARGET_zx279131) +zte-core +TARGET_zte:kmod-zte-npu-pon +TARGET_zx279131:kmod-zx279131-xpon +kmod-i2c-gpio
endef

define Package/zte-pon-tools/description
  Native zero-wrapper ZTE ZX279133 GPON/XG-PON/XGS-PON/10G-EPON control stack
  over /dev/zte-pon (linked via /usr/sbin/zte-core): C11 zte-pond, <2ms C11
  zte-ponctl, C11 Semtech GN28L95/GN28L96/GN28L97 & UX3360/UX3361 BOSA
  calibration (zte-pon-calibrate), and redacted .tar.gz diagnostics.
endef

define Package/zte-pon-tools/conffiles
/etc/config/pon
endef

define Build/Prepare
endef

define Build/Compile
endef

define Package/zte-pon-tools/install
	$(INSTALL_DIR) $(1)/etc/config $(1)/etc/hotplug.d/iface $(1)/etc/init.d \
		$(1)/etc/uci-defaults $(1)/lib/preinit $(1)/lib/upgrade/keep.d \
		$(1)/usr/bin $(1)/usr/sbin
	$(if $(CONFIG_TARGET_zx279131),$(INSTALL_CONF) ./files/pon-zx279131.config $(1)/etc/config/pon,$(INSTALL_CONF) ./files/pon.config $(1)/etc/config/pon)
	$(INSTALL_DATA) ./files/zte-pon-tools.keep $(1)/lib/upgrade/keep.d/zte-pon-tools
	$(if $(CONFIG_TARGET_zx279131),,$(INSTALL_DATA) ./files/14-zte-pon-wan-guard $(1)/etc/hotplug.d/iface/14-zte-pon-wan-guard)
	$(if $(CONFIG_TARGET_zx279131),,$(INSTALL_BIN) ./files/zte-pon-mac.init $(1)/etc/init.d/zte-pon-mac)
	$(if $(CONFIG_TARGET_zx279131),$(INSTALL_BIN) ./files/zte-pond-zx279131.init $(1)/etc/init.d/zte-pond,$(INSTALL_BIN) ./files/zte-pond.init $(1)/etc/init.d/zte-pond)
	$(if $(CONFIG_TARGET_zx279131),,$(INSTALL_BIN) ./files/12-zte-pon-mac $(1)/etc/uci-defaults/12_zte-pon-mac)
	$(if $(CONFIG_TARGET_zx279131),,$(INSTALL_BIN) ./files/99-zte-onu-network $(1)/etc/uci-defaults/99-zte-onu-network)
	$(if $(CONFIG_TARGET_zx279131),,$(INSTALL_DATA) ./files/99_09_zte_onu_diag $(1)/lib/preinit/99_09_zte_onu_diag)
	$(if $(CONFIG_TARGET_zx279131),,$(INSTALL_BIN) ./files/zte-onu-diag $(1)/usr/bin/zte-onu-diag)
	$(if $(CONFIG_TARGET_zx279131),,$(INSTALL_BIN) ./files/zte-pon-debug $(1)/usr/sbin/zte-pon-debug)
	$(if $(CONFIG_TARGET_zx279131),,$(INSTALL_BIN) ./files/zte-onu-bridge-test $(1)/usr/sbin/zte-onu-bridge-test)
	$(LN) zte-core $(1)/usr/sbin/zte-pond
	$(LN) zte-core $(1)/usr/sbin/zte-ponctl
	$(if $(CONFIG_TARGET_zx279131),,$(LN) zte-core $(1)/usr/sbin/zte-pon-calibrate)
	$(LN) ../sbin/zte-core $(1)/usr/bin/zte-pondctl
	$(LN) ../sbin/zte-core $(1)/usr/bin/pondctl
endef

$(eval $(call BuildPackage,zte-pon-tools))
