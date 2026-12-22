"""NDLOCR-Lite の行データ（XML）を、読み上げ用の文章に組み立てる。"""
import re
import statistics
import xml.etree.ElementTree as ET

CJK = r"\u3000-\u30ff\u3400-\u9fff\uff00-\uffef"
CHROME = re.compile(r"^[\d\s:：%％/／.,\-–—]+$|^\d+\s*(ページ|分|頁).*$|^(ページ|位置No)")


def _lines(page):
    """読む順に並べ、二重に検出された行を1つにする。"""
    out = []
    for block_no, block in enumerate(page.iter()):
        if block.tag not in ("TEXTBLOCK", "PAGE"):
            continue
        for e in block.findall("LINE"):
            text = (e.get("STRING") or "").strip()
            x, y, w, h = (int(float(e.get(k))) for k in ("X", "Y", "WIDTH", "HEIGHT"))
            if not text or w <= 0 or h <= 0 or e.get("TYPE") == "広告文字":
                continue
            out.append(dict(x=x, y=y, w=w, h=h, text=text, block=block_no,
                            title=e.get("TYPE") == "タイトル本文",
                            order=int(e.get("ORDER") or 0), conf=float(e.get("CONF") or 0)))
    keep = []
    for a in sorted(out, key=lambda l: -l["conf"]):
        if all(_overlap(a, b) < 0.7 for b in keep):
            keep.append(a)
    return sorted(keep, key=lambda l: l["order"])


def _overlap(a, b):
    w = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
    h = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
    return max(0, w) * max(0, h) / min(a["w"] * a["h"], b["w"] * b["h"])


def _is_vertical(line):
    return line["h"] > line["w"]


def to_text(page_xml):
    page = ET.fromstring(page_xml)
    if page.tag != "PAGE":
        page = page.find(".//PAGE")
    width, height = int(page.get("WIDTH")), int(page.get("HEIGHT"))
    lines = _lines(page)
    if not lines:
        return ""
    # 文字数の多い向きを、このページの向きとみなす
    vertical = sum(len(l["text"]) * (1 if _is_vertical(l) else -1) for l in lines) > 0

    def in_margin(l, r):
        return l["y"] + l["h"] < height * r or l["y"] > height * (1 - r)

    # 時計、電池、書名、ページ番号など、上下の余白にある表示を捨てる
    lines = [l for l in lines if not (
        in_margin(l, 0.12) and not _is_vertical(l) if vertical
        else in_margin(l, 0.08) and CHROME.match(l["text"]))]
    if not lines:
        return ""

    thick = lambda l: l["w"] if vertical else l["h"]
    long_lines = [thick(l) for l in lines if len(l["text"]) >= 6] or [thick(l) for l in lines]
    size = statistics.median(long_lines)
    lines = [l for l in lines if l["title"] or thick(l) >= size * 0.55]  # 細い行はふりがな

    # 行の始まりと終わりの位置（縦書きなら上下、横書きなら左右）
    for l in lines:
        l["a"] = l["y"] if vertical else l["x"]
        l["b"] = l["a"] + (l["h"] if vertical else l["w"])
    edges = {}
    for l in lines:
        a, b = edges.get(l["block"], (l["a"], l["b"]))
        edges[l["block"]] = min(a, l["a"]), max(b, l["b"])

    text, prev = "", None
    for l in lines:
        if prev:
            indented = l["a"] - edges[l["block"]][0] > size * 0.6
            short = edges[prev["block"]][1] - prev["b"] > size * 1.6
            # 会話などで段落全体が下がっているときは、文の途中で切らない
            if indented and l["a"] - prev["a"] <= size * 0.6 and not re.search(r"[。！？!?」』）)]$", prev["text"]):
                indented = False
            if indented or short or l["title"] or prev["title"]:
                text += "\n"
            elif re.search(r"[A-Za-z0-9]$", text) and re.match(r"[A-Za-z0-9]", l["text"]):
                text += " "
        text += l["text"]
        prev = l
    return re.sub(rf"(?<=[{CJK}])[ \u3000]+(?=[{CJK}])", "", text).strip()
