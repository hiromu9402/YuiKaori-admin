"""セットリストのテキスト形式（管理画面の一括入力）。

    Love∞Vision
    [メドレー] LOVE涙色 / ラムのラブソング / Baby, Baby, Baby♡
    == アンコール
    winter tale [short]
    夜とワンダーランド [備考: Acoustic ver.]
    == Wアンコール
    治癒治癒ちゅっ♡

- 1行に1曲。空行は無視する
- 「[メドレー]」で始まる行は、「 / 」（前後に空白のあるスラッシュ）で区切った曲をメドレーとして扱う
- 「== 本編」「== アンコール」「== Wアンコール」で区分を切り替える（最初は本編）
- 曲名のあとに「[short]」を付けるとショート版、「[備考: …]」を付けると備考になる（メドレーの中の曲にも付けられる）
"""
import re
from dataclasses import dataclass, field

from . import models as m
from .normalize import clean

MEDLEY_PREFIX = "[メドレー]"
MEDLEY_SEP = " / "
SECTION_HEADERS = {
    "本編": m.SetlistItem.MAIN,
    "アンコール": m.SetlistItem.ENCORE,
    "Wアンコール": m.SetlistItem.WENCORE,
}
SECTION_LABELS = {v: k for k, v in SECTION_HEADERS.items()}
SHORT_MARK = "[short]"
# 曲名の末尾の [short]・[ショート]・[備考: …]（コロンは全角も可）
_MARK = re.compile(r"\s*\[(?:(short|ショート)|備考\s*[:：]\s*([^\]]*))\]\s*$", re.IGNORECASE)


class SetlistSyntaxError(ValueError):
    pass


@dataclass
class Entry:
    section: str
    pos: int
    titles: list = field(default_factory=list)
    medley: bool = False
    marks: list = field(default_factory=list)  # titles と同じ順に (ショート版か, 備考)

    def __post_init__(self):
        if not self.marks:
            self.marks = [(False, "")] * len(self.titles)


def split_marks(text):
    """「曲名 [short] [備考: …]」を (曲名, ショート版か, 備考) にする。"""
    title, short, note = clean(text), False, ""
    while (mark := _MARK.search(title)):
        if mark.group(1):
            short = True
        else:
            note = clean(mark.group(2))
        title = clean(title[:mark.start()])
    return title, short, note


def with_marks(title, short=False, note=""):
    """split_marks の逆。"""
    return title + (f" {SHORT_MARK}" if short else "") + (f" [備考: {note}]" if note else "")


def _entry(lineno, section, pos, texts, medley):
    parts = [split_marks(t) for t in texts]
    for title, _, _ in parts:
        if not title:
            raise SetlistSyntaxError(f"{lineno}行目: 曲名がありません")
    return Entry(section, pos, [p[0] for p in parts], medley=medley, marks=[(p[1], p[2]) for p in parts])


def parse(text):
    """テキストを Entry のリストにする。書き方が間違っていれば SetlistSyntaxError。"""
    entries, section, pos = [], m.SetlistItem.MAIN, {}
    seen_sections = set()
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = clean(raw)
        if not line:
            continue
        if line.startswith("=="):
            name = clean(line[2:])
            if name not in SECTION_HEADERS:
                raise SetlistSyntaxError(
                    f"{lineno}行目: 区分「{name}」はわかりません（本編・アンコール・Wアンコール のどれかを書いてください）")
            section = SECTION_HEADERS[name]
            if section in seen_sections:
                raise SetlistSyntaxError(f"{lineno}行目: 区分「{name}」が2回出てきます")
            seen_sections.add(section)
            continue
        pos[section] = pos.get(section, 0) + 1
        if line.startswith(MEDLEY_PREFIX):
            titles = _split_medley(line[len(MEDLEY_PREFIX):])
            if not titles:
                raise SetlistSyntaxError(f"{lineno}行目: メドレーの曲がありません")
            entries.append(_entry(lineno, section, pos[section], titles, medley=True))
        else:
            entries.append(_entry(lineno, section, pos[section], [line], medley=False))
    if not any(e.section == m.SetlistItem.MAIN for e in entries):
        raise SetlistSyntaxError("本編の曲がありません")
    return entries


def _split_medley(text):
    # 曲名に含まれる「//」（Empty//Princess. など）で切らないよう、前後に空白のある「 / 」だけで区切る
    return [clean(t) for t in f" {clean(text)} ".split(MEDLEY_SEP) if clean(t)]


def to_text(live):
    """公演の今のセットリストをテキスト形式にする（一括入力の初期値）。"""
    lines, current = [], m.SetlistItem.MAIN
    items = sorted(live.setlist_items.select_related("song"),
                   key=lambda i: ([s for s, _ in m.SetlistItem.SECTIONS].index(i.section), i.pos, i.sub_pos))
    groups = []
    for it in items:
        if groups and groups[-1][0] == (it.section, it.pos):
            groups[-1][1].append(it)
        else:
            groups.append(((it.section, it.pos), [it]))
    for (section, _), its in groups:
        if section != current:
            lines.append(f"== {SECTION_LABELS[section]}")
            current = section
        if its[0].sub_pos:
            lines.append(f"{MEDLEY_PREFIX} " + MEDLEY_SEP.join(with_marks(i.song.title, i.short, i.note) for i in its))
        else:
            lines.append(with_marks(its[0].song.title, its[0].short, its[0].note))
    return "\n".join(lines)
