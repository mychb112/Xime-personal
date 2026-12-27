#!/usr/bin/env python3
"""用 rime-ice（雾凇拼音）词库重建 pinyin_simp 主词库与扩展词库。

用法：
    python3 scripts/build_pinyin_simp_dict.py \
        --src /path/to/rime-ice/cn_dicts \
        --legacy app/src/main/assets/rime/pinyin_simp.dict.yaml \
        --main-out app/src/main/assets/rime/pinyin_simp.dict.yaml \
        --ext-out app/src/main/assets/rime/pinyin_simp_ext.dict.yaml

规则：
- 主词库 = rime-ice 8105 单字（字频来自 25 亿字语料）+ 旧主库中未被覆盖的生僻字。
- 扩展词库 = rime-ice base（基础词库）+ ext（扩展词库）+ others（杂项），按 (词条, 编码)
  对主词库去重。
- 音节重映射：nve→nue、lve→lue（rime-ice 注音约定 → 本项目约定）。
- 音节校验：扩展词库条目的每个音节必须出现在单字集（主+旧）合集中，不满足者丢弃并计数。
- 大写字母/数字等非拼音条目（rime_ice.dict.yaml 顶层的 A~Z、0~9、3D 等）不参与：
  这些条目绑定雾凇方案的大写造词功能，本项目 CMG 折叠键盘有自己的大写链路。
- 权重保留 rime-ice 原值（单字 0..77M、base 1..19M、ext 统一 100，同一量纲内排序）。
"""

import argparse
import re
import sys
from collections import OrderedDict

DICT_EXTENSION = ".dict.yaml"

# 来源词库注音约定 → 主词库注音约定的音节重映射
SYLLABLE_REMAP = {
    "nve": "nue",
    "lve": "lue",
}


def parse_entries(path):
    """解析 rime 词库：返回 entries 列表 (word, code, weight_or_None)。

    跳过注释、表头分隔符与空行；编码做空白规范化。
    """
    entries = []
    in_body = False
    seen_body_start = False
    with open(path, encoding="utf-8") as f:
        for line_no, raw in enumerate(f, 1):
            line = raw.rstrip("\n")
            if not in_body:
                if line.strip() == "...":
                    in_body = True
                    seen_body_start = True
                continue
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            word = parts[0].strip()
            code = re.sub(r"\s+", " ", parts[1].strip())
            weight = None
            if len(parts) >= 3:
                w = parts[2].strip()
                if re.fullmatch(r"-?\d+(\.\d+)?", w):
                    weight = w
            entries.append((word, code, weight))
    if not seen_body_start and not entries:
        raise SystemExit(f"{path}: 未找到表头分隔符 '...' 且无条目")
    return entries


def remap_syllables(code):
    return " ".join(SYLLABLE_REMAP.get(s, s) for s in code.split(" "))


def is_pure_pinyin(code):
    """编码必须全为小写拉丁音节（排除大写字母/数字造词条目）。"""
    return all(re.fullmatch(r"[a-z]+", s) for s in code.split(" "))


def is_cjk(word):
    return all(0x3400 <= ord(ch) <= 0x9FFF or 0x20000 <= ord(ch) <= 0x2A6DF
               for ch in word) and len(word) > 0


def load_source(path, label, stats):
    kept = OrderedDict()
    seen = set()
    for word, code, weight in parse_entries(path):
        code = remap_syllables(code)
        if not is_pure_pinyin(code):
            stats[f"{label} 非拼音编码"] = stats.get(f"{label} 非拼音编码", 0) + 1
            continue
        key = (word, code)
        if key in seen:
            stats[f"{label} 内部重复"] = stats.get(f"{label} 内部重复", 0) + 1
            continue
        seen.add(key)
        kept[key] = (word, code, weight)
    return kept


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", required=True, help="rime-ice cn_dicts 目录")
    parser.add_argument("--legacy", required=True, help="旧主词库（AOSP），用于生僻字兜底")
    parser.add_argument("--main-out", required=True, help="输出主词库路径")
    parser.add_argument("--ext-out", required=True, help="输出扩展词库路径")
    parser.add_argument("--tencent-out", default=None,
                        help="输出腾讯词向量词库路径（text+weight 两列格式，缺省不收录）")
    parser.add_argument("--tencent-src", default=None,
                        help="腾讯词向量源文件（默认取 <src>/tencent.dict.yaml）")
    args = parser.parse_args()

    stats = {}

    chars = load_source(f"{args.src}/8105.dict.yaml", "8105单字", stats)
    core = load_source(f"{args.src}/base.dict.yaml", "base", stats)
    ext = load_source(f"{args.src}/ext.dict.yaml", "ext", stats)
    misc = load_source(f"{args.src}/others.dict.yaml", "others", stats)
    legacy = parse_entries(args.legacy)

    # 主词库字符集
    main_entries = OrderedDict()
    main_syllables = set()
    for word, code, weight in chars.values():
        main_entries[(word, code)] = (word, code, weight)
        main_syllables.update(code.split(" "))

    # 生僻字兜底：旧主库的单字若未被 8105 覆盖，原样保留（罕见字权重低，不影响主流排序）
    legacy_char_keys = set()
    for word, code, weight in legacy:
        code = remap_syllables(code)
        if len(word) != 1 or not is_cjk(word) or not is_pure_pinyin(code):
            continue
        key = (word, code)
        if key in main_entries:
            continue
        main_entries[key] = (word, code, weight)
        legacy_char_keys.add(key)
        main_syllables.update(code.split(" "))
    stats["生僻字兜底"] = len(legacy_char_keys)

    # 扩展词库：base → ext → others，对主词库与彼此去重，音节校验
    ext_entries = OrderedDict()
    seen_ext = set()
    dropped_syllable = []
    for label, source in (("base", core), ("ext", ext), ("others", misc)):
        for word, code, weight in source.values():
            key = (word, code)
            if key in main_entries or key in seen_ext:
                continue
            syllables = code.split(" ")
            unknown = [s for s in syllables if s not in main_syllables]
            if unknown:
                if len(dropped_syllable) < 8:
                    dropped_syllable.append(f"{word}\t{code} (未知音节: {unknown})")
                stats["扩展词库 未知音节丢弃"] = stats.get("扩展词库 未知音节丢弃", 0) + 1
                continue
            seen_ext.add(key)
            ext_entries[key] = (word, code, weight)

    # 常用词抽检
    spot = ["中国", "你好", "时间", "现在", "觉得"]
    spot_hits = {w: main_entries.get((w, None)) for w in []}  # noqa: F841
    spot_report = {}
    for w in spot:
        found = [(k[1], v[2]) for k, v in main_entries.items() if k[0] == w]
        found += [(k[1], v[2]) for k, v in ext_entries.items() if k[0] == w]
        spot_report[w] = found[:2]

    # 腾讯词向量库：text+weight 两列格式（无拼音列，librime 按字表自动注音），
    # 与 base/ext 无重复（上游已保证），原样收录，不参与音节校验与去重。
    tencent_count = 0
    tencent_path = args.tencent_src or f"{args.src}/tencent.dict.yaml"
    if args.tencent_out:
        tencent_count = copy_tencent(tencent_path, args.tencent_out)

    write_main(args.main_out, main_entries, tencent=bool(args.tencent_out and tencent_count))
    write_ext(args.ext_out, ext_entries)

    print("== 统计 ==")
    for k in sorted(stats):
        print(f"  {k}: {stats[k]}")
    print(f"  主词库条目: {len(main_entries)}")
    print(f"  扩展词库条目: {len(ext_entries)}")
    if args.tencent_out:
        print(f"  腾讯词库条目: {tencent_count}")
    print("== 常用词抽检（词在库中的编码与权重）==")
    for w, hits in spot_report.items():
        print(f"  {w}: {hits if hits else '!!! 未找到'}")
    if dropped_syllable:
        print("== 丢弃样例 ==")
        for s in dropped_syllable:
            print(f"  {s}")


def copy_tencent(src, out):
    """腾讯词向量库直通收录：text+weight 两列，跳过表头与畸形行，按行去重。"""
    kept = OrderedDict()
    in_body = False
    with open(src, encoding="utf-8") as f:
        for raw in f:
            line = raw.rstrip("\n")
            if not in_body:
                if line.strip() == "...":
                    in_body = True
                continue
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            parts = s.split("\t")
            if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
                continue
            word, weight = parts[0].strip(), parts[1].strip()
            if not re.fullmatch(r"\d+", weight):
                continue
            if word in kept:
                continue
            kept[word] = f"{word}\t{weight}"
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("# Rime dictionary\n")
        f.write("# encoding: utf-8\n")
        f.write("#\n")
        f.write("# pinyin_simp 腾讯词向量词库（自动生成，请勿手工编辑）\n")
        f.write("# 来源：rime-ice tencent.dict.yaml（三字以上长尾词，text+weight 两列，\n")
        f.write("#       无拼音列，librime 按主库字表自动注音）\n")
        f.write("# 生成：scripts/build_pinyin_simp_dict.py\n")
        f.write("\n")
        f.write("---\n")
        f.write("name: pinyin_simp_tencent\n")
        f.write('version: "2026-12-28"\n')
        f.write("sort: by_weight\n")
        f.write("columns:\n")
        f.write("  - text\n")
        f.write("  - weight\n")
        f.write("...\n")
        for line in kept.values():
            f.write(line + "\n")
    return len(kept)


def write_main(path, entries, tencent=False):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("# Rime dictionary\n")
        f.write("# encoding: utf-8\n")
        f.write("#\n")
        f.write("# pinyin_simp 基础词库（自动生成，请勿手工编辑）\n")
        f.write("# 来源：rime-ice（雾凇拼音）8105 单字字表 + 旧 AOSP 主库生僻字兜底\n")
        f.write("# 字频：25 亿字语料汉字字频表（via rime-ice）\n")
        f.write("# 生成：scripts/build_pinyin_simp_dict.py\n")
        f.write("\n")
        f.write("---\n")
        f.write("name: pinyin_simp\n")
        f.write('version: "2026-12-28"\n')
        f.write("sort: by_weight\n")
        f.write("import_tables:\n")
        f.write("  - pinyin_simp_ext\n")
        if tencent:
            f.write("  - pinyin_simp_tencent\n")
        f.write("...\n")
        for word, code, weight in entries.values():
            if weight is None:
                f.write(f"{word}\t{code}\n")
            else:
                f.write(f"{word}\t{code}\t{weight}\n")


def write_ext(path, entries):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("# Rime dictionary\n")
        f.write("# encoding: utf-8\n")
        f.write("#\n")
        f.write("# pinyin_simp 扩展词库（自动生成，请勿手工编辑）\n")
        f.write("# 来源：rime-ice（雾凇拼音）base + ext + others，对主词库去重\n")
        f.write("# 生成：scripts/build_pinyin_simp_dict.py\n")
        f.write("\n")
        f.write("---\n")
        f.write("name: pinyin_simp_ext\n")
        f.write('version: "2026-12-28"\n')
        f.write("sort: by_weight\n")
        f.write("...\n")
        for word, code, weight in entries.values():
            if weight is None:
                f.write(f"{word}\t{code}\n")
            else:
                f.write(f"{word}\t{code}\t{weight}\n")


if __name__ == "__main__":
    sys.exit(main())
