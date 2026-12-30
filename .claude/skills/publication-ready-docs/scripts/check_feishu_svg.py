#!/usr/bin/env python3
"""Structural gate for Feishu whiteboard flowchart/architecture SVGs.

Checks before uploading to Feishu:
1. Valid XML with <svg> root and numeric viewBox.
2. Landscape aspect ratio (1.3 <= W/H <= 2.2) suited to Feishu's 820px doc viewport.
3. No unsupported Feishu whiteboard SVG elements (<pattern>, <clipPath>, <mask>, non-shadow <filter>).
4. Readable text font size (>= 10px).
5. @larksuite/whiteboard-cli --check passes with zero textOverflow/nodeOverlap/textOcclusion.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

BANNED_TAGS = {"pattern", "clipPath", "mask"}
SHADOW_FILTER_CHILDREN = {
    "feDropShadow",
    "feGaussianBlur",
    "feOffset",
    "feFlood",
    "feComposite",
    "feMerge",
    "feMergeNode",
}
FONT_SIZE_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)")
STYLE_FONT_RE = re.compile(r"font-size\s*:\s*([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def check_svg_structure(svg_path: Path, min_ratio: float, max_ratio: float, min_font: float) -> list[str]:
    errors: list[str] = []
    try:
        tree = ET.parse(svg_path)
    except ET.ParseError as exc:
        return [f"XML parse error: {exc}"]

    root = tree.getroot()
    if local_name(root.tag) != "svg":
        errors.append(f"Root tag must be <svg>, got <{local_name(root.tag)}>")
        return errors

    vb = (root.get("viewBox") or "").strip()
    parts = [p for p in re.split(r"[\s,]+", vb) if p]
    if len(parts) != 4:
        errors.append(f"Missing or invalid viewBox={vb!r}; expected '0 0 W H'")
    else:
        try:
            width = float(parts[2])
            height = float(parts[3])
            if width <= 0 or height <= 0:
                errors.append(f"viewBox width/height must be positive: {width}x{height}")
            else:
                ratio = width / height
                if ratio < min_ratio or ratio > max_ratio:
                    errors.append(
                        f"Aspect ratio {ratio:.2f} ({int(width)}x{int(height)}) outside "
                        f"[{min_ratio:.2f}, {max_ratio:.2f}]; use landscape layout (e.g. 1200x720) for Feishu 820px viewport"
                    )
        except ValueError:
            errors.append(f"Non-numeric viewBox={vb!r}")

    for elem in root.iter():
        tag = local_name(elem.tag)
        if tag in BANNED_TAGS:
            errors.append(f"Unsupported Feishu whiteboard element <{tag}> found")
        elif tag == "filter":
            children = [local_name(c.tag) for c in elem]
            bad = [c for c in children if c not in SHADOW_FILTER_CHILDREN]
            if bad:
                errors.append(f"Unsupported non-shadow <filter> primitives: {', '.join(sorted(set(bad)))}")
            if children.count("feDropShadow") > 1:
                errors.append("Multiple <feDropShadow> primitives inside one <filter> are unsupported")
        elif tag in {"text", "tspan"}:
            raw_fs = elem.get("font-size")
            if not raw_fs and elem.get("style"):
                m = STYLE_FONT_RE.search(elem.get("style") or "")
                raw_fs = m.group(1) if m else None
            if raw_fs:
                m = FONT_SIZE_RE.search(raw_fs)
                if m and float(m.group(1)) < min_font:
                    txt = "".join(elem.itertext()).strip()[:30]
                    errors.append(f"Font size {m.group(1)}px < {min_font:g}px on <{tag}> ({txt!r})")

    return errors


def check_whiteboard_cli(svg_path: Path) -> list[str]:
    if not shutil.which("npx"):
        return ["npx not found; cannot run @larksuite/whiteboard-cli --check"]

    cmd = ["npx", "-y", "@larksuite/whiteboard-cli@^0.2.13", "-i", str(svg_path), "-f", "svg", "--check"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    combined = (proc.stdout + "\n" + proc.stderr).strip()
    errors: list[str] = []
    if proc.returncode != 0:
        errors.append(f"whiteboard-cli --check exited {proc.returncode}: {combined[-500:]}")
        return errors

    for metric in ("textOverflow", "nodeOverlap", "textOcclusion"):
        m = re.search(rf'"{metric}"\s*:\s*(\d+)|{metric}\s*[:=]\s*(\d+)', combined)
        if m:
            val = int(m.group(1) or m.group(2))
            if val > 0:
                errors.append(f"whiteboard-cli reported {metric}={val}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate SVG before Feishu whiteboard upload.")
    parser.add_argument("svg", type=Path, help="Path to SVG file")
    parser.add_argument("--min-ratio", type=float, default=1.3, help="Minimum width/height ratio (default: 1.3)")
    parser.add_argument("--max-ratio", type=float, default=2.2, help="Maximum width/height ratio (default: 2.2)")
    parser.add_argument("--min-font", type=float, default=10.0, help="Minimum font size in px (default: 10)")
    parser.add_argument("--skip-cli", action="store_true", help="Skip @larksuite/whiteboard-cli check")
    args = parser.parse_args()

    if not args.svg.is_file():
        print(f"FAIL: file not found: {args.svg}", file=sys.stderr)
        return 2

    errors = check_svg_structure(args.svg, args.min_ratio, args.max_ratio, args.min_font)
    if not args.skip_cli:
        errors.extend(check_whiteboard_cli(args.svg))

    if errors:
        print(f"FAIL ({len(errors)} issue(s)) in {args.svg}:")
        for err in errors:
            print(f"  - {err}")
        return 1

    print(f"PASS: {args.svg}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
