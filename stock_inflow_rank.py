#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A股资金净流入排行分析工具。

功能：拉取当前交易时段（盘中累计）主力资金净流入排名前 N 的个股，输出包含
    - 主力资金净流入额
    - 净流入率（主力净流入净占比）
    - 外盘 / 内盘
    - 是否涨停
等信息的榜单，并可导出 CSV。

数据来源：东方财富公开行情接口（push2.eastmoney.com）。

注意：东方财富的「资金流向排名」是按全市场实时/盘中累计计算的，没有公开提供
「任意历史某一天盘中分时段」的全市场净流入排名接口。因此本工具默认分析的是
**当前交易时段**的数据。如果你需要某个具体交易日（例如 6 月 10 号）的榜单，
需要在那一天的交易时段内运行本工具。

用法示例：
    python3 stock_inflow_rank.py                 # 前 20 名，打印表格
    python3 stock_inflow_rank.py --top 30        # 前 30 名
    python3 stock_inflow_rank.py --csv out.csv   # 同时导出 CSV
    python3 stock_inflow_rank.py --no-quote      # 跳过外盘/内盘逐只拉取（更快）
"""

import argparse
import csv
import json
import sys
import threading
import time
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor

# 东方财富推送节点，依次尝试（部分网络环境下个别节点不可用）
PUSH_HOSTS = [
    "https://7.push2.eastmoney.com",
    "https://push2.eastmoney.com",
    "https://1.push2.eastmoney.com",
    "https://82.push2.eastmoney.com",
]

# 记录最近一次成功的节点，后续请求优先使用，避免反复尝试失效节点
_GOOD_HOST = {"url": None}
_GOOD_HOST_LOCK = threading.Lock()

UT = "fa5fd1943c7b386f172d6893dbfba10b"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Referer": "https://data.eastmoney.com/",
}


def _try_host(host, path_and_query):
    """请求单个节点并解析 JSON；成功返回 dict，失败返回 None。"""
    url = host + path_and_query
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw = resp.read().decode("utf-8", "ignore")
        data = json.loads(raw)
        if isinstance(data, dict) and data.get("rc") == 0:
            return data
    except (urllib.error.URLError, urllib.error.HTTPError, ValueError, OSError):
        return None
    return None


def _http_get_json(path_and_query, retries=4):
    """对多个推送节点依次尝试请求并解析 JSON，失败时指数退避重试。

    优先使用最近一次成功的节点，避免对失效节点反复等待超时。
    """
    for attempt in range(retries):
        hosts = list(PUSH_HOSTS)
        good = _GOOD_HOST["url"]
        if good and good in hosts:  # 把上次成功的节点排到最前
            hosts.remove(good)
            hosts.insert(0, good)
        for host in hosts:
            data = _try_host(host, path_and_query)
            if data is not None:
                with _GOOD_HOST_LOCK:
                    _GOOD_HOST["url"] = host
                return data
        if attempt < retries - 1:
            time.sleep(2 ** attempt)
    raise RuntimeError("请求失败（已尝试所有节点）")


def secid_of(code):
    """根据证券代码推断东方财富 secid（市场前缀.代码）。

    1 = 上交所；0 = 深交所 / 北交所。
    """
    if code[0] in ("5", "6", "9"):
        return "1." + code
    return "0." + code


def fetch_fund_flow_rank(top):
    """拉取主力净流入排名（降序），返回前 top 只。

    字段：
        f12 代码  f14 名称  f2 最新价  f3 涨跌幅
        f62 主力净流入净额  f184 主力净流入净占比（净流入率）
        f66 超大单净额  f72 大单净额  f78 中单净额  f84 小单净额
    """
    # fs 涵盖沪深京全部 A 股
    fs = "m:0+t:6,m:0+t:13,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:7,m:1+t:3"
    fields = "f12,f14,f2,f3,f62,f184,f66,f72,f78,f84"
    query = (
        "/api/qt/clist/get?pn=1&pz=%d&po=1&np=1&fltt=2&invt=2&fid=f62"
        "&fs=%s&fields=%s&ut=%s" % (max(top, 1), fs, fields, UT)
    )
    data = _http_get_json(query)
    diff = (data.get("data") or {}).get("diff") or []
    rows = []
    for item in diff[:top]:
        rows.append(
            {
                "code": str(item.get("f12", "")),
                "name": item.get("f14", ""),
                "price": _num(item.get("f2")),
                "pct": _num(item.get("f3")),
                "main_net": _num(item.get("f62")),       # 主力净流入净额(元)
                "net_ratio": _num(item.get("f184")),     # 主力净流入净占比(%)
                "super_big": _num(item.get("f66")),
                "big": _num(item.get("f72")),
                "mid": _num(item.get("f78")),
                "small": _num(item.get("f84")),
            }
        )
    return rows


def fetch_quote(code):
    """逐只拉取个股行情，取外盘/内盘/昨收等。

    f43 最新价  f44 最高  f45 最低  f46 今开  f60 昨收
    f49 外盘    f161 内盘  f48 成交额  f47 成交量(总手)
    """
    fields = "f43,f44,f45,f46,f47,f48,f49,f60,f161,f57,f58"
    query = "/api/qt/stock/get?secid=%s&fltt=2&invt=2&fields=%s&ut=%s" % (
        secid_of(code),
        fields,
        UT,
    )
    try:
        data = _http_get_json(query, retries=2)
    except RuntimeError:
        return {}
    d = data.get("data") or {}
    return {
        "last": _num(d.get("f43")),
        "high": _num(d.get("f44")),
        "prev_close": _num(d.get("f60")),
        "outer": _num(d.get("f49")),   # 外盘（主动买，单位：手）
        "inner": _num(d.get("f161")),  # 内盘（主动卖，单位：手）
        "amount": _num(d.get("f48")),  # 成交额(元)
    }


def limit_up_ratio(code, name):
    """根据板块/是否 ST 返回涨停幅度比例。"""
    is_st = "ST" in (name or "").upper()
    if code[:1] in ("4", "8"):          # 北交所
        return 0.30
    if code[:3] == "688" or code[:3] in ("300", "301"):  # 科创板 / 创业板
        return 0.20
    if is_st:                            # 主板 ST
        return 0.05
    return 0.10                          # 主板普通


def is_limit_up(code, name, last, prev_close):
    """根据昨收与板块涨停比例判断是否涨停。"""
    if not last or not prev_close:
        return None
    ratio = limit_up_ratio(code, name)
    limit_price = round(prev_close * (1 + ratio), 2)
    return last >= limit_price - 0.001


def _num(v):
    """把接口返回的值安全转为 float，'-' / None 视为 None。"""
    if v is None or v == "-" or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _fmt_money(v):
    """元 -> 万元 / 亿元 友好展示。"""
    if v is None:
        return "-"
    yi = v / 1e8
    if abs(yi) >= 1:
        return "%.2f亿" % yi
    return "%.0f万" % (v / 1e4)


def _fmt_hand(v):
    """手数友好展示（万手/手）。"""
    if v is None:
        return "-"
    if abs(v) >= 1e4:
        return "%.1f万" % (v / 1e4)
    return "%.0f" % v


def _enrich(r):
    """为单只股票补充外盘/内盘/涨停等（供线程池调用）。"""
    q = fetch_quote(r["code"])
    r["outer"] = q.get("outer")
    r["inner"] = q.get("inner")
    r["amount"] = q.get("amount")
    prev_close = q.get("prev_close")
    last = q.get("last") or r["price"]
    r["limit_up"] = is_limit_up(r["code"], r["name"], last, prev_close)
    return r


def build_rows(top, with_quote=True):
    rank = fetch_fund_flow_rank(top)
    for i, r in enumerate(rank, 1):
        r["rank"] = i
    if with_quote:
        # 并发拉取个股行情，显著缩短逐只请求的总耗时
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(_enrich, rank))
    else:
        for r in rank:
            r["outer"] = r["inner"] = r["amount"] = None
            r["limit_up"] = None
    return rank


def print_table(rows):
    header = ["排名", "代码", "名称", "最新价", "涨跌幅%", "主力净流入",
              "净流入率%", "外盘(手)", "内盘(手)", "涨停"]
    print("  ".join(header))
    print("-" * 92)
    for r in rows:
        limit = "是" if r.get("limit_up") else ("否" if r.get("limit_up") is not None else "-")
        line = "%4s  %-7s %-7s %7s  %7s  %10s  %8s  %9s  %9s  %s" % (
            r["rank"],
            r["code"],
            (r["name"] or "")[:6],
            "%.2f" % r["price"] if r["price"] is not None else "-",
            "%+.2f" % r["pct"] if r["pct"] is not None else "-",
            _fmt_money(r["main_net"]),
            "%.2f" % r["net_ratio"] if r["net_ratio"] is not None else "-",
            _fmt_hand(r.get("outer")),
            _fmt_hand(r.get("inner")),
            limit,
        )
        print(line)


def write_csv(rows, path):
    cols = [
        ("rank", "排名"),
        ("code", "代码"),
        ("name", "名称"),
        ("price", "最新价"),
        ("pct", "涨跌幅(%)"),
        ("main_net", "主力净流入(元)"),
        ("net_ratio", "净流入率(%)"),
        ("super_big", "超大单净额(元)"),
        ("big", "大单净额(元)"),
        ("outer", "外盘(手)"),
        ("inner", "内盘(手)"),
        ("amount", "成交额(元)"),
        ("limit_up", "是否涨停"),
    ]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow([c[1] for c in cols])
        for r in rows:
            row = []
            for key, _ in cols:
                v = r.get(key)
                if key == "limit_up":
                    v = "是" if v else ("否" if v is not None else "")
                row.append("" if v is None else v)
            writer.writerow(row)
    print("\n已导出 CSV: %s" % path)


def main():
    parser = argparse.ArgumentParser(
        description="A股主力资金净流入排行（当前交易时段）"
    )
    parser.add_argument("--top", type=int, default=20, help="取前 N 名，默认 20")
    parser.add_argument("--csv", metavar="PATH", help="导出 CSV 到指定路径")
    parser.add_argument(
        "--no-quote",
        action="store_true",
        help="跳过逐只拉取外盘/内盘/涨停（更快，但缺少这些列）",
    )
    args = parser.parse_args()

    print("正在拉取主力净流入排名前 %d 名（当前交易时段）..." % args.top)
    try:
        rows = build_rows(args.top, with_quote=not args.no_quote)
    except RuntimeError as exc:
        print("错误：%s" % exc, file=sys.stderr)
        return 1

    if not rows:
        print("未获取到数据（可能非交易时段或接口暂不可用）。", file=sys.stderr)
        return 1

    print()
    print_table(rows)

    if args.csv:
        write_csv(rows, args.csv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
