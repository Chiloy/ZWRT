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


sh = replace_once(
    sh,
    'NFT_HOOK_IN="/usr/share/nftables.d/chain-prepend/input/21-zte-iptv-msd.nft"',
    'NFT_HOOK_IN="/usr/share/nftables.d/chain-pre/input/21-zte-iptv-msd.nft"',
    "fw4 input hook directory",
)
sh = replace_once(
    sh,
    "mkdir -p /usr/share/nftables.d/chain-prepend/input",
    "mkdir -p /usr/share/nftables.d/chain-pre/input",
    "create fw4 input hook directory",
)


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
if "FCC RTCP rx group=%s:%u server=%s:%u" not in c:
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

fcc_response_old = '''		if (fmt == 3U && n >= 20 && h->fcc_redirects < 3) {
			/* FMT=3: FCC Server Redirect / Response */
			uint8_t result = buf[12];
			if (result != 0 && result != 1) {
				/* Rejected -> fallback immediately to multicast */
				hub_close_fcc(h, false);
				h->fcc_st = FCC_MCAST_ACTIVE;
				(void)hub_join_multicast(h);
				return;
			}
			uint16_t new_sig_port = (uint16_t)(((uint16_t)buf[14] << 8) | buf[15]);
			struct in_addr new_ip;
			memcpy(&new_ip.s_addr, &buf[16], 4);
			if (new_ip.s_addr != 0 && new_ip.s_addr != h->fcc_srv_addr.s_addr) {
				h->fcc_srv_addr = new_ip;
				if (new_sig_port > 0)
					h->fcc_srv_port = new_sig_port;
				h->fcc_redirects++;
				h->fcc_fallback_ms = mono_ms() + 450ULL;
				hub_send_fcc_request(h);
			}
		} else if (fmt == 4U) {
			/* FMT=4: Sync Notification -> Join multicast group now! */
			h->fcc_st = FCC_SYNCING;
			(void)hub_join_multicast(h);
		}
'''
fcc_response_new = '''		if (fmt == 3U) {
			/* Telecom/ZTE FMT=3 FCI (36 bytes): result, action, signal/media
			 * ports, reserved, redirect IP, valid time and bitrates. */
			if (n < 36 || h->fcc_st != FCC_REQ_SENT)
				continue;
			uint8_t result = buf[12];
			uint8_t action = buf[13];
			uint16_t sig_port = (uint16_t)(((uint16_t)buf[14] << 8) | buf[15]);
			uint16_t media_port = (uint16_t)(((uint16_t)buf[16] << 8) | buf[17]);
			struct in_addr server_ip = h->fcc_srv_addr;
			memcpy(&server_ip.s_addr, &buf[20], 4);
			if (server_ip.s_addr == 0)
				server_ip = h->fcc_srv_addr;
			char server_text[INET_ADDRSTRLEN];
			(void)inet_ntop(AF_INET, &server_ip, server_text, sizeof(server_text));
			syslog(LOG_NOTICE, "FCC FMT=3 fields result=%u action=%u signal_port=%u media_port=%u server=%s valid_time=%u speed=%u speed_after_sync=%u",
			       (unsigned int)result, (unsigned int)action,
			       (unsigned int)sig_port, (unsigned int)media_port, server_text,
			       (unsigned int)(((uint32_t)buf[24] << 24) | ((uint32_t)buf[25] << 16) | ((uint32_t)buf[26] << 8) | buf[27]),
			       (unsigned int)(((uint32_t)buf[28] << 24) | ((uint32_t)buf[29] << 16) | ((uint32_t)buf[30] << 8) | buf[31]),
			       (unsigned int)(((uint32_t)buf[32] << 24) | ((uint32_t)buf[33] << 16) | ((uint32_t)buf[34] << 8) | buf[35]));
			if (result != 0) {
				syslog(LOG_WARNING, "FCC server rejected request result=%u; falling back to multicast", (unsigned int)result);
				hub_close_fcc(h, false);
				h->fcc_st = FCC_MCAST_ACTIVE;
				(void)hub_join_multicast(h);
				continue;
			}
			if (action == 3U) {
				if (h->fcc_redirects >= 3) {
					syslog(LOG_WARNING, "FCC redirect limit reached; falling back to multicast");
					hub_close_fcc(h, false);
					h->fcc_st = FCC_MCAST_ACTIVE;
					(void)hub_join_multicast(h);
					continue;
				}
				h->fcc_srv_addr = server_ip;
				if (sig_port > 0)
					h->fcc_srv_port = sig_port;
				h->fcc_redirects++;
				h->fcc_fallback_ms = mono_ms() + h->fcc_wait_ms;
				syslog(LOG_NOTICE, "FCC redirect #%d to %s:%u", h->fcc_redirects,
				       server_text, (unsigned int)h->fcc_srv_port);
				hub_send_fcc_request(h);
				continue;
			}
			if (action == 1U) {
				syslog(LOG_NOTICE, "FCC server says unicast is not needed; joining multicast");
				hub_close_fcc(h, false);
				h->fcc_st = FCC_MCAST_ACTIVE;
				(void)hub_join_multicast(h);
				continue;
			}
			if (action == 2U) {
				struct sockaddr_in kick = {
					.sin_family = AF_INET,
					.sin_addr = server_ip,
				};
				if (media_port > 0) {
					kick.sin_port = htons(media_port);
					(void)sendto(h->fcc_rtcp_fd, NULL, 0, MSG_DONTWAIT,
						     (struct sockaddr *)&kick, sizeof(kick));
				}
				if (sig_port > 0) {
					kick.sin_port = htons(sig_port);
					(void)sendto(h->fcc_rtcp_fd, NULL, 0, MSG_DONTWAIT,
						     (struct sockaddr *)&kick, sizeof(kick));
				}
				h->fcc_srv_addr = server_ip;
				if (sig_port > 0)
					h->fcc_srv_port = sig_port;
				h->fcc_st = FCC_UNICAST;
				h->fcc_start_ms = mono_ms();
				syslog(LOG_NOTICE, "FCC accepted unicast burst from %s media_port=%u signal_port=%u",
				       server_text, (unsigned int)media_port, (unsigned int)sig_port);
				continue;
			}
			syslog(LOG_WARNING, "FCC unsupported response action=%u; falling back to multicast", (unsigned int)action);
			hub_close_fcc(h, false);
			h->fcc_st = FCC_MCAST_ACTIVE;
			(void)hub_join_multicast(h);
		} else if (fmt == 4U) {
			/* FMT=4: Sync Notification -> Join multicast group now! */
			h->fcc_st = FCC_SYNCING;
			(void)hub_join_multicast(h);
		}
'''
if fcc_response_new not in c:
    c = replace_once(c, fcc_response_old, fcc_response_new, "Telecom FMT=3 redirect and unicast handling")

c = replace_once(
    c,
    "\tuint16_t fcc_cli_port;\n",
    "\tuint16_t fcc_cli_port;\n"
    "\tuint8_t fcc_client_port_mode;\n"
    "\tuint8_t fcc_request_repeats;\n"
    "\tuint32_t fcc_wait_ms;\n"
    "\tbool fcc_default_route;\n",
    "runtime FCC experiment fields",
)
c = replace_once(
    c,
    "\t/* Telecom / ZTE / Huawei FCC Request: RTCP PT=205, FMT=2 (24 bytes) */\n"
    "\tuint8_t pkt[24];",
    "\t/* Telecom / ZTE FCC request: RTCP PT=205, FMT=2 (40 bytes). */\n"
    "\tuint8_t pkt[40];",
    "FCC request packet length",
)
c = replace_once(
    c,
    "\tpkt[3] = 5;          /* 5 dwords = 24 bytes */",
    "\tpkt[3] = 9;          /* 9 dwords = 40 bytes */",
    "FCC request RTCP length field",
)
fcc_send_once = "\t(void)sendto(h->fcc_rtcp_fd, pkt, sizeof(pkt), MSG_DONTWAIT,\n"
fcc_send_once += "\t\t     (struct sockaddr *)&dst, sizeof(dst));"
fcc_send_repeat = "\tfor (uint8_t i = 0; i < h->fcc_request_repeats; i++) {\n"
fcc_send_repeat += "\t\tssize_t sent = sendto(h->fcc_rtcp_fd, pkt, sizeof(pkt), MSG_DONTWAIT,\n"
fcc_send_repeat += "\t\t\t\t      (struct sockaddr *)&dst, sizeof(dst));\n"
fcc_send_repeat += "\t\tif (sent != (ssize_t)sizeof(pkt)) {\n"
fcc_send_repeat += "\t\t\tsyslog(LOG_WARNING, \"FCC request send failed group=%s:%u: %s\",\n"
fcc_send_repeat += "\t\t\t       inet_ntoa(h->mcast_addr), (unsigned int)h->mcast_port,\n"
fcc_send_repeat += "\t\t\t       sent < 0 ? strerror(errno) : \"short UDP send\");\n"
fcc_send_repeat += "\t\t\tbreak;\n\t\t}\n\t}"
fcc_send_diagnostic = "\tchar dump[3U * sizeof(pkt) + 1U];\n"
fcc_send_diagnostic += "\tchar group_ip[INET_ADDRSTRLEN], server_ip[INET_ADDRSTRLEN];\n"
fcc_send_diagnostic += "\tsize_t dump_len = sizeof(pkt);\n\tchar *dump_p = dump;\n"
fcc_send_diagnostic += "\tfor (size_t j = 0; j < dump_len; j++)\n"
fcc_send_diagnostic += "\t\tdump_p += snprintf(dump_p, (size_t)(dump + sizeof(dump) - dump_p), \"%02x%s\",\n"
fcc_send_diagnostic += "\t\t\t\t\t  pkt[j], j + 1U == dump_len ? \"\" : \" \" );\n"
fcc_send_diagnostic += "\t*dump_p = '\\0';\n"
fcc_send_diagnostic += "\t(void)inet_ntop(AF_INET, &h->mcast_addr, group_ip, sizeof(group_ip));\n"
fcc_send_diagnostic += "\t(void)inet_ntop(AF_INET, &h->fcc_srv_addr, server_ip, sizeof(server_ip));\n"
fcc_send_diagnostic += "\tfor (uint8_t i = 0; i < h->fcc_request_repeats; i++) {\n"
fcc_send_diagnostic += "\t\tssize_t sent = sendto(h->fcc_rtcp_fd, pkt, sizeof(pkt), MSG_DONTWAIT,\n"
fcc_send_diagnostic += "\t\t\t\t      (struct sockaddr *)&dst, sizeof(dst));\n"
fcc_send_diagnostic += "\t\tsyslog(sent == (ssize_t)sizeof(pkt) ? LOG_NOTICE : LOG_WARNING,\n"
fcc_send_diagnostic += "\t\t       \"FCC RTCP tx group=%s:%u server=%s:%u bytes=%zd fmt=%u pt=%u raw[0:%zu]=%s\",\n"
fcc_send_diagnostic += "\t\t       group_ip, (unsigned int)h->mcast_port, server_ip,\n"
fcc_send_diagnostic += "\t\t       (unsigned int)h->fcc_srv_port, sent, (unsigned int)(pkt[0] & 0x1fU),\n"
fcc_send_diagnostic += "\t\t       (unsigned int)pkt[1], dump_len, dump);\n"
fcc_send_diagnostic += fcc_send_repeat[fcc_send_repeat.index("\t\tif (sent !="):]

if "FCC RTCP tx group=%s:%u server=%s:%u" not in c:
    if fcc_send_once in c:
        c = c.replace(fcc_send_once, fcc_send_repeat, 1)
    c = replace_once(c, fcc_send_repeat, fcc_send_diagnostic,
                     "FCC request transmit diagnostic log")
c = replace_once(
    c,
    "\t\t\t.sin_addr = h->ctx->ucast_local_ip,",
    "\t\t\t.sin_addr = h->fcc_default_route ? (struct in_addr){ .s_addr = htonl(INADDR_ANY) } :\n"
    "\t\t\t\t\t\t\t\t      h->ctx->ucast_local_ip,",
    "FCC route source bind selection",
)
c = replace_once(
    c,
    "\tif (h->ctx->ucast_ifname[0]) {",
    "\tif (h->ctx->ucast_ifname[0] && !h->fcc_default_route) {",
    "FCC route device bind selection",
)
c = replace_once(
    c,
    "\th->fcc_cli_port = base_port;",
    "\th->fcc_cli_port = (uint16_t)(base_port + h->fcc_client_port_mode);",
    "FCC request client port selection",
)
c = replace_once(
    c,
    "\th->fcc_fallback_ms = now + 450ULL;",
    "\th->fcc_fallback_ms = now + h->fcc_wait_ms;",
    "FCC configurable response wait",
)
c = replace_once(
    c,
    "\tuint64_t now = mono_ms();\n\th->fcc_st = FCC_REQ_SENT;\n"
    "\th->fcc_start_ms = now;\n\th->fcc_fallback_ms = now + h->fcc_wait_ms;\n"
    "\thub_send_fcc_request(h);",
    "\tuint64_t now = mono_ms();\n\th->fcc_st = FCC_REQ_SENT;\n"
    "\th->fcc_start_ms = now;\n\th->fcc_fallback_ms = now + h->fcc_wait_ms;\n"
    "\tchar group_ip[INET_ADDRSTRLEN], server_ip[INET_ADDRSTRLEN];\n"
    "\t(void)inet_ntop(AF_INET, &h->mcast_addr, group_ip, sizeof(group_ip));\n"
    "\t(void)inet_ntop(AF_INET, &h->fcc_srv_addr, server_ip, sizeof(server_ip));\n"
    "\tsyslog(LOG_NOTICE, \"FCC request group=%s:%u server=%s:%u local_media=%u local_signal=%u advertised_port=%u route=%s repeats=%u wait_ms=%u\",\n"
    "\t       group_ip, (unsigned int)h->mcast_port, server_ip, (unsigned int)h->fcc_srv_port,\n"
    "\t       (unsigned int)base_port, (unsigned int)(base_port + 1U),\n"
    "\t       (unsigned int)h->fcc_cli_port, h->fcc_default_route ? \"default\" : \"bound\",\n"
    "\t       (unsigned int)h->fcc_request_repeats, (unsigned int)h->fcc_wait_ms);\n"
    "\thub_send_fcc_request(h);",
    "FCC request experiment diagnostic log",
)
c = replace_once(
    c,
    "\t\t\t\t\t     uint16_t fcc_port)",
    "\t\t\t\t\t     uint16_t fcc_port,\n"
    "\t\t\t\t\t     uint8_t fcc_port_mode, uint8_t fcc_repeats,\n"
    "\t\t\t\t\t     uint32_t fcc_wait_ms, bool fcc_default_route)",
    "FCC runtime option hub arguments",
)
c = replace_once(
    c,
    "\th->fcc_srv_port = fcc_port;",
    "\th->fcc_srv_port = fcc_port;\n"
    "\th->fcc_client_port_mode = fcc_port_mode;\n"
    "\th->fcc_request_repeats = fcc_repeats;\n"
    "\th->fcc_wait_ms = fcc_wait_ms;\n"
    "\th->fcc_default_route = fcc_default_route;",
    "FCC runtime option hub values",
)
if "fcc-port must be media or signal" not in c:
    c = replace_once(
        c,
        "\t\t\tchar fcc_q[96] = \"\";\n"
    "\t\t\tif (extract_query_param(query, \"fcc\", fcc_q, sizeof(fcc_q)))\n"
    "\t\t\t\t(void)parse_ip_port(fcc_q, &f_ip, &f_port);\n\t\t}\n",
    "\t\t\tchar fcc_q[96] = \"\";\n"
    "\t\t\tif (extract_query_param(query, \"fcc\", fcc_q, sizeof(fcc_q)))\n"
    "\t\t\t\t(void)parse_ip_port(fcc_q, &f_ip, &f_port);\n\t\t}\n\n"
    "\t\tuint8_t fcc_port_mode = 0, fcc_repeats = 1;\n"
    "\t\tuint32_t fcc_wait_ms = 450;\n"
    "\t\tbool fcc_default_route = false;\n"
    "\t\tchar fcc_opt[32] = \"\";\n"
    "\t\tif (extract_query_param(query, \"fcc-port\", fcc_opt, sizeof(fcc_opt))) {\n"
    "\t\t\tif (strcmp(fcc_opt, \"signal\") == 0) fcc_port_mode = 1;\n"
    "\t\t\telse if (strcmp(fcc_opt, \"media\") == 0) fcc_port_mode = 0;\n"
    "\t\t\telse { send_http_error(c, 400, \"fcc-port must be media or signal\\n\"); return; }\n"
    "\t\t}\n"
    "\t\tif (extract_query_param(query, \"fcc-retry\", fcc_opt, sizeof(fcc_opt))) {\n"
    "\t\t\tlong value = strtol(fcc_opt, NULL, 10);\n"
    "\t\t\tif (value < 1 || value > 3) { send_http_error(c, 400, \"fcc-retry must be 1..3\\n\"); return; }\n"
    "\t\t\tfcc_repeats = (uint8_t)value;\n"
    "\t\t}\n"
    "\t\tif (extract_query_param(query, \"fcc-wait-ms\", fcc_opt, sizeof(fcc_opt))) {\n"
    "\t\t\tlong value = strtol(fcc_opt, NULL, 10);\n"
    "\t\t\tif (value < 250 || value > 2000) { send_http_error(c, 400, \"fcc-wait-ms must be 250..2000\\n\"); return; }\n"
    "\t\t\tfcc_wait_ms = (uint32_t)value;\n"
    "\t\t}\n"
    "\t\tif (extract_query_param(query, \"fcc-route\", fcc_opt, sizeof(fcc_opt))) {\n"
    "\t\t\tif (strcmp(fcc_opt, \"default\") == 0) fcc_default_route = true;\n"
    "\t\t\telse if (strcmp(fcc_opt, \"bound\") != 0) { send_http_error(c, 400, \"fcc-route must be bound or default\\n\"); return; }\n"
    "\t\t}\n",
        "FCC URL experiment parameters",
    )
# Old versions of this build-time patch selected the RTCP signal port by
# default. The Huawei FCC server sends RTP/TS to the advertised port, so the
# safe default must be the even RTP/media socket.
c = c.replace(
    "\t\tuint8_t fcc_port_mode = 1, fcc_repeats = 1;",
    "\t\tuint8_t fcc_port_mode = 0, fcc_repeats = 1;",
)
c = replace_once(
    c,
    "\t\tstruct channel_hub *h = get_or_create_hub(c->ctx, m_ip, m_port, f_ip, f_port);",
    "\t\tstruct channel_hub *h = get_or_create_hub(c->ctx, m_ip, m_port, f_ip, f_port,\n"
    "\t\t\t\t\t\t\t\t fcc_port_mode, fcc_repeats, fcc_wait_ms, fcc_default_route);",
    "FCC URL experiment values to hub",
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
