"""
Adblock 规则死链清洗脚本 (dns_cleaner.py) - 终极防误杀 & 缓存压缩 & README同步版
核心功能：
  1. 弃用 aiodns，改用 dnspython 精确区分 NXDOMAIN(真死) 和 SERVFAIL(假死)，确保 0 误杀。
  2. 引入增量缓存机制，大幅缩短每周运行时间。
  3. 【缓存压缩】使用 gzip 压缩 dns_cache.json，将 57MB 的缓存压缩至 10MB 以内，
     彻底解决 GitHub 50MB 警告，并大幅提升 CI 读写速度。
  4. 【精准同步】使用正则精确匹配 README.md 中的表格格式，自动更新规则总数。

【最小化优化说明】
- main() 不再使用 f.readlines() 一次性载入 45MB+ 规则文件。
- 改为两遍流式扫描：
  1) 第一遍仅提取域名、建立 rule -> domain 映射，并统计原始行数/逻辑毒瘤数；
  2) 第二遍根据 DNS 缓存状态流式过滤死链，写入临时文件。
- 使用 os.replace() 原子替换输出文件，避免中途异常损坏原文件。
- 保留原有 DNS 检查、缓存裁剪、README 同步逻辑不变。
"""
import re
import os
import time
import json
import gzip  # 【新增】引入 gzip 模块用于压缩缓存
import zlib  # 【方案E】TTL 确定性抖动
import asyncio
import multiprocessing  # 【新增】DNS 阶段多进程分片，吃满多核
from concurrent.futures import ProcessPoolExecutor  # 【新增】同上
import dns.resolver
import dns.asyncresolver
from datetime import datetime
import tqdm  # noqa: F401  # 故意加载仓库根目录的 tqdm.py 影子模块，注册 atexit 深度去重钩子（勿删）

# ================= 1. 核心配置区 =================
INPUT_FILE = "ADBLOCK_RULE_COLLECTION.txt"
OUTPUT_FILE = "ADBLOCK_RULE_COLLECTION.txt"
# 【核心修改】将缓存文件改为 gzip 压缩格式，解决 57MB 超限问题
CACHE_FILE = "dns_cache.json.gz"
README_FILE = "README.md"

# 【稳健配置】asyncio 协程并发 1000，保证速度且不触发 DNS 限速
MAX_WORKERS = 1000
DNS_TIMEOUT = 3.0  # 单次查询超时 3 秒

CACHE_ALIVE_DAYS = 7   # 存活域名 7 天内不复查
CACHE_DEAD_DAYS = 3    # 死链域名 3 天后复查
HEARTBEAT_SEC = 10     # 进度心跳间隔（秒）
# =================================================

# ================= 1.5 公共异步 DNS 引擎（国际初查 + CN/国际复核，多引擎分摊） =================
# 只用无过滤公共 DNS，避免 AdGuard/Quad9 安全端点等把广告域解析成 NXDOMAIN 造成误判。
# 用 16 个国际 + 9 个 CN 引擎分摊 1000 并发的负载，而不是降并发。
INTL_RESOLVERS = [
    "1.1.1.1", "1.0.0.1",                 # Cloudflare
    "8.8.8.8", "8.8.4.4",                 # Google
    "9.9.9.10", "149.112.112.10",         # Quad9 无过滤端点
    "208.67.222.222", "208.67.220.220",   # OpenDNS
    "4.2.2.1", "4.2.2.2",                 # Level3
    "64.6.64.6", "64.6.65.6",             # Verisign
    "185.222.222.222", "45.11.45.11",     # DNS.SB
    "77.88.8.8", "77.88.8.1",             # Yandex
]
CN_RESOLVERS = [
    "223.5.5.5", "223.6.6.6",             # AliDNS
    "119.29.29.29", "119.28.28.28",       # DNSPod
    "180.76.76.76",                       # Baidu
    "114.114.114.114", "114.114.115.115", # 114DNS
    "1.2.4.8",                            # CNNIC
    "182.254.116.116",                    # DNSPod
]


def _make_resolvers(ips):
    rs = []
    for ip in ips:
        r = dns.asyncresolver.Resolver(configure=False)
        r.nameservers = [ip]
        r.timeout = DNS_TIMEOUT
        r.lifetime = DNS_TIMEOUT
        rs.append(r)
    return rs


async def _query_status(r, d):
    try:
        await r.resolve(d, "A")
        return "alive"       # NOERROR 有应答
    except dns.resolver.NXDOMAIN:
        return "nx"          # 仅记嫌疑
    except dns.resolver.NoAnswer:
        return "alive"       # NOERROR 空应答 = 存活
    except Exception:
        return "unknown"     # 超时/SERVFAIL → 保守保留


async def _check_all(domains, workers=MAX_WORKERS):
    """
    asyncio 异步批量检查：
      阶段1 用国际池初查，NXDOMAIN 只记嫌疑（不立即判死）；
      阶段2 用 CN + 另一个国际引擎复核，全票 NXDOMAIN 才判死；
      超时/SERVFAIL/无应答任一"非 nx" → 保守保留（0 误杀）。
    与旧版语义完全一致（唯一死刑：两个独立引擎都确认 NXDOMAIN）。
    """
    total, done = len(domains), 0
    intl = _make_resolvers(INTL_RESOLVERS)
    cn = _make_resolvers(CN_RESOLVERS)
    suspects, suspect_src = [], {}

    # 阶段1：国际池初查，NXDOMAIN 只记嫌疑
    q = asyncio.Queue()
    for d in domains:
        q.put_nowait(d)

    async def worker(i):
        nonlocal done
        r = intl[i % len(intl)]
        while True:
            try:
                d = q.get_nowait()
            except asyncio.QueueEmpty:
                return
            if await _query_status(r, d) == "nx":
                suspects.append(d)
                suspect_src[d] = i % len(intl)
            done += 1

    async def heartbeat():
        while True:
            await asyncio.sleep(HEARTBEAT_SEC)
            print(f"🔄 [初查] {done}/{total} ({done/(total or 1)*100:.1f}%) | 嫌疑: {len(suspects)}", flush=True)

    hb = asyncio.create_task(heartbeat())
    try:
        await asyncio.gather(*[worker(i) for i in range(workers)])  # 保持 1000
    finally:
        hb.cancel()

    # 阶段2：CN + 另一个国际复核，全票 NXDOMAIN 才判死
    dead, cdone = set(), 0
    if suspects:
        print(f"🔍 [复核] {len(suspects)} 个嫌疑域名（CN + 另一国际）...", flush=True)
        q2 = asyncio.Queue()
        for d in suspects:
            q2.put_nowait(d)

        async def cworker(i):
            nonlocal cdone
            r_cn = cn[i % len(cn)]
            while True:
                try:
                    d = q2.get_nowait()
                except asyncio.QueueEmpty:
                    return
                r_intl = intl[(suspect_src.get(d, 0) + 1) % len(intl)]  # 换一个国际引擎
                a = await _query_status(r_cn, d)
                b = await _query_status(r_intl, d)
                if a == "nx" and b == "nx":
                    dead.add(d)  # 任一 alive/unknown 保留
                cdone += 1

        async def cheartbeat():
            while True:
                await asyncio.sleep(HEARTBEAT_SEC)
                print(f"🔍 [复核] {cdone}/{len(suspects)} | 判死: {len(dead)}", flush=True)

        hb2 = asyncio.create_task(cheartbeat())
        try:
            await asyncio.gather(*[cworker(i) for i in range(min(workers, len(suspects)))])
        finally:
            hb2.cancel()

    return dead


# =================================================

# ================= 2. 缓存与 README 管理 =================
def load_cache():
    """加载并解压本地 DNS 缓存文件"""
    if os.path.exists(CACHE_FILE):
        try:
            # 【修改】使用 gzip 解压读取
            with gzip.open(CACHE_FILE, 'rt', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_cache(cache):
    """保存并压缩 DNS 缓存文件"""
    # 【修改】使用 gzip 压缩保存，并使用紧凑格式 (separators) 进一步减小体积
    with gzip.open(CACHE_FILE, 'wt', encoding='utf-8') as f:
        json.dump(cache, f, separators=(',', ':'))


def update_readme(final_count):
    """
    【精准同步】自动更新 README.md 中的规则数量统计。
    精确匹配格式：| 📏 规则总数 | 893,686 条 |
    """
    if not os.path.exists(README_FILE):
        print("⚠️ 未找到 README.md，跳过更新。")
        return

    with open(README_FILE, 'r', encoding='utf-8') as f:
        content = f.read()

    original_content = content

    # 【核心正则】精确匹配 README 表格行
    pattern = r'(\| 📏 规则总数 \| )([\d,]+)( 条 \|)'

    def replacer(match):
        # 将新数字格式化为带千分位逗号的形式
        formatted_count = f"{final_count:,}"
        return f"{match.group(1)}{formatted_count}{match.group(3)}"

    content = re.sub(pattern, replacer, content)

    if content != original_content:
        with open(README_FILE, 'w', encoding='utf-8') as f:
            f.write(content)
        print(f"📝 已成功同步更新 README.md 中的规则数量为: {final_count:,}")
    else:
        print("⚠️ 未在 README.md 中匹配到 '| 📏 规则总数 | xxx 条 |' 格式。")


# ================= 3. 域名提取 =================
def extract_and_clean_rule(rule):
    """提取域名，同时过滤掉逻辑无效的毒瘤规则"""
    rule = rule.strip()
    if not rule or rule.startswith('!') or rule.startswith('[') or rule.startswith('@@'):
        return None, True
    # 过滤毒瘤宽泛规则
    if rule in ['||com^', '||net^', '||org^', '||cn^', '||top^']:
        return None, False

    match = re.match(r'^\|\|([^/^\s]+)', rule)
    if match:
        domain = match.group(1).split(':')[0]
        domain = re.sub(r'[^a-zA-Z0-9.-]', '', domain)
        if domain and '.' in domain:
            return domain, True
    return None, True


# ================= 4. 稳健的 DNS 检查 =================
def _check_shard(args):
    """【新增】子进程 worker：独立事件循环跑一个分片，吃满多核。
    fork 子进程退出走 os._exit，不会触发 tqdm.py 影子模块注册的 atexit 深度去重钩子。"""
    shard, workers = args
    return asyncio.run(_check_all(shard, workers))


def batch_check_domains(domains_to_check):
    """批量 DNS 检查（asyncio 异步版，签名/返回值与原函数一致）"""
    if not domains_to_check:
        return set()

    domains = list(domains_to_check)
    # 【新增】按 CPU 核数分片（上限 4）；小批量自动回退单进程，避免无谓开销
    n_proc = min(4, os.cpu_count() or 1)
    if n_proc <= 1 or len(domains) < 2000:
        n_proc = 1

    print(f"🌐 [稳健模式] 准备检查 {len(domains)} 个域名 (并发: {MAX_WORKERS}, 进程: {n_proc})...")
    start_time = time.time()
    if n_proc == 1:
        dead_domains = asyncio.run(_check_all(domains))
    else:
        per = max(1, MAX_WORKERS // n_proc)   # 每进程并发 = 总并发/进程数，总负载不变
        shards = [(domains[i::n_proc], per) for i in range(n_proc)]
        ctx = multiprocessing.get_context("fork")   # 显式 fork：避免 spawn 重导入影子模块
        with ProcessPoolExecutor(max_workers=n_proc, mp_context=ctx) as ex:
            dead_domains = set().union(*ex.map(_check_shard, shards))
    elapsed = time.time() - start_time
    print(f"✅ DNS 检查完成！耗时: {elapsed:.2f} 秒。发现 {len(dead_domains)} 个真死链。")
    return dead_domains


# ================= 5. 主执行流程 =================
def main():
    if not os.path.exists(INPUT_FILE):
        print(f"❌ 错误: 找不到输入文件 '{INPUT_FILE}'。")
        raise SystemExit(1)

    # 【最小化优化】第一遍流式扫描：只提取域名与映射，不保存完整规则列表
    original_count = 0
    unique_domains = set()
    rule_domain_mapping = {}
    logically_invalid_count = 0

    with open(INPUT_FILE, 'r', encoding='utf-8') as f:
        for line in f:
            original_count += 1
            domain, is_valid = extract_and_clean_rule(line)
            if not is_valid:
                logically_invalid_count += 1
                continue
            if domain:
                unique_domains.add(domain)
                rule_domain_mapping[line.strip()] = domain

    # ⬇️ 新增：空输入守卫
    if not unique_domains:
        print("❌ 未提取到任何域名，疑似生成阶段异常；保留旧缓存，终止本轮")
        raise SystemExit(1)

    cache = load_cache()
    now = datetime.now()

    # 【修复】裁剪缓存：只保留当前规则中仍存在的域名，防止缓存无限膨胀
    # 缓存条目数从此 ≤ 当前规则唯一域名数，有上界、不再累积；
    # 消失的域名直接丢弃，将来若再出现就重新查一次，代价极小。
    _before = len(cache)
    cache = {d: v for d, v in cache.items() if d in unique_domains}
    print(f"🧹 缓存裁剪: {_before} → {len(cache)}（清除 {_before - len(cache)} 个已不在规则中的陈旧域名）")

    # 步骤 B: 增量缓存比对
    domains_to_check = set()
    domain_status = {}

    for domain in unique_domains:
        if domain in cache:
            last_check = datetime.fromtimestamp(cache[domain]['time'])
            is_alive = cache[domain]['alive']
            # 【方案E】只提前、不延后：按域名 crc32 加 0~23h 抖动，摊平到期风暴
            age = (now - last_check).total_seconds()
            jitter = zlib.crc32(domain.encode()) % 86400
            ttl = (CACHE_ALIVE_DAYS if is_alive else CACHE_DEAD_DAYS) * 86400 - jitter
            if age < ttl:
                domain_status[domain] = is_alive
                continue
        domains_to_check.add(domain)

    print(f"🎯 共 {len(unique_domains)} 个域名。缓存命中 {len(unique_domains)-len(domains_to_check)} 个，需新查询 {len(domains_to_check)} 个。")

    # 步骤 C: 执行 DNS 检查
    if domains_to_check:
        dead_domains = batch_check_domains(domains_to_check)
        for d in domains_to_check:
            is_dead = d in dead_domains
            cache[d] = {'alive': not is_dead, 'time': now.timestamp()}
            domain_status[d] = not is_dead

    # 【修复】无论本次是否有新查询，都写回裁剪后的缓存
    save_cache(cache)

    # 【最小化优化】第二遍流式扫描：根据 domain_status 过滤死链，写入临时文件
    output_tmp = OUTPUT_FILE + ".tmp"
    removed_dead_count = 0
    final_count = 0

    with open(INPUT_FILE, 'r', encoding='utf-8') as fin, \
         open(output_tmp, 'w', encoding='utf-8') as fout:
        for line in fin:
            rule_stripped = line.strip()

            # 保留空行、注释、头部区块
            if not rule_stripped or rule_stripped.startswith('!') or rule_stripped.startswith('['):
                fout.write(line)
                final_count += 1
                continue

            # 过滤毒瘤宽泛规则（这些在第一遍已被计入 logically_invalid_count）
            if rule_stripped in ['||com^', '||net^', '||org^', '||cn^', '||top^']:
                continue

            mapped_domain = rule_domain_mapping.get(rule_stripped)
            if mapped_domain and not domain_status.get(mapped_domain, True):
                removed_dead_count += 1
                continue

            fout.write(line)
            final_count += 1

    # 原子替换，避免中途异常导致输出文件损坏
    os.replace(output_tmp, OUTPUT_FILE)

    # 步骤 F: 输出统计报告
    print("\n" + "=" * 50)
    print("🎉 规则清洗任务完成！统计报告：")
    print(f" ├─ 原始规则总数: {original_count}")
    print(f" ├─ 逻辑剔除(毒瘤): {logically_invalid_count}")
    print(f" ├─ 死链剔除(无效): {removed_dead_count}")
    print(f" └─ 最终保留规则: {final_count}")
    print("=" * 50 + "\n")

    # 步骤 G: 精准同步更新 README
    update_readme(final_count)


if __name__ == "__main__":
    main()
