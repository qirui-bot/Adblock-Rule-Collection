# -- coding: utf-8 --
"""
双栈 Hosts 转 ABP 规则生成器 (Ultimate Clean & User-Friendly Edition)

功能概述：
    解析多个上游双栈 Hosts / ABP 规则源，提取有效域名，
    转化为统一的 ABP (Adblock Plus) 格式，并进行深度清洗、去重、优化。

核心特性：
    - 自动安装缺失依赖（requests、tqdm）
    - CI 环境（GitHub Actions）自适应：禁用彩色输出与进度条
    - 彩色日志分级输出（info / success / warning / error）
    - 带进度条的抓取与清洗流程
    - 临时目录备份旧文件，防止数据丢失
    - SHA-256 文件校验
    - 数据漏斗统计（含各上游源具体新增规则数量）
    - 兼容高级 ABP 语法（通配符、白名单 @@||、$dnsrewrite 等）
    - 后缀树 (Suffix Trie) 深度去重，消除冗余子域名规则
    - 自动更新 README.md 中的仓库状态与上游源列表
    - 严格 DNS 层过滤：剔除所有美容规则、正则表达式及网络层路径规则
    - 使用 ThreadPoolExecutor 并行抓取上游源，显着缩短下载耗时
    - 【新增】上游指纹短路：无变化时快速跳过整轮生成
    - 【本次优化】上游正文缓存：304 命中直接复用本地 gz 正文，避免每轮全量重下
    - 【本次优化:方案B】新增统计门控：CI 默认跳过 45MB 旧文件读取 + 百万级 set 差集
    - 【本次优化】白名单判定改为按点对齐的后缀集合查找（_is_whitelisted）
"""

import os
import sys
import re
import time
import json
import gzip
import shutil
import hashlib
import tempfile
import threading
import ipaddress
import subprocess
import traceback
import random
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse
from concurrent.futures import ThreadPoolExecutor, as_completed

# =====================================================================
# 0. 环境预检与 CI (GitHub Actions) 自适应
# =====================================================================

# 检查 Python 版本，低于 3.8 则终止运行
if sys.version_info < (3, 8):
    print("❌ 错误: 本脚本需要 Python 3.8 或更高版本。请升级您的 Python 环境。")
    sys.exit(1)

# 判断当前是否运行在 GitHub Actions CI 环境中
IS_CI = os.getenv("GITHUB_ACTIONS") == "true"

# Windows 非 CI 环境下启用 ANSI 转义序列支持（使彩色输出生效）
if os.name == 'nt' and not IS_CI:
    os.system('')

class Colors:
    """
    终端颜色常量类。
    在 CI 环境中所有颜色代码置为空字符串，避免日志中出现乱码转义符。
    """
    RESET   = "" if IS_CI else "\033[0m"
    BOLD    = "" if IS_CI else "\033[1m"
    RED     = "" if IS_CI else "\033[91m"
    GREEN   = "" if IS_CI else "\033[92m"
    YELLOW  = "" if IS_CI else "\033[93m"
    BLUE    = "" if IS_CI else "\033[94m"
    CYAN    = "" if IS_CI else "\033[96m"
    MAGENTA = "" if IS_CI else "\033[95m"

def log_info(msg):
    """输出蓝色信息级别日志"""
    print(f"{Colors.BLUE}ℹ️  {msg}{Colors.RESET}")

def log_success(msg):
    """输出绿色成功级别日志"""
    print(f"{Colors.GREEN}✅ {msg}{Colors.RESET}")

def log_warning(msg):
    """
    输出黄色警告级别日志。
    CI 环境下使用 GitHub Actions 专用的 ::warning:: 格式，
    以便在 Actions 面板中正确显示警告注释。
    """
    if IS_CI:
        print(f"::warning::{msg}")
    else:
        print(f"{Colors.YELLOW}⚠️  {msg}{Colors.RESET}")

def log_error(msg):
    """
    输出红色错误级别日志。
    CI 环境下使用 GitHub Actions 专用的 ::error:: 格式。
    """
    if IS_CI:
        print(f"::error::{msg}")
    else:
        print(f"{Colors.RED}❌ {msg}{Colors.RESET}")

# =====================================================================
# 1. 依赖自动安装 (带权限容错)
# =====================================================================

def install_package(package):
    """
    自动安装指定的 Python 包。
    先尝试全局安装，若因权限不足失败，则回退到 --user 模式安装。
    若两种方式均失败，输出错误提示并终止程序。

    Args:
        package (str): 需要安装的 pip 包名
    """
    print(f"📦 正在自动安装缺失依赖: {package}...")
    try:
        # 第一次尝试：全局安装
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", package])
    except subprocess.CalledProcessError:
        try:
            # 第二次尝试：用户级安装（无需管理员权限）
            subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "--user", package])
        except subprocess.CalledProcessError:
            log_error(f"无法安装 {package}，请手动执行: pip install {package}")
            sys.exit(1)

# 尝试导入 requests，若缺失则自动安装后再导入
try:
    import requests
except ImportError:
    install_package("requests")
    import requests

# 尝试导入 tqdm（进度条库），若缺失则自动安装后再导入
try:
    from tqdm import tqdm
except ImportError:
    install_package("tqdm")
    from tqdm import tqdm

# =====================================================================
# 1.5 【新增】内容清洗函数：去除动态头部注释，稳定指纹
# =====================================================================

def clean_body_for_hash(text):
    """
    清洗文本：去除动态头部注释（时间戳 / 版本号），
    只保留规则正文用于计算稳定哈希。

    这样可避免上游源每次更新注释中的 `! Last modified: xxx`
    或 `! Version: xxx` 造成指纹抖动，导致短路失效。

    Args:
        text (str): 原始响应文本

    Returns:
        str: 仅包含规则正文的规范文本
    """
    lines = text.splitlines()
    cleaned = []
    for line in lines:
        s = line.strip()
        if not s:
            continue
        # 跳过 ABP 标准注释 (!) 和 hosts 标准注释 (#)
        if s.startswith('!') or s.startswith('#'):
            continue
        # 跳过元数据头 (如 [Adblock Plus 2.0])
        if s.startswith('['):
            continue
        cleaned.append(s)
    return '\n'.join(cleaned)

# =====================================================================
# 2. 核心配置区 (硬编码，保持仓库绝对整洁)
# =====================================================================

# 上游规则源 URL 列表
# 包含多个知名 Hosts / ABP 规则仓库的原始文件地址
# 脚本会依次抓取并解析这些源
UPSTREAM_URLS = [
    "https://raw.githubusercontent.com/Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts0",
    "https://raw.githubusercontent.com/Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts1",
    "https://raw.githubusercontent.com/Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts2",
    "https://raw.githubusercontent.com/Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts3",
    "https://raw.githubusercontent.com/Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts4",
    "https://raw.githubusercontent.com/Ultimate-Hosts-Blacklist/Ultimate.Hosts.Blacklist/master/hosts/hosts5",
    "https://raw.githubusercontent.com/hululu1068/AdGuard-Rule/main/rule/all.txt",
    "https://raw.githubusercontent.com/fynks/blocklists/main/blocklists/personal.txt",
    "https://raw.githubusercontent.com/elliottophellia/adlist/main/hosts",
    "https://filters.adtidy.org/android/filters/3_optimized.txt",
    "https://filters.adtidy.org/android/filters/17_optimized.txt",
    "https://qirui-bot.github.io/HyperADRules/dns.txt",
    "https://qirui-bot.github.io/HyperADRules/allow.txt",
    "https://hblock.molinero.dev/hosts_adblock.txt",
    "https://raw.githubusercontent.com/vip592850-blip/ros-routing-rules/main/reject_adlist.txt",
    "https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts",
    "https://raw.githubusercontent.com/nanzhinet/adblockfilters/main/rules/adblockdns.txt",
]

# 并行抓取的最大线程数（I/O 密集型任务，10~15 之间较为合适）
# 若担心触发上游限流，可下调至 5~6；若网络条件极佳可上调至 15~20
MAX_DOWNLOAD_WORKERS = 15

# 【本次优化】上游正文缓存目录（走 actions/cache，不入 git）
# 304 命中时从此目录的 <sha>.gz 复用旧正文，避免每轮全量重下
UPSTREAM_CACHE_DIR = "upstream_cache"

# 白名单域名集合
# 这些域名及其所有子域名不会被拦截，而是生成 @@|| 白名单规则
# 包含：AdGuard 官方域名、常见路由器管理地址、被误杀的正常网站
WHITELIST_DOMAINS = {
    "adguard.com", "adguard-dns.io", "adguard.info",
    "fritz.box", "fritz.nas", "fritz.repeater", "router.asus.com", "miwifi.com",
    "change.org", "binance.com", "freshbooks.com", "freepik.com", "garmin.com",
    "leadpages.co", "clickfunnels.com", "wixsite.com", "weebly.com", "ck.page"
}

# 【本次优化】白名单判定辅助函数
# 语义等价于：domain == w or domain.endswith('.' + w)
# 但改用按点对齐的后缀集合查找，避免 O(len(WHITELIST_DOMAINS)) 的逐个 endswith 扫描。
def _is_whitelisted(domain: str) -> bool:
    parts = domain.split('.')
    return any('.'.join(parts[i:]) in WHITELIST_DOMAINS for i in range(len(parts)))

# =====================================================================
# 3. 正则表达式引擎 (清洗管道)
# =====================================================================

# 匹配 Hosts 文件中的 IP 前缀行，捕获后面的域名部分
# 支持 0.0.0.0、0.0.0、127.0.0.1、localhost 等常见前缀
RE_HOSTS_PREFIX = re.compile(r'^(?:0\.0\.0\.0|0\.0\.0|127\.0\.0\.1|localhost)[.\-]?(.*)$', re.IGNORECASE)

# 匹配免费托管平台上的随机哈希子域名（通常是钓鱼/垃圾站点）
# 例如：a1b2c3d4e5f6.netlify.app、xyz789abc123.vercel.app
RE_FREE_HOSTING_HASH = re.compile(
    r'^[a-z0-9\-]{12,}\.(netlify\.app|vercel\.app|web\.app|firebaseapp\.com|pages\.dev|000webhostapp\.com|github\.io|glitch\.me|repl\.co)$'
)

# 匹配纯数字域名（如 12345.com）或裸 IP 地址，这些通常是无效/低质量条目
RE_PURE_NUMERIC_OR_IP = re.compile(r'^(\d+\.(com|net|org|xyz|top|club|info|biz)|\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})$')

# 匹配内网/本地保留后缀，这些域名不应出现在公共拦截列表中
RE_MALFORMED_SUFFIX = re.compile(r'\.(domain\.name|local|lan|corp|internal|home|nas)$')

# 标准域名合法性校验正则
# 规则：总长度 1-253 字符，每级标签 1-63 字符，仅含字母数字和连字符，顶级域 2-63 字符
RE_DOMAIN_VALID = re.compile(r'^(?=.{1,253}$)(?:[A-Za-z0-9\-]{1,63}\.)+[A-Za-z0-9\-]{2,63}$')

# =====================================================================
# 4. 核心解析函数 (精准剥离修饰符，绝对拦截路径特征)
# =====================================================================

# ABP 语法中合法的 # 开头前缀（美容规则等）
# 这些规则在 DNS 层面无法处理，解析时会被识别并丢弃
_VALID_HASH_PREFIXES = ("##", "#@#", "#$#", "#$@#", "#?#", "#@?#", "#%#")

# 【新增】模块级常量：将原 parse_line 内每行重建的 reserved 集合提升，并加入常见合法 IP 快路径
_RESERVED_DOMAINS = frozenset({
    'localhost', 'localhost.localdomain', 'broadcasthost',
    'ip6-localhost', 'ip6-loopback', 'ip6-localnet',
    'ip6-mcastprefix', 'ip6-allnodes', 'ip6-allrouters'
})
_FAST_IPS = frozenset({'0.0.0.0', '127.0.0.1', '::', '::1'})

def is_comment_line(line: str) -> bool:
    """
    判断一行是否为注释行。

    注释行的判定规则：
    - 以 '!' 开头（ABP 标准注释）
    - 以 '[' 开头（Adblock 元数据头，如 [Adblock Plus 2.0]）
    - 以 '#' 开头，但不属于合法的 ABP 美容规则前缀

    Args:
        line (str): 待判断的文本行

    Returns:
        bool: True 表示是注释行，应跳过
    """
    if line.startswith('!') or line.startswith('['):
        return True
    if line.startswith('#') and not line.startswith(_VALID_HASH_PREFIXES):
        return True
    return False

def parse_line(line: str):
    """
    智能解析每一行规则，将其分类为纯域名或 ABP 规则。

    解析策略优先级：
    A) @@ 开头 → 白名单规则，直接保留
    B) / 开头 → 正则表达式规则，DNS 层无法处理，丢弃
    C) || 开头 → ABP 拦截规则，剥离 $ 修饰符后提取域名部分
       - 若包含 / ? | 等路径/参数特征，判定为网络层规则，丢弃
       - 若包含 * 通配符，保留为 ABP 规则
       - 若为合法纯域名，归类为 DOMAIN
    D) ## 等美容规则前缀 → DNS 无法处理，丢弃
    E) Hosts 格式 (IP + 域名) → 提取纯域名
    F) 单列纯域名 → 直接归类为 DOMAIN

    Args:
        line (str): 待解析的文本行

    Returns:
        tuple|None: ('DOMAIN', domain) 或 ('ABP_RULE', rule) 或 None（丢弃）
    """
    stripped = line.strip()

    # 跳过空行和注释行
    if not stripped or is_comment_line(stripped):
        return None

    # 🔥 策略 A: 识别并保留白名单规则（@@ 开头）
    if stripped.startswith('@@'):
        return ('ABP_RULE', stripped)

    # 🔥 策略 B: 坚决丢弃正则表达式规则（/ 开头，DNS 层面无法处理）
    if stripped.startswith('/'):
        return None

    # 🔥 策略 C: 专门处理 || 开头的拦截规则（核心修复）
    if stripped.startswith('||'):
        # 步骤 1: 精准剥离 $ 修饰符（如 $important, $third-party 等），只取域名部分
        base_rule = stripped.split('$')[0]

        # 步骤 2: 提取 || 和 ^ 之间的内容（自动补全缺失的 ^）
        if base_rule.endswith('^'):
            domain_part = base_rule[2:-1]
        else:
            domain_part = base_rule[2:]

        # 🔥 步骤 3: 绝对防线 —— 只要包含 / ? |，直接判定为网络层/路径规则，坚决丢弃
        if '/' in domain_part or '?' in domain_part or '|' in domain_part:
            return None

        # 步骤 4: 剩下的才可能是合法的域名或域名通配符
        if '*' in domain_part:
            # 包含通配符，保留为 ABP 规则格式
            return ('ABP_RULE', f"||{domain_part}^")
        elif RE_DOMAIN_VALID.match(domain_part):
            # 合法纯域名，归类为 DOMAIN（后续统一转 ABP 格式）
            return ('DOMAIN', domain_part)
        else:
            # 非标准但可能是有效的 ABP 域名模式，保留为 ABP 规则
            return ('ABP_RULE', f"||{domain_part}^")

    # 🔥 策略 D: 其他高级 ABP 规则（如 ## 美容规则），DNS 无法处理，坚决丢弃
    if any(stripped.startswith(p) for p in _VALID_HASH_PREFIXES):
        return None

    # 策略 E: 解析 Hosts 格式（IP 地址 + 域名）
    parts = stripped.split()
    if len(parts) >= 2:
        ip_part, domain_part = parts[0], parts[1]
        # 【修改】常见合法 IP 快路径，避免每行构造 ipaddress 对象；其余输入仍走原校验
        if ip_part in _FAST_IPS:
            is_ip = True
        else:
            try:
                ipaddress.ip_address(ip_part)
                is_ip = True
            except ValueError:
                is_ip = False
        if is_ip:
            # 【修改】使用模块级常量，不再每行重建集合
            if domain_part.lower() in _RESERVED_DOMAINS:
                return None
            return ('DOMAIN', domain_part)

    # 策略 F: 单列纯域名（无 IP 前缀）
    if len(parts) == 1:
        return ('DOMAIN', parts[0])

    # 无法识别的行格式，丢弃
    return None

# =====================================================================
# 5. 深度清洗与去重管道
# =====================================================================

def clean_and_optimize_domains(raw_domains):
    """
    对原始域名集合执行深度清洗与优化。

    清洗流程（按顺序执行）：
    1. 统一转小写、去除空白
    2. 尝试从残留的 Hosts 前缀中恢复域名
    3. 域名合法性校验（RE_DOMAIN_VALID）
    4. 剔除纯数字域名和裸 IP 地址
    5. 剔除内网/本地保留后缀域名
    6. 白名单域名直接放行（不参与后续过滤）
    7. 剔除免费托管平台上的随机哈希子域名（钓鱼/垃圾站）
    8. 后缀树去重：若父域名已存在，则剔除其所有子域名

    Args:
        raw_domains (set): 原始解析出的域名集合

    Returns:
        tuple: (final_domains: set, stats: dict)
            - final_domains: 清洗后的最终域名集合
            - stats: 各清洗步骤的统计计数
    """
    log_info("🧹 启动深度清洗与优化管道...")

    # 统计字典：记录各清洗步骤剔除/处理的域名数量
    stats = {'restored': 0, 'phishing': 0, 'whitelisted': 0, 'redundant': 0, 'malformed': 0}
    cleaned_domains = set()

    # 使用 tqdm 进度条遍历所有原始域名（CI 环境下禁用进度条）
    iterator = tqdm(raw_domains, desc="清洗域名", ncols=80, colour="cyan", disable=IS_CI)

    for domain in iterator:
        # 统一转小写并去除首尾空白
        domain = domain.strip().lower()
        if not domain:
            continue

        # 步骤 1: 检查是否残留 Hosts 前缀（如 "0.0.0.0example.com"），尝试恢复
        match = RE_HOSTS_PREFIX.match(domain)
        if match:
            restored_domain = match.group(1)
            if restored_domain and RE_DOMAIN_VALID.match(restored_domain):
                domain = restored_domain
                stats['restored'] += 1
            else:
                stats['malformed'] += 1
                continue

        # 步骤 2: 域名合法性校验
        if not RE_DOMAIN_VALID.match(domain):
            stats['malformed'] += 1
            continue

        # 步骤 3: 剔除纯数字域名和裸 IP 地址
        if RE_PURE_NUMERIC_OR_IP.match(domain):
            stats['malformed'] += 1
            continue

        # 步骤 4: 剔除内网/本地保留后缀
        if RE_MALFORMED_SUFFIX.search(domain):
            stats['malformed'] += 1
            continue

        # 步骤 5: 白名单域名直接放行，不参与后续过滤
        # 🔧 修复：白名单域名也需要进行合法性校验，避免无效域名进入白名单
        if _is_whitelisted(domain):
            if RE_DOMAIN_VALID.match(domain):  # 新增：白名单域名合法性校验
                cleaned_domains.add(domain)
                stats['whitelisted'] += 1
            else:
                stats['malformed'] += 1  # 不合法的白名单域名计入畸形统计
            continue

        # 步骤 6: 剔除免费托管平台上的随机哈希子域名（高概率钓鱼/垃圾站）
        if RE_FREE_HOSTING_HASH.match(domain):
            stats['phishing'] += 1
            continue

        # 通过所有检查，加入清洗后集合
        cleaned_domains.add(domain)

    # 步骤 7: 剔除冗余子域名
    # 原理：若父域名（如 example.com）已在集合中，
    # 则其子域名（如 ad.example.com）是冗余的，因为拦截父域名已覆盖所有子域名
    log_info("🔍 正在剔除冗余子域名...")
    # 按域名长度升序排序，确保父域名先被处理
    sorted_domains = sorted(cleaned_domains, key=len)
    final_domains = set()

    for domain in sorted_domains:
        parts = domain.split('.')
        is_redundant = False
        # 逐级检查是否存在已收录的父域名
        for i in range(1, len(parts)):
            if '.'.join(parts[i:]) in final_domains:
                is_redundant = True
                break
        if not is_redundant:
            final_domains.add(domain)
        else:
            stats['redundant'] += 1

    return final_domains, stats

# =====================================================================
# 6. 后缀树 (Suffix Tree) 深度去重引擎
# =====================================================================

def suffix_tree_dedup(rules):
    """
    使用后缀树（反转 Trie 树）对 ABP 规则进行无损深度去重。

    算法原理：
    1. 将规则分为"纯域名规则"和"高级规则"（含通配符等）
    2. 对纯域名规则，将域名按 '.' 分割后反转，插入 Trie 树
       例如 "ad.example.com" → ["com", "example", "ad"]
    3. 插入时若经过已标记 is_end 的节点，说明存在更短的父域名，当前域名为冗余
    4. 遍历 Trie 树提取所有非冗余域名
    5. 对高级规则，检查其域名部分是否已被纯域名规则覆盖

    Args:
        rules (set): 待去重的 ABP 规则集合

    Returns:
        set: 去重后的最终规则集合
    """
    log_info("🌳 启动后缀树 (Suffix Tree) 深度去重管道...")

    # 分类：纯域名规则 vs 高级规则（含通配符 * 或其他特殊语法）
    pure_domains, advanced_rules = set(), set()

    for rule in rules:
        # 纯域名规则特征：以 || 开头、以 ^ 结尾、不含 $ 修饰符和 * 通配符
        if rule.startswith('||') and rule.endswith('^') and '$' not in rule and '*' not in rule:
            pure_domains.add(rule[2:-1])  # 提取 || 和 ^ 之间的域名
        else:
            # 尝试从高级规则中提取域名部分（允许包含 * 通配符）
            match = re.match(r'^\|\|([a-zA-Z0-9*.\-]+)\^', rule)
            if match:
                advanced_rules.add((rule, match.group(1)))
            else:
                # 无法提取域名的规则（如白名单等），保留但不参与去重
                advanced_rules.add((rule, None))

    final_pure_domains = set()
    for domain in pure_domains:
        parts = domain.split('.')
        for i in range(1, len(parts)):
            if '.'.join(parts[i:]) in pure_domains:   # 查原集合，与插入顺序无关
                break
        else:
            final_pure_domains.add(domain)

    # 过滤高级规则：若其域名部分已被纯域名规则覆盖，则剔除
    final_advanced_rules = set()
    for rule, domain in advanced_rules:
        if domain:
            parts, is_covered = domain.split('.'), False
            # 检查该域名的任意后缀是否已在纯域名集合中
            for i in range(len(parts)):
                if '.'.join(parts[i:]) in final_pure_domains:
                    is_covered = True
                    break
            if not is_covered:
                final_advanced_rules.add(rule)
        else:
            # 无法提取域名的规则直接保留
            final_advanced_rules.add(rule)

    # 合并纯域名规则和高级规则，生成最终集合
    final_rules = set(f"||{d}^" for d in final_pure_domains)
    final_rules.update(final_advanced_rules)

    log_success(f"🌳 后缀树去重完成：剔除 {len(rules) - len(final_rules)} 条冗余规则。")
    return final_rules

# =====================================================================
# 7. 网络请求、备份与临时文件清理
# =====================================================================

# =====================================================================
# 【本次优化:方案①】上游正文缓存（与 custom_rules_injector.py 同款模式）
# =====================================================================
# 目的：304 命中时直接复用本地 <sha>.gz 正文，避免"任意一源变更 → 全量串行重下"。
# 安全：缓存键是内容 sha（命中即内容逐字节等价）；读写失败/缺失 → 自动退化为无条件 GET。
# =====================================================================

def _read_body(sha):
    """从本地缓存读取正文（gzip 压缩）。sha 为空或文件不存在/损坏则返回 None。"""
    if not sha:
        return None
    path = os.path.join(UPSTREAM_CACHE_DIR, sha + ".gz")
    if not os.path.exists(path):
        return None
    try:
        with gzip.open(path, "rt", encoding="utf-8", errors="ignore") as f:
            return f.read()
    except Exception:
        return None

def _write_body(sha, text):
    """将正文原子写入本地缓存（gzip 压缩）。写失败不影响主流程（下次走无条件 GET 兜底）。"""
    if not sha or text is None:
        return
    try:
        os.makedirs(UPSTREAM_CACHE_DIR, exist_ok=True)
        path = os.path.join(UPSTREAM_CACHE_DIR, sha + ".gz")
        tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass

def _prune_cache(referenced_shas):
    """清理 upstream_cache 中不再被 state 引用的缓存文件，控制磁盘占用。"""
    if not os.path.isdir(UPSTREAM_CACHE_DIR):
        return
    ref = set(s for s in referenced_shas if s)
    for name in os.listdir(UPSTREAM_CACHE_DIR):
        if not name.endswith(".gz"):
            continue
        sha = name[:-3]
        if sha not in ref:
            try:
                os.remove(os.path.join(UPSTREAM_CACHE_DIR, name))
            except OSError:
                pass

# 【本次优化:方案①】每线程独立 Session，跨轮复用连接（降低 TLS 握手开销）
_thread_local = threading.local()

def _get_session():
    """返回当前线程绑定的 requests.Session（首次调用时自动初始化）。"""
    sess = getattr(_thread_local, "session", None)
    if sess is None:
        sess = requests.Session()
        # 每线程连接池设小一点即可（同一线程串行使用，连接复用）
        sess.mount("https://", requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=4))
        sess.mount("http://", requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=4))
        _thread_local.session = sess
    return sess

# ---- A1: 替换 fetch_with_retry + fetch_all_parallel，新增 _http_get/_fingerprint ----
def _http_get(url, meta, retries=5, timeout=30):
    """
    带条件请求（If-None-Match / If-Modified-Since）的 HTTP GET。
    返回 (text, new_meta)：
      - 若 304 → 优先从本地缓存读正文；命中返回 (cached_text, 原 meta)，未命中返回 (None, 原 meta)
      - 若 200 → 写入缓存并返回 (text, 新 meta: etag/lm/sha)
      - 若全部重试失败 → (None, 原 meta)
    meta 来自 pipeline_state.json 的 http 字段。
    """
    headers = {}
    if meta.get("etag"): headers["If-None-Match"] = meta["etag"]
    if meta.get("lm"):   headers["If-Modified-Since"] = meta["lm"]
    for i in range(retries):
        try:
            r = _get_session().get(url, headers=headers, timeout=timeout)
            if r.status_code == 304:
                # 【本次优化:方案①】304 命中：直接复用本地缓存正文（命中即内容等价）
                cached = _read_body(meta.get("sha"))
                return cached, meta
            r.raise_for_status()
            sha = hashlib.sha256(clean_body_for_hash(r.text).encode("utf-8", "ignore")).hexdigest()
            # 【本次优化:方案①】200 新正文写入缓存，供下轮 304 复用
            _write_body(sha, r.text)
            return r.text, {"etag": r.headers.get("ETag"),
                            "lm": r.headers.get("Last-Modified"), "sha": sha}
        except Exception as e:
            if i < retries - 1:
                delay = 2 ** i + random.uniform(0, 1)          # 1→2→4→8s + 0~1s 抖动
                resp = getattr(e, "response", None)
                if resp is not None and resp.status_code in (429, 503):
                    ra = resp.headers.get("Retry-After")
                    if ra and ra.isdigit():
                        delay = max(delay, min(int(ra), 60))   # 尊重限流头，封顶 60s
                time.sleep(delay)
            else:
                log_warning(f"抓取失败 {url} -> {e}")
                return None, meta

def fetch_all_parallel(urls, max_workers=MAX_DOWNLOAD_WORKERS, http_meta=None):
    """
    使用线程池并行抓取所有上游源（条件请求版）。

    返回值：
      - url_contents: {url: text | None}；None 表示 304 但本地无缓存，或抓取失败
      - new_meta:     {url: {etag, lm, sha}}，用于下轮条件请求与指纹计算
    """
    http_meta = http_meta or {}
    url_contents, new_meta = {}, {}
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map = {executor.submit(_http_get, u, http_meta.get(u, {})): u for u in urls}
        for future in tqdm(as_completed(future_map), total=len(urls),
                           desc="抓取上游源", ncols=80, colour="green", disable=IS_CI):
            u = future_map[future]
            try:
                content, meta = future.result()
            except Exception as e:
                log_warning(f"抓取异常 {u} -> {e}")
                content, meta = None, http_meta.get(u, {})
            url_contents[u] = content
            new_meta[u] = meta
    return url_contents, new_meta

def _fingerprint(meta):
    """
    基于 url + 上游内容 sha + 关键配置文件字节计算指纹。
    上游内容无变化且配置文件无变化 → 指纹不变 → 可短路。

    【升级】返回 (总哈希, 明细字典)，明细用于指纹差异分析，
    100% 对齐 HyperADRules 的诊断粒度（可定位到具体 CFG 文件）。
    """
    h = hashlib.sha256()
    details = {}
    # 1. 记录所有上游 URL 的独立哈希明细
    for u in UPSTREAM_URLS:
        sha = meta.get(u, {}).get("sha") or "MISSING"
        details[f"URL:{u}"] = sha
        h.update(u.encode()); h.update(b"\x00")
        h.update(sha.encode()); h.update(b"\x00")
    # 2. 记录所有配置文件的独立哈希明细
    for cfg in ("custom_rules_injector.py", "Adblock_Rule_Generator.py", "custom_sources.txt"):
        if os.path.exists(cfg):
            content = open(cfg, "rb").read()
            details[f"CFG:{cfg}"] = hashlib.sha256(content).hexdigest()
            h.update(content)
    return h.hexdigest(), details
# ---- 原有 fetch_with_retry 保留（供可能的外部调用），但 main 不再调用 ----
def fetch_with_retry(url, retries=3, timeout=15):
    """
    带重试机制的 HTTP GET 请求（保留以兼容，main 中已改用 _http_get）。
    """
    for i in range(retries):
        try:
            response = requests.get(url, timeout=timeout)
            response.raise_for_status()
            return response.text
        except Exception as e:
            if i < retries - 1:
                wait_time = 2 ** i
                time.sleep(wait_time)
            else:
                log_warning(f"抓取失败 {url} -> {e}")
                return None

def backup_to_temp_dir(file_path):
    """
    将指定文件备份到系统临时目录。
    备份文件名包含时间戳，避免覆盖。

    Args:
        file_path (str): 需要备份的文件路径
    """
    if os.path.exists(file_path):
        temp_dir = tempfile.gettempdir()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = os.path.join(temp_dir, f"ADBLOCK_RULE_{timestamp}.bak")
        shutil.copy2(file_path, backup_path)  # copy2 保留文件元数据
        log_success(f"旧文件已备份至: {Colors.CYAN}{backup_path}{Colors.RESET}")

def calculate_sha256(file_path):
    """
    计算文件的 SHA-256 哈希值，用于完整性校验。
    🔧 优化：使用更大的读取块（64KB），提高大文件处理效率。

    Args:
        file_path (str): 目标文件路径

    Returns:
        str: 十六进制格式的 SHA-256 哈希字符串
    """
    sha256_hash = hashlib.sha256()
    with open(file_path, "rb") as f:
        # 🔧 优化：块大小从 4096 字节增大到 65536 字节（64KB），减少 I/O 次数
        for byte_block in iter(lambda: f.read(65536), b""):
            sha256_hash.update(byte_block)
    return sha256_hash.hexdigest()

def load_previous_rules(file_path):
    """
    从上一次生成的规则文件中加载规则集合。
    用于对比计算新增规则数量。

    Args:
        file_path (str): 规则文件路径

    Returns:
        set: 旧规则集合，若文件不存在则返回空集合
    """
    if not os.path.exists(file_path):
        return set()
    
    previous_rules = set()
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                # 跳过注释行和空行
                if line and not line.startswith('!'):
                    previous_rules.add(line)
    except Exception as e:
        log_warning(f"读取旧规则文件失败: {e}")
    
    return previous_rules

# =====================================================================
# 8. 自动更新 README.md 状态
# =====================================================================

def update_readme(timestamp, num_rules, upstream_urls):
    """
    自动更新 README.md 中的仓库状态表格和上游源列表。

    通过 HTML 注释标记 <!-- AUTO_STATUS_START/END --> 和
    <!-- AUTO_UPSTREAM_START/END --> 定位需要替换的区域，
    使用正则表达式进行精准替换，不影响 README 的其他内容。

    🔧 修复：Markdown 表格的 | 两侧必须添加空格，否则渲染异常。

    Args:
        timestamp (str): 格式化的时间戳字符串
        num_rules (int): 最终规则总数
        upstream_urls (list): 上游源 URL 列表
    """
    readme_path = "README.md"
    if not os.path.exists(readme_path):
        return

    try:
        with open(readme_path, "r", encoding="utf-8") as f:
            content = f.read()

        num_rules_str = f"{num_rules:,}"

        # 构建仓库状态表格 HTML 块
        # 🔧 修复：| 两侧添加空格，确保 Markdown 表格正确渲染
        status_block = f"""<!-- AUTO_STATUS_START -->
<h3 align="center">📊 仓库状态</h3>

| 项目 | 状态 |
| --- | --- |
| 🕐 最后更新时间 | {timestamp} (UTC+8) |
| 📏 规则总数 | {num_rules_str} 条 |
| 🔄 更新频率 | 每 2 小时自动更新 |
| 📦 文件格式 | ABP 兼容格式 (支持通配符/静默拦截，已剔除正则) |
<!-- AUTO_STATUS_END -->"""

        # 构建上游源列表的可折叠详情块
        upstream_rows = []
        for i, url in enumerate(upstream_urls, 1):
            source_name = extract_source_name(url)
            upstream_rows.append(f"| {i} | `{source_name}` | [链接]({url}) |")

        # 🔧 修复：| 两侧添加空格，确保 Markdown 表格正确渲染
        upstream_block = f"""<!-- AUTO_UPSTREAM_START -->
<details>
<summary>📋 点击展开完整上游源列表（共 {len(upstream_urls)} 个）</summary>

| 序号 | 上游源 | 链接 |
| --- | --- | --- |
{chr(10).join(upstream_rows)}
</details>
<!-- AUTO_UPSTREAM_END -->"""

        # 使用正则表达式替换标记区域内的内容（re.DOTALL 使 . 匹配换行符）
        content = re.sub(r'<!-- AUTO_STATUS_START -->.*?<!-- AUTO_STATUS_END -->', status_block, content, flags=re.DOTALL)
        content = re.sub(r'<!-- AUTO_UPSTREAM_START -->.*?<!-- AUTO_UPSTREAM_END -->', upstream_block, content, flags=re.DOTALL)

        # 写回更新后的内容
        with open(readme_path, "w", encoding="utf-8") as f:
            f.write(content)

        log_success("✅ README.md 状态已更新")
    except Exception as e:
        log_error(f"更新 README.md 失败: {e}")

# =====================================================================
# 9. 辅助函数：从 URL 提取简短源名称
# =====================================================================

def extract_source_name(url):
    """
    从上游 URL 提取用于 README 展示的简短源名称。

    规则：
    - 统一显示去掉协议和域名后的路径；
    - 如果路径为空，则回退显示域名。
    """
    try:
        parsed = urlparse(url)
        path = parsed.path.strip("/")
        return path if path else parsed.netloc.lower()
    except Exception:
        return url

# =====================================================================
# 10. 主流程
# =====================================================================

def main():
    """
    主执行流程：
    1. 加载上一次生成的规则文件
    2. 并行抓取所有上游源（ThreadPoolExecutor），随后顺序解析（记录每条规则的首次来源）
    3. 深度清洗域名
    4. 转换为 ABP 格式
    5. 后缀树去重
    6. 严格 DNS 层过滤
    7. 生成输出文件
    8. 输出详细数据漏斗报告（含各上游源具体新增规则数量）
    9. 更新 README.md
    """
    start_time = time.time()
    print(f"\n{Colors.BOLD}{Colors.CYAN}🚀 双栈 Hosts 转 ABP 规则生成器 (Ultimate Edition){Colors.RESET}\n")

    output_filename = "ADBLOCK_RULE_COLLECTION.txt"

    # 【本次优化:方案B】新增统计门控
    # - CI 默认关闭（该统计只喂日志报告，不参与任何规则生成/过滤/去重）
    # - 本地默认开启；随时可用 RULE_DIFF_STATS=1 或 =0 强制开关
    DIFF_STATS = os.getenv("RULE_DIFF_STATS", "0" if IS_CI else "1") == "1"

    try:
        # ---- 加载旧规则文件，用于计算新增规则 ----
        if DIFF_STATS:
            previous_rules = load_previous_rules(output_filename)
            if previous_rules:
                log_info(f"已加载旧规则文件，共 {len(previous_rules):,} 条规则，将计算新增规则数量")
            else:
                log_info("未找到旧规则文件，本次为首次生成")
        else:
            previous_rules = set()
            log_info("已跳过新增统计（RULE_DIFF_STATS=1 可开启）")

        # ---- 初始化数据容器 ----
        # 使用字典记录每条规则的首次来源，key 是规则/域名，value 是源名称
        raw_domains = {}        # 原始域名 → 首次出现的源
        kept_abp_rules = {}     # ABP 规则 → 首次出现的源
        failed_urls = []        # 抓取失败的 URL 列表
        upstream_stats = {}     # 各上游源的详细统计

        log_info(f"开始抓取并解析 {len(UPSTREAM_URLS)} 个上游源...")

        # ---- A2: 阶段 1 + 阶段 1a 条件请求与指纹短路（替换原整块）----
        state_file = "pipeline_state.json"
        prev_state = {}
        if os.path.exists(state_file):
            try: prev_state = json.load(open(state_file))
            except Exception: prev_state = {}

        log_info(f"⚡ 条件并发抓取（最大并发数: {MAX_DOWNLOAD_WORKERS}）...")
        url_contents, http_meta = fetch_all_parallel(
            UPSTREAM_URLS, max_workers=MAX_DOWNLOAD_WORKERS,
            http_meta=prev_state.get("http", {}))

        # ---- 阶段 1a: 上游指纹短路（100% 对齐 HyperADRules 版）----
        fingerprint, current_details = _fingerprint(http_meta)
        prev_details = prev_state.get("details", {})
        prev_fp = prev_state.get("fp", "")

        # ===== [对齐 HyperADRules] 4 行状态汇报 =====
        print(f"\n🔍 [短路诊断] 历史指纹: {prev_fp[:12] if prev_fp else '无(首次运行)'}...")
        print(f"🔍 [短路诊断] 本轮指纹: {fingerprint[:12]}...")
        failed_count = sum(1 for u in url_contents.values() if u is None)
        print(f"🔍 [短路诊断] 全部下载成功: {failed_count == 0}")
        print(f"🔍 [短路诊断] 产物文件存在: {os.path.exists(output_filename)}")
        # =============================================

        if prev_fp == fingerprint and os.path.exists(output_filename):
            print("✅ 条件全部满足，准备短路退出 (exit 42)\n")
            log_info("上游与配置无变化，短路：跳过解析/清洗/输出")
            # ===== [新增] 通知 GitHub Actions 跳过后续步骤 =====
            github_env = os.environ.get("GITHUB_ENV")
            if github_env:
                with open(github_env, "a", encoding="utf-8") as f:
                    f.write("SKIP_REST=true\n")
            # =====================================================
            prev_state.update({"fp": fingerprint, "http": http_meta, "details": current_details})
            with open(state_file, "w") as f: json.dump(prev_state, f)
            return

        # ===== [对齐 HyperADRules] 指纹差异分析 =====
        print(f"{Colors.BOLD}🚧 放弃短路，需要全量构建。原因:{Colors.RESET}")
        if prev_fp and prev_fp != fingerprint:
            print("  - 指纹变化！🔍 [指纹差异分析] 发现以下项发生了变化：")
            all_keys = set(list(prev_details.keys()) + list(current_details.keys()))
            changed_count = 0
            for k in sorted(all_keys):
                p = prev_details.get(k, "N/A")
                c = current_details.get(k, "N/A")
                if p != c:
                    print(f"    ❌ 变化项: {k}")
                    p_show = p[:16] if p != "N/A" else "N/A"
                    c_show = c[:16] if c != "N/A" else "N/A"
                    print(f"       上次: {p_show}...")
                    print(f"       本次: {c_show}...")
                    changed_count += 1
            if changed_count == 0:
                print("    ⚠️ 奇怪：明细没变，但总指纹变了")
        else:
            print("  - 首次运行，无历史指纹，或产物文件缺失。")
        print("")
        # =============================================

        # 需要构建：对 304/失败导致正文缺失的源补取正文
        # 【本次优化:方案①】顺序：本地缓存命中直接复用 → 未命中才并行 GET（复用 Session + 写缓存）
        missing_urls = [u for u in UPSTREAM_URLS if url_contents.get(u) is None]
        still_missing = []
        for u in missing_urls:
            cached = _read_body(http_meta.get(u, {}).get("sha"))
            if cached is not None:
                url_contents[u] = cached
            else:
                still_missing.append(u)
        if still_missing:
            # 【本次优化:方案①】并行补取 + Session 复用连接 + 写缓存
            def _refetch(u):
                for i in range(5):                      # 5 次尝试，指数退避
                    try:
                        r = _get_session().get(u, timeout=(10, 60))
                        r.raise_for_status()
                        sha = hashlib.sha256(clean_body_for_hash(r.text).encode("utf-8", "ignore")).hexdigest()
                        _write_body(sha, r.text)
                        return u, r.text, {"etag": r.headers.get("ETag"),
                                           "lm": r.headers.get("Last-Modified"),
                                           "sha": sha}
                    except Exception as e:
                        if i < 4:
                            time.sleep(2 ** i + random.uniform(0, 1))
                        else:
                            log_warning(f"补取正文失败 {u} -> {e}")
                            return u, None, http_meta.get(u, {})
            with ThreadPoolExecutor(max_workers=MAX_DOWNLOAD_WORKERS) as ex:
                for u, text, meta in ex.map(_refetch, still_missing):
                    if text is not None:
                        url_contents[u] = text
                        http_meta[u] = meta
        # 【修改点】补取后重新计算指纹与明细，确保 state 保存的是最终值
        fingerprint, current_details = _fingerprint(http_meta)
        # ---- A2 块结束 ----

        # ---- 阶段 1b: 顺序解析下载结果（纯 CPU 操作，速度极快） ----
        for url in tqdm(UPSTREAM_URLS, desc="解析上游源", ncols=80, colour="green", disable=IS_CI):
            content = url_contents.get(url)
            source_name = extract_source_name(url)

            # 为当前源初始化独立计数器
            url_domains_count = 0
            url_abp_rules_count = 0

            if content:
                # 逐行解析内容
                for line in content.splitlines():
                    result = parse_line(line)
                    if result:
                        if result[0] == 'DOMAIN':
                            domain = result[1]
                            url_domains_count += 1
                            # 仅记录首次出现的源
                            if domain not in raw_domains:
                                raw_domains[domain] = source_name
                        elif result[0] == 'ABP_RULE':
                            rule = result[1]
                            url_abp_rules_count += 1
                            # 仅记录首次出现的源
                            if rule not in kept_abp_rules:
                                kept_abp_rules[rule] = source_name
            else:
                failed_urls.append(url)

            # 记录当前上游源的统计信息
            upstream_stats[source_name] = {
                'domains': url_domains_count,
                'abp_rules': url_abp_rules_count,
                'total': url_domains_count + url_abp_rules_count,
                'status': '✅' if content else '❌ 抓取失败'
            }

        # ---- 阶段 2: 深度清洗与优化域名 ----
        final_domains, clean_stats = clean_and_optimize_domains(set(raw_domains.keys()))

        # ---- 阶段 3: 将清洗后的域名转换为 ABP 格式规则 ----
        final_abp_rules = {}  # 规则 → 来源
        for domain in final_domains:
            # 判断是否为白名单域名，是则生成 @@|| 白名单规则
            is_whitelist = _is_whitelisted(domain)
            if is_whitelist:
                rule = f"@@||{domain}^$important"
            else:
                rule = f"||{domain}^"
            # 保留来源信息
            final_abp_rules[rule] = raw_domains.get(domain, 'unknown')

        # 合并从上游源直接保留的 ABP 规则
        for rule, source in kept_abp_rules.items():
            if rule not in final_abp_rules:
                final_abp_rules[rule] = source

        # ---- 阶段 4: 后缀树深度去重 ----
        pre_dedup_count = len(final_abp_rules)
        deduped_rules_set = suffix_tree_dedup(set(final_abp_rules.keys()))
        suffix_tree_reduced = pre_dedup_count - len(deduped_rules_set)
        
        # 保留去重后的来源信息
        final_abp_rules = {rule: final_abp_rules[rule] for rule in deduped_rules_set if rule in final_abp_rules}

        # ---- 阶段 5: 严格 DNS 层过滤（终极防线） ----
        # 目标：确保最终输出仅包含 DNS 层面可执行的有效规则
        strict_dns_rules = {}  # 规则 → 来源

        for rule, source in final_abp_rules.items():
            rule = rule.strip()
            if not rule:
                continue

            # 处理白名单规则 (@@||...^)
            if rule.startswith('@@||'):
                match = re.match(r'^@@\|\|([a-zA-Z0-9*.\-]+)\^', rule)
                # 确保白名单域名中不含路径或参数特征
                if match and '/' not in match.group(1) and '?' not in match.group(1):
                    strict_dns_rules[f"@@||{match.group(1)}^$important"] = source
                continue

            # 处理拦截规则 (||...^)
            if rule.startswith('||') and rule.endswith('^'):
                domain_part = rule[2:-1]

                # 🔥 第一道防线：绝对不允许出现路径(/)、参数(?)、管道符(|)
                if '/' in domain_part or '?' in domain_part or '|' in domain_part:
                    continue

                # 🔥 第二道防线：处理通配符 '*'，并防范顶级域名误杀
                if '*' in domain_part:
                    # 跳过形如 *.com、*.net 等顶级域名通配（会造成大面积误杀）
                    if re.match(r'^\*\.[a-zA-Z]{2,6}$', domain_part):
                        continue
                    # 跳过国际化顶级域名通配（如 *.xn--xxx）
                    if re.match(r'^\*\.xn--[a-zA-Z0-9\-]+$', domain_part):
                        continue
                    # 合法通配符规则，添加 $dnsrewrite=NOERROR 后缀
                    strict_dns_rules[f"{rule}$dnsrewrite=NOERROR"] = source

                # 第三道防线：处理纯域名（通过正则校验）
                elif RE_DOMAIN_VALID.match(domain_part):
                    strict_dns_rules[f"{rule}$dnsrewrite=NOERROR"] = source

                # 第四道防线：处理 IP 地址（直接保留，不添加 dnsrewrite）
                else:
                    try:
                        ipaddress.ip_address(domain_part)
                        strict_dns_rules[rule] = source
                    except ValueError:
                        # 既非合法域名也非 IP，丢弃
                        continue
                continue

        # ---- 阶段 6: 生成输出文件 ----
        num_rules = len(strict_dns_rules)

        # 备份旧文件到临时目录
        backup_to_temp_dir(output_filename)

        # 生成 UTC+8 时间戳
        tz_utc8 = timezone(timedelta(hours=8))
        timestamp = datetime.now(tz_utc8).strftime("%Y-%m-%d %H:%M:%S")

        # 构建文件头部注释（ABP 标准格式）
        header = f"""! Title: Adblock-Rule-Collection (Strict DNS Rules)
! Description: 仅包含由 || 和 @@|| 开头且经过严格校验的有效 DNS 拦截规则。已自动剔除所有美容规则、正则及网络层路径规则。
! Homepage: https://github.com/qirui-bot/Adblock-Rule-Collection
! LICENSE1: https://github.com/qirui-bot/Adblock-Rule-Collection/blob/main/LICENSE-GPL%203.0
! LICENSE2: https://github.com/qirui-bot/Adblock-Rule-Collection/blob/main/LICENSE-CC-BY-NC-SA%204.0
! Generated: {timestamp} (UTC+8)
! Total rules: {num_rules}
"""

        # 写入输出文件：头部注释 + 排序后的规则
        with open(output_filename, "w", encoding="utf-8") as f:
            f.write(header)
            for rule in sorted(strict_dns_rules.keys()):
                f.write(rule + "\n")

        # ---- 阶段 7: 计算文件元数据 ----
        file_size_bytes = os.path.getsize(output_filename)
        # 根据文件大小选择合适的单位
        if file_size_bytes > 1024 * 1024:
            size_str = f"{file_size_bytes / (1024 * 1024):.2f} MB"
        else:
            size_str = f"{file_size_bytes / 1024:.2f} KB"

        file_hash = calculate_sha256(output_filename)
        elapsed_time = time.time() - start_time

        # ---- 阶段 8: 更新 README.md ----
        update_readme(timestamp, num_rules, UPSTREAM_URLS)

        # ---- 阶段 9: 计算各上游源的新增规则数量 ----
        # 【本次优化:方案B】统计门控：仅在 DIFF_STATS=True 时做差集与按源计数
        if DIFF_STATS:
            # 计算新增规则集合
            new_rules = set(strict_dns_rules.keys()) - previous_rules

            # 统计每个源贡献的新增规则数量
            source_new_counts = {}
            for rule in new_rules:
                source = strict_dns_rules.get(rule, 'unknown')
                source_new_counts[source] = source_new_counts.get(source, 0) + 1
        else:
            new_rules = set()
            source_new_counts = {}

        # ---- 阶段 10: 输出详细数据漏斗报告 ----
        print(f"\n{Colors.BOLD}📊 数据漏斗与体检报告:{Colors.RESET}")

        # 10.1 各上游源贡献明细（仅显示新增规则数量）
        print(f" │")
        print(f" ├─ {Colors.BOLD}📥 上游源新增规则明细:{Colors.RESET}")
        for source_name, stat in upstream_stats.items():
            status_icon = stat['status']
            if not DIFF_STATS:
                # 【本次优化:方案B】统计门控：跳过 new_count 展示，仅报解析计数
                if stat['total'] > 0:
                    print(f" │   ├─ {status_icon} {Colors.CYAN}{source_name}{Colors.RESET}: "
                          f"(本次解析 {stat['total']} 条)")
                else:
                    print(f" │   ├─ {status_icon} {Colors.CYAN}{source_name}{Colors.RESET}: "
                          f"无有效规则")
                continue
            new_count = source_new_counts.get(source_name, 0)
            
            if stat['total'] > 0:
                if new_count > 0:
                    print(f" │   ├─ {status_icon} {Colors.CYAN}{source_name}{Colors.RESET}: "
                          f"新增 {Colors.GREEN}{Colors.BOLD}+{new_count}{Colors.RESET} 条 "
                          f"(本次解析 {stat['total']} 条)")
                else:
                    print(f" │   ├─ {status_icon} {Colors.CYAN}{source_name}{Colors.RESET}: "
                          f"无新增 (本次解析 {stat['total']} 条)")
            else:
                print(f" │   ├─ {status_icon} {Colors.CYAN}{source_name}{Colors.RESET}: "
                      f"无有效规则")

        # 失败源汇总
        if failed_urls:
            print(f" │   └─ {Colors.RED}❌ 抓取失败源: {len(failed_urls)} 个{Colors.RESET}")
        else:
            print(f" │   └─ {Colors.GREEN}✅ 所有上游源抓取成功{Colors.RESET}")

        # 10.2 数据漏斗各阶段统计
        print(f" │")
        print(f" ├─ {Colors.BOLD}🔢 数据漏斗:{Colors.RESET}")
        print(f" │   ├─ 原始提取域名总数: {Colors.YELLOW}{len(raw_domains):,}{Colors.RESET}")
        print(f" │   ├─ 直接保留ABP规则: {Colors.YELLOW}{len(kept_abp_rules):,}{Colors.RESET}")
        print(f" │   │")
        print(f" │   ├─ {Colors.MAGENTA}🧹 深度清洗统计:{Colors.RESET}")
        print(f" │   │   ├─ 从Hosts前缀恢复: {clean_stats['restored']:,}")
        print(f" │   │   ├─ 剔除畸形域名: {clean_stats['malformed']:,}")
        print(f" │   │   ├─ 剔除钓鱼/垃圾站: {clean_stats['phishing']:,}")
        print(f" │   │   ├─ 白名单放行: {clean_stats['whitelisted']:,}")
        print(f" │   │   └─ 剔除冗余子域名: {clean_stats['redundant']:,}")
        print(f" │   │")
        print(f" │   ├─ 清洗后有效域名: {Colors.YELLOW}{len(final_domains):,}{Colors.RESET}")
        print(f" │   ├─ 合并后规则总数: {Colors.YELLOW}{pre_dedup_count:,}{Colors.RESET}")
        print(f" │   ├─ 🌳 后缀树去重剔除: {Colors.RED}{suffix_tree_reduced:,}{Colors.RESET} 条冗余")
        print(f" │   ├─ 去重后规则数: {Colors.YELLOW}{len(final_abp_rules):,}{Colors.RESET}")
        print(f" │   ├─ 🛡️ 严格DNS过滤剔除: {Colors.RED}{len(final_abp_rules) - num_rules:,}{Colors.RESET} 条无效规则")
        print(f" │   │")
        print(f" │   ├─ {Colors.GREEN}{Colors.BOLD}✅ 最终有效规则: {num_rules:,}{Colors.RESET}")
        if DIFF_STATS:
            print(f" │   └─ {Colors.GREEN}{Colors.BOLD}🆕 本次新增规则: {len(new_rules):,}{Colors.RESET}")
        else:
            print(f" │   └─ {Colors.YELLOW}📊 新增统计已跳过 (RULE_DIFF_STATS=1 开启){Colors.RESET}")

        # 10.3 文件元数据
        print(f" │")
        print(f" ├─ 📦 文件大小: {Colors.CYAN}{size_str}{Colors.RESET}")
        print(f" ├─ 🔐 SHA-256: {Colors.CYAN}{file_hash}{Colors.RESET}")
        print(f" └─ ⏱️  总耗时: {Colors.YELLOW}{elapsed_time:.2f} 秒{Colors.RESET}\n")

        log_success(f"成功生成文件: {Colors.CYAN}{output_filename}{Colors.RESET}")

        # ---- 阶段 11: 写入指纹状态文件，供下一轮短路判断 ----
        # ---- A3: 同时保存 http_meta（etag/lm/sha）与 details（独立哈希明细），供下轮诊断 ----
        with open(state_file, "w") as f:
            json.dump({"fp": fingerprint, "http": http_meta, "details": current_details}, f)
        # 【本次优化:方案①】清理不再被 state 引用的缓存文件，避免磁盘膨胀
        _prune_cache([http_meta.get(u, {}).get("sha") for u in UPSTREAM_URLS])

    except KeyboardInterrupt:
        # 用户手动中断（Ctrl+C），安全退出
        print(f"\n{Colors.YELLOW}⚠️ 用户中断，安全退出。{Colors.RESET}")
        sys.exit(0)
    except Exception as e:
        # 🔧 优化：记录完整的堆栈信息，便于调试定位问题
        log_error(f"发生未知错误: {e}")
        if not IS_CI:  # CI 环境下不输出堆栈，避免日志过长
            print(f"{Colors.RED}{traceback.format_exc()}{Colors.RESET}")
        sys.exit(1)

# =====================================================================
# 程序入口
# =====================================================================
if __name__ == "__main__":
    main()
