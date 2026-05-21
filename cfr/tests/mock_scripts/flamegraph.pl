#!/usr/bin/env python3
r"""Mock flamegraph.pl — produces a minimal valid SVG flame graph.

Usage: flamegraph.pl [--title=...] [--width=N] [--minwidth=N] [--maxdepth=N] [folded_file]
"""
import sys
import os

DEFAULT_WIDTH = 1600

def parse_args(args):
    title = "CPU Flame Graph"
    width = DEFAULT_WIDTH
    maxdepth = None
    minwidth = 0.1
    folded_file = None

    for arg in args:
        if arg.startswith("--title="):
            title = arg.split("=", 1)[1]
        elif arg.startswith("--width="):
            width = int(arg.split("=", 1)[1])
        elif arg.startswith("--minwidth="):
            minwidth = float(arg.split("=", 1)[1])
        elif arg.startswith("--maxdepth="):
            maxdepth = int(arg.split("=", 1)[1])
        elif not arg.startswith("-"):
            folded_file = arg
    return title, width, minwidth, maxdepth, folded_file


def parse_folded(filepath):
    stacks = []
    total = 0
    with open(filepath) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.rsplit(" ", 1)
            if len(parts) == 2:
                count = int(parts[1])
                total += count
                stacks.append((parts[0], count))
    return stacks, total


def generate_svg(title, width, stacks, total):
    bar_height = 16
    font_size = 12
    padding = 20
    height = len(stacks) * bar_height + padding * 3 if stacks else 120

    svg = f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"
     viewBox="0 0 {width} {height}" version="1.1">
  <defs>
    <linearGradient id="hot" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" style="stop-color:#f08000;stop-opacity:1"/>
      <stop offset="100%" style="stop-color:#a00000;stop-opacity:1"/>
    </linearGradient>
    <linearGradient id="cold" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" style="stop-color:#6baed6;stop-opacity:1"/>
      <stop offset="100%" style="stop-color:#08519c;stop-opacity:1"/>
    </linearGradient>
    <linearGradient id="idle" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" style="stop-color:#c0c0c0;stop-opacity:1"/>
      <stop offset="100%" style="stop-color:#808080;stop-opacity:1"/>
    </linearGradient>
  </defs>

  <rect width="100%" height="100%" fill="#ffffff"/>

  <text x="{padding}" y="{padding + 4}" font-size="16" font-weight="bold" fill="#333333">
    {title} — {total:,} samples | Mock Flame Graph
  </text>
'''

    colors = ["hot", "cold", "idle"]
    y = padding + 30

    for i, (func, count) in enumerate(stacks):
        pct = count / max(total, 1)
        bar_w = max(pct * (width - padding * 2), 5)
        color = colors[i % len(colors)]

        if len(func) > 80:
            label = func[:77] + "..."
        else:
            label = func

        svg += f'''  <rect x="{padding}" y="{y}" width="{bar_w:.1f}" height="{bar_height}"
        fill="url(#{color})" rx="2" ry="2" opacity="0.85">
    <title>{func} — {count:,} samples ({pct:.1%})</title>
  </rect>
  <text x="{padding + 4}" y="{y + bar_height - 4}" font-size="{font_size}" fill="#ffffff">
    {label}
  </text>
'''
        y += bar_height + 2

    svg += f'''
  <text x="{padding}" y="{y + 16}" font-size="11" fill="#999999">
    Mock Flame Graph — CFR Local Test
  </text>
</svg>'''

    return svg


def main():
    title, width, _minwidth, _maxdepth, folded_file = parse_args(sys.argv[1:])

    if not folded_file or not os.path.exists(folded_file):
        sys.stdout.write(generate_svg(title, width, [], 0))
        return

    stacks, total = parse_folded(folded_file)
    svg = generate_svg(title, width, stacks, total)
    sys.stdout.write(svg)


if __name__ == "__main__":
    main()
