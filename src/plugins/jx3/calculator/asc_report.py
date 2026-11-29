"""Build ASC reports using measured circle positions, without bot state."""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import json
from math import cos, radians, sin
from pathlib import Path
import re
from typing import Any

def position_map(round_data: dict, rotation: float = 0) -> dict:
    """One linear scale for X and Y; labels may move, coordinate anchors don't."""
    width, height = 952, 540
    measured = [circle for circle in round_data["circles"] if circle.get("position")]
    missing = [circle["target"]["name"] for circle in round_data["circles"] if not circle.get("position")]
    if not measured:
        return {"nodes": [], "missing": missing, "width": width, "height": height, "inferred": 0}
    boss = round_data.get("boss_position")
    origin_x = boss["x"] if boss else sum(c["position"]["x"] for c in measured) / len(measured)
    origin_y = boss["y"] if boss else sum(c["position"]["y"] for c in measured) / len(measured)
    angle = radians(rotation)

    def rotate(position: dict) -> tuple[float, float]:
        x, y = position["x"] - origin_x, position["y"] - origin_y
        return x * cos(angle) - y * sin(angle), -(x * sin(angle) + y * cos(angle))

    points = [rotate(c["position"]) for c in measured] + ([(0.0, 0.0)] if boss else [])
    xs, ys = zip(*points)
    span_x, span_y = max(xs) - min(xs), max(ys) - min(ys)
    scale = min((width - 290) / max(span_x, 1), (height - 180) / max(span_y, 1))
    offset_x = (width - span_x * scale) / 2 - min(xs) * scale
    offset_y = (height - span_y * scale) / 2 - min(ys) * scale

    def project(position: dict) -> tuple[float, float]:
        x, y = rotate(position)
        return round(x * scale + offset_x, 2), round(y * scale + offset_y, 2)

    boss_point = {"x": round(offset_x, 2), "y": round(offset_y, 2)} if boss else None
    used = [(boss_point["x"] - 70, boss_point["y"] - 32, 140, 90)] if boss_point else []
    for circle in measured:
        anchor_x, anchor_y = project(circle["position"])
        used.append((anchor_x - 20, anchor_y - 20, 40, 40))
    nodes = []
    label_width, label_height = 192, 78

    def overlap(a: tuple, b: tuple) -> float:
        return max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))

    # Give failed circles first choice of readable label space. A leader line
    # always goes back to the unmodified, uniformly scaled measured position.
    for circle in sorted(measured, key=lambda c: c["success"] is not False):
        x, y = project(circle["position"])
        offsets = [(24, -39), (-216, -39), (-96, -102), (-96, 26),
                   (24, -54), (-216, -54), (24, 22), (-216, 22), (24, -104), (-216, -104)]
        choices = [(x + dx, y + dy, label_width, label_height) for dx, dy in offsets]
        choices += [(edge, row, label_width, label_height) for edge in (18, width - label_width - 18)
                    for row in range(22, height - label_height - 16, 90)]
        choices = [box for box in choices if box[0] >= 14 and box[1] >= 14
                   and box[0] + box[2] <= width - 14 and box[1] + box[3] <= height - 14]
        label = min(choices, key=lambda box: sum(overlap(box, other) for other in used) * 10_000
                    + (box[0] + label_width / 2 - x) ** 2 + (box[1] + label_height / 2 - y) ** 2)
        used.append(label)
        end_x = min(max(x, label[0]), label[0] + label_width)
        end_y = min(max(y, label[1]), label[1] + label_height)
        nodes.append({**circle, "x": x, "y": y, "label_x": round(label[0], 2), "label_y": round(label[1], 2),
                      "leader_x": round(end_x, 2), "leader_y": round(end_y, 2),
                      "inferred": circle["position"]["evidence"] != "settlement_npc"})
    return {"nodes": nodes, "boss": boss_point, "missing": missing, "width": width, "height": height,
            "inferred": sum(node["inferred"] for node in nodes), "scale": scale, "rotation": rotation}


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _wall_time(value: Any) -> str:
    try:
        return datetime.fromtimestamp(int(value), timezone(timedelta(hours=8))).strftime("%H:%M:%S")
    except (TypeError, ValueError, OverflowError, OSError):
        return "—"


def _battle_time(value: Any) -> str:
    ms = _safe_int(value, -1)
    if ms < 0:
        return "—"
    seconds = ms // 1000
    return f"{seconds // 60:02}:{seconds % 60:02}"


def build_asc_analysis_data(
    raw_data: Any,
    file_name: str = "",
    anonymous: bool = False,
    assets: str | Path | None = None,
) -> dict[str, Any]:
    """Keep UI numbering, identities and geometry consistent across the report."""
    data = raw_data.get("data", raw_data) if isinstance(raw_data, dict) else {}
    raw_rounds = data.get("rounds", []) if isinstance(data, dict) else []
    if not isinstance(raw_rounds, list):
        raw_rounds = []
    valid_rounds = [r for r in raw_rounds if isinstance(r, dict) and isinstance(r.get("circles"), list)]
    match = re.match(r"^(?:ASC-)?(\d{4}-\d{2}-\d{2})-(\d{2})-(\d{2})-(\d{2})(?:-|\.)", file_name)
    log_time = f"{match[1]}　{match[2]}:{match[3]}:{match[4]}" if match else ""
    if not valid_rounds:
        return {"rounds": [], "log_time": log_time}

    asset_root = Path(assets) if assets else Path(__file__).resolve().parents[3] / "assets"
    kungfus = json.loads((asset_root / "source/jx3/kungfu_internel_id.json").read_text(encoding="utf-8"))
    kungfus = {_safe_int(value): name for name, value in kungfus.items()}
    icons = {}
    aliases = {}

    def person(raw: dict) -> dict:
        full_name = str(raw.get("player_name") or "未知玩家")
        name, _, server = full_name.partition("·")
        if anonymous:
            uid = _safe_int(raw.get("player_id"))
            key = f"id:{uid}" if uid else f"name:{full_name}"
            if key not in aliases:
                aliases[key] = f"匿名玩家 {len(aliases) + 1}"
            name, server = aliases[key], ""
        kungfu_id = _safe_int(raw.get("kungfu_id"))
        kungfu = kungfus.get(kungfu_id, "通用")
        if kungfu.endswith("·悟"):
            kungfu = "问水诀" if kungfu == "山居问水剑·悟" else kungfu[:-2]
        if kungfu not in icons:
            icon = asset_root / "image/jx3/kungfu" / f"{kungfu}.png"
            if not icon.is_file():
                icon = asset_root / "image/jx3/kungfu/通用.png"
            icons[kungfu] = "data:image/png;base64," + base64.b64encode(icon.read_bytes()).decode("ascii")
        return {"name": name, "server": server, "kungfu": kungfu, "icon": icons[kungfu]}

    rounds = []
    for index, raw in enumerate(valid_rounds, 1):
        raw_circles = [c for c in raw["circles"] if isinstance(c, dict) and isinstance(c.get("target"), dict)]
        # Same-batch PartyBuffList entries sort by player dwID, not JCL order.
        raw_circles.sort(key=lambda c: _safe_int(c["target"].get("player_id")))
        # Register every target first to give repeated identities stable aliases.
        targets = [person(c["target"]) for c in raw_circles]
        required_count = max(1, _safe_int(raw.get("required_player_count"), 4))
        circles = []
        for display_order, (circle, target) in enumerate(zip(raw_circles, targets), 1):
            success = circle.get("success")
            success = success if isinstance(success, bool) else None
            state = "success" if success is True else "failed" if success is False else "unknown"
            target_id = _safe_int(circle["target"].get("player_id"))
            members = circle.get("players") or []
            helpers = [person(p) for p in members if isinstance(p, dict)
                       and _safe_int(p.get("player_id")) != target_id]
            devoured = [person(p)["name"] for p in circle.get("devoured_players", []) if isinstance(p, dict)]
            count = max(0, _safe_int(circle.get("player_count")))
            match_status = circle.get("match_status", "missing_settlement")
            detail = ""
            if success is False:
                detail = f"少 {required_count - count} 人" if count < required_count else "触发邪渊吞噬"
            elif match_status == "ambiguous":
                detail = "圈归属待确认"
            circles.append({
                "order": display_order, "log_order": circle.get("order"), "target": target,
                "success": success, "state": state, "player_count": count,
                "helpers": helpers, "devoured_players": devoured, "detail": detail,
                "match_status": match_status, "position": circle.get("position"),
                "label": "承伤成功" if success is True else "承伤失败" if success is False
                         else "未确认" if match_status == "ambiguous" else "未结算",
            })
        all_success = raw.get("all_circles_success")
        state = "success" if all_success is True else "failed" if all_success is False else "unknown"
        target_count = _safe_int(raw.get("target_count"), len(circles))
        warning = ""
        if state == "failed":
            failed = [f"{c['target']['name']}圈 {c['player_count']}人" for c in circles if c["success"] is False]
            warning = "承伤未达标：" + "；".join(failed) + "。"
        elif state == "unknown":
            warning = (f"本轮仅观察到 {target_count} 名点名，结算记录不足，暂不判定整轮成败。"
                       if target_count < 5 else "本轮结算或圈归属记录不足，暂不判定整轮成败。")
        round_data = {
            "order": _safe_int(raw.get("order"), index), "circles": circles,
            "boss_position": raw.get("boss_position"), "state": state, "warning": warning,
            "target_count": target_count,
            "successful_circle_count": _safe_int(raw.get("successful_circle_count")),
            "wall_time": _wall_time(raw.get("start_timestamp")),
            "battle_time": _battle_time(raw.get("start_elapsed_ms")),
        }
        round_data["map"] = position_map(round_data)
        rounds.append(round_data)
    return {"rounds": rounds, "log_time": log_time}
