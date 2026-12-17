// SPDX-License-Identifier: GPL-2.0-only
#include <linux/capability.h>
#include <linux/hex.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/poll.h>
#include <linux/slab.h>
#include <linux/uaccess.h>
#include <linux/unaligned.h>
#include <linux/zte_pon.h>
#include <linux/zx279131_pon_pp.h>

#include "zx279131-xpon-private.h"

struct zx_zte_file {
	struct zx_xpon *xpon;
	bool writer;
};

static int zx_zte_open(struct inode *inode, struct file *file)
{
	struct miscdevice *misc = file->private_data;
	struct zx_xpon *xpon = container_of(misc, struct zx_xpon, zte_miscdev);
	struct zx_zte_file *priv;
	bool writer = !!(file->f_mode & FMODE_WRITE);

	priv = kzalloc(sizeof(*priv), GFP_KERNEL);
	if (!priv)
		return -ENOMEM;
	mutex_lock(&xpon->state_lock);
	if (xpon->removing) {
		mutex_unlock(&xpon->state_lock);
		kfree(priv);
		return -ENODEV;
	}
	if (writer && atomic_cmpxchg(&xpon->zte_writer, 0, 1)) {
		mutex_unlock(&xpon->state_lock);
		kfree(priv);
		return -EBUSY;
	}
	atomic_inc(&xpon->zte_users);
	mutex_unlock(&xpon->state_lock);
	priv->xpon = xpon;
	priv->writer = writer;
	file->private_data = priv;
	return 0;
}

static int zx_zte_release(struct inode *inode, struct file *file)
{
	struct zx_zte_file *priv = file->private_data;
	struct zx_xpon *xpon = priv->xpon;

	if (priv->writer)
		atomic_set(&xpon->zte_writer, 0);
	if (atomic_dec_and_test(&xpon->zte_users) && READ_ONCE(xpon->removing))
		complete(&xpon->zte_closed);
	kfree(priv);
	return 0;
}

void zx_xpon_zte_rx_omci(struct zx_xpon *xpon, const u8 *data, unsigned int len)
{
	unsigned long flags;
	u8 next;

	if (!READ_ONCE(xpon->zte_misc_registered) ||
	    len > ZTE_PON_OMCI_MAX_PDU || READ_ONCE(xpon->removing))
		return;
	spin_lock_irqsave(&xpon->zte_omci_lock, flags);
	next = (xpon->zte_rx_head + 1) % ARRAY_SIZE(xpon->zte_omci_rx);
	if (next == xpon->zte_rx_tail)
		xpon->zte_rx_tail = (xpon->zte_rx_tail + 1) %
				    ARRAY_SIZE(xpon->zte_omci_rx);
	xpon->zte_omci_rx[xpon->zte_rx_head].len = len;
	memcpy(xpon->zte_omci_rx[xpon->zte_rx_head].data, data, len);
	xpon->zte_rx_head = next;
	spin_unlock_irqrestore(&xpon->zte_omci_lock, flags);
	wake_up_interruptible(&xpon->zte_omci_wait);
}

static ssize_t zx_zte_read(struct file *file, char __user *buf, size_t count,
			   loff_t *pos)
{
	struct zx_xpon *xpon = ((struct zx_zte_file *)file->private_data)->xpon;
	unsigned long flags;
	u8 *pdu;
	size_t len;
	int ret;

	if (!count)
		return 0;
	pdu = kmalloc(ZTE_PON_OMCI_MAX_PDU, GFP_KERNEL);
	if (!pdu)
		return -ENOMEM;
	for (;;) {
		spin_lock_irqsave(&xpon->zte_omci_lock, flags);
		if (xpon->zte_rx_head != xpon->zte_rx_tail) {
			len = xpon->zte_omci_rx[xpon->zte_rx_tail].len;
			if (count < len) {
				spin_unlock_irqrestore(&xpon->zte_omci_lock, flags);
				ret = -EMSGSIZE;
				break;
			}
			memcpy(pdu, xpon->zte_omci_rx[xpon->zte_rx_tail].data, len);
			xpon->zte_rx_tail = (xpon->zte_rx_tail + 1) %
					    ARRAY_SIZE(xpon->zte_omci_rx);
			spin_unlock_irqrestore(&xpon->zte_omci_lock, flags);
			ret = copy_to_user(buf, pdu, len) ? -EFAULT : (int)len;
			break;
		}
		spin_unlock_irqrestore(&xpon->zte_omci_lock, flags);
		if (READ_ONCE(xpon->removing)) {
			ret = -ENODEV;
			break;
		}
		if (file->f_flags & O_NONBLOCK) {
			ret = -EAGAIN;
			break;
		}
		ret = wait_event_interruptible(xpon->zte_omci_wait,
			READ_ONCE(xpon->removing) ||
			READ_ONCE(xpon->zte_rx_head) != READ_ONCE(xpon->zte_rx_tail));
		if (ret)
			break;
	}
	kfree(pdu);
	return ret;
}

static int zx_xpon_zte_tx_omci(struct zx_xpon *xpon, const u8 *data,
				      unsigned int len)
{
	u8 *pdu;
	unsigned int body;
	int ret;

	if (len < 10 || len > ZTE_PON_OMCI_MAX_PDU + 4)
		return -EINVAL;
	if (data[3] == 0x0a) {
		body = 44;
		if (len != body && len != body + 4)
			return -EINVAL;
	} else if (data[3] == 0x0b) {
		body = 10U + get_unaligned_be16(data + 8);
		if (body > ZTE_PON_OMCI_MAX_PDU ||
		    (len != body && len != body + 4))
			return -EINVAL;
	} else {
		return -EINVAL;
	}
	pdu = kmalloc(body + 4, GFP_KERNEL);
	if (!pdu)
		return -ENOMEM;
	mutex_lock(&xpon->state_lock);
	if (xpon->removing)
		ret = -ENODEV;
	else if (!xpon->hw_initialized || xpon->onu_state != ZX_XGPON_O5 ||
		 !xpon->onu_id_valid)
		ret = -ENOLINK;
	else {
		memcpy(pdu, data, body);
		ret = zx_xpon_omci_xmit(xpon, pdu, body);
		if (!ret)
			xpon->stats.omci_tx++;
	}
	mutex_unlock(&xpon->state_lock);
	kfree(pdu);
	return ret;
}

static ssize_t zx_zte_write(struct file *file, const char __user *buf,
			    size_t count, loff_t *pos)
{
	struct zx_xpon *xpon = ((struct zx_zte_file *)file->private_data)->xpon;
	u8 *pdu;
	int ret;

	if (!(file->f_mode & FMODE_WRITE) || !capable(CAP_NET_ADMIN))
		return -EPERM;
	if (count < 10 || count > ZTE_PON_OMCI_MAX_PDU + 4)
		return -EINVAL;
	pdu = memdup_user(buf, count);
	if (IS_ERR(pdu))
		return PTR_ERR(pdu);
	ret = zx_xpon_zte_tx_omci(xpon, pdu, count);
	kfree(pdu);
	return ret ? ret : count;
}

static __poll_t zx_zte_poll(struct file *file, poll_table *wait)
{
	struct zx_xpon *xpon = ((struct zx_zte_file *)file->private_data)->xpon;
	__poll_t mask = 0;

	poll_wait(file, &xpon->zte_omci_wait, wait);
	if (READ_ONCE(xpon->removing))
		return EPOLLHUP | EPOLLERR;
	if (READ_ONCE(xpon->zte_rx_head) != READ_ONCE(xpon->zte_rx_tail))
		mask |= EPOLLIN | EPOLLRDNORM;
	if (file->f_mode & FMODE_WRITE)
		mask |= EPOLLOUT | EPOLLWRNORM;
	return mask;
}

static int zx_zte_parse_sn(const char *sn, u8 out[8])
{
	size_t len = strnlen(sn, 20);

	if (len == 16)
		return hex2bin(out, sn, 8);
	if (len != 12)
		return -EINVAL;
	memcpy(out, sn, 4);
	return hex2bin(out + 4, sn + 4, 4);
}

static int zx_zte_parse_regid(const char *str, u8 out[36])
{
	size_t len = strnlen(str, 76);

	memset(out, 0, 36);
	if (!len)
		return 0;
	if (len == 74 && str[0] == '0' && (str[1] == 'x' || str[1] == 'X'))
		return hex2bin(out, str + 2, 36);
	if (len > 36)
		return -EINVAL;
	memcpy(out, str, len);
	return 0;
}

static int zx_zte_config(struct zx_xpon *xpon, const struct zte_pon_config *cfg)
{
	struct zx_xpon_identity next;
	u8 sn[8], regid[36];
	enum airoha_xpon_mode mode;
	bool mode_changed = false;
	bool identity_changed = false;
	int ret = 0;

	if (cfg->flags & ~(ZTE_PON_CFG_F_SET_MODE | ZTE_PON_CFG_F_SET_CRED |
			   ZTE_PON_CFG_F_SET_TUNING | ZTE_PON_CFG_F_REREGISTER |
			   ZTE_PON_CFG_F_FORCE_REINIT | ZTE_PON_CFG_F_STOP_LASER))
		return -EOPNOTSUPP;
	if (cfg->flags & ZTE_PON_CFG_F_STOP_LASER) {
		if (cfg->flags != ZTE_PON_CFG_F_STOP_LASER)
			return -EINVAL;
		mutex_lock(&xpon->state_lock);
		if (xpon->removing)
			ret = -ENODEV;
		else if (!xpon->admin_disabled) {
			xpon->admin_disabled = true;
			if (xpon->hw_initialized)
				zx_xpon_hw_stop_locked(xpon);
			zx_xpon_ploam_reset_locked(xpon);
			xpon->zte_auth_state = 0xff;
			zx_xpon_sync_laser_locked(xpon);
			zx_xpon_update_service_carrier_locked(xpon);
		}
		mutex_unlock(&xpon->state_lock);
		return ret;
	}
	if ((cfg->flags & ZTE_PON_CFG_F_SET_TUNING) &&
	    (cfg->omci_tx_mode != 5 || cfg->omci_ik_mode > 2))
		return -EOPNOTSUPP;
	if (cfg->flags & ZTE_PON_CFG_F_SET_MODE) {
		if (cfg->pon_mode == ZTE_PON_MODE_XGPON)
			mode = AIROHA_XPON_MODE_XGPON;
		else if (cfg->pon_mode == ZTE_PON_MODE_XGSPON)
			mode = AIROHA_XPON_MODE_XGSPON;
		else
			return -EOPNOTSUPP;
	}
	if (cfg->flags & ZTE_PON_CFG_F_SET_CRED) {
		if (zx_zte_parse_sn(cfg->sn, sn) ||
		    zx_zte_parse_regid(cfg->regid, regid))
			return -EINVAL;
	}
	mutex_lock(&xpon->state_lock);
	if (xpon->removing) {
		ret = -ENODEV;
		goto out;
	}
	if (cfg->flags & ZTE_PON_CFG_F_SET_MODE) {
		ret = zx_xpon_set_mode_locked(xpon, mode);
		if (ret)
			goto out;
		mode_changed = xpon->active_mode_valid && xpon->active_mode != mode;
	}
	if (cfg->flags & ZTE_PON_CFG_F_SET_CRED) {
		next = xpon->identity.pending_identity;
		memcpy(next.serial_number, sn, sizeof(sn));
		next.serial_configured = true;
		next.serial_source = "zte-pon";
		memcpy(next.registration_id, regid, sizeof(regid));
		next.registration_id_configured = true;
		xpon->identity.pending_identity = next;
		identity_changed = !xpon->identity.active_identity.serial_configured ||
			memcmp(xpon->identity.active_identity.serial_number, sn, sizeof(sn)) ||
			memcmp(xpon->identity.active_identity.registration_id,
			       regid, sizeof(regid));
		if (!xpon->hw_initialized) {
			xpon->identity.active_identity = next;
		} else if (xpon->onu_state <= ZX_XGPON_O2_3) {
			xpon->identity.active_identity = next;
			zx_xpon_hw_set_sn(xpon, sn);
			zx_xpon_hw_set_reg_id(xpon, regid);
			if (xpon->keys.pon_tag_valid)
				zx_xpon_keys_derive_from_regid(xpon,
						       xpon->keys.pon_tag);
			identity_changed = false;
		}
	}
	if (mode_changed || (xpon->hw_initialized && identity_changed) ||
	    xpon->admin_disabled ||
	    (cfg->flags & (ZTE_PON_CFG_F_REREGISTER |
			   ZTE_PON_CFG_F_FORCE_REINIT))) {
		xpon->admin_disabled = false;
		if (xpon->hw_initialized)
			zx_xpon_hw_stop_locked(xpon);
		zx_xpon_ploam_reset_locked(xpon);
		xpon->active_mode = xpon->configured_mode;
		xpon->identity.active_identity = xpon->identity.pending_identity;
		xpon->zte_auth_state = 0xff;
		zx_xpon_sync_laser_locked(xpon);
		mod_delayed_work(system_wq, &xpon->poll_work, 0);
	}
	if (cfg->flags & ZTE_PON_CFG_F_SET_TUNING)
		xpon->zte_ik_mode = cfg->omci_ik_mode;
out:
	mutex_unlock(&xpon->state_lock);
	memzero_explicit(sn, sizeof(sn));
	memzero_explicit(regid, sizeof(regid));
	return ret;
}

static int zx_zte_datapath(struct zx_xpon *xpon, const struct zte_pon_datapath *dp)
{
	struct zx_xpon_data_path_entry *entries;
	unsigned long flags;
	unsigned int i;
	int ret;

	if (dp->count > ZTE_PON_MAX_FLOWS || dp->service_ready > 1)
		return -EINVAL;
	entries = kcalloc(dp->count ?: 1, sizeof(*entries), GFP_KERNEL);
	if (!entries)
		return -ENOMEM;
	for (i = 0; i < dp->count; i++) {
		const struct zte_pon_flow *f = &dp->flows[i];

		if (f->vlan_act != ZTE_PON_VLAN_PASS || f->aes_enable ||
		    f->uni_vid != f->ani_vid ||
		    !f->pbit_mask || f->gem_id == 0xffff ||
		    (f->multicast ? (f->alloc_id != 0 && f->alloc_id != 0xffff) :
		     f->alloc_id > 0x3fff) ||
		    f->uni_vid == ZTE_PON_VLAN_UNTAGGED ||
		    (f->uni_vid > 4094 && f->uni_vid != ZTE_PON_VLAN_UNSPEC)) {
			ret = -EOPNOTSUPP;
			goto out;
		}
		/* OMCI uses zero for multicast; the native driver uses 0xffff. */
		entries[i].alloc_id = f->multicast ? 0xffff : f->alloc_id;
		entries[i].gem_id = f->gem_id;
		entries[i].vlan_id = f->uni_vid;
		entries[i].pbit_mask = f->pbit_mask;
		entries[i].multicast = !!f->multicast;
	}
	mutex_lock(&xpon->state_lock);
	if (xpon->removing)
		ret = -ENODEV;
	else if (!dp->count) {
		zx_xpon_data_path_on_epoch_reset_locked(xpon);
		xpon->service_ready = false;
		ret = 0;
	} else if (!xpon->hw_initialized || xpon->onu_state != ZX_XGPON_O5) {
		ret = -ENOLINK;
	} else {
		ret = zx_xpon_zte_apply_flows_locked(xpon, entries, dp->count);
		if (ret == -EAGAIN) {
			spin_lock_irqsave(&xpon->data_path.lock, flags);
			memcpy(xpon->data_path.pending_entries, entries,
			       dp->count * sizeof(*entries));
			xpon->data_path.pending_count = dp->count;
			spin_unlock_irqrestore(&xpon->data_path.lock, flags);
			ret = 0;
		}
		if (!ret) {
			xpon->service_ready = !!dp->service_ready;
			zx_xpon_update_service_carrier_locked(xpon);
		}
	}
	mutex_unlock(&xpon->state_lock);
out:
	kfree(entries);
	return ret;
}

static long zx_zte_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	struct zx_xpon *xpon = ((struct zx_zte_file *)file->private_data)->xpon;
	void __user *uarg = (void __user *)arg;
	struct zte_pon_info info = {};
	struct zte_pon_config *cfg;
	struct zte_pon_datapath *dp;
	struct zte_pon_msk msk;
	u32 state;
	int ret;

	if (READ_ONCE(xpon->removing))
		return -ENODEV;
	if (cmd == ZTE_PON_IOC_GET_INFO) {
		mutex_lock(&xpon->state_lock);
		info.abi_version = ZTE_PON_ABI_VERSION;
		info.pon_mode = xpon->configured_mode == AIROHA_XPON_MODE_XGSPON ?
			ZTE_PON_MODE_XGSPON : ZTE_PON_MODE_XGPON;
		info.onu_state = xpon->onu_state;
		info.initialized = xpon->hw_initialized;
		info.tx_enabled = xpon->tx_armed;
		info.rx_los = !xpon->optical_signal;
		info.cdr_locked = xpon->phy_ready;
		info.pll_locked = xpon->phy_ready;
		info.ds_synced = xpon->xgtc_sync;
		info.keys_derived = xpon->keys.keys_derived;
		info.omci_mic_verified = 1;
		info.service_ready = xpon->service_ready;
		info.loid_auth_status = xpon->zte_auth_state;
		info.onu_id = xpon->onu_id;
		info.flow_count = xpon->data_path.count;
		info.eqd = xpon->eqd;
		info.state_seq = xpon->zte_state_seq;
		info.ploam_rx_cnt = xpon->stats.ploamd_rx;
		info.ploam_tx_cnt = xpon->stats.ploamu_tx;
		info.omci_rx_cnt = xpon->stats.omci_rx;
		info.omci_tx_cnt = xpon->stats.omci_tx;
		if (xpon->identity.pending_identity.serial_configured)
			bin2hex(info.sn, xpon->identity.pending_identity.serial_number, 8);
		info.omci_tx_mode = 5;
		info.omci_ik_mode = xpon->zte_ik_mode;
		mutex_unlock(&xpon->state_lock);
		return copy_to_user(uarg, &info, sizeof(info)) ? -EFAULT : 0;
	}
	/* ponctl configures the device through a read-only descriptor. */
	if (!capable(CAP_NET_ADMIN) ||
	    (cmd != ZTE_PON_IOC_SET_CONFIG && !(file->f_mode & FMODE_WRITE)))
		return -EPERM;
	switch (cmd) {
	case ZTE_PON_IOC_SET_CONFIG:
		cfg = memdup_user(uarg, sizeof(*cfg));
		if (IS_ERR(cfg))
			return PTR_ERR(cfg);
		ret = zx_zte_config(xpon, cfg);
		memzero_explicit(cfg, sizeof(*cfg));
		kfree(cfg);
		return ret;
	case ZTE_PON_IOC_SET_MSK:
		if (copy_from_user(&msk, uarg, sizeof(msk)))
			return -EFAULT;
		if (msk.ik_mode > ZTE_PON_IK_AFTER_TWO_TX) {
			ret = -EINVAL;
		} else {
			mutex_lock(&xpon->state_lock);
			ret = xpon->hw_initialized && !xpon->removing ? 0 : -ENOLINK;
			if (!ret)
				zx_xpon_keys_derive_from_msk_deferred(xpon, msk.msk,
							    msk.ik_mode);
			mutex_unlock(&xpon->state_lock);
		}
		memzero_explicit(&msk, sizeof(msk));
		return ret;
	case ZTE_PON_IOC_SET_DATAPATH:
		dp = memdup_user(uarg, sizeof(*dp));
		if (IS_ERR(dp))
			return PTR_ERR(dp);
		ret = zx_zte_datapath(xpon, dp);
		kfree(dp);
		return ret;
	case ZTE_PON_IOC_SET_AUTH_STATE:
		if (copy_from_user(&state, uarg, sizeof(state)))
			return -EFAULT;
		if (state != 0xff && state > 4)
			return -EINVAL;
		mutex_lock(&xpon->state_lock);
		ret = xpon->removing ? -ENODEV : 0;
		if (!ret)
			xpon->zte_auth_state = state;
		mutex_unlock(&xpon->state_lock);
		return ret;
	default:
		return -ENOTTY;
	}
}

static const struct file_operations zx_zte_fops = {
	.owner = THIS_MODULE,
	.open = zx_zte_open,
	.release = zx_zte_release,
	.read = zx_zte_read,
	.write = zx_zte_write,
	.poll = zx_zte_poll,
	.unlocked_ioctl = zx_zte_ioctl,
	.compat_ioctl = compat_ptr_ioctl,
	.llseek = noop_llseek,
};

int zx_xpon_zte_register(struct zx_xpon *xpon)
{
	int ret;

	spin_lock_init(&xpon->zte_omci_lock);
	init_waitqueue_head(&xpon->zte_omci_wait);
	init_completion(&xpon->zte_closed);
	atomic_set(&xpon->zte_users, 0);
	atomic_set(&xpon->zte_writer, 0);
	xpon->zte_auth_state = 0xff;
	xpon->zte_ik_mode = ZTE_PON_IK_AFTER_NEXT_TX;
	xpon->zte_miscdev.minor = MISC_DYNAMIC_MINOR;
	xpon->zte_miscdev.name = "zte-pon";
	xpon->zte_miscdev.fops = &zx_zte_fops;
	xpon->zte_miscdev.parent = xpon->dev;
	ret = misc_register(&xpon->zte_miscdev);
	if (!ret)
		xpon->zte_misc_registered = true;
	return ret;
}

void zx_xpon_zte_unregister(struct zx_xpon *xpon)
{
	if (!xpon->zte_misc_registered)
		return;
	mutex_lock(&xpon->state_lock);
	xpon->removing = true;
	mutex_unlock(&xpon->state_lock);
	wake_up_interruptible(&xpon->zte_omci_wait);
	misc_deregister(&xpon->zte_miscdev);
	xpon->zte_misc_registered = false;
	if (atomic_read(&xpon->zte_users))
		wait_for_completion(&xpon->zte_closed);
}
