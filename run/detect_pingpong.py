#!/usr/bin/env python3
import re
import subprocess
import time
import os
import sys
import signal
import shutil
import glob
from collections import defaultdict, deque


MAX_HISTORY = 20             
PINGPONG_THRESHOLD = 3       
TRACE_OUTPUT = "/home/jz/migrate_trace.dat"
PIDFILE = "/tmp/trace-cmd-record.pid"

TRACE_BIN = shutil.which("trace-cmd") or os.environ.get("TRACE_CMD_PATH")
if TRACE_BIN:
    TRACE_CMD = [
        TRACE_BIN, "record",
        "-e", "migrate:mm_migrate_pages_start",
        "-e", "migrate:mm_migrate_pages",
        "-o", TRACE_OUTPUT
    ]
    REPORT_CMD = [TRACE_BIN, "report", TRACE_OUTPUT]
else:
    TRACE_CMD = None
    REPORT_CMD = None

def _is_process_alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def start_recording():
    """开始采集：启动 trace-cmd 并把 pid 写入 PIDFILE"""
    if TRACE_CMD is None:
        print("错误: 未找到 trace-cmd。请安装 trace-cmd 并确保在 PATH 中，或设置 TRACE_CMD_PATH。")
        return

    if os.path.exists(PIDFILE):
        try:
            with open(PIDFILE, "r") as f:
                pid = int(f.read().strip())
            if _is_process_alive(pid):
                print(f"trace-cmd 已在运行 (pid={pid})")
                return
        except Exception:
            pass

    try:
        p = subprocess.Popen(TRACE_CMD, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except FileNotFoundError:
        print("启动 trace-cmd 失败：可执行文件不存在或不可执行。")
        return
    except PermissionError:
        print("启动 trace-cmd 权限不足，请以 root/sudo 运行。")
        return

    with open(PIDFILE, "w") as f:
        f.write(str(p.pid))
    print(f"已启动 trace-cmd (pid={p.pid}), 输出文件：{TRACE_OUTPUT}")

def _terminate_pid(pid, timeout=5.0):
    try:
        os.kill(pid, signal.SIGINT)
    except OSError:
        return
    start = time.time()
    while _is_process_alive(pid) and (time.time() - start) < timeout:
        time.sleep(0.1)
    if _is_process_alive(pid):
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass

def stop_and_report():
    """停止采集并生成报告/分析（会对 TRACE_OUTPUT 及所有 TRACE_OUTPUT.cpu* 文件执行 report 并合并结果）。"""
    if os.path.exists(PIDFILE):
        try:
            with open(PIDFILE, "r") as f:
                pid = int(f.read().strip())
            if _is_process_alive(pid):
                print(f"停止 trace-cmd (pid={pid})...")
                _terminate_pid(pid)
            else:
                print("pid 对应进程不存在，继续尝试清理。")
        except Exception as e:
            print(f"读取 PIDFILE 失败：{e}")
        # try:
        #     os.remove(PIDFILE)
        except Exception:
            pass
    else:
        print("PIDFILE 不存在，尝试使用 pkill 停止 trace-cmd...")
        # 回退：pkill 停止所有 trace-cmd record 进程
        subprocess.run(["pkill", "-f", "trace-cmd record"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # 给 trace-cmd 时间写入输出
    time.sleep(2)

    # 收集 base 文件和所有 cpu 分片文件
    trace_glob = TRACE_OUTPUT + "*"  # e.g. /home/jz/migrate_trace.dat*
    files = sorted([p for p in glob.glob(trace_glob) if os.path.isfile(p)])
    if not files:
        print(f"未找到 trace 输出文件：{trace_glob}")
        return

    if TRACE_BIN is None:
        print("错误: 未找到 trace-cmd，无法生成报告。")
        return

    print("发现 trace 文件：")
    for p in files:
        print("  " + p)

    # 对每个文件分别 run trace-cmd report 并合并输出
    reports = []
    for p in files:
        try:
            out = subprocess.check_output([TRACE_BIN, "report", p]).decode(errors="ignore")
            reports.append(f"--- report: {os.path.basename(p)} ---\n" + out)
        except subprocess.CalledProcessError as e:
            print(f"trace-cmd report {p} 失败: {e}")
        except FileNotFoundError:
            print("trace-cmd report 命令不可用。")
            return

    merged_output = "\n".join(reports)
    if not merged_output.strip():
        print("trace-cmd report 没有产生输出，无法分析。")
        return

    _analyze_trace(merged_output)

def _analyze_trace(trace_output):
    # 支持两种情况：
    # 1) Trace 中包含 mm_migrate_pages_start 并携带 src_node/dst_node/pfn 字段 —— 可做 page-level 跟踪
    # 2) Trace 只有 mm_migrate_pages 汇总行（nr_succeeded/nr_failed） —— 退而求其次做汇总统计
    pattern_start = re.compile(r"(?:\w+:)?mm_migrate_pages_start:.*?(?:src_node=(\d+).*?dst_node=(\d+).*?pfn=(\d+))?", re.S)
    pattern_pages = re.compile(r"(?:\w+:)?mm_migrate_pages:\s*.*?nr_succeeded=(\d+).*?nr_failed=(\d+)", re.S)

    page_migrations = defaultdict(deque)

    # 尝试提取 pfn 级的 start 记录（只有当行中包含 src_node/dst_node/pfn 时才有效）
    for m in pattern_start.finditer(trace_output):
        g = m.groups()
        # groups() -> (src, dst, pfn) or (None, None, None) when fields absent
        if not g or g[0] is None or g[1] is None or g[2] is None:
            continue
        src, dst, pfn = g
        try:
            src = int(src); dst = int(dst); pfn = int(pfn)
        except Exception:
            continue
        ts = time.time()
        history = page_migrations[pfn]
        if len(history) >= MAX_HISTORY:
            history.popleft()
        history.append((ts, src, dst))

    # 如果没有任何 pfn 级记录，退而统计汇总行 nr_succeeded/nr_failed
    if not page_migrations:
        total_succ = 0
        total_fail = 0
        for m in pattern_pages.finditer(trace_output):
            s, f = m.groups()
            try:
                total_succ += int(s)
                total_fail += int(f)
            except Exception:
                continue
        print("没有找到 pfn 级迁移记录，使用 mm_migrate_pages 汇总行统计：")
        print(f"  nr_succeeded={total_succ}, nr_failed={total_fail}")
        return

    # 否则对每个页面统计方向变化次数（简单的 ping-pong 检测）
    pingpong_pages = 0
    total_pages = len(page_migrations)

    for pfn, hist in page_migrations.items():
        dirs = [f"{s}->{d}" for _, s, d in hist]
        changes = sum(d1 != d2 for d1, d2 in zip(dirs, dirs[1:]))
        if changes >= PINGPONG_THRESHOLD:
            pingpong_pages += 1

    rate = pingpong_pages / total_pages * 100 if total_pages > 0 else 0

    print(f"\n========== Ping-Pong 检测结果 ==========")
    print(f"总迁移页面数：{total_pages}")
    print(f"检测到 Ping-Pong 页面数：{pingpong_pages}")
    print(f"Ping-Pong 比例：{rate:.2f}%")
    print("=======================================")

    print("\nTop 10 ping-pong 页面：")
    page_scores = []
    for pfn, hist in page_migrations.items():
        dirs = [f"{s}->{d}" for _, s, d in hist]
        changes = sum(d1 != d2 for d1, d2 in zip(dirs, dirs[1:]))
        page_scores.append((pfn, changes))
    page_scores.sort(key=lambda x: x[1], reverse=True)
    for pfn, changes in page_scores[:10]:
        print(f"Page PFN={pfn}, Direction Changes={changes}")





if __name__ == "__main__":
    if len(sys.argv) == 2:
        cmd = sys.argv[1].lower()
        if cmd == "start":
            start_recording()
            sys.exit(0)
        elif cmd == "stop":
            stop_and_report()
            sys.exit(0)
    # print("用法: python3 detect_pingpong.py [start|stop]")
