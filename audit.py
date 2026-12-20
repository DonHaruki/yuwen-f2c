# -*- coding: utf-8 -*-
"""
audit.py — 21语教 F & C 班纪念站安全与隐私检查脚本

用法：
    python audit.py --site

可选本地私有规则文件：.privacy_patterns.local.json（已加入 .gitignore，不随公开仓库提交）
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_JS = ROOT / "site" / "assets" / "data.js"
SCHED_JS = ROOT / "site" / "assets" / "schedule_data.js"
LOCAL_RULES_PATH = ROOT / ".privacy_patterns.local.json"

# 通用受限文件名关键词（不含个人隐私明文）
DEFAULT_RESTRICTED_FILE_TOKENS = (
    "切勿外传", "切勿挂网", "勿外传", "勿外傳",
    "成绩", "补考", "缓考", "重修", "挂科",
    "联系方式", "学号", "名单", "未提交", "检测列表", "报名表",
    "综合测评", "请假", "信息表", "信息修改表", "流水号",
    "是否符合单独指导", "分数", "得分", "得A",
    "学生详情", "报名统计", "修改表", "心理晴雨表",
    "分配", "分组", "分班", "座位表", "表扬榜",
    "答辩安排", "实践作业主题",
)

GENERIC_FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("邮箱地址", re.compile(r"[A-Za-z0-9._%+-]+@(?!example\.com\b|users\.noreply\.github\.com\b)[A-Za-z0-9.-]+\.[A-Za-z]{2,}", re.I)),
    ("手机号", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("疑似学号", re.compile(r"(?<!\d)2155\d{7}(?!\d)|学号[：:\s]*\d{6,}")),
    ("腾讯会议直链", re.compile(r"meeting\.tencent\.com/dm/\S+", re.I)),
    ("会议密码", re.compile(r"密码[：:\s]*\d{4,}")),
    ("禁外传标记", re.compile(r"请勿向外面转发")),
    ("本机绝对路径", re.compile(r"[A-Za-z]:\\\\(?:Users|启蒙|素材|聊天记录)|/(?:Users|home)/[^\s\"'<>]+", re.I)),
)

BIRTHDAY_NAME_RE = re.compile(r"[\u4e00-\u9fa5]{2,4}\s+\d{1,2}\.\d{1,3}")
SCHED_NON_NAME_PREFIXES = {"作微小说", "诗歌鉴赏", "机测试题", "通客观题"}


def load_local_rules() -> tuple[tuple[str, ...], tuple[str, ...], bool]:
    if not LOCAL_RULES_PATH.is_file():
        return (), (), False
    data = json.loads(LOCAL_RULES_PATH.read_text(encoding="utf-8"))
    forbidden = tuple(str(x) for x in data.get("forbidden_all_tokens", []) if x)
    restricted = tuple(str(x) for x in data.get("restricted_file_tokens", []) if x)
    return forbidden, restricted, True


def _scan_text(label: str, text: str, forbidden_tokens: tuple[str, ...], violations: list[str]) -> None:
    text_lower = text.lower()
    for tok in forbidden_tokens:
        tok_lower = tok.lower()
        start = 0
        while True:
            idx = text_lower.find(tok_lower, start)
            if idx < 0:
                break
            snippet = text[max(0, idx - 24):idx + len(tok) + 24]
            violations.append(f"[{label} 禁词] {tok!r} -> …{snippet}…")
            start = idx + len(tok)

    for rule_name, rx in GENERIC_FORBIDDEN_PATTERNS:
        for m in rx.finditer(text):
            snippet = text[max(0, m.start() - 16):m.end() + 16]
            violations.append(f"[{label} {rule_name}] {m.group(0)!r} -> …{snippet}…")


def audit_site() -> int:
    local_forbidden, local_restricted, has_local = load_local_rules()
    if not has_local:
        print(f"WARN: 未找到 {LOCAL_RULES_PATH.name}，仅执行通用隐私与格式规则检查。")

    restricted_tokens = DEFAULT_RESTRICTED_FILE_TOKENS + local_restricted

    if not DATA_JS.exists():
        print(f"未找到 {DATA_JS}，请先运行 build.py")
        return 1

    raw = DATA_JS.read_text(encoding="utf-8")
    prefix = "window.CLASS_ARCHIVE = "
    if not raw.startswith(prefix) or not raw.rstrip().endswith(";"):
        print("data.js 格式不符合预期")
        return 1

    json_str = raw[len(prefix):].rstrip()[:-1].replace("<\\/", "</")
    data = json.loads(json_str)

    flat = json.dumps(data, ensure_ascii=False)
    violations: list[str] = []

    _scan_text("data.js", flat, local_forbidden, violations)

    for m in BIRTHDAY_NAME_RE.finditer(flat):
        snippet = flat[max(0, m.start() - 16):m.end() + 16]
        violations.append(f"[data.js 姓名生日后缀] {m.group(0)!r} -> …{snippet}…")

    for fitem in data.get("archive", {}).get("files", []):
        fn = fitem.get("filename", "")
        fn_lower = fn.lower()
        for tok in restricted_tokens:
            if tok.lower() in fn_lower:
                violations.append(f"[受限文件名] {tok!r} in {fn!r}")

    sched_count = 0
    if SCHED_JS.exists():
        sraw = SCHED_JS.read_text(encoding="utf-8")
        sm = re.search(r"window\.COURSE_NOTICES\s*=\s*(\{.*\})\s*;?\s*$", sraw, re.S)
        if not sm:
            violations.append("[schedule_data.js] 格式不符合预期")
        else:
            sdata = json.loads(sm.group(1))
            sched_count = len(sdata.get("entries", []))
            sflat = json.dumps(sdata, ensure_ascii=False)
            _scan_text("schedule_data.js", sflat, local_forbidden, violations)
            for m in BIRTHDAY_NAME_RE.finditer(sflat):
                prefix_word = m.group(0).split()[0]
                if prefix_word in SCHED_NON_NAME_PREFIXES:
                    continue
                snippet = sflat[max(0, m.start() - 16):m.end() + 16]
                violations.append(f"[schedule_data.js 姓名生日后缀] {m.group(0)!r} -> …{snippet}…")

    if violations:
        for v in violations:
            print("FAIL:", v)
        print(f"站点审计未通过：违规命中 {len(violations)} 项")
        return 1

    print(
        f"站点审计通过：文存 {len(data.get('essays', []))} 篇、"
        f"编年 {len(data.get('chronicle', []))} 卷、"
        f"群聊 {len(data.get('archive', {}).get('groups', []))} 个、"
        f"课程文件 {len(data.get('archive', {}).get('files', []))} 条、"
        f"课讯 {sched_count} 条 | 本地规则={'已加载' if has_local else '缺失'} | 违规命中 0 项"
    )
    return 0


if __name__ == "__main__":
    sys.exit(audit_site())
