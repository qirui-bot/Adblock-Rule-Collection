<!-- 居中的大标题 -->
<h1 align="center" style="font-size: 100px; margin-bottom: 40px;">Adblock-Rule-Collection</h1>
<!-- 居中的副标题 -->
<h2 align="center" style="font-size: 30px; margin-bottom: 40px;">一个收集hosts规则，进行转化、合并、去重并剔除无效链接的广告过滤器，兼容常见的广告过滤应用程序（如Adblock Plus、AdGuard 等），每2小时更新一次，确保即时同步上游减少误杀。采用cron-job确保每2小时更新 </h2>

<!-- 🔽 脚本会自动替换此标记之间的内容 🔽 -->
<!-- AUTO_STATUS_START -->
<h3 align="center">📊 仓库状态</h3>

| 项目 | 状态 |
| --- | --- |
| 🕐 最后更新时间 | 2027-01-03 02:18:33 (UTC+8) |
| 📏 规则总数 | 1,006,861 条 |
| 🔄 更新频率 | 每 2 小时自动更新 |
| 📦 文件格式 | ABP 兼容格式 (支持通配符/静默拦截，已剔除正则) |
<!-- AUTO_STATUS_END -->
<!-- 🔼 脚本会自动替换此标记之间的内容 🔼 -->

一、关于Adblock-Rule-Collection，本仓库是一个收集hosts规则，进行转化、合并、去重并剔除无效链接的广告过滤器，兼容常见的广告过滤应用程序（如Adblock Plus、AdGuard 等），每2小时更新一次，确保即时同步上游减少误杀 。你可以在Adblock_Rule_Generator.py中修改urls列表来添加自定义的双栈 Hosts 上游源
<hr>
警告:本过滤器订阅有可能破坏某些网站的功能，使用前请斟酌考虑，如有误杀请积极向上游 Hosts 源反馈，本仓库仅提供双栈 Hosts 解析、转化、去重、合并功能
<hr>
<br>

二、本仓库使用方式如下：

1、订阅地址

| 过滤器类型 | 订阅地址 |
| --- | --- |
| 双栈 Hosts 转化 ABP 规则 | [Github](https://qirui-bot.github.io/Adblock-Rule-Collection/ADBLOCK_RULE_COLLECTION.txt) |

2、下载到本地
从 上游源 下载过滤器文件进行本地导入。每 2 小时自动发布一次。

三、适用范围
适用于 AdGuard、Adblock Plus 等各类符合 Adblock Plus 语法的广告拦截程序以及 DNS 服务器
<br>

四、规则来源
本仓库从以下双栈 Hosts 源提取域名并转化为 ABP 格式：

<!-- 🔽 脚本会自动替换此标记之间的内容 🔽 -->
<!-- AUTO_UPSTREAM_START -->
<details>
<summary>📋 点击展开完整上游源列表（共 62 个）</summary>

| 序号 | 上游源 | 链接 |
| --- | --- | --- |
| 1 | `Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts0` | [链接](https://raw.githubusercontent.com/Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts0) |
| 2 | `Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts1` | [链接](https://raw.githubusercontent.com/Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts1) |
| 3 | `Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts2` | [链接](https://raw.githubusercontent.com/Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts2) |
| 4 | `Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts3` | [链接](https://raw.githubusercontent.com/Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts3) |
| 5 | `Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts4` | [链接](https://raw.githubusercontent.com/Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts4) |
| 6 | `Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts5` | [链接](https://raw.githubusercontent.com/Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts5) |
| 7 | `hululu1068/AdGuard-Rule/main/rule/all.txt` | [链接](https://raw.githubusercontent.com/hululu1068/AdGuard-Rule/main/rule/all.txt) |
| 8 | `fynks/blocklists/main/blocklists/personal.txt` | [链接](https://raw.githubusercontent.com/fynks/blocklists/main/blocklists/personal.txt) |
| 9 | `elliottophellia/adlist/main/hosts` | [链接](https://raw.githubusercontent.com/elliottophellia/adlist/main/hosts) |
| 10 | `android/filters/3_optimized.txt` | [链接](https://filters.adtidy.org/android/filters/3_optimized.txt) |
| 11 | `android/filters/17_optimized.txt` | [链接](https://filters.adtidy.org/android/filters/17_optimized.txt) |
| 12 | `HyperADRules/dns.txt` | [链接](https://qirui-bot.github.io/HyperADRules/dns.txt) |
| 13 | `HyperADRules/allow.txt` | [链接](https://qirui-bot.github.io/HyperADRules/allow.txt) |
| 14 | `hosts_adblock.txt` | [链接](https://hblock.molinero.dev/hosts_adblock.txt) |
| 15 | `vip592850-blip/ros-routing-rules/main/reject_adlist.txt` | [链接](https://raw.githubusercontent.com/vip592850-blip/ros-routing-rules/main/reject_adlist.txt) |
| 16 | `StevenBlack/hosts/master/hosts` | [链接](https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts) |
| 17 | `nanzhinet/adblockfilters/main/rules/adblockdns.txt` | [链接](https://raw.githubusercontent.com/nanzhinet/adblockfilters/main/rules/adblockdns.txt) |
| 18 | `qq5460168/666/master/dns.txt` | [链接](https://raw.githubusercontent.com/qq5460168/666/master/dns.txt) |
| 19 | `SpiralGlobe6864/FUCKYOU-P-C-D-N-ADGUARD/main/P-C-D-N-BAN-AdGuard.txt` | [链接](https://raw.githubusercontent.com/SpiralGlobe6864/FUCKYOU-P-C-D-N-ADGUARD/main/P-C-D-N-BAN-AdGuard.txt) |
| 20 | `hagezi/dns-blocklists/main/adblock/ultimate.txt` | [链接](https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/ultimate.txt) |
| 21 | `hagezi/dns-blocklists/main/adblock/popupads.txt` | [链接](https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/popupads.txt) |
| 22 | `hagezi/dns-blocklists/main/adblock/doh-vpn-proxy-bypass.txt` | [链接](https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/doh-vpn-proxy-bypass.txt) |
| 23 | `hagezi/dns-blocklists/main/adblock/dyndns.txt` | [链接](https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/dyndns.txt) |
| 24 | `hagezi/dns-blocklists/main/adblock/tif.medium.txt` | [链接](https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/tif.medium.txt) |
| 25 | `hagezi/dns-blocklists/main/adblock/native.huawei.txt` | [链接](https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/native.huawei.txt) |
| 26 | `hagezi/dns-blocklists/main/adblock/native.xiaomi.txt` | [链接](https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/native.xiaomi.txt) |
| 27 | `hagezi/dns-blocklists/main/adblock/native.oppo-realme.txt` | [链接](https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/native.oppo-realme.txt) |
| 28 | `hagezi/dns-blocklists/main/adblock/native.vivo.txt` | [链接](https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/native.vivo.txt) |
| 29 | `hagezi/dns-blocklists/main/adblock/native.tiktok.extended.txt` | [链接](https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/native.tiktok.extended.txt) |
| 30 | `hagezi/dns-blocklists/main/adblock/native.winoffice.txt` | [链接](https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/native.winoffice.txt) |
| 31 | `hagezi/dns-blocklists/main/adblock/hoster.txt` | [链接](https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/hoster.txt) |
| 32 | `hagezi/dns-blocklists/main/adblock/nosafesearch.txt` | [链接](https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/nosafesearch.txt) |
| 33 | `hagezi/dns-blocklists/main/adblock/spam-tlds.txt` | [链接](https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/spam-tlds.txt) |
| 34 | `daboq11/ban-pcdn/main/Ban-pcdn.txt` | [链接](https://raw.githubusercontent.com/daboq11/ban-pcdn/main/Ban-pcdn.txt) |
| 35 | `lisrain/adguard-home-config/master/output/filters.txt` | [链接](https://raw.githubusercontent.com/lisrain/adguard-home-config/master/output/filters.txt) |
| 36 | `cbuijs/adblocks/main/ultimate.adblock.txt` | [链接](https://raw.githubusercontent.com/cbuijs/adblocks/main/ultimate.adblock.txt) |
| 37 | `smdx/AdGHome_Filter_List/main/AdGHome-PCDN.txt` | [链接](https://raw.githubusercontent.com/smdx/AdGHome_Filter_List/main/AdGHome-PCDN.txt) |
| 38 | `ammnt/DeadEnd/main/filter.txt` | [链接](https://raw.githubusercontent.com/ammnt/DeadEnd/main/filter.txt) |
| 39 | `1Hosts/Lite/adblock.txt` | [链接](https://badmojr.github.io/1Hosts/Lite/adblock.txt) |
| 40 | `ph00lt0/blocklist/master/blocklist.txt` | [链接](https://raw.githubusercontent.com/ph00lt0/blocklist/master/blocklist.txt) |
| 41 | `sutchan/DNS_Shield/main/public/adguard.txt` | [链接](https://raw.githubusercontent.com/sutchan/DNS_Shield/main/public/adguard.txt) |
| 42 | `guandasheng/adguardhome/main/rule/all.txt` | [链接](https://raw.githubusercontent.com/guandasheng/adguardhome/main/rule/all.txt) |
| 43 | `tomcat10005/adguard-/main/rule/all.txt` | [链接](https://raw.githubusercontent.com/tomcat10005/adguard-/main/rule/all.txt) |
| 44 | `cenk/bad-hosts/main/bad-hosts-abp` | [链接](https://raw.githubusercontent.com/cenk/bad-hosts/main/bad-hosts-abp) |
| 45 | `ghostnetic/adblock-filter-compiler/main/blocklist.txt` | [链接](https://raw.githubusercontent.com/ghostnetic/adblock-filter-compiler/main/blocklist.txt) |
| 46 | `KnightmareVIIVIIXC/AIO-Firebog-Blocklists/main/lists/aiofirebog.txt` | [链接](https://raw.githubusercontent.com/KnightmareVIIVIIXC/AIO-Firebog-Blocklists/main/lists/aiofirebog.txt) |
| 47 | `REIJI007/Adblock-Rule-Collection/main/ADBLOCK_RULE_COLLECTION_DNS.txt` | [链接](https://raw.githubusercontent.com/REIJI007/Adblock-Rule-Collection/main/ADBLOCK_RULE_COLLECTION_DNS.txt) |
| 48 | `VoidInTheShell/pcdn-block-list/master/pcdn_block_adh.txt` | [链接](https://raw.githubusercontent.com/VoidInTheShell/pcdn-block-list/master/pcdn_block_adh.txt) |
| 49 | `nickspaargaren/no-google/master/pihole-google-adguard-important.txt` | [链接](https://raw.githubusercontent.com/nickspaargaren/no-google/master/pihole-google-adguard-important.txt) |
| 50 | `privacyfilters/Microsoft-Blocker/main/adblock_dns_nomicrosoft.txt` | [链接](https://raw.githubusercontent.com/privacyfilters/Microsoft-Blocker/main/adblock_dns_nomicrosoft.txt) |
| 51 | `gnowmil/AdGuardHome-Rules/main/AntiPCDN.txt` | [链接](https://raw.githubusercontent.com/gnowmil/AdGuardHome-Rules/main/AntiPCDN.txt) |
| 52 | `JunerLee/bili-pcdn-rules/main/adguard-bili-pcdn.txt` | [链接](https://raw.githubusercontent.com/JunerLee/bili-pcdn-rules/main/adguard-bili-pcdn.txt) |
| 53 | `Tempest-Solutions-Company/pihole_blocklists/main/banking_trojan.txt` | [链接](https://raw.githubusercontent.com/Tempest-Solutions-Company/pihole_blocklists/main/banking_trojan.txt) |
| 54 | `Tempest-Solutions-Company/pihole_blocklists/main/c2_servers.txt` | [链接](https://raw.githubusercontent.com/Tempest-Solutions-Company/pihole_blocklists/main/c2_servers.txt) |
| 55 | `Tempest-Solutions-Company/pihole_blocklists/main/malware.txt` | [链接](https://raw.githubusercontent.com/Tempest-Solutions-Company/pihole_blocklists/main/malware.txt) |
| 56 | `zzusec/ads-blocklist/main/ads.txt` | [链接](https://raw.githubusercontent.com/zzusec/ads-blocklist/main/ads.txt) |
| 57 | `Ealenn/AdGuard-Home-List/gh-pages/AdGuard-Home-List.Block.txt` | [链接](https://raw.githubusercontent.com/Ealenn/AdGuard-Home-List/gh-pages/AdGuard-Home-List.Block.txt) |
| 58 | `siankatabg/FuFu-AdGuard-blacklist/master/fufu-adguard-blacklist.txt` | [链接](https://raw.githubusercontent.com/siankatabg/FuFu-AdGuard-blacklist/master/fufu-adguard-blacklist.txt) |
| 59 | `ppfeufer/adguard-filter-list/master/blocklist` | [链接](https://raw.githubusercontent.com/ppfeufer/adguard-filter-list/master/blocklist) |
| 60 | `SamirPaulb/filter-lists/main/filters.txt` | [链接](https://raw.githubusercontent.com/SamirPaulb/filter-lists/main/filters.txt) |
| 61 | `dns-blocklist/blocklist.txt` | [链接](https://ascopes.github.io/dns-blocklist/blocklist.txt) |
| 62 | `LJGZ/all.txt` | [链接](https://wansheng8.github.io/LJGZ/all.txt) |
</details>
<!-- AUTO_UPSTREAM_END -->
<!-- 🔼 脚本会自动替换此标记之间的内容 🔼 -->

<br>
<br>

LICENSE
CC-BY-NC-SA 4.0 License
GPL-3.0 License
