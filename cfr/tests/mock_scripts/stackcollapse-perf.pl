#!/usr/bin/env python3
"""Mock stackcollapse-perf.pl — produces fake folded call stacks."""
import sys
import os

FOLDED_STACKS = """\
main;process_request;handle_get;parse_json 42
main;process_request;handle_get;db_query 38
main;process_request;handle_post;validate 25
main;process_request;handle_post;db_insert 15
main;event_loop;epoll_wait 180
main;event_loop;dispatch;handle_get 35
main;event_loop;dispatch;handle_post 20
kernel;entry_SYSCALL_64;sys_read;vfs_read 88
kernel;entry_SYSCALL_64;sys_write;vfs_write 66
kernel;entry_SYSCALL_64;sys_futex;do_futex 44
kernel;schedule;__schedule;pick_next_task 52
kernel;softirq;net_rx_action;process_backlog 30
libc;malloc;__libc_malloc;sys_brk 12
libc;free;__libc_free 10
java;com.example.Service;handleRequest;queryDb 55
java;com.example.Service;handleRequest;writeCache 22
gc;G1ParScanThreadState;copy_to_survivor_space 18
"""

if __name__ == "__main__":
    perf_file = sys.argv[1] if len(sys.argv) > 1 else "/dev/stdin"
    if os.path.exists(perf_file):
        size = os.path.getsize(perf_file)
        multiplier = 1
        if size > 1024 * 1024:
            multiplier = size // (1024 * 1024)
        for line in FOLDED_STACKS.strip().split("\n"):
            func, count = line.rsplit(" ", 1)
            print(f"{func} {int(count) * max(1, multiplier)}")
    else:
        sys.stdout.write(FOLDED_STACKS)
