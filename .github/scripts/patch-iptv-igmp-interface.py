#!/usr/bin/env python3
"""Apply local zte-iptv-msd diagnostics and IGMP fixes at build time."""

from pathlib import Path


source = Path("package/zte/zte-iptv-msd/src/zte_iptv_msd.c")
init = Path("package/zte/zte-iptv-msd/files/zte-iptv-msd.init")
config = Path("package/zte/zte-iptv-msd/files/zte-iptv-msd.config")

c = source.read_text()
sh = init.read_text()
uci = config.read_text()


def replace_once(text: str, old: str, new: str, label: str) -> str:
    if new in text:
        return text
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"Expected exactly one {label} anchor; found {count}")
    return text.replace(old, new, 1)


c = replace_once(
    c,
    "\tint mcast_fd;\n\tint fcc_rtp_fd;",
    "\tint mcast_fd;\n\tint igmp_fd;\n\tint fcc_rtp_fd;",
    "hub IGMP fd field",
)
c = replace_once(
    c,
    "\tchar mcast_ifname[IFNAMSIZ];\n\tint mcast_ifindex;\n\tchar ucast_ifname[IFNAMSIZ];",
    "\tchar mcast_ifname[IFNAMSIZ];\n\tint mcast_ifindex;\n"
    "\tchar igmp_ifname[IFNAMSIZ];\n\tint igmp_ifindex;\n"
    "\tchar ucast_ifname[IFNAMSIZ];",
    "context IGMP interface fields",
)
c = replace_once(
    c,
    "\tif (ctx->mcast_ifname[0])\n\t\tctx->mcast_ifindex = (int)if_nametoindex(ctx->mcast_ifname);\n"
    "\tif (ctx->ucast_ifname[0]) {",
    "\tif (ctx->mcast_ifname[0])\n\t\tctx->mcast_ifindex = (int)if_nametoindex(ctx->mcast_ifname);\n"
    "\tif (ctx->igmp_ifname[0])\n\t\tctx->igmp_ifindex = (int)if_nametoindex(ctx->igmp_ifname);\n"
    "\tif (ctx->ucast_ifname[0]) {",
    "refresh IGMP interface index",
)
c = replace_once(
    c,
    '''\t\t\t"\\\"mcast_iface\\\":\\\"%s\\\",\\\"ucast_iface\\\":\\\"%s\\\","''',
    '''\t\t\t"\\\"mcast_iface\\\":\\\"%s\\\",\\\"igmp_iface\\\":\\\"%s\\\",\\\"ucast_iface\\\":\\\"%s\\\","''',
    "IGMP interface status JSON field",
)
c = replace_once(
    c,
    "\t\t\tctx->mcast_ifname, ctx->ucast_ifname,\n",
    "\t\t\tctx->mcast_ifname, ctx->igmp_ifname, ctx->ucast_ifname,\n",
    "IGMP interface status JSON value",
)
c = replace_once(
    c,
    'syslog(LOG_INFO, "Started zte-iptv-msd on %s:%u (mcast=%s ucast=%s ring=%zuKiB precache=%zuKiB fcc=%d rtsp=%d)",',
    'syslog(LOG_INFO, "Started zte-iptv-msd on %s:%u (mcast=%s igmp=%s ucast=%s ring=%zuKiB precache=%zuKiB fcc=%d rtsp=%d)",',
    "IGMP startup log format",
)
c = replace_once(
    c,
    "\t       ctx.mcast_ifname[0] ? ctx.mcast_ifname : \"any\",\n"
    "\t       ctx.ucast_ifname[0] ? ctx.ucast_ifname : \"any\",",
    "\t       ctx.mcast_ifname[0] ? ctx.mcast_ifname : \"any\",\n"
    "\t       ctx.igmp_ifname[0] ? ctx.igmp_ifname : \"same\",\n"
    "\t       ctx.ucast_ifname[0] ? ctx.ucast_ifname : \"any\",",
    "IGMP startup log interface value",
)

# Keep FCC responses observable even when the server uses an FMT that this
# client does not yet interpret. The bounded hex dump is enough to decode the
# RTCP header and vendor FCI without flooding logs with a large UDP payload.
c = replace_once(
    c,
    "\t\tuint8_t fmt = buf[0] & 0x1fU;\n\n\t\tif (fmt == 3U && n >= 20 && h->fcc_redirects < 3) {",
    "\t\tuint8_t fmt = buf[0] & 0x1fU;\n"
    "\t\tchar dump[3U * 128U + 1U];\n"
    "\t\tchar group_ip[INET_ADDRSTRLEN], server_ip[INET_ADDRSTRLEN];\n"
    "\t\tsize_t dump_len = (size_t)n < 128U ? (size_t)n : 128U;\n"
    "\t\tchar *dump_p = dump;\n"
    "\t\tfor (size_t j = 0; j < dump_len; j++)\n"
    "\t\t\tdump_p += snprintf(dump_p, (size_t)(dump + sizeof(dump) - dump_p), \"%02x%s\",\n"
    "\t\t\t\t\t  buf[j], j + 1U == dump_len ? \"\" : \" \");\n"
    "\t\t*dump_p = '\\0';\n"
    "\t\tuint16_t rtcp_words = (uint16_t)(((uint16_t)buf[2] << 8) | buf[3]);\n"
    "\t\t(void)inet_ntop(AF_INET, &h->mcast_addr, group_ip, sizeof(group_ip));\n"
    "\t\t(void)inet_ntop(AF_INET, &h->fcc_srv_addr, server_ip, sizeof(server_ip));\n"
    "\t\tsyslog(LOG_NOTICE, \"FCC RTCP rx group=%s:%u server=%s:%u bytes=%zd version=%u padding=%u fmt=%u pt=%u rtcp_len=%u raw[0:%zu]=%s\",\n"
    "\t\t       group_ip, (unsigned int)h->mcast_port,\n"
    "\t\t       server_ip, (unsigned int)h->fcc_srv_port, n,\n"
    "\t\t       (unsigned int)(buf[0] >> 6), (unsigned int)((buf[0] >> 5) & 1U),\n"
    "\t\t       (unsigned int)fmt, (unsigned int)buf[1],\n"
    "\t\t       (unsigned int)(rtcp_words + 1U) * 4U, dump_len, dump);\n\n"
    "\t\tif (fmt == 3U && n >= 20 && h->fcc_redirects < 3) {",
    "FCC RTCP response diagnostic log",
)

# Match rtp2httpd's Telecom FCC request: its FCI client-port field is populated
# from the signal/RTCP socket (the odd port in the media/signal pair), not the
# RTP media socket (the even port).
c = replace_once(
    c,
    "\th->fcc_cli_port = base_port;",
    "\th->fcc_cli_port = (uint16_t)(base_port + 1U);",
    "FCC request client signal port",
)

join_helper = '''static int hub_join_igmp_control(struct channel_hub *h)
{
	struct ip_mreqn mr;
	int fd;

	if (!h->ctx->igmp_ifname[0] || h->ctx->igmp_ifindex <= 0 ||
	    h->ctx->igmp_ifindex == h->ctx->mcast_ifindex)
		return 0;
	if (h->igmp_fd >= 0)
		return 0;

	fd = socket(AF_INET, SOCK_DGRAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
	if (fd < 0)
		goto fail;
	if (setsockopt(fd, SOL_SOCKET, SO_BINDTODEVICE, h->ctx->igmp_ifname,
		       (socklen_t)strlen(h->ctx->igmp_ifname)) < 0) {
		close(fd);
		goto fail;
	}

	memset(&mr, 0, sizeof(mr));
	mr.imr_multiaddr = h->mcast_addr;
	mr.imr_ifindex = h->ctx->igmp_ifindex;
	if (setsockopt(fd, IPPROTO_IP, IP_ADD_MEMBERSHIP, &mr, sizeof(mr)) < 0) {
		close(fd);
		goto fail;
	}
	h->igmp_fd = fd;
	return 0;

fail:
	syslog(LOG_WARNING, "IGMP join for %s:%u on %s failed: %s",
	       inet_ntoa(h->mcast_addr), (unsigned int)h->mcast_port,
	       h->ctx->igmp_ifname, strerror(errno));
	return -1;
}

'''
c = replace_once(
    c,
    "static int hub_join_multicast(struct channel_hub *h)\n{",
    join_helper + "static int hub_join_multicast(struct channel_hub *h)\n{",
    "IGMP control join helper insertion",
)
c = replace_once(
    c,
    "\th->mcast_joined = true;\n\tif (h->ctx->rejoin_sec > 0)",
    "\th->mcast_joined = true;\n"
    "\tif (hub_join_igmp_control(h) < 0)\n"
    "\t\tsyslog(LOG_WARNING, \"Continuing with multicast receive interface only\");\n"
    "\tif (h->ctx->rejoin_sec > 0)",
    "join IGMP control interface",
)
c = replace_once(
    c,
    "\th->mcast_fd = -1;\n\th->fcc_rtp_fd = -1;",
    "\th->mcast_fd = -1;\n\th->igmp_fd = -1;\n\th->fcc_rtp_fd = -1;",
    "hub IGMP fd initialization",
)
c = replace_once(
    c,
    "\tif (h->mcast_fd >= 0) {\n\t\t(void)epoll_ctl(h->ctx->ep_fd, EPOLL_CTL_DEL, h->mcast_fd, NULL);\n"
    "\t\tclose(h->mcast_fd);\n\t\th->mcast_fd = -1;\n\t}\n\tfree(h->ring);",
    "\tif (h->mcast_fd >= 0) {\n\t\t(void)epoll_ctl(h->ctx->ep_fd, EPOLL_CTL_DEL, h->mcast_fd, NULL);\n"
    "\t\tclose(h->mcast_fd);\n\t\th->mcast_fd = -1;\n\t}\n"
    "\tif (h->igmp_fd >= 0) {\n\t\tclose(h->igmp_fd);\n\t\th->igmp_fd = -1;\n\t}\n\tfree(h->ring);",
    "close IGMP control socket",
)
c = replace_once(
    c,
    "\t\t\t(void)setsockopt(h->mcast_fd, IPPROTO_IP, MCAST_LEAVE_GROUP, &gr, sizeof(gr));\n"
    "\t\t\t(void)setsockopt(h->mcast_fd, IPPROTO_IP, MCAST_JOIN_GROUP, &gr, sizeof(gr));\n"
    "\t\t\th->next_rejoin_ms = now + (uint64_t)ctx->rejoin_sec * 1000ULL;",
    "\t\t\t(void)setsockopt(h->mcast_fd, IPPROTO_IP, MCAST_LEAVE_GROUP, &gr, sizeof(gr));\n"
    "\t\t\t(void)setsockopt(h->mcast_fd, IPPROTO_IP, MCAST_JOIN_GROUP, &gr, sizeof(gr));\n"
    "\t\t\tif (h->igmp_fd >= 0) {\n"
    "\t\t\t\tstruct ip_mreqn mr;\n"
    "\t\t\t\tmemset(&mr, 0, sizeof(mr));\n"
    "\t\t\t\tmr.imr_multiaddr = h->mcast_addr;\n"
    "\t\t\t\tmr.imr_ifindex = ctx->igmp_ifindex;\n"
    "\t\t\t\t(void)setsockopt(h->igmp_fd, IPPROTO_IP, IP_DROP_MEMBERSHIP, &mr, sizeof(mr));\n"
    "\t\t\t\tif (setsockopt(h->igmp_fd, IPPROTO_IP, IP_ADD_MEMBERSHIP, &mr, sizeof(mr)) < 0)\n"
    "\t\t\t\t\tsyslog(LOG_WARNING, \"IGMP rejoin on %s failed: %s\", ctx->igmp_ifname, strerror(errno));\n"
    "\t\t\t}\n"
    "\t\t\th->next_rejoin_ms = now + (uint64_t)ctx->rejoin_sec * 1000ULL;",
    "periodic IGMP control rejoin",
)
c = replace_once(
    c,
    '\twhile ((opt = getopt(argc, argv, "b:p:m:u:R:P:B:c:j:F:T:U:k:s:C:DNXh")) != -1) {',
    '\twhile ((opt = getopt(argc, argv, "b:p:m:u:g:R:P:B:c:j:F:T:U:k:s:C:DNXh")) != -1) {',
    "IGMP interface command-line option",
)
c = replace_once(
    c,
    "\t\tcase 'u':\n\t\t\tsnprintf(ctx.ucast_ifname, sizeof(ctx.ucast_ifname), \"%s\", optarg);\n\t\t\tbreak;\n\t\tcase 'R':",
    "\t\tcase 'u':\n\t\t\tsnprintf(ctx.ucast_ifname, sizeof(ctx.ucast_ifname), \"%s\", optarg);\n\t\t\tbreak;\n"
    "\t\tcase 'g':\n\t\t\tsnprintf(ctx.igmp_ifname, sizeof(ctx.igmp_ifname), \"%s\", optarg);\n\t\t\tbreak;\n\t\tcase 'R':",
    "IGMP interface argument parser",
)
c = replace_once(
    c,
    '"Usage: %s [-b ip] [-p port] [-m mcast_if] [-u ucast_if] [-R ring_kb]',
    '"Usage: %s [-b ip] [-p port] [-m mcast_if] [-u ucast_if] [-g igmp_if] [-R ring_kb]',
    "IGMP usage text",
)

sh = replace_once(
    sh,
    "\tlocal enabled port bind_scope mcast_tok ucast_tok mcast_dev=\"\" ucast_dev=\"\"",
    "\tlocal enabled port bind_scope mcast_tok ucast_tok igmp_tok igmp_ver"
    " mcast_dev=\"\" ucast_dev=\"\" igmp_dev=\"\"",
    "init IGMP locals",
)
sh = replace_once(
    sh,
    "\tconfig_get mcast_tok main mcast_iface \"auto\"\n\tconfig_get ucast_tok main ucast_iface \"auto\"",
    "\tconfig_get mcast_tok main mcast_iface \"auto\"\n"
    "\tconfig_get ucast_tok main ucast_iface \"auto\"\n"
    "\tconfig_get igmp_tok main igmp_iface \"\"\n"
    "\tconfig_get igmp_ver main igmp_version \"3\"",
    "read IGMP UCI options",
)
sh = replace_once(
    sh,
    "\tif [ -z \"$ucast_dev\" ] && [ \"$auto_ucast\" -eq 0 ] && [ -n \"$mcast_dev\" ]; then\n"
    "\t\tucast_dev=\"$mcast_dev\"\n\tfi\n\n\tif [ -z \"$mcast_dev\" ] && [ -z \"$ucast_dev\" ]; then",
    "\tif [ -z \"$ucast_dev\" ] && [ \"$auto_ucast\" -eq 0 ] && [ -n \"$mcast_dev\" ]; then\n"
    "\t\tucast_dev=\"$mcast_dev\"\n\tfi\n"
    "\tif [ -z \"$igmp_tok\" ]; then igmp_tok=\"$mcast_tok\"; fi\n"
    "\tif [ \"$igmp_tok\" = \"auto\" ]; then\n"
    "\t\tigmp_dev=\"$mcast_dev\"\n"
    "\telse\n"
    "\t\tigmp_dev=\"$(resolve_dev_from_token \"$igmp_tok\" || true)\"\n"
    "\tfi\n"
    "\tif [ -z \"$igmp_dev\" ]; then\n"
    "\t\tigmp_dev=\"$mcast_dev\"\n"
    "\t\tlogger -t zte-iptv-msd -p daemon.warn \"IGMP interface unavailable; falling back to multicast interface\"\n"
    "\tfi\n\n\tif [ -z \"$mcast_dev\" ] && [ -z \"$ucast_dev\" ]; then",
    "resolve IGMP interface",
)
rp_anchor = (
    '\tfor d in default "$mcast_dev" "$ucast_dev"; do\n'
    '\t\t[ -n "$d" ] && [ -w "/proc/sys/net/ipv4/conf/$d/rp_filter" ] && \\\n'
    '\t\t\techo 0 > "/proc/sys/net/ipv4/conf/$d/rp_filter" 2>/dev/null || true\n'
    '\tdone\n'
)
rp_new = (
    '\tfor d in default "$mcast_dev" "$ucast_dev" "$igmp_dev"; do\n'
    '\t\t[ -n "$d" ] && [ -w "/proc/sys/net/ipv4/conf/$d/rp_filter" ] && \\\n'
    '\t\t\techo 0 > "/proc/sys/net/ipv4/conf/$d/rp_filter" 2>/dev/null || true\n'
    '\tdone\n'
    '\tcase "$igmp_ver" in\n'
    '\t\t2|3) [ -w "/proc/sys/net/ipv4/conf/$igmp_dev/force_igmp_version" ] && \\\n'
    '\t\t\techo "$igmp_ver" > "/proc/sys/net/ipv4/conf/$igmp_dev/force_igmp_version" 2>/dev/null || true ;;\n'
    '\t\t*) logger -t zte-iptv-msd -p daemon.warn "Invalid IGMP version $igmp_ver; kernel default retained" ;;\n'
    '\tesac\n'
)
sh = replace_once(sh, rp_anchor, rp_new, "IGMP sysctl setup")
sh = replace_once(
    sh,
    '\t[ -n "$mcast_dev" ] && procd_append_param command -m "$mcast_dev"\n'
    '\t[ -n "$ucast_dev" ] && procd_append_param command -u "$ucast_dev"',
    '\t[ -n "$mcast_dev" ] && procd_append_param command -m "$mcast_dev"\n'
    '\t[ -n "$ucast_dev" ] && procd_append_param command -u "$ucast_dev"\n'
    '\t[ -n "$igmp_dev" ] && procd_append_param command -g "$igmp_dev"',
    "pass IGMP interface to daemon",
)

uci = replace_once(
    uci,
    "\toption mcast_iface 'auto'\n\toption ucast_iface 'auto'\n",
    "\toption mcast_iface 'auto'\n\toption ucast_iface 'auto'\n"
    "\toption igmp_iface 'zte_iptv_wan'\n\toption igmp_version '2'\n",
    "default IGMP UCI options",
)

source.write_text(c)
init.write_text(sh)
config.write_text(uci)
