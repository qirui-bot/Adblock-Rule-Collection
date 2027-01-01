#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Adblock-Rule-Collection 自定义规则剔除与统计更新脚本
功能：剔除指定上游规则、同步更新规则文件头部与 README.md 的数量统计。
使用：配置下方 EXCLUDE_SOURCES 链接后，运行 python3 custom_rules_injector.py

【最小化优化说明】
- process_file() 改为两遍流式扫描：
  1) 第一遍仅统计剔除数量与剩余有效规则数，不写入文件；
  2) 第二遍流式写入临时文件，并在文件头部更新 ! Total rules / ! Total count。
- 避免 f.readlines() 一次性载入 45MB+ 文件，显着降低 OOM 风险。
- 使用 os.replace() 原子替换，避免中途异常导致原文件损坏。
- count_file() 改为流式统计，保留原接口语义。
"""
import requests
import os
import re
import gzip  # 【新增】剔除源正文缓存压缩
import hashlib  # 【新增】正文 sha256（缓存键）
import json  # 【新增】条件 GET 状态文件
import threading  # 【新增】状态字典线程锁
from urllib3.util.retry import Retry   # urllib3 随 requests 自带，零新增依赖
from concurrent.futures import ThreadPoolExecutor, as_completed

# ==================== 【配置区域】 ====================
# 需要【去除】的上游源链接 (在此添加你希望剔除的第三方规则列表 URL)
EXCLUDE_SOURCES = [
    "https://raw.githubusercontent.com/Natsuki-Kaede/Natsuki-List/main/hosts.txt",
    "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/native.roku.txt",
    "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/native.lgwebos.txt",
    "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/native.samsung.txt",
    "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/native.apple.txt",
    "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/native.amazon.txt",
    "https://raw.githubusercontent.com/ABPindo/indonesianadblockrules/master/subscriptions/abpindo.txt",
    "https://raw.githubusercontent.com/yous/YousList/master/hosts.txt",
    "https://raw.githubusercontent.com/DandelionSprout/adfilt/master/NorwegianExperimentalList%20alternate%20versions/NordicFiltersAdGuardHome.txt",
    "https://raw.githubusercontent.com/lassekongo83/Frellwits-filter-lists/master/Frellwits-Swedish-Hosts-File.txt",
    "https://easylist-downloads.adblockplus.org/easylistdutch.txt",
    "https://raw.githubusercontent.com/DRSDavidSoft/additional-hosts/master/domains/blacklist/unwanted-iranian.txt",
    "https://raw.githubusercontent.com/cchevy/macedonian-pi-hole-blocklist/master/hosts.txt",
    "https://www.github.developerdan.com/hosts/lists/facebook-extended.txt",
    "https://www.github.developerdan.com/hosts/lists/dating-services-extended.txt",
    "https://raw.githubusercontent.com/anudeepND/blacklist/master/facebook.txt",
    "https://abpvn.com/android/abpvn.txt",
    "https://raw.githubusercontent.com/bigdargon/hostsVN/master/hosts",
    "https://raw.githubusercontent.com/FadeMind/hosts.extras/master/GoodbyeAds-YouTube-Adblock-Extension/hosts",
    "https://raw.githubusercontent.com/xxcriticxx/.pl-host-file/master/hosts.txt",
    "https://raw.githubusercontent.com/jerryn70/GoodbyeAds/master/Formats/GoodbyeAds-YouTube-AdBlock-Filter.txt",
    "https://raw.githubusercontent.com/hectorm/hmirror/master/data/turkish-ad-hosts/list.txt",
    "https://raw.githubusercontent.com/DandelionSprout/adfilt/master/NorwegianExperimentalList%20alternate%20versions/DandelionSproutsNorskeFiltreDomains.txt",
    "https://easylist-downloads.adblockplus.org/Liste_AR.txt",
    "https://easylist-downloads.adblockplus.org/bulgarian_list.txt",
    "https://easylist-downloads.adblockplus.org/easylistczechslovak.txt",
    "https://easylist-downloads.adblockplus.org/easylistgermany.txt",
    "https://easylist-downloads.adblockplus.org/liste_fr.txt",
    "https://easylist-downloads.adblockplus.org/israellist.txt",
    "https://easylist-downloads.adblockplus.org/abpindo.txt",
    "https://easylist-downloads.adblockplus.org/easylistitaly.txt",
    "https://easylist-downloads.adblockplus.org/koreanlist.txt",
    "https://easylist-downloads.adblockplus.org/latvianlist.txt",
    "https://easylist-downloads.adblockplus.org/easylistlithuania.txt",
    "https://easylist-downloads.adblockplus.org/easylistpolish.txt",
    "https://easylist-downloads.adblockplus.org/easylistportuguese.txt",
    "https://easylist-downloads.adblockplus.org/advblock.txt",
    "https://easylist-downloads.adblockplus.org/easylistspanish.txt",
    "https://raw.githubusercontent.com/FilteringDev/filterslists-KO/refs/heads/master/filterslists/adblocking/filters-share/1st_domains.txt",
    "https://raw.githubusercontent.com/FilteringDev/filterslists-KO/refs/heads/master/filterslists/adblocking/filters-share/3rd_domains.txt",
    "https://raw.githubusercontent.com/AdguardTeam/FiltersRegistry/master/filters/filter_7_Japanese/filter.txt",
    "https://raw.githubusercontent.com/tofukko/filter/master/Adblock_Plus_list.txt",
    "https://easylist-downloads.adblockplus.org/ruadlist.txt",
    "https://raw.githubusercontent.com/AdguardTeam/FiltersRegistry/master/filters/filter_1_Russian/filter.txt",
    "https://raw.githubusercontent.com/AdguardTeam/FiltersRegistry/master/filters/filter_16_French/filter.txt",
    "https://raw.githubusercontent.com/AdguardTeam/FiltersRegistry/master/filters/filter_6_German/filter.txt",
    "https://raw.githubusercontent.com/AdguardTeam/FiltersRegistry/master/filters/filter_9_Spanish/filter.txt",
    "https://raw.githubusercontent.com/AdguardTeam/FiltersRegistry/master/filters/filter_13_Turkish/filter.txt",
    "https://raw.githubusercontent.com/omerdduran/turk-adfilter/main/turk-adfilter.txt",
    "https://raw.githubusercontent.com/remad0/TurkHosts404/refs/heads/main/dns-blocklists/adblock.txt",
    "https://raw.githubusercontent.com/symbuzzer/Turkish-Ad-Hosts/main/hosts",
    "https://raw.githubusercontent.com/AdguardTeam/FiltersRegistry/master/filters/filter_23_Ukrainian/filter.txt",
    "https://raw.githubusercontent.com/ukrainianfilters/lists/main/ads/ads.txt",
    "https://raw.githubusercontent.com/ukrainianfilters/lists/main/combined/combined.txt",
    "https://raw.githubusercontent.com/ukrainianfilters/lists/main/privacy/privacy.txt",
    "https://easylist-downloads.adblockplus.org/indianlist.txt",
    "https://raw.githubusercontent.com/brave/adblock-lists/refs/heads/master/custom/is.txt",
    "https://raw.githubusercontent.com/DandelionSprout/Swedish-List-for-Adblock-Plus/refs/heads/main/Swedish%20List%20for%20All-Nordic.txt",
    "https://raw.githubusercontent.com/DandelionSprout/adfilt/master/NorwegianExperimentalList%20alternate%20versions/NordicFiltersABP-Inclusion.txt",
    "https://raw.githubusercontent.com/Hakame-kun/uBlock-Filters-Indonesia/master/uBlock%20Indo/ubindo.txt",
    "https://raw.githubusercontent.com/easylist-thailand/easylist-thailand/master/subscription/easylist-thailand.txt",
    "https://raw.githubusercontent.com/bigdargon/hostsVN/master/filters/adservers.txt",
    "https://raw.githubusercontent.com/bigdargon/hostsVN/master/option/hosts-VN",
    "https://codeberg.org/KhodeKiaa/PersianBlocker/raw/branch/main/PersianBlocker.txt",
    "https://raw.githubusercontent.com/MasterKia/PersianBlocker/main/PersianBlockerAds-Hosts.txt",
    "https://raw.githubusercontent.com/MasterKia/PersianBlocker/main/PersianBlockerHosts.txt",
    "https://raw.githubusercontent.com/MasterKia/PersianBlocker/main/PersianBlockerTrackers-Hosts.txt",
    "https://raw.githubusercontent.com/AdguardTeam/FiltersRegistry/master/filters/filter_8_Dutch/filter.txt",
    "https://cdn.jsdelivr.net/gh/hufilter/hufilter@gh-pages/hufilter.txt",
    "https://raw.githubusercontent.com/DandelionSprout/adfilt/master/SerboCroatianList.txt",
    "https://raw.githubusercontent.com/DeepSpaceHarbor/Macedonian-adBlock-Filters/refs/heads/master/Filters",
    "https://raw.githubusercontent.com/betterwebleon/slovenian-list/refs/heads/master/filters.txt",
    "https://www.zoso.ro/pages/rolist.txt",
    "https://www.zoso.ro/pages/rolist2.txt",
    "https://www.void.gr/kargig/void-gr-filters.txt",
    "https://raw.githubusercontent.com/andromedarabbit/List-KR/master/filter.txt",
    "https://raw.githubusercontent.com/unchartedsky/adguard-kr/master/adguard-kr.txt",
    "https://raw.githubusercontent.com/Yuki2718/adblock/master/japanese/jp-filters.txt",
    "https://raw.githubusercontent.com/Yuki2718/adblock/master/japanese/jp-paranoid.txt",
    "https://raw.githubusercontent.com/Yuki2718/adblock/master/japanese/jp-annoyances.txt",
    "https://raw.githubusercontent.com/bkrcrc/turk-adlist/master/hosts",
    "https://raw.githubusercontent.com/MajkiIT/polish-ads-filter/master/polish-adblock-filters/adblock.txt",
    "https://raw.githubusercontent.com/olegwukr/polish-privacy-filters/master/adblock.txt",
    "https://raw.githubusercontent.com/tomasko126/easylistczechandslovak/master/filters.txt",
    "https://raw.githubusercontent.com/ConvolutionExpected/CZ-SK-hosts-file-to-block-trackers-and-ads/main/AdsAndTrackers",
    "https://raw.githubusercontent.com/ABPindo/indonesianadblockrules/master/subscriptions/domain.txt",
    "https://raw.githubusercontent.com/jakdev121/AMS2/master/pi_indo_ads.txt",
    "https://raw.githubusercontent.com/farrokhi/adblock-iran/master/filter.txt",
    "https://raw.githubusercontent.com/lassekongo83/Frellwits-filter-lists/master/Frellwits-Swedish-Filter.txt",
    "https://filters.hufilter.hu/hufilter-dns.txt",
    "https://raw.githubusercontent.com/kargig/greek-adblockplus-filter/master/void-gr-filters.txt",
    "https://raw.githubusercontent.com/hosts-file/BulgarianHostsFile/master/bhf.txt",
    "https://raw.githubusercontent.com/KokichaKolevTM/BG-Adblock-list/main/BG-Adblock-list.txt",
    "https://lists.blocklist.de/lists/all.txt",
    "https://raw.githubusercontent.com/BlackJack8/iOSAdblockList/master/Regular%20Hosts.txt",
    "https://raw.githubusercontent.com/mitchellkrogza/Top-Attacking-IP-Addresses-Against-Wordpress-Sites/master/wordpress-attacking-ips.txt",
    "https://raw.githubusercontent.com/Dogino/Discord-Phishing-URLs/main/scam-urls.txt",
    "https://filters.adtidy.org/extension/chromium/filters/246.txt",
    "https://raw.githubusercontent.com/MajkiIT/polish-ads-filter/master/polish-pihole-filters/adguard_mobile_host.txt",
    "https://raw.githubusercontent.com/AdguardTeam/AdguardFilters/master/GermanFilter/sections/adservers.txt",
    "https://raw.githubusercontent.com/PolishFiltersTeam/PolishAnnoyanceFilters/master/PAF_push.txt",
    "https://filters.adtidy.org/extension/chromium/filters/108.txt",
    "https://filters.adtidy.org/extension/chromium/filters/107.txt",
    "https://cdn.jsdelivr.net/npm/@list-kr/filterslists@latest/dist/filterslist-AdGuard.txt",
    "https://filters.adtidy.org/extension/ublock/filters/7.txt",
    "https://filters.adtidy.org/extension/chromium/filters/243.txt",
    "https://easylist-downloads.adblockplus.org/latvianlist-minified.txt",
    "https://raw.githubusercontent.com/ElCap1tan/PiHole-Parsed-Filter-Lists/master/lists/easylistdutch.host",
    "https://raw.githubusercontent.com/ElCap1tan/PiHole-Parsed-Filter-Lists/master/lists/easylistgermany.host",
    "https://raw.githubusercontent.com/ElCap1tan/PiHole-Parsed-Filter-Lists/master/lists/abpindo.host",
    "https://filters.adtidy.org/extension/chromium/filters/232.txt",
    "https://filters.adtidy.org/extension/chromium/filters/109.txt",
    "https://easylist-downloads.adblockplus.org/advblock+cssfixes.txt",
    "https://filters.adtidy.org/extension/chromium/filters/249.txt",
    "https://raw.githubusercontent.com/michalterbert/pihole_pl/master/hosts.txt.txt",
    "https://v.firebog.net/hosts/Prigent-Crypto.txt",
    "https://v.firebog.net/hosts/Prigent-Ads.txt",
    "https://raw.githubusercontent.com/PolishFiltersTeam/KADhosts/master/KADhosts.txt",
    "https://raw.githubusercontent.com/Ultimate-Hosts-Blacklist/Bad_JAV_Sites/master/domains.list",
    "https://raw.githubusercontent.com/StevenBlack/hosts/master/alternates/fakenews-gambling-porn-social-only/hosts",
    "https://dl.red.flag.domains/red.flag.domains.txt",
    "https://raw.githubusercontent.com/Phishing-Database/Phishing.Database/master/phishing-domains-ACTIVE/phishing-domains-ACTIVE1.adblock",
    "https://raw.githubusercontent.com/Phishing-Database/Phishing.Database/master/phishing-domains-ACTIVE/phishing-domains-ACTIVE2.adblock",
    "https://phish.co.za/latest/phishing-domains-ACTIVE.txt",
    #"https://raw.githubusercontent.com/Phishing-Database/Phishing.Database/master/phishing-domains-ACTIVE.txt",上面三行为备份链接
    "https://raw.githubusercontent.com/mitchellkrogza/Badd-Boyz-Hosts/master/hosts",
    "https://v.firebog.net/hosts/Prigent-Malware.txt",
    "https://easylist.to/easylist/fanboy-social.txt",
    "https://filters.adtidy.org/windows/filters/4.txt",
    "https://raw.githubusercontent.com/RPiList/specials/master/Blocklisten/malware",
    "https://raw.githubusercontent.com/RPiList/specials/master/Blocklisten/Phishing-Angriffe",
    "https://blocklistproject.github.io/Lists/porn.txt",
    "https://blocklistproject.github.io/Lists/abuse.txt",
    "https://github.com/ramazansancar/notes/raw/main/piHoleAdList.txt",
    "https://github.com/easylist-thailand/easylist-thailand/raw/master/subscription/easylist-thailand.txt",
    "https://github.com/SlashArash/adblockfa/raw/master/adblockfa.txt",
    "https://raw.githubusercontent.com/blocklistproject/Lists/main/facebook.txt",
    "https://raw.githubusercontent.com/blocklistproject/Lists/main/adobe.txt",
    "https://raw.githubusercontent.com/blocklistproject/Lists/main/fortnite.txt",
    "https://easylist.to/easylistgermany/easylistgermany.txt",
    "https://raw.githubusercontent.com/AdguardTeam/AdguardFilters/master/CyrillicFilters/RussianFilter/sections/adservers_firstparty.txt",
    "https://raw.githubusercontent.com/AdguardTeam/AdguardFilters/master/TurkishFilter/sections/adservers.txt",
    "https://raw.githubusercontent.com/AdguardTeam/AdguardFilters/master/TurkishFilter/sections/adservers_firstparty.txt",
    "https://raw.githubusercontent.com/easylist/EasyListHebrew/master/EasyListHebrew.txt",
    "https://raw.githubusercontent.com/easylist/easylist/master/easylist_cookie/easylist_cookie_international_specific_block.txt",
    "https://raw.githubusercontent.com/easylist/easylist/master/easylist_cookie/easylist_cookie_specific_block.txt",
    "https://raw.githubusercontent.com/blocklistproject/Lists/main/torrent.txt",
    "https://raw.githubusercontent.com/blocklistproject/Lists/main/twitter.txt",
    "https://raw.githubusercontent.com/blocklistproject/Lists/main/vaping.txt",
    "https://raw.githubusercontent.com/blocklistproject/Lists/main/whatsapp.txt",
    "https://raw.githubusercontent.com/StevenBlack/hosts/master/data/add.Spam/hosts",
    "https://raw.githubusercontent.com/StevenBlack/hosts/master/data/add.Risk/hosts",
    "https://raw.githubusercontent.com/FadeMind/hosts.extras/master/UncheckyAds/hosts",
    "https://paulgb.github.io/BarbBlock/blacklists/hosts-file.txt",
    "https://raw.githubusercontent.com/chadmayfield/my-pihole-blocklists/master/lists/pi_blocklist_porn_top1m.list",
    "https://phishing.army/download/phishing_army_blocklist_extended.txt",
    "https://raw.githubusercontent.com/jerryn70/GoodbyeAds/master/Extension/GoodbyeAds-Samsung-AdBlock.txt",
    "https://raw.githubusercontent.com/jerryn70/GoodbyeAds/master/Extension/GoodbyeAds-Spotify-AdBlock.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_62.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_35.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_22.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_19.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_43.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_25.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_15.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_36.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_20.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_13.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_41.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_14.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_17.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_26.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_40.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_16.txt",
    "https://raw.githubusercontent.com/bkrucarci/turk-adlist/master/hosts",
    "https://raw.githubusercontent.com/yous/YousList/master/youslist.txt",
    "https://raw.githubusercontent.com/realodix/adblockid/main/dist/adblockid.adfl.txt",
    "https://raw.githubusercontent.com/jkrejcha/AdmiraList/master/AdmiraList.txt",
    "https://secure.fanboy.co.nz/fanboy-agegate.txt",
    "https://raw.githubusercontent.com/AdguardTeam/FiltersRegistry/master/filters/filter_26_Italian/filter.txt",
    "https://raw.githubusercontent.com/AdguardTeam/FiltersRegistry/master/filters/filter_27_Polish/filter.txt",
    "https://raw.githubusercontent.com/abpvn/abpvn/master/filter/abpvn.txt",
    "https://raw.githubusercontent.com/finnish-easylist-addition/finnish-easylist-addition/gh-pages/Finland_adb.txt",
    "https://raw.githubusercontent.com/gioxx/xfiles/master/filtri.txt",
    "https://raw.githubusercontent.com/tcptomato/ROad-Block/master/road-block-filters-light.txt",
    "https://ubo-et.lepik.io/list.txt",
    "https://raw.githubusercontent.com/ukrainianfilters/lists/main/annoyances/annoyances.txt",
    "https://hole.cert.pl/domains/v2/domains.txt",
    "https://bilsectr.github.io/sgb-api-bridge/domain-list.txt",
    "https://raw.githubusercontent.com/elliotwutingfeng/USOM-Blocklists/main/urls_ABP.txt",  #为上一行的备用链接
    "https://raw.githubusercontent.com/bigdargon/hostsVN/master/extensions/threat/hosts",
    "https://raw.githubusercontent.com/chainapsis/phishing-block-list/refs/heads/main/block-list.txt",
    "https://raw.githubusercontent.com/MetaMask/eth-phishing-detect/master/src/hosts.txt",
    "https://raw.githubusercontent.com/ShadowWhisperer/BlockLists/master/Lists/Scam",
    "https://raw.githubusercontent.com/marco-acorte/antispam-it/main/antispam-it.txt",
    "https://raw.githubusercontent.com/ABPindo/indonesianadblockrules/refs/heads/master/src/adult/adult_thirdparty.txt",
    "https://raw.githubusercontent.com/arfshl/anti-gambling-domains/refs/heads/main/domains.txt",
    "https://raw.githubusercontent.com/bigdargon/hostsVN/master/extensions/gambling/hosts-VN",
    "https://raw.githubusercontent.com/omerdduran/turk-adfilter/main/turk-adfilter-bahis.txt",
    "https://raw.githubusercontent.com/Perflyst/PiHoleBlocklist/master/AmazonFireTV.txt",
    "https://raw.githubusercontent.com/Perflyst/PiHoleBlocklist/master/SmartTV.txt",
    "https://v.firebog.net/hosts/Kowabit.txt",
    "https://raw.githubusercontent.com/Kees1958/W3C_annual_most_used_survey_blocklist/master/EU_US_MV3_most_common_ad%2Btracking_networks.txt",
    "https://adguardteam.github.io/HostlistsRegistry/assets/filter_57.txt",
    "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/nsfw.txt",
    "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/social.txt",
    "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/gambling.txt",
    "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/fake.txt",
    "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/anti.piracy.txt",
    "https://raw.githubusercontent.com/AdguardTeam/AdguardFilters/master/CyrillicFilters/common-sections/adservers.txt",
    "https://raw.githubusercontent.com/AdguardTeam/AdguardFilters/master/JapaneseFilter/sections/adservers.txt",
    "https://raw.githubusercontent.com/AdguardTeam/AdguardFilters/master/SpanishFilter/sections/adservers.txt",
    "https://raw.githubusercontent.com/AdguardTeam/AdguardFilters/master/DutchFilter/sections/adservers.txt",
    "https://raw.githubusercontent.com/AdguardTeam/AdguardFilters/master/FrenchFilter/sections/adservers.txt",
    "https://raw.githubusercontent.com/AdguardTeam/AdguardFilters/master/CyrillicFilters/UkrainianFilter/sections/adservers_firstparty.txt",
    "https://raw.githubusercontent.com/AdguardTeam/AdguardFilters/master/CyrillicFilters/common-sections/adservers_firstparty.txt",
    "https://raw.githubusercontent.com/AdguardTeam/AdguardFilters/master/DutchFilter/sections/adservers_firstparty.txt",
    "https://raw.githubusercontent.com/AdguardTeam/AdguardFilters/master/FrenchFilter/sections/adservers_firstparty.txt",
    "https://raw.githubusercontent.com/AdguardTeam/AdguardFilters/master/ItalianFilter/sections/adservers_firstparty.txt",
    "https://raw.githubusercontent.com/AdguardTeam/AdguardFilters/master/JapaneseFilter/sections/adservers_firstparty.txt",
    "https://raw.githubusercontent.com/AdguardTeam/AdguardFilters/master/SpanishFilter/sections/adservers_firstparty.txt",
    "https://raw.githubusercontent.com/Tempest-Solutions-Company/pihole_blocklists/main/phishing.txt",
    "https://malware-filter.gitlab.io/malware-filter/phishing-filter-hosts.txt",
    "https://www.fanboy.co.nz/fanboy-antifacebook.txt",
    "https://filters.adtidy.org/android/filters/6_optimized.txt",
    "https://filters.adtidy.org/android/filters/1_optimized.txt",
    "https://filters.adtidy.org/android/filters/16_optimized.txt",
    "https://filters.adtidy.org/android/filters/7_optimized.txt",
    "https://filters.adtidy.org/android/filters/13_optimized.txt",
    "https://filters.adtidy.org/android/filters/9_optimized.txt",
    "https://filters.adtidy.org/android/filters/8_optimized.txt",
    "https://filters.adtidy.org/android/filters/27_optimized.txt",
    "https://filters.adtidy.org/android/filters/23_optimized.txt",
    "https://filters.adtidy.org/android/filters/26_optimized.txt",
    "https://fanboy.co.nz/fanboy-antifonts.txt",
    "https://raw.githubusercontent.com/MajkiIT/polish-ads-filter/master/adblock_social_filters/adblock_social_list.txt",
    "https://easylist-downloads.adblockplus.org/cntblock.txt",
    "https://raw.githubusercontent.com/PolishFiltersTeam/PolishAnnoyanceFilters/master/PPB.txt",
    "https://raw.githubusercontent.com/MajkiIT/polish-ads-filter/master/cookies_filters/adblock_cookies.txt",
    "https://raw.githubusercontent.com/FiltersHeroes/KAD/master/KAD.txt",
    "https://raw.githubusercontent.com/FiltersHeroes/PolishAntiAnnoyingSpecialSupplement/master/polish_rss_filters.txt",
    "https://raw.githubusercontent.com/DandelionSprout/adfilt/master/NorwegianExperimentalList%20alternate%20versions/NordicFiltersAdGuard.txt",
    "https://raw.githubusercontent.com/realodix/AdBlockID/main/dist/adblockid.adfl.txt",
    "https://raw.githubusercontent.com/RandomAdversary/Macedonian-adBlock-Filters/master/Filters",
    "https://raw.githubusercontent.com/Latvian-List/adblock-latvian/master/lists/latvian-list.txt",
    "https://raw.githubusercontent.com/abpvn/abpvn/master/filter/abpvn_adguard.txt",
    "https://stanev.org/abp/adblock_bg.txt",
    "https://raw.githubusercontent.com/PersianBlocker/PersianBlocker/main/PersianBlocker.txt",
    "https://filters.hufilter.hu/hufilter-adguard.txt",
    "https://cdn.jsdelivr.net/npm/@filteringdev/filterslists-ko@latest/dist/filterslist-AdGuard-classic.txt",
    "https://raw.githubusercontent.com/EasyList-Lithuania/easylist_lithuania/master/easylistlithuania.txt",
]

# 是否更新 README.md 和规则文件头部的数量统计
UPDATE_README = True
UPDATE_TOTAL_COUNT = True
README_FILE = "README.md"

# 并发下载线程数（可根据网络环境调整，建议 8~16）
MAX_DOWNLOAD_WORKERS = 15

# 【新增】条件 GET 状态文件（入 git）与正文缓存目录（走 actions/cache，不入 git）
EXCLUDE_STATE_FILE = "exclude_state.json"
EXCLUDE_CACHE_DIR = "exclude_cache"
_state_old = {}      # 上一轮各 URL 的 etag/lm/sha
_state_new = {}      # 本轮各 URL 的 etag/lm/sha（线程安全写入）
_state_lock = threading.Lock()

# ==================== 核心逻辑 ====================
# 【适配修改】目标文件指向 Adblock-Rule-Collection 的核心输出文件
TARGET_FILES = ["ADBLOCK_RULE_COLLECTION.txt"]

# 【统一链路重试策略】线程局部 Session：消除 15 线程共享 Session 隐患，与 HyperADRules 对齐
_thread_local = threading.local()


def get_session():
    """获取当前线程的 requests.Session（首次调用时初始化）"""
    if not hasattr(_thread_local, 'session'):
        s = requests.Session()
        adapter = requests.adapters.HTTPAdapter(
            pool_connections=4, pool_maxsize=4,
            max_retries=Retry(total=4, backoff_factor=1,      # 5 次尝试
                              backoff_jitter=1.0,             # urllib3<2.0 则删此行
                              status_forcelist=(429, 500, 502, 503, 504),
                              respect_retry_after_header=True)
        )
        s.mount('https://', adapter)
        s.mount('http://', adapter)
        _thread_local.session = s
    return _thread_local.session


def _body_path(sha):
    """【新增】正文缓存文件路径"""
    return os.path.join(EXCLUDE_CACHE_DIR, sha + ".gz")


def _read_body(sha):
    """【新增】读取缓存正文；不存在/损坏返回 None"""
    p = _body_path(sha)
    if sha and os.path.exists(p):
        try:
            with gzip.open(p, "rt", encoding="utf-8", errors="ignore") as f:
                return f.read()
        except Exception:
            return None
    return None


def _write_body(sha, text):
    """【新增】原子写入缓存正文（临时文件 + os.replace，避免多线程写坏）"""
    os.makedirs(EXCLUDE_CACHE_DIR, exist_ok=True)
    p = _body_path(sha)
    tmp = f"{p}.{threading.get_ident()}.tmp"
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, p)


def _meta_of(resp, text):
    """【新增】从响应提取 etag/lm 并计算正文 sha"""
    return {
        "etag": resp.headers.get("ETag"),
        "lm": resp.headers.get("Last-Modified"),
        "sha": hashlib.sha256(text.encode("utf-8", "ignore")).hexdigest(),
    }


def _clean_lines(text):
    """【新增】去除注释后返回规则列表（与原 fetch_rules 内联逻辑一致）"""
    return [
        line.split('!')[0].split('#')[0].strip()
        for line in text.splitlines()
        if line.split('!')[0].split('#')[0].strip()
    ]


def _save_state():
    """【新增】持久化条件 GET 状态，并裁剪无引用的缓存正文"""
    try:
        with open(EXCLUDE_STATE_FILE, 'w', encoding='utf-8') as f:
            json.dump(_state_new, f, separators=(',', ':'))
        keep = {m.get("sha") for m in _state_new.values() if m.get("sha")}
        if os.path.isdir(EXCLUDE_CACHE_DIR):
            for fn in os.listdir(EXCLUDE_CACHE_DIR):
                if fn.endswith(".gz") and fn[:-3] not in keep:
                    try:
                        os.remove(os.path.join(EXCLUDE_CACHE_DIR, fn))
                    except OSError:
                        pass
    except Exception as e:
        print(f"  ⚠️ 保存剔除状态失败: {e}")


def fetch_rules(url):
    """下载规则文件，去除注释后返回规则列表（使用 Session 复用连接）"""
    # 【修改】条件 GET：未变化(304)复用缓存正文；失败回退旧正文，返回语义与原版一致
    meta = _state_old.get(url, {})
    headers = {}
    if meta.get("etag"):
        headers["If-None-Match"] = meta["etag"]
    if meta.get("lm"):
        headers["If-Modified-Since"] = meta["lm"]
    try:
        session = get_session()
        # (连接超时, 读取超时) 分离，避免大文件读取时过早超时
        resp = session.get(url, headers=headers, timeout=(10, 30))
        if resp.status_code == 304:
            text = _read_body(meta.get("sha"))
            if text is None:
                # 冷缓存：无条件重取一次正文
                resp = session.get(url, timeout=(10, 30))
                resp.raise_for_status()
                text = resp.text
                meta = _meta_of(resp, text)
                _write_body(meta["sha"], text)
            new_meta = meta
        else:
            resp.raise_for_status()
            text = resp.text
            new_meta = _meta_of(resp, text)
            _write_body(new_meta["sha"], text)
        with _state_lock:
            _state_new[url] = new_meta
        return _clean_lines(text)
    except Exception as e:
        print(f"  ❌ 下载失败 [{url}]: {e}")
        with _state_lock:
            _state_new[url] = meta      # 保留旧校验器，下轮继续条件请求
        text = _read_body(meta.get("sha"))   # 回退旧正文（比直接返回 [] 更稳）
        if text is None:
            return []
        return _clean_lines(text)


def fetch_all_sources(urls, max_workers=MAX_DOWNLOAD_WORKERS):
    """并发下载所有上游规则，返回合并后的规则列表"""
    all_rules = []
    total = len(urls)
    completed = 0

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_url = {executor.submit(fetch_rules, url): url for url in urls}
        for future in as_completed(future_to_url):
            rules = future.result()
            if rules:
                all_rules.extend(rules)
            completed += 1
            if completed % 20 == 0 or completed == total:
                print(f"  📥 下载进度: {completed}/{total}")
    return all_rules


def extract_domain(rule):
    """从 AdGuard 规则中提取核心域名"""
    rule = rule.strip()
    if rule.startswith('@@||'):
        rule = rule[4:]
    elif rule.startswith('||'):
        rule = rule[2:]
    if '$' in rule:
        rule = rule.split('$')[0]
    if rule.endswith('^'):
        rule = rule[:-1]
    return rule.lower()


def is_rule_line(line):
    """判断是否为有效规则行（用于统计）"""
    s = line.strip()
    if not s or s.startswith('[Adblock') or s.startswith('!'):
        return False
    if s.startswith('#') and not s.startswith('##'):
        return False
    return True


def count_rules(lines):
    """统计有效规则行数"""
    return sum(1 for l in lines if is_rule_line(l))


def count_file(path):
    """统计文件中的有效规则数

    【最小化优化】改为流式读取，避免 f.readlines() 全量加载大文件。
    """
    if not os.path.exists(path):
        return 0

    count = 0
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            if is_rule_line(line):
                count += 1
    return count


def update_total_header(lines):
    """更新文件头部的 ! Total rules: 或 ! Total count:

    保留原函数以兼容可能的外部调用；当前 process_file() 已改为流式两遍扫描，
    不再依赖该函数对整文件列表做内存内修改。
    """
    if not UPDATE_TOTAL_COUNT:
        return lines

    total = count_rules(lines)
    for i, line in enumerate(lines):
        if line.strip().startswith('! Total rules:') or line.strip().startswith('! Total count:'):
            prefix = "! Total rules:" if "! Total rules:" in line else "! Total count:"
            lines[i] = f'{prefix} {total}\n'
            break
    return lines


def update_readme(total_count=None):
    """更新 README.md 中的规则数量 (兼容 Adblock-Rule-Collection 格式)"""
    if not UPDATE_README or not os.path.exists(README_FILE):
        return

    # 若调用方已提供统计数（来自 process_file 的返回值），则避免二次读取大文件
    if total_count is None:
        total_count = count_file("ADBLOCK_RULE_COLLECTION.txt")

    with open(README_FILE, 'r', encoding='utf-8') as f:
        text = f.read()

    original = text

    # 【适配修改】兼容 Adblock-Rule-Collection 的 README 表格格式: | 📏 规则总数 | 893,686 条 |
    text = re.sub(r'(\| 📏 规则总数 \| )([\d,]+)( 条 \|)', rf'\g<1>{total_count:,}\g<3>', text)

    # 兼容 HyperADRules 的文本格式: 拦截规则数量: 12345
    text = re.sub(r'(拦截规则数量[^0-9]*?)\d+', rf'\g<1>{total_count}', text)

    if text != original:
        with open(README_FILE, 'w', encoding='utf-8') as f:
            f.write(text)
        print("\n📝 已更新 README.md 规则数量")


def process_file(filename, exclude_domains, exclude_exact):
    """处理单个规则文件：剔除 + 更新统计（返回剩余有效规则数）

    【最小化优化】
    - 不再使用 f.readlines() 一次性载入整个大文件。
    - 第一遍流式扫描：统计将被剔除的规则数量 removed，以及剩余有效规则数 valid_count。
    - 第二遍流式扫描：写入临时文件 .tmp，并在遇到头部统计行时写入最新 valid_count。
    - 最后使用 os.replace() 原子替换原文件，避免中途异常导致文件损坏。
    """
    if not os.path.exists(filename):
        print(f"⚠️ 跳过 {filename}（不存在）")
        return 0

    print(f"\n⚙️ 处理: {filename}")

    # 确保查找集合为 set，保证 O(1) 性能
    exclude_domains = set(exclude_domains)
    exclude_exact = set(exclude_exact)

    def should_remove(clean, clean_lower):
        """判断一条清理后的规则是否应被剔除。

        保持原逻辑：
        - 精确匹配剔除
        - AdGuard 域名规则剔除
        - Hosts 格式剔除
        - 裸域名剔除
        """
        if clean_lower in exclude_exact:
            return True

        if clean.startswith(('||', '@@||')):
            return extract_domain(clean) in exclude_domains

        if clean.startswith(('0.0.0.0', '127.0.0.1')):
            parts = clean.split()
            return len(parts) > 1 and parts[1].lower() in exclude_domains

        if '/' not in clean and '.' in clean:
            return clean_lower in exclude_domains

        return False

    # ---------- 第一遍：流式统计 ----------
    removed = 0
    valid_count = 0
    in_block = False

    with open(filename, 'r', encoding='utf-8') as fin:
        for line in fin:
            # 跳过/清理残留的自定义注入块（保证幂等，清理旧版脚本留下的痕迹）
            if '! >>>>> CUSTOM_INJECT_START <<<<<' in line:
                in_block = True
                continue
            if '! >>>>> CUSTOM_INJECT_END <<<<<' in line:
                in_block = False
                continue
            if in_block:
                continue

            clean = line.split('!')[0].split('#')[0].strip()
            if not clean:
                continue

            clean_lower = clean.lower()
            if should_remove(clean, clean_lower):
                removed += 1
                continue

            if is_rule_line(line):
                valid_count += 1

    # ---------- 第二遍：流式写入临时文件并更新头部 ----------
    tmp_path = filename + ".tmp"
    header_updated = False
    in_block = False

    with open(filename, 'r', encoding='utf-8') as fin, \
         open(tmp_path, 'w', encoding='utf-8') as fout:
        for line in fin:
            # 跳过/清理残留的自定义注入块（保证幂等，清理旧版脚本留下的痕迹）
            if '! >>>>> CUSTOM_INJECT_START <<<<<' in line:
                in_block = True
                continue
            if '! >>>>> CUSTOM_INJECT_END <<<<<' in line:
                in_block = False
                continue
            if in_block:
                continue

            # 更新文件头部的 ! Total rules: 或 ! Total count:
            # 只替换第一个匹配头部行，保持原 update_total_header() 语义。
            if not header_updated:
                stripped = line.strip()
                if stripped.startswith('! Total rules:') or stripped.startswith('! Total count:'):
                    prefix = "! Total rules:" if "! Total rules:" in stripped else "! Total count:"
                    fout.write(f'{prefix} {valid_count}\n')
                    header_updated = True
                    continue

            clean = line.split('!')[0].split('#')[0].strip()
            if not clean:
                fout.write(line)
                continue

            clean_lower = clean.lower()
            if should_remove(clean, clean_lower):
                continue

            fout.write(line)

    # 原子替换，防止中途报错导致原文件损坏
    os.replace(tmp_path, filename)

    print(f"  ✅ 完成 | 🗑️ 剔除 {removed} 条规则 | 📊 剩余 {valid_count} 条")
    return valid_count


def main():
    print("🚀 开始执行规则剔除与统计更新...")

    # 解析排除列表
    exclude_domains, exclude_exact = set(), set()
    if EXCLUDE_SOURCES:
        print(f"\n🔍 并发解析排除列表（{len(EXCLUDE_SOURCES)} 个上游源）...")
        # 【新增】加载上一轮条件 GET 状态（etag/lm/sha）
        global _state_old
        if os.path.exists(EXCLUDE_STATE_FILE):
            try:
                with open(EXCLUDE_STATE_FILE, 'r', encoding='utf-8') as f:
                    _state_old = json.load(f)
            except Exception:
                _state_old = {}
        # 并发下载所有上游规则
        all_rules = fetch_all_sources(EXCLUDE_SOURCES)
        # 【新增】保存本轮状态并裁剪缓存正文
        _save_state()
        for rule in all_rules:
            if rule.startswith(('||', '@@||')):
                exclude_domains.add(extract_domain(rule))
            elif rule.startswith(('0.0.0.0', '127.0.0.1')):
                parts = rule.split()
                if len(parts) > 1:
                    exclude_domains.add(parts[1].lower())
            else:
                if '/' not in rule and '.' in rule:
                    exclude_domains.add(rule.lower())
                exclude_exact.add(rule)
        print(f"  📊 提取 {len(exclude_domains)} 个域名, {len(exclude_exact)} 条精确规则")
    else:
        print("⚠️ 未配置需要剔除的上游源 (EXCLUDE_SOURCES)")

    # 处理目标文件，并累计剩余有效规则数
    total_count = 0
    for f in TARGET_FILES:
        total_count += process_file(f, exclude_domains, exclude_exact)

    # 更新 README（复用已统计好的 total_count，避免二次读取大文件）
    update_readme(total_count if total_count > 0 else None)

    print("\n🎉 剔除与统计更新完成！")


if __name__ == "__main__":
    main()
