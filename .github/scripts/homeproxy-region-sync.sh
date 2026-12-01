#!/bin/sh
# Sync HomeProxy subscription nodes into country URLTest routing groups.
set -eu

for section in $(uci -q show homeproxy | sed -n 's/^homeproxy\.\(region_[a-z_]*\)=routing_node$/\1/p'); do
    uci -q delete "homeproxy.$section"
done

for section in $(uci -q show homeproxy | sed -n 's/^homeproxy\.\([^.]*\)=node$/\1/p'); do
    [ -n "$(uci -q get "homeproxy.$section.grouphash" || true)" ] || continue
    label="$(uci -q get "homeproxy.$section.label" || true)"
    case "$label" in
        *香港*) region=hk; country=香港 ;;
        *台湾*) region=tw; country=台湾 ;;
        *新加坡*) region=sg; country=新加坡 ;;
        *日本*) region=jp; country=日本 ;;
        *美国*) region=us; country=美国 ;;
        *韩国*) region=kr; country=韩国 ;;
        *菲律宾*) region=ph; country=菲律宾 ;;
        *英国*) region=uk; country=英国 ;;
        *印度尼西亚*) region=id; country=印度尼西亚 ;;
        *印度*) region=in; country=印度 ;;
        *德国*) region=de; country=德国 ;;
        *巴西*) region=br; country=巴西 ;;
        *澳大利亚*) region=au; country=澳大利亚 ;;
        *阿联酋*) region=ae; country=阿联酋 ;;
        *俄罗斯*) region=ru; country=俄罗斯 ;;
        *马来西亚*) region=my; country=马来西亚 ;;
        *越南*) region=vn; country=越南 ;;
        *泰国*) region=th; country=泰国 ;;
        *瑞典*) region=se; country=瑞典 ;;
        *法国*) region=fr; country=法国 ;;
        *土耳其*) region=tr; country=土耳其 ;;
        *南非*) region=za; country=南非 ;;
        *瑞士*) region=ch; country=瑞士 ;;
        *加拿大*) region=ca; country=加拿大 ;;
        *意大利*) region=it; country=意大利 ;;
        *以色列*) region=il; country=以色列 ;;
        *西班牙*) region=es; country=西班牙 ;;
        *墨西哥*) region=mx; country=墨西哥 ;;
        *智利*) region=cl; country=智利 ;;
        *哥伦比亚*) region=co; country=哥伦比亚 ;;
        *) continue ;;
    esac
    group="region_$region"
    if ! uci -q get "homeproxy.$group" >/dev/null 2>&1; then
        uci set "homeproxy.$group=routing_node"
        uci set "homeproxy.$group.label=$country · 自动测速"
        uci set "homeproxy.$group.enabled=1"
        uci set "homeproxy.$group.node=urltest"
        uci set "homeproxy.$group.urltest_url=https://www.gstatic.com/generate_204"
        uci set "homeproxy.$group.urltest_interval=180"
        uci set "homeproxy.$group.urltest_tolerance=50"
    fi
    uci add_list "homeproxy.$group.urltest_nodes=$section"
done

selected="$(uci -q get homeproxy.routing.default_outbound || true)"
case "$selected" in
    region_*)
        if ! uci -q get "homeproxy.$selected" >/dev/null 2>&1; then
            uci set homeproxy.routing.default_outbound=direct-out
            logger -t homeproxy-region-sync "Selected region disappeared; falling back to direct-out"
        fi
        ;;
esac
uci commit homeproxy
logger -t homeproxy-region-sync "Refreshed HomeProxy country URLTest groups"
