"""Read references and citations out of any thesis PDF.

Two routes: clickable citation links (exact), or the printed [n] markers (fallback).
Every sentence keeps its page and line boxes so the review screen can highlight it.
"""
import re
from bisect import bisect_right
from collections import Counter

import pymupdf

from .textutil import clean_doi, sentence_spans

REF_HEADING = re.compile(r"^\W*(?:[\dA-Z.]+\s+)?(references|bibliography|literature|literatur(?:verzeichnis)?|works cited)\s*$", re.I)
LABEL = re.compile(r"^\s*\[(\d{1,3})\]\s*")
# [3], [3, 5-7], and with a note: [3, Sec. 11.5]
MARKER = re.compile(r"\[\s*(\d{1,3}(?:\s*[,;–—-]\s*\d{1,3}(?![\w.]))*)(?:\s*[,;]\s*[^\d\s\[\]][^\[\]]{0,60})?\s*\]")
NOT_A_CITATION = re.compile(r"[∈=×<>≤≥]\s*$")  # [10, 50] after these is an interval


class Line:
    __slots__ = ("page", "bbox", "chars", "size", "block")

    def __init__(self, page, block, raw):
        self.page, self.block, self.bbox = page, block, raw["bbox"]
        self.chars = [(c["c"], c["bbox"]) for s in raw["spans"] for c in s["chars"]]
        sizes = Counter()
        for s in raw["spans"]:
            sizes[round(s["size"], 1)] += len(s["chars"])
        self.size = sizes.most_common(1)[0][0] if sizes else 0

    @property
    def text(self):
        return "".join(c for c, _ in self.chars)


def read_lines(doc):
    lines = []
    for page in doc:
        for b, block in enumerate(page.get_text("rawdict")["blocks"]):
            for raw in block.get("lines", []):
                line = Line(page.number, (page.number, b), raw)
                if line.text.strip():
                    lines.append(line)
    return drop_running_heads(doc, lines)


def drop_running_heads(doc, lines):
    """Remove page numbers and the chapter title repeated at the top of each page."""
    def edge(l):
        h = doc[l.page].rect.height
        return l.bbox[3] < h * 0.085 or l.bbox[1] > h * 0.84

    def key(l):
        return re.sub(r"[\d\W]+", " ", l.text).strip().lower()
    seen = Counter(key(l) for l in lines if edge(l))
    number = re.compile(r"^\s*(\d{1,4}|[ivxlc]+)\s*$", re.I)
    return [l for l in lines if not (edge(l) and (number.match(l.text) or (key(l) and seen[key(l)] > 1
                                                  and l.bbox[3] < doc[l.page].rect.height * 0.085)
                                                  or (l.bbox[3] < doc[l.page].rect.height * 0.075)))]


class Flow:
    """Continuous text where every character still knows its page and box."""

    def __init__(self, vocab):
        self.chars, self.where, self.vocab = [], [], vocab

    def add(self, line):
        chars = list(line.chars)
        while chars and chars[-1][0].isspace():
            chars.pop()
        if self.chars and chars:
            tail = "".join(self.chars[-40:])
            m = re.search(r"([^\W\d_]+)[-\u00ad]$", tail)
            head = re.match(r"[^\W\d_]+", "".join(c for c, _ in chars))
            if m and head and head.group()[0].islower():
                whole, hyph = (m.group(1) + head.group()).lower(), f"{m.group(1)}-{head.group()}".lower()
                if self.vocab[whole] >= self.vocab[hyph]:
                    self.chars.pop(), self.where.pop()
            elif not self.chars[-1].isspace():
                self.chars.append(" "), self.where.append(None)
        for c, box in chars:
            self.chars.append(" " if c.isspace() else c)
            self.where.append((line.page, box))

    @property
    def text(self):
        return "".join(self.chars)

    def boxes(self, start, end):
        """One rectangle per printed line between two offsets."""
        out = []
        for w in self.where[start:end]:
            if not w:
                continue
            page, (x0, y0, x1, y1) = w
            last = out[-1] if out else None
            if last and last["page"] == page + 1 and abs((last["rect"][1] + last["rect"][3]) / 2 - (y0 + y1) / 2) < 5:
                r = last["rect"]
                r[:] = [min(r[0], x0), min(r[1], y0), max(r[2], x1), max(r[3], y1)]
            else:
                out.append({"page": page + 1, "rect": [x0, y0, x1, y1]})
        for b in out:
            b["rect"] = [round(v, 1) for v in b["rect"]]
        return out


def build_flows(lines):
    """Main text is one flow per section; captions, tables and footnotes get their own."""
    sizes, vocab = Counter(), Counter()
    for l in lines:
        sizes[l.size] += len(l.chars)
        vocab.update(w.lower() for w in re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", l.text))
    body_size = sizes.most_common(1)[0][0]
    blocks = {}
    for l in lines:
        blocks.setdefault(l.block, []).append(l)
    flows, body, side = [], None, None
    for block in blocks.values():
        weight = Counter()
        for l in block:
            weight[l.size] += len(l.chars)
        size = weight.most_common(1)[0][0]
        if abs(size - body_size) <= 0.6:
            kind = "body"
            if body is None:
                body = Flow(vocab)
                flows.append((kind, body))
            target, side = body, None
        elif size > body_size:
            body = side = None  # a heading ends the section
            continue
        else:
            kind = "side"
            if side is None or re.match(r"\s*(Figure|Table|Fig\.|Abbildung|Tabelle)\s*[\dA-Z]", block[0].text):
                side = Flow(vocab)
                flows.append((kind, side))
            target = side
        for l in block:
            target.add(l)
    return flows


def expand(text):
    """'3, 5-7' -> [3, 5, 6, 7]"""
    out = []
    for part in re.split(r"[,;]", text):
        nums = [int(n) for n in re.findall(r"\d+", part)]
        if len(nums) == 2 and 0 < nums[1] - nums[0] < 100:
            out += range(nums[0], nums[1] + 1)
        else:
            out += nums
    return out


def find_reference_section(lines):
    """Line index just after the last heading called References or Bibliography."""
    hits = [i for i, l in enumerate(lines) if REF_HEADING.match(l.text)]
    for i in reversed(hits):
        if sum(bool(LABEL.match(l.text)) for l in lines[i:i + 60]) >= 2:
            return i + 1
    return hits[-1] + 1 if hits else None


def link_targets(doc):
    """Named citation destinations: {name: (page, y from the top)}."""
    out = {}
    for name, d in doc.resolve_names().items():
        if name.startswith("cite.") and d.get("page", -1) >= 0 and d.get("to"):
            out[name] = (d["page"], doc[d["page"]].rect.height - d["to"][1])
    return out


def key_of(name):
    """'cite.0@Smith2020' (biblatex) or 'cite.Smith2020' (natbib) -> 'Smith2020'."""
    return re.sub(r"^cite\.(?:\d+@)?", "", name)


def join_text(lines, vocab):
    f = Flow(vocab)
    for l in lines:
        f.add(l)
    return " ".join(f.text.split())


def make_reference(number, raw, key=None):
    raw = LABEL.sub("", raw).strip()
    return {"number": number, "key": key, "raw": raw, "doi": printed_doi(raw)}


def printed_doi(raw):
    """Read a DOI from a printed entry, undoing the spaces left by line breaks."""
    m = re.search(r"\b10\.\s?\d{4,9}\s?/.*", raw)
    if not m:
        return None
    s = re.sub(r"^10\.\s?(\d{4,9})\s?/\s?", r"10.\1/", m.group())
    while True:  # a DOI broken after - . _ / goes on with a piece that contains a digit
        joined = re.sub(r"^(\S*[-._/(])\s(?=[^\s:]*\d|[A-Za-z]\.?$)(?!https?:)", r"\1", s)
        if joined == s:
            return clean_doi(s)
        s = joined


def references_from_links(lines, targets):
    pos = [(l.page, l.bbox[1]) for l in lines]
    order = sorted(targets.items(), key=lambda t: t[1])
    starts = [bisect_right(pos, (page, y - 4)) for _, (page, y) in order]
    vocab, refs = Counter(), []
    for i, (name, _) in enumerate(order):
        if i + 1 < len(order):
            end = starts[i + 1]
        else:  # the last entry ends at the first clear gap or page break
            end = starts[i] + 1
            while end < len(lines) and lines[end].page == lines[end - 1].page \
                    and lines[end].bbox[1] - lines[end - 1].bbox[3] < 6:
                end += 1
        raw = join_text(lines[starts[i]:end], vocab)
        m = LABEL.match(raw)
        refs.append(make_reference(int(m.group(1)) if m else i + 1, raw, key_of(name)))
    return refs


def references_from_text(lines, start):
    refs, current, number = [], [], None
    for l in lines[start:]:
        m = LABEL.match(l.text)
        if m and int(m.group(1)) == (number or 0) + 1:
            if current:
                refs.append(make_reference(number, join_text(current, Counter())))
            current, number = [l], int(m.group(1))
        elif number:
            if l.size > current[0].size + 1.5:
                break  # next heading
            current.append(l)
    if current:
        refs.append(make_reference(number, join_text(current, Counter())))
    return refs


def read_thesis(path, use_links=True):
    with pymupdf.open(path) as doc:  # closed afterwards, so the thesis folder can be renamed
        return _read(doc, use_links)


def _read(doc, use_links):
    lines = read_lines(doc)
    targets = link_targets(doc) if use_links else {}
    if len(targets) >= 2:
        method = "links"
        refs = references_from_links(lines, targets)
        first = min(targets.values())
        body = [l for l in lines if (l.page, l.bbox[1]) < (first[0], first[1] - 4)]
        after = [l for l in lines if l.page > max(targets.values())[0]]
    else:
        method = "markers"
        start = find_reference_section(lines)
        if start is None:
            raise SystemExit("No clickable citations and no References heading found in this PDF.")
        refs = references_from_text(lines, start)
        if not refs:
            raise SystemExit("This PDF has no citation links and no [1]-style bibliography. "
                             "Author-year styles without links are not supported yet.")
        body, after = lines[:start - 1], []
    flows = build_flows(body) + (build_flows(after) if after else [])
    known = {r["number"] for r in refs}
    by_key = {r["key"]: r["number"] for r in refs if r["key"]}

    anchors = {}
    if method == "links":
        for page in doc:
            for l in page.get_links():
                name = l.get("nameddest") or l.get("name") or ""
                if name in targets:
                    anchors.setdefault(page.number, []).append((l["from"], by_key[key_of(name)]))

    cites, used = [], set()
    for kind, flow in flows:
        text = flow.text
        found = []  # (start, end, numbers, how)
        hits = link_hits(flow, anchors, used)
        for m in MARKER.finditer(text):
            nums = expand(m.group(1))
            linked = [n for s, e, n in hits if s < m.end() and e > m.start()]
            if method == "links" and not linked:
                continue  # e.g. an interval like [0, 1]
            if method == "markers" and NOT_A_CITATION.search(text[:m.start()]):
                continue
            nums = nums if set(linked) <= set(nums) else linked
            if all(n in known for n in nums):
                found.append((m.start(), m.end(), nums, set(linked)))
        covered = [(s, e) for s, e, _, _ in found]
        for s, e, n in hits:  # author-year or unusual markers
            if not any(s < ce and e > cs for cs, ce in covered):
                found.append((s, e, [n], {n}))
        spans = sentence_spans(text)
        for s, e, nums, linked in sorted(found):
            i = max(0, bisect_right([a for a, _ in spans], s) - 1)
            a, b = spans[i]
            for n in nums:
                cites.append({
                    "reference": n, "marker": text[s:e], "group": sorted(set(nums)), "where": kind,
                    "page": next(w[0] + 1 for w in flow.where[s:e] if w),
                    "from_range": method == "links" and n not in linked,
                    "sentence": " ".join(text[a:b].split()),
                    "before": " ".join(text[spans[max(0, i - 3)][0]:a].split()),
                    "after": " ".join(text[b:spans[min(len(spans) - 1, i + 1)][1]].split()),
                    "marker_boxes": flow.boxes(s, e), "sentence_boxes": flow.boxes(a, b)})
    for c in cites:
        if c["where"] == "side":
            row = table_row([l for l in body + after if l.page == c["page"] - 1], c["marker_boxes"][0]["rect"])
            if row:
                c.update(row, where="table")
    cites.sort(key=lambda c: (c["page"], c["marker_boxes"][0]["rect"][1], c["marker_boxes"][0]["rect"][0]))
    for i, c in enumerate(cites, 1):
        c["id"] = f"c{i:04d}"
    lost = [{"page": p + 1, "reference": n, "rect": [round(v, 1) for v in r]}
            for p, items in anchors.items() for r, n in items if (p, tuple(r)) not in used]
    return {"method": method, "pages": len(doc), "references": refs, "citations": cites, "unplaced_links": lost,
            "text": [f.text for _, f in flows],
            "tables": thesis_tables(body + after)}


def thesis_tables(lines):
    """{'4.4': text} for every captioned table, one printed line per row, cells separated by |."""
    sizes = Counter()
    for l in lines:
        sizes[l.size] += len(l.chars)
    body, out = sizes.most_common(1)[0][0], {}
    for i, l in enumerate(lines):
        m = re.match(r"\s*(?:Table|Tabelle)\s+([A-Z\d]+(?:\.\d+)*)\s*[:.]", l.text)
        if not m or l.size > body - 0.6:
            continue
        rows = []
        for k in lines[i:]:
            if k.page != l.page or k.size > body - 0.6:
                break
            rows.append(k)
        rows.sort(key=lambda k: (round(k.bbox[1] / 3), k.bbox[0]))
        text, last = "", None
        for k in rows:
            text += (" | " if last is not None and abs(k.bbox[1] - last) < 3 else "\n") + k.text.strip()
            last = k.bbox[1]
        out.setdefault(m.group(1), text.strip())
    return out


def table_row(lines, marker):
    """Text of the one table row holding a marker, or None if it is not in a table.

    A row starts where the first and the last column both have text on the same line.
    """
    mid = (marker[1] + marker[3]) / 2
    own = [l for l in lines if l.bbox[1] <= mid <= l.bbox[3] and l.bbox[0] - 1 <= marker[0] <= l.bbox[2]]
    if not own:
        return None
    lines = [l for l in lines if abs(l.size - own[0].size) <= 0.3]
    columns = []  # [x, how many lines start there]
    for l in sorted(lines, key=lambda l: l.bbox[0]):
        if columns and l.bbox[0] - columns[-1][0] < 4:
            columns[-1][1] += 1
        else:
            columns.append([l.bbox[0], 1])
    most = max(n for _, n in columns)
    columns = [x for x, n in columns if n >= max(3, most * 0.3)]
    if len(columns) < 2:
        return None

    def column(l):
        return max(0, bisect_right(columns, l.bbox[0] + 4) - 1)
    first = [l.bbox[1] for l in lines if column(l) == 0]
    last = [l.bbox[1] for l in lines if column(l) == len(columns) - 1]
    starts = sorted(y for y in first if any(abs(y - z) < 3 for z in last))
    i = bisect_right(starts, mid) - 1
    if i < 0 or len(starts) < 3:
        return None
    top, bottom = starts[i] - 3, starts[i + 1] - 3 if i + 1 < len(starts) else float("inf")

    def cells(y0, y1):
        picked = sorted((l for l in lines if y0 <= l.bbox[1] < y1), key=lambda l: (column(l), l.bbox[1], l.bbox[0]))
        groups = {}
        for l in picked:
            groups.setdefault(column(l), []).append(l)
        return " | ".join(join_text(g, Counter()) for g in groups.values()), picked
    text, picked = cells(top, bottom)
    return {"sentence": text, "before": cells(starts[0] - 3, starts[1] - 3)[0], "after": "",
            "sentence_boxes": [{"page": l.page + 1, "rect": [round(v, 1) for v in l.bbox]} for l in picked]}


def link_hits(flow, anchors, used):
    """Match link rectangles to characters: [(start, end, reference number)]."""
    out = []
    for i, w in enumerate(flow.where):
        if not w or w[0] not in anchors:
            continue
        page, (x0, y0, x1, y1) = w
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        for rect, n in anchors[page]:
            if rect.x0 <= cx <= rect.x1 and rect.y0 <= cy <= rect.y1:
                used.add((page, tuple(rect)))
                if out and out[-1][2] == n and i - out[-1][1] <= 2:
                    out[-1] = (out[-1][0], i + 1, n)
                else:
                    out.append((i, i + 1, n))
                break
    return out


