import math
import bisect
from array import array
from dataclasses import dataclass
from operator import attrgetter
from typing import TYPE_CHECKING

from PyQt6.QtWidgets import QWidget
from PyQt6.QtGui import QPainter, QColor, QPen, QFont, QBrush, QFontMetrics, QGuiApplication, QPainterPath, QPixmap, QTransform
from PyQt6.QtCore import Qt, QLineF, QPointF, QRectF, pyqtSignal, QCoreApplication
from PyQt6.QtPrintSupport import QPrinter
from harmonica_models import HarmonicaMapper
from midi_timing import RepeatRange

if TYPE_CHECKING:
    from midi_engine import NoteEvent


_BEND_STEPS_PER_SEMITONE = 0.58
_LABEL_ALIGN = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft


@dataclass(slots=True)
class _CompactHole:
    """Reusable glyphs for the small breath sign and the full-size fingering."""
    breath: QPainterPath
    number: QPainterPath
    width: float
    height: float

    @classmethod
    def create(cls, label: str, font: QFont, small_font: QFont):
        # The mapper keeps the canonical notation for printing and playback.
        # Move just the slide marker. Low-register dots and bend marks stay
        # with the hole, even for two-digit numbers.
        text = label[2:] + "<" if label[1:2] == "<" else label[1:]
        sign = QPainterPath()
        sign.addText(0.0, 0.0, small_font, "+" if label[0] == "+" else "−")
        body = QPainterPath()
        body.addText(0.0, 0.0, font, text)
        mark, digits = sign.boundingRect(), body.boundingRect()
        offset = mark.width() + 1.0
        sign.translate(-mark.left(), -mark.center().y())
        body.translate(offset - digits.left(), -digits.center().y())
        return cls(sign, body, offset + digits.width(), max(1.0, digits.height()))

    def fit(self, rect: QRectF) -> QPainterPath:
        # Anchor both parts in the exposed area after overlap resolution.
        # Narrow attacks compress horizontally without losing the last digit.
        sy = min(1.0, max(1.0, rect.height() - 4.0) / self.height)
        sx = min(sy, max(0.5, rect.width() - 1.0) / self.width)
        sign_y = min(rect.height() / 2, 2.0 + 0.33 * self.height * sy)
        path = self.breath.translated(0.0, sign_y / sy)
        path.addPath(self.number.translated(0.0, rect.height() / (2 * sy)))
        transform = QTransform.fromTranslate(rect.x(), rect.y())
        transform.scale(sx, sy)
        return transform.map(path)


@dataclass(slots=True)
class _PlaybackStrip:
    image: QPixmap
    view: tuple
    start_ms: float
    playhead_ms: float
    next_change_ms: float
    label_span: int


def _print_end(note: "NoteEvent") -> float:
    # Playback pads very short notes to 35 ms. That padding must never
    # create a continuation or an extra page past the actual MIDI release.
    return min(note.release_ms, note.start_ms + note.duration_ms)


@dataclass(slots=True)
class _Tab:
    event: "NoteEvent"
    box: QRectF
    label_box: QRectF
    label: str
    action: str
    accidental: str
    playable: bool
    highlighted: bool
    active: bool
    path: QPainterPath | None

    def avoid(self, front: "_Tab"):
        """Only the part of the foreground tab over the text can hide it."""
        area = self.label_box
        # Extra space for a short tab's label is not part of the tab itself.
        # Adjacent notes can share an edge up to floating-point rounding.
        left = area.left() + 3
        right = min(area.right() - 3, self.box.right())
        if right <= left or front.box.right() <= left or front.box.left() >= right - 1e-6:
            return
        bounds = front.box
        if front.path is not None:
            bounds = front.path.boundingRect()
            if not bounds.intersects(area):
                return
            # A bend at the far end must not displace a label at the attack.
            strip = QPainterPath()
            strip.addRect(QRectF(left, bounds.top(), right - left, bounds.height()))
            bounds = front.path.intersected(strip).boundingRect()
        if bounds.top() <= area.top() < bounds.bottom() < area.bottom():
            area.setTop(bounds.bottom())
        elif area.top() < bounds.top() < area.bottom() <= bounds.bottom():
            area.setBottom(bounds.top())


def _layout_tabs(items: list[_Tab], printing: bool) -> list[_Tab]:
    # Active or selected tabs stay in front. Within each layer, upper notes
    # cover lower neighbours regardless of the order of tracks in the MIDI.
    def layer(tab):
        return tab.active, printing or tab.highlighted, -tab.box.top()

    # Input is time-ordered. Retain only tabs whose fill or label can still overlap.
    nearby = []
    for tab in items:
        x = tab.box.left()
        nearby = [other for other in nearby if other.box.right() > x or other.label_box.right() > x]
        for other in nearby:
            if other.box.top() == tab.box.top() and other.box.left() < x:
                if other.label_box.right() > x:
                    # Leave the duration box untouched. Only the text has to
                    # end before the next attack, even for overlapping notes.
                    other.label_box.setRight(max(other.label_box.left() + 1, x - 1))
            elif layer(other) > layer(tab):
                tab.avoid(other)
            else:
                other.avoid(tab)
        nearby.append(tab)
    return sorted(items, key=layer)


class KaraokeBarWidget(QWidget):
    """Панель відображення слів караоке над нижнім скролбаром."""

    def __init__(self, project):
        super().__init__()
        self.project = project
        self.current_ms = 0.0
        self.setFixedHeight(32)

    def _find_active_idx(self, ms: float) -> int:
        return bisect.bisect_right(self.project.lyrics, ms, key=attrgetter("ms")) - 1

    def set_time_ms(self, ms: float):
        old_idx = self._find_active_idx(self.current_ms)
        self.current_ms = ms
        new_idx = self._find_active_idx(ms)
        if new_idx != old_idx:
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        h = self.height()

        painter.fillRect(0, 0, w, h, QColor("#16191F"))
        painter.setPen(QPen(QColor("#2E3440"), 1))
        painter.drawLine(0, 0, w, 0)

        lyrics = self.project.lyrics
        if not lyrics:
            return

        active_idx = self._find_active_idx(self.current_ms)
        start_i = max(0, active_idx - 8 if active_idx >= 0 else 0)
        end_i = min(len(lyrics), start_i + 26)

        font_normal = QFont()
        font_normal.setStyleHint(QFont.StyleHint.SansSerif)
        font_normal.setPixelSize(15)
        font_bold = QFont()
        font_bold.setStyleHint(QFont.StyleHint.SansSerif)
        font_bold.setPixelSize(16)
        font_bold.setBold(True)

        x = 14
        painter.setFont(font_normal)
        painter.setPen(QPen(QColor("#61AFEF")))
        painter.drawText(x, int(h * 0.68), "🎤 ")
        x += 26

        for i in range(start_i, end_i):
            ev = lyrics[i]
            if ev.is_new_line and i > start_i:
                painter.setFont(font_normal)
                painter.setPen(QPen(QColor("#4B5363")))
                painter.drawText(x, int(h * 0.68), "  •  ")
                x += QFontMetrics(font_normal).horizontalAdvance("  •  ")

            if i == active_idx:
                painter.setFont(font_bold)
                painter.setPen(QPen(QColor("#2ECC71")))
            elif i < active_idx:
                painter.setFont(font_normal)
                painter.setPen(QPen(QColor("#7F8C8D")))
            else:
                painter.setFont(font_normal)
                painter.setPen(QPen(QColor("#E6E6E6")))

            fm = QFontMetrics(painter.font())
            tw = fm.horizontalAdvance(ev.text)
            if x + tw > w - 12:
                break
            painter.drawText(x, int(h * 0.68), ev.text)
            x += tw


class TimelineMinimapBar(QWidget):
    """Навігаційна панель над скролбаром із мітками тактів, позицією маркера та виділеним лупом."""
    seek_requested = pyqtSignal(float)

    def __init__(self, project, canvas):
        super().__init__()
        self.project = project
        self.canvas = canvas
        self.setFixedHeight(22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.project.total_duration_ms > 0:
            ratio = max(0.0, min(1.0, event.position().x() / max(1, self.width())))
            self.seek_requested.emit(ratio * self.project.total_duration_ms)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton and self.project.total_duration_ms > 0:
            ratio = max(0.0, min(1.0, event.position().x() / max(1, self.width())))
            self.seek_requested.emit(ratio * self.project.total_duration_ms)

    def paintEvent(self, event):
        painter = QPainter(self)
        w = self.width()
        h = self.height()
        painter.fillRect(0, 0, w, h, QColor("#121418"))
        painter.setPen(QPen(QColor("#2F3542"), 1))
        painter.drawRect(0, 0, w - 1, h - 1)

        total_ms = max(1.0, self.project.total_duration_ms)

        if self.canvas.loop_start_ms is not None and self.canvas.loop_end_ms is not None:
            lx1 = (self.canvas.loop_start_ms / total_ms) * w
            lx2 = (self.canvas.loop_end_ms / total_ms) * w
            painter.fillRect(QRectF(lx1, 1, max(3.0, lx2 - lx1), h - 2), QColor(46, 204, 113, 85))

        font = QFont()
        font.setStyleHint(QFont.StyleHint.SansSerif)
        font.setPixelSize(10)
        font.setBold(True)
        painter.setFont(font)
        for m in self.project.measures:
            if m.ms > total_ms:
                break
            mx = (m.ms / total_ms) * w
            if m.bar_number == 1 or m.bar_number % 4 == 0:
                painter.setPen(QPen(QColor("#57606F"), 1.2))
                painter.drawLine(int(round(mx)), 2, int(round(mx)), h - 2)
                painter.setPen(QPen(QColor("#A4B0BE")))
                painter.drawText(int(round(mx + 3)), h - 6, str(m.bar_number))
            else:
                painter.setPen(QPen(QColor("#2F3542"), 0.8))
                painter.drawLine(int(round(mx)), h - 6, int(round(mx)), h - 2)

        vis_start_ms = self.canvas.view_start_ms
        vis_dur_ms = self.canvas.get_visible_duration_ms()
        vx = (vis_start_ms / total_ms) * w
        vw = max(12.0, (vis_dur_ms / total_ms) * w)
        painter.fillRect(QRectF(vx, 1, vw, h - 2), QColor(52, 152, 219, 65))
        painter.setPen(QPen(QColor("#3498DB"), 1.2))
        painter.drawRect(QRectF(vx, 1, vw, h - 2))

        px = (self.canvas.playhead_ms / total_ms) * w
        painter.setPen(QPen(QColor("#FF4757"), 2.2))
        painter.drawLine(int(round(px)), 0, int(round(px)), h)


class ModernTabCanvas(QWidget):
    """Класичний 5-лінійний діатонічний нотний стан із підтримкою Pitch Bend, прозорості та підсвічування активних нот."""
    seek_requested = pyqtSignal(float)
    viewport_changed = pyqtSignal()
    horizontal_browse_requested = pyqtSignal()
    loop_changed = pyqtSignal()

    BARS_PER_PAGE = 4
    MIN_DIATONIC = 14  # C2
    # Chromatic Solo in B reaches MIDI 109 (Db8). Leave one row for the accidental.
    MAX_DIATONIC = 58  # E8

    TREBLE_LINES = {30, 32, 34, 36, 38}
    BASS_LINES = {18, 20, 22, 24, 26}
    MIDDLE_C_LINE = 28
    PLAYHEAD_MODES = ("vertical", "bar", "both", "highlight", "progress_tabs")
    PROGRESS_POSITIONS = ("below", "above")

    def __init__(self, project):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.project = project
        self.harp_type = "Richter Diatonic (10 holes)"
        self.harp_key = "C"
        self.color_mode = "track"
        self.tab_display_mode = "holes"
        self.compact_holes = False
        self.accidental_mode = "auto"
        self.highlighted_track: int | None = None
        self.playhead_ms = 0.0
        self.playhead_mode = "vertical"
        self.progress_position = "below"
        self.progress_width = 3

        self.bar_label_prefix = "Такт"
        self.empty_hint_text = "Натисніть «📂 Файл» (Ctrl+O) або перетягніть MIDI / KAR файл у вікно"

        self.view_start_ms = 0.0
        self.scroll_y = 0

        self.loop_start_ms: float | None = None
        self.loop_end_ms: float | None = None
        self.snap_to_beats = True
        self._drag_snap = True
        self._selecting_loop = False
        self._select_anchor_ms = 0.0
        self._resize_loop_edge = None
        self._resize_loop_original = None
        self._resize_loop_press_x = 0.0
        self._resize_loop_edge_x = 0.0
        self._loop_label_key = None
        self._loop_label = ("", 0)
        self._loop_badge_key = None
        self._loop_badge_image = None

        self.px_per_ms = 0.09
        self.row_height = 22
        self.tab_height_scale = 1.12
        self.tab_font_family = "JetBrains Mono"
        self.tab_font_size = 12
        self.left_margin = 80

        self.theme = {
            "bg": QColor("#181A1F"),
            "staff_line": QColor("#5A6275"),
            "ledger_line": QColor("#252932"),
            "bar_line": QColor("#4B5363"),
            "bar_text": QColor("#9AA4B8"),
            "blow": QColor("#2ECC71"),
            "draw": QColor("#3498DB"),
            "draw_bend": QColor("#9B59B6"),
            "blow_bend": QColor("#E67E22"),
            "blow_slide": QColor("#1ABC9C"),
            "draw_slide": QColor("#CF3F67"),
            "out_of_range": QColor("#545B66"),
            "text": QColor("#FFFFFF"),
            "playhead": QColor("#FF4757"),
            "played_tabs": QColor("#64748B")
        }
        self._tab_cache: dict[tuple[int, str, str, str, bool], dict] = {}
        self._staff_cache: dict[tuple[int, bool], tuple[int, str]] = {}
        self._font_cache: dict[tuple[str, int, bool, int], QFont] = {}
        self._label_widths: dict[tuple[str, int, bool], dict[str, int]] = {}
        self._hole_glyphs: dict[tuple[str, int], dict[str, _CompactHole]] = {}
        self._notes_ref = None
        self._latest_ends = array("d")
        self._playing = False
        self._strip: _PlaybackStrip | None = None

    @property
    def shows_progress_line(self) -> bool:
        return self.playhead_mode in ("bar", "both", "progress_tabs")

    @property
    def highlights_played_tabs(self) -> bool:
        return self.playhead_mode in ("highlight", "progress_tabs")

    def set_playback_active(self, active: bool):
        self._playing = active
        if not active:
            self._strip = None

    def invalidate_cache(self):
        self._tab_cache.clear()
        self._staff_cache.clear()
        self._font_cache.clear()
        self._label_widths.clear()
        self._hole_glyphs.clear()
        self._loop_label_key = None
        self._loop_badge_key = None
        self._loop_badge_image = None
        self._strip = None
        self._notes_ref = None
        self.update()

    def _get_note_search_range(self, start_ms: float) -> int:
        notes = self.project.notes
        if notes is not self._notes_ref or len(notes) != len(self._latest_ends):
            # End times are not sorted in a chord. Their running maximum is.
            # Once a long note ends, later frames can skip the whole old prefix.
            latest = 0.0
            ends = array("d")
            for note in notes:
                latest = max(latest, note.start_ms + note.duration_ms)
                ends.append(latest)
            self._latest_ends = ends
            self._notes_ref = notes
        return bisect.bisect_right(self._latest_ends, start_ms + 1e-6)

    def _visible_measures(self, start_ms: float, end_ms: float):
        bars = self.project.measures
        first = bisect.bisect_right(bars, start_ms, key=attrgetter("end_ms"))
        # Include the closing line at end_ms, even on an exact page boundary.
        last = bisect.bisect_right(bars, end_ms, lo=first, key=attrgetter("ms"))
        return bars[first:last]

    def set_highlighted_track(self, track_idx: int | None):
        self.highlighted_track = track_idx
        self.update()

    def get_visible_duration_ms(self) -> float:
        usable_w = max(100.0, float(self.width() - self.left_margin))
        return usable_w / max(0.001, self.px_per_ms)

    def get_total_content_height(self) -> int:
        total_steps = self.MAX_DIATONIC - self.MIN_DIATONIC + 1
        return max(580, total_steps * self.row_height + 90)

    def set_view_start_ms(self, ms: float):
        max_start = max(0.0, self.project.total_duration_ms + 500.0 - self.get_visible_duration_ms() * 0.5)
        new_ms = max(0.0, min(ms, max_start))
        if abs(new_ms - self.view_start_ms) > 0.01:
            self.view_start_ms = new_ms
            self.viewport_changed.emit()
            self.update()

    def set_scroll_y(self, y: int):
        max_y = max(0, self.get_total_content_height() - self.height())
        new_y = max(0, min(int(y), max_y))
        if new_y != self.scroll_y:
            self.scroll_y = new_y
            self.update()

    @property
    def selecting_loop(self) -> bool:
        return self._selecting_loop

    def selected_repeat(self) -> RepeatRange | None:
        start, end = self.loop_start_ms, self.loop_end_ms
        if self._selecting_loop or start is None or end is None or not 0 <= start < end:
            return None
        return RepeatRange(start, end)

    def clear_loop(self):
        self._selecting_loop = False
        self._resize_loop_edge = None
        self._resize_loop_original = None
        self.loop_start_ms = None
        self.loop_end_ms = None
        self.loop_changed.emit()
        self.update()

    def _display_start_ms(self) -> float:
        # Move the raster by whole device pixels. Use the same origin for the
        # ruler and its hit tests, without quantizing the playback clock.
        if self._playing:
            scale = self.px_per_ms * self.devicePixelRatioF()
            return round(self.view_start_ms * scale) / scale
        return self.view_start_ms

    def _x_to_ms(self, x: float) -> float:
        max_ms = max(0.0, self.project.total_duration_ms)
        raw = self._display_start_ms() + (x - self.left_margin) / self.px_per_ms
        return max(0.0, min(raw, max_ms))

    def _ruler_time(self, x: float, snap: bool) -> float:
        ms = self._x_to_ms(x)
        bar = self.project.measure_at_ms(ms)
        duration = self.project.total_duration_ms
        if not bar or ms in (0, duration):
            return ms
        if snap:
            # Include the next downbeat and the end of a partial last bar.
            return min((t for t in (*bar.beat_ms, bar.end_ms, duration) if t <= duration),
                       key=lambda t: abs(t - ms))
        # The ruler rounds each bar line to a pixel. In free mode only that
        # exact pixel stands for the bar time, with no magnetic zone around it.
        edge = min((bar.ms, bar.end_ms), key=lambda t: abs(t - ms))
        line_x = self.left_margin + (edge - self._display_start_ms()) * self.px_per_ms
        if edge <= duration and round(x) == round(line_x):
            return edge
        return ms

    def _loop_caption(self) -> str:
        start, end = self.loop_start_ms, self.loop_end_ms
        if start is None or end is None or start >= end:
            return ""
        first = self.project.measure_at_ms(start)
        last = self.project.measure_at_ms(end)
        if first and last and start in first.beat_ms and end in last.beat_ms:
            a = f"{first.bar_number}.{first.beat_ms.index(start) + 1}"
            b = f"{last.bar_number}.{last.beat_ms.index(end) + 1}"
            suffix = f" · 1 {self.bar_label_prefix.lower()}" if start == first.ms and end == first.end_ms else ""
            return f"{a} → {b}{suffix}"

        def timestamp(ms):
            minutes, rest = divmod(round(ms), 60000)
            return f"{minutes}:{rest // 1000:02}.{rest % 1000:03}"

        return f"{timestamp(start)} → {timestamp(end)}"

    def _cached_loop_label(self):
        key = (self.loop_start_ms, self.loop_end_ms, self.bar_label_prefix)
        if key != self._loop_label_key:
            caption = self._loop_caption()
            font = self._make_px_font("Sans", 12, bold=True)
            self._loop_label = (caption, QFontMetrics(font).horizontalAdvance(caption))
            self._loop_label_key = key
        return self._loop_label

    def _cached_loop_badge(self, width, height):
        # Only the badge position changes while following playback.
        caption, text_width = self._cached_loop_label()
        ratio = self.devicePixelRatioF()
        key = (caption, width, height, ratio)
        if key != self._loop_badge_key:
            image = QPixmap(math.ceil(width * ratio), math.ceil(height * ratio))
            if image.isNull():
                return image
            image.setDevicePixelRatio(ratio)
            image.fill(Qt.GlobalColor.transparent)
            badge = QRectF(0, 0, width, height)
            layer = QPainter(image)
            try:
                layer.setRenderHint(QPainter.RenderHint.Antialiasing)
                layer.setFont(self._make_px_font("Sans", 12, bold=True))
                layer.setPen(Qt.PenStyle.NoPen)
                layer.setBrush(QColor("#145C49"))
                layer.drawRoundedRect(badge, 4, 4)
                layer.setPen(QColor("#FFFFFF"))
                caption_rect = badge.adjusted(4, 0, -19, 0)
                if text_width > caption_rect.width():
                    caption = layer.fontMetrics().elidedText(
                        caption, Qt.TextElideMode.ElideRight, int(caption_rect.width()))
                layer.drawText(caption_rect, Qt.AlignmentFlag.AlignCenter, caption)
                x, y = width - 9.5, height / 2
                layer.setPen(QPen(QColor("#FFFFFF"), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                layer.drawLine(QLineF(x - 2.5, y - 2.5, x + 2.5, y + 2.5))
                layer.drawLine(QLineF(x - 2.5, y + 2.5, x + 2.5, y - 2.5))
            finally:
                layer.end()
            self._loop_badge_key = key
            self._loop_badge_image = image
        return self._loop_badge_image

    def _loop_ruler_controls(self):
        start, end = self.loop_start_ms, self.loop_end_ms
        w = float(self.width())
        if start is None or end is None or start >= end or w < self.left_margin + 38:
            return (), None, None
        header_h = max(26, int(self.row_height * 1.25))
        origin = self._display_start_ms()
        edges = tuple(self.left_margin + (ms - origin) * self.px_per_ms for ms in (start, end))
        x1, x2 = max(self.left_margin, edges[0]), min(w, edges[1])
        if x2 <= x1:
            return (), None, None
        handles = tuple(
            (edge, x, QRectF(max(self.left_margin, min(x - 5, w - 10)), header_h - 12, 10, 11))
            for edge, x in enumerate(edges) if self.left_margin <= x <= w
        )
        _, text_width = self._cached_loop_label()
        width = min(text_width + 36, w - self.left_margin - 4)
        center = (x1 + x2) / 2
        if x2 - x1 < width + 30:
            center = x2 + 16 + width / 2 if x2 + width + 18 < w else x1 - 12 - width / 2
        left = max(self.left_margin + 2, min(center - width / 2, w - width - 2))
        badge = QRectF(left, 1, width, header_h - 13)
        return handles, badge, QRectF(badge.right() - 19, badge.top(), 19, badge.height())

    def _resize_loop_at(self, x: float):
        original = self._resize_loop_original
        edge = self._resize_loop_edge
        if original is None or edge is None:
            return
        offset = x - self._resize_loop_press_x
        start, end = original
        if abs(offset) >= 1.0:
            ms = self._ruler_time(self._resize_loop_edge_x + offset, self._drag_snap)
            if edge == 0:
                start = ms
            else:
                end = ms
        if start < end and (self._drag_snap or end - start >= 50.0 or (start, end) == original):
            self.loop_start_ms, self.loop_end_ms = start, end

    def _set_drag_end(self, x: float):
        current = self._ruler_time(x, self._drag_snap)
        self.loop_start_ms = min(self._select_anchor_ms, current)
        self.loop_end_ms = max(self._select_anchor_ms, current)

    def wheelEvent(self, event):
        delta_y = event.angleDelta().y()
        delta_x = event.angleDelta().x()
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier or abs(delta_x) > abs(delta_y):
            step_px = -(delta_x if delta_x != 0 else delta_y) * 0.6
            previous = self.view_start_ms
            self.set_view_start_ms(previous + step_px / self.px_per_ms)
            if self.view_start_ms != previous:
                self.horizontal_browse_requested.emit()
        else:
            self.set_scroll_y(self.scroll_y - int(delta_y * 0.4))
        self.viewport_changed.emit()
        event.accept()

    def mouseDoubleClickEvent(self, event):
        header_h = max(26, int(self.row_height * 1.25))
        if event.position().y() <= header_h:
            self.clear_loop()
            event.accept()

    def mousePressEvent(self, event):
        header_h = max(26, int(self.row_height * 1.25))
        x = event.position().x()
        y = event.position().y()
        if y <= header_h and x >= self.left_margin and self.project.total_duration_ms > 0:
            snap = self.snap_to_beats != bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            clicked_ms = self._ruler_time(x, snap)
            if event.button() == Qt.MouseButton.LeftButton:
                handles, _, clear = self._loop_ruler_controls()
                if clear is not None and clear.contains(event.position()):
                    self.clear_loop()
                    event.accept()
                    return
                hit = [item for item in handles if item[2].contains(event.position())]
                if hit:
                    edge, edge_x, _ = min(hit, key=lambda item: abs(item[1] - x))
                    self._resize_loop_edge = edge
                    self._resize_loop_press_x = x
                    self._resize_loop_edge_x = edge_x
                    self._resize_loop_original = (self.loop_start_ms, self.loop_end_ms)
                    self._selecting_loop = True
                    self._drag_snap = snap
                    event.accept()
                    return
                self._selecting_loop = True
                self._drag_snap = snap
                self._select_anchor_ms = clicked_ms
                self.loop_start_ms = clicked_ms
                self.loop_end_ms = clicked_ms
                self.loop_changed.emit()
                self.update()
                return
            elif event.button() == Qt.MouseButton.RightButton:
                if self.loop_start_ms is not None and self.loop_end_ms is not None:
                    previous_start = self.loop_start_ms
                    if clicked_ms < self.loop_start_ms:
                        self.loop_start_ms = clicked_ms
                    elif clicked_ms > self.loop_end_ms:
                        self.loop_end_ms = clicked_ms
                    else:
                        if abs(clicked_ms - self.loop_start_ms) < abs(clicked_ms - self.loop_end_ms):
                            self.loop_start_ms = clicked_ms
                        else:
                            self.loop_end_ms = clicked_ms
                    if self.loop_end_ms <= self.loop_start_ms or (
                            not snap and self.loop_end_ms - self.loop_start_ms < 50.0):
                        self.clear_loop()
                    else:
                        self.loop_changed.emit()
                        if previous_start != self.loop_start_ms and self.playhead_ms == previous_start:
                            self.seek_requested.emit(self.loop_start_ms)
                        self.update()
                return

        if event.button() == Qt.MouseButton.LeftButton:
            self.seek_requested.emit(self._x_to_ms(x))
            self.update()

    def mouseMoveEvent(self, event):
        if self._selecting_loop and (event.buttons() & Qt.MouseButton.LeftButton):
            if self._resize_loop_edge is not None:
                self._resize_loop_at(event.position().x())
            else:
                self._set_drag_end(event.position().x())
                self.loop_changed.emit()
            self.update()
            event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._selecting_loop:
            if self._resize_loop_edge is not None:
                self._resize_loop_at(event.position().x())
                original = self._resize_loop_original
                self._selecting_loop = False
                self._resize_loop_edge = None
                self._resize_loop_original = None
                if original != (self.loop_start_ms, self.loop_end_ms):
                    self.loop_changed.emit()
                    if self.loop_start_ms != original[0] and self.playhead_ms == original[0]:
                        self.seek_requested.emit(self.loop_start_ms)
                self.update()
                event.accept()
                return
            # Qt may coalesce the last move. Commit the actual release point
            # and seek just once, even when dragging right to left.
            self._set_drag_end(event.position().x())
            self._selecting_loop = False
            length = self.loop_end_ms - self.loop_start_ms
            if length <= 0 or (not self._drag_snap and length < 80.0):
                self.clear_loop()
                self.seek_requested.emit(self._select_anchor_ms)
            else:
                self.seek_requested.emit(self.loop_start_ms)
                self.loop_changed.emit()
                self.update()

    def _make_px_font(self, family: str, px_size: int, bold: bool = False, stretch: int = 100) -> QFont:
        px_size = max(7, int(px_size))
        key = (family, px_size, bold, stretch)
        if key in self._font_cache:
            return self._font_cache[key]
        f = QFont(family)
        if family in ("JetBrains Mono", "Monospace"):
            f.setStyleHint(QFont.StyleHint.Monospace)
        elif family == "Serif":
            f.setStyleHint(QFont.StyleHint.Serif)
        else:
            f.setStyleHint(QFont.StyleHint.SansSerif)
        # X11 can rasterize the same glyph differently on the cached pixmap
        # and the repainted left edge. Keep both on grayscale antialiasing.
        if QGuiApplication.platformName() == "xcb":
            f.setStyleStrategy(QFont.StyleStrategy.NoSubpixelAntialias)
        f.setPixelSize(px_size)
        if bold:
            f.setBold(True)
        if stretch != 100:
            f.setStretch(stretch)
        self._font_cache[key] = f
        return f

    @staticmethod
    def _dim_out_of_range_color(base: QColor, is_printing: bool = False) -> QColor:
        h, s, l, _ = base.getHslF()
        if is_printing:
            return QColor.fromHslF(max(0.0, h), s * 0.25, min(0.84, l * 0.5 + 0.42), 0.85)
        return QColor.fromHslF(max(0.0, h), s * 0.30, max(0.24, l * 0.52), 0.72)

    @staticmethod
    def _dim_unselected_track_color(base: QColor) -> QColor:
        h, s, l, _ = base.getHslF()
        return QColor.fromHslF(max(0.0, h), s * 0.28, max(0.20, l * 0.45), 0.35)

    @staticmethod
    def _build_bent_note_path(
        ev,
        start_ms: float,
        end_ms: float,
        left_pad: float,
        px_per_ms: float,
        base_y_center: float,
        box_h: float,
        row_height: float
    ) -> QPainterPath:
        semi_to_px = row_height * _BEND_STEPS_PER_SEMITONE
        left = max(start_ms, ev.start_ms)
        right = min(end_ms, ev.start_ms + ev.duration_ms)
        if right <= left:
            return QPainterPath()

        # Pitch is held between wheel events, including across a page boundary.
        pts = [(left, 0.0)]
        for bp in ev.bend_points:
            at_ms = ev.start_ms + bp.offset_ms
            if at_ms >= right:
                break
            if at_ms <= left:
                pts[0] = (left, bp.semitones)
            else:
                pts.append((at_ms, bp.semitones))
        pts.append((right, pts[-1][1]))

        top_poly = []
        bot_poly = []
        half_h = box_h * 0.5

        for idx, (abs_ms, semi) in enumerate(pts):
            px = left_pad + (abs_ms - start_ms) * px_per_ms
            cy = base_y_center - semi * semi_to_px
            if idx > 0:
                prev_semi = pts[idx - 1][1]
                prev_cy = base_y_center - prev_semi * semi_to_px
                top_poly.append((px, prev_cy - half_h))
                bot_poly.append((px, prev_cy + half_h))
            top_poly.append((px, cy - half_h))
            bot_poly.append((px, cy + half_h))

        path = QPainterPath()
        path.moveTo(top_poly[0][0], top_poly[0][1])
        for px, py in top_poly[1:]:
            path.lineTo(px, py)
        for px, py in reversed(bot_poly):
            path.lineTo(px, py)
        path.closeSubpath()
        return path

    def _draw_score(self, painter, start_ms, end_ms, width, playhead_ms):
        painter.save()
        painter.translate(0.0, -float(self.scroll_y))
        height = max(self.get_total_content_height(), self.height() + self.scroll_y)
        content_rect = QRectF(0.0, 0.0, width, float(height))
        result = self.render_viewport_slice(
            painter,
            start_ms=start_ms,
            end_ms=end_ms,
            target_rect=content_rect,
            px_per_ms=self.px_per_ms,
            row_height=self.row_height,
            font_px=int(self.tab_font_size * 1.3),
            is_printing=False,
            override_playhead_ms=playhead_ms
        )
        painter.restore()
        return result

    def _paint_score(self, painter, start_ms, end_ms, playhead_ms):
        """Reuse the scrolling score until the next visible attack or release."""
        w, h = self.width(), self.height()
        ratio = self.devicePixelRatioF()
        ahead = 160
        # Limit the extra backing store to about 46 MiB even at high DPI.
        if (not self._playing or not self.project.notes
                or (w + ahead) * h * ratio ** 2 > 12_000_000):
            self._strip = None
            self._draw_score(painter, start_ms, end_ms, w, playhead_ms)
            return

        view = (w, h, ratio, self.scroll_y, self.row_height, self.px_per_ms, self.left_margin,
                id(self.project.notes), len(self.project.notes), frozenset(self.project.visible_tracks),
                self.highlighted_track, self.tab_font_family, self.tab_font_size,
                self.tab_height_scale, self.tab_display_mode, self.compact_holes, self.color_mode,
                self.accidental_mode, self.harp_type, self.harp_key, self.highlights_played_tabs)
        strip = self._strip
        shift = round((start_ms - strip.start_ms) * self.px_per_ms * ratio) / ratio if strip else 0
        if (strip is None or strip.view != view or not 0 <= shift <= ahead
                or not strip.playhead_ms <= playhead_ms < strip.next_change_ms):
            if strip is not None and strip.view == view:
                image = strip.image
            else:
                image = QPixmap(math.ceil((w + ahead) * ratio), math.ceil(h * ratio))
                if image.isNull():
                    self._strip = None
                    self._draw_score(painter, start_ms, end_ms, w, playhead_ms)
                    return
                image.setDevicePixelRatio(ratio)
                image.fill(self.theme["bg"])
            target = QPainter(image)
            target.setRenderHint(QPainter.RenderHint.Antialiasing)
            try:
                change, span = self._draw_score(target, start_ms, end_ms + ahead / self.px_per_ms,
                                                w + ahead, playhead_ms)
            finally:
                target.end()
            strip = self._strip = _PlaybackStrip(image, view, start_ms, playhead_ms, change, span)
            shift = 0

        painter.drawPixmap(QPointF(-shift, 0), strip.image)
        if shift:
            # Clefs stay fixed. Notes entering from the left need their label
            # and bend recomputed at the cut, with space to see the next attack.
            edge = self.left_margin + strip.label_span
            painter.save()
            painter.setClipRect(0, 0, edge, h)
            right = edge + strip.label_span
            self._draw_score(painter, start_ms, start_ms + 2 * strip.label_span / self.px_per_ms,
                             right, playhead_ms)
            painter.restore()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = float(self.width())
        h = float(self.height())
        header_h = max(26, int(self.row_height * 1.25))
        cur_playhead_ms = float(self.playhead_ms)
        start_ms = self._display_start_ms()
        end_ms = start_ms + self.get_visible_duration_ms() + 100.0
        self._paint_score(painter, start_ms, end_ms, cur_playhead_ms)

        has_loop = (
            self.loop_start_ms is not None
            and self.loop_end_ms is not None
            and self.loop_end_ms > self.loop_start_ms
        )
        if has_loop:
            lx1 = self.left_margin + (self.loop_start_ms - start_ms) * self.px_per_ms
            lx2 = self.left_margin + (self.loop_end_ms - start_ms) * self.px_per_ms
            vis_x1 = max(float(self.left_margin), lx1)
            vis_x2 = min(w, lx2)
            if vis_x2 > vis_x1:
                painter.fillRect(
                    QRectF(vis_x1, header_h, vis_x2 - vis_x1, h - header_h),
                    QColor(46, 204, 113, 28)
                )
            if self.left_margin <= lx1 <= w:
                painter.setPen(QPen(QColor("#2ECC71"), 1.6, Qt.PenStyle.DashLine))
                painter.drawLine(int(round(lx1)), header_h, int(round(lx1)), int(h))
            if self.left_margin <= lx2 <= w:
                painter.setPen(QPen(QColor("#E67E22"), 1.6, Qt.PenStyle.DashLine))
                painter.drawLine(int(round(lx2)), header_h, int(round(lx2)), int(h))

        header_bg = QColor(self.theme["bg"])
        header_bg.setAlpha(248)
        painter.fillRect(0, 0, int(w), header_h, header_bg)

        if has_loop:
            lx1 = self.left_margin + (self.loop_start_ms - start_ms) * self.px_per_ms
            lx2 = self.left_margin + (self.loop_end_ms - start_ms) * self.px_per_ms
            vis_x1 = max(float(self.left_margin), lx1)
            vis_x2 = min(w, lx2)
            if vis_x2 > vis_x1:
                painter.fillRect(
                    QRectF(vis_x1, 1, vis_x2 - vis_x1, header_h - 2),
                    QColor(46, 204, 113, 95)
                )
                painter.setPen(QPen(QColor("#2ECC71"), 1.8))
                painter.drawRect(QRectF(vis_x1, 1, vis_x2 - vis_x1, header_h - 2))

        painter.setPen(QPen(self.theme["bar_line"], 1.3))
        painter.drawLine(0, header_h, int(w), header_h)

        # A file ending on a downbeat still belongs to its last audible bar.
        duration = self.project.total_duration_ms
        bar_time = math.nextafter(duration, 0.0) if cur_playhead_ms >= duration > 0 else cur_playhead_ms
        current_bar = self.project.measure_at_ms(bar_time)
        num, denom = (current_bar.numerator, current_bar.denominator) if current_bar else self.project.time_sig
        painter.setFont(self._make_px_font("Sans", max(11, int(self.row_height * 0.6)), bold=True))
        hdr_txt_color = QColor("#1E272E") if self.theme["bg"].lightnessF() > 0.55 else self.theme["text"]
        painter.setPen(QPen(hdr_txt_color))
        painter.drawText(
            QRectF(8, 0, self.left_margin - 12, header_h),
            Qt.AlignmentFlag.AlignCenter,
            f"{self.bar_label_prefix} {num}/{denom}"
        )

        for m in self._visible_measures(start_ms, end_ms):
            bx = self.left_margin + (m.ms - start_ms) * self.px_per_ms
            bx_px = int(round(bx))

            if bx >= self.left_margin - 2:
                painter.setPen(QPen(self.theme["bar_line"], 1.5))
                line_x = bx if self._playing else bx_px
                painter.drawLine(QLineF(line_x, 2, line_x, header_h - 2))

                painter.setPen(QPen(self.theme["bar_text"]))
                label = f"{m.bar_number}" + (f" ({m.numerator}/{m.denominator})" if m.is_signature_change and m.bar_number > 1 else "")
                painter.drawText(bx_px + 5, int(header_h * 0.72), label)

            beats = max(1, m.numerator)
            if (m.end_ms - m.ms) * self.px_per_ms >= 12 * len(m.beat_ms):
                sub_pen = QPen(self.theme["bar_line"], 0.9)
                for b, beat_ms in enumerate(m.beat_ms[1:], 1):
                    sub_x = self.left_margin + (beat_ms - start_ms) * self.px_per_ms
                    if sub_x < self.left_margin:
                        continue
                    tick_top = header_h - (10 if (beats % 2 == 0 and b == beats // 2) else 6)
                    painter.setPen(sub_pen)
                    line_x = sub_x if self._playing else round(sub_x)
                    painter.drawLine(QLineF(line_x, tick_top, line_x, header_h - 2))

        if not self.project.notes:
            hint_rect = QRectF(self.left_margin, header_h, w - self.left_margin, h - header_h)
            painter.setPen(QPen(QColor(255, 255, 255, 85)))
            painter.setFont(self._make_px_font("Sans", 18, bold=False))
            painter.drawText(hint_rect, Qt.AlignmentFlag.AlignCenter, self.empty_hint_text)

        px = self.left_margin + (cur_playhead_ms - self.view_start_ms) * self.px_per_ms
        if self.playhead_mode in ("vertical", "both") and self.left_margin - 2 <= px <= w + 2:
            px_int = int(round(px))
            painter.setPen(QPen(self.theme["playhead"], 2.4))
            painter.drawLine(px_int, 0, px_int, int(h))

        if self.shows_progress_line and duration > 0 and px >= self.left_margin:
            # Cover the visible part of every elapsed bar, even when the
            # user scrolls back and the playhead itself is off the right edge.
            thickness = self.progress_width
            radius = thickness * 0.5 + 1.5
            y = radius if self.progress_position == "above" else float(header_h)
            color = self.theme["playhead"]
            painter.setPen(QPen(color, thickness, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            painter.drawLine(QLineF(self.left_margin, y, min(w, px), y))
            if px <= w:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(color)
                painter.drawEllipse(QPointF(px, y), radius, radius)

        if has_loop:
            handles, badge, clear = self._loop_ruler_controls()
            if badge is not None:
                image = self._cached_loop_badge(badge.width(), badge.height())
                if not image.isNull():
                    # Align a static glyph image to whole device pixels.
                    ratio = image.devicePixelRatioF()
                    point = QPointF(round(badge.x() * ratio) / ratio, round(badge.y() * ratio) / ratio)
                    painter.drawPixmap(point, image)
            if not self._selecting_loop or self._resize_loop_edge is not None:
                for edge, _, grip in handles:
                    color = QColor("#2ECC71" if edge == 0 else "#E67E22")
                    painter.setPen(QPen(QColor("#182829"), 1))
                    painter.setBrush(color)
                    painter.drawRoundedRect(grip, 3, 3)
                    center = grip.center()
                    for delta in (-1.4, 1.4):
                        painter.drawLine(QLineF(center.x() + delta, center.y() - 2.5,
                                                center.x() + delta, center.y() + 2.5))

    def _prefer_flats_for(self, ev):
        if ev.channel == 9:
            # Drum numbers have no key. Keep their staff positions stable on transpose.
            return self.accidental_mode == "flats"
        return HarmonicaMapper.should_prefer_flats(
            self.harp_key, self.project.song_key, self.accidental_mode, ev.prefer_flat
        )

    def render_viewport_slice(
        self,
        painter: QPainter,
        start_ms: float,
        end_ms: float,
        target_rect: QRectF,
        px_per_ms: float,
        row_height: float,
        font_px: int,
        is_printing: bool = False,
        diatonic_bounds: tuple[int, int] | None = None,
        override_playhead_ms: float | None = None
    ):
        bg_color = QColor("#FFFFFF") if is_printing else self.theme["bg"]
        staff_color = QColor("#2C3E50") if is_printing else self.theme["staff_line"]
        ledger_color = QColor("#EAECEF") if is_printing else self.theme["ledger_line"]
        bar_color = QColor("#8395A7") if is_printing else self.theme["bar_line"]
        bar_text_color = QColor("#2C3E50") if is_printing else self.theme["bar_text"]

        painter.save()
        painter.setClipRect(target_rect, Qt.ClipOperation.IntersectClip)
        painter.fillRect(target_rect, bg_color)

        origin_x = target_rect.x()
        origin_y = target_rect.y()
        left_pad = origin_x + self.left_margin
        right_edge = target_rect.right()

        min_d, max_d = diatonic_bounds if diatonic_bounds else (self.MIN_DIATONIC, self.MAX_DIATONIC)
        top_offset = origin_y + (26 if is_printing else max(32, int(row_height * 1.4)))

        for d_idx in range(min_d, max_d + 1):
            y_center = (max_d - d_idx) * row_height + top_offset + row_height / 2

            if d_idx in self.TREBLE_LINES or d_idx in self.BASS_LINES:
                painter.setPen(QPen(staff_color, 1.5))
                painter.drawLine(int(left_pad - 10), int(y_center), int(right_edge), int(y_center))
            elif d_idx == self.MIDDLE_C_LINE:
                pen = QPen(staff_color, 1.1, Qt.PenStyle.DashLine)
                if self._playing and not is_printing:
                    # Keep the dash phase continuous at the left cut.
                    pen.setDashOffset((start_ms * px_per_ms / pen.widthF()) % sum(pen.dashPattern()))
                painter.setPen(pen)
                painter.drawLine(int(left_pad - 10), int(y_center), int(right_edge), int(y_center))
            elif not is_printing:
                painter.setPen(QPen(ledger_color, 0.7))
                painter.drawLine(int(left_pad), int(y_center), int(right_edge), int(y_center))

        bar_font = self._make_px_font("Sans", 13 if is_printing else max(11, int(row_height * 0.55)), bold=True)
        painter.setFont(bar_font)

        beat_color = QColor(bar_color)
        beat_color.setAlpha(95 if not is_printing else 110)
        mid_beat_color = QColor(bar_color)
        mid_beat_color.setAlpha(155 if not is_printing else 160)
        # Rounding lines to logical pixels would put the moving part of a
        # beat up to one pixel away from its fixed edge at 125% scaling.
        moving = self._playing and not is_printing

        for m in self._visible_measures(start_ms, end_ms):
            bx = left_pad + (m.ms - start_ms) * px_per_ms
            bx_px = int(round(bx))

            if bx >= left_pad - 2 and bx <= right_edge:
                painter.setPen(QPen(bar_color, 1.5 if m.is_signature_change else 1.1))
                if moving:
                    painter.drawLine(QLineF(bx, origin_y, bx, target_rect.bottom()))
                else:
                    painter.drawLine(bx_px, int(origin_y), bx_px, int(target_rect.bottom()))
                if m.ms == end_ms:
                    # Keep the closing line. The following bar belongs to the next slice.
                    break

                if is_printing:
                    painter.setPen(QPen(bar_text_color))
                    painter.drawText(bx_px + 5, int(origin_y + 18), f"{self.bar_label_prefix} {m.bar_number}")

                if m.is_signature_change or abs(m.ms - start_ms) < 5.0:
                    painter.setFont(self._make_px_font("Serif", 15 if is_printing else max(12, int(row_height * 0.85)), bold=True))
                    y_sig = top_offset + 16
                    painter.drawText(bx_px + 6, int(y_sig), f"{m.numerator}/{m.denominator}")
                    painter.setFont(bar_font)

            beats = max(1, m.numerator)
            if (m.end_ms - m.ms) * px_per_ms >= 10 * len(m.beat_ms):
                for b, beat_ms in enumerate(m.beat_ms[1:], 1):
                    sub_x = left_pad + (beat_ms - start_ms) * px_per_ms
                    if sub_x < left_pad or sub_x > right_edge:
                        continue
                    is_half_bar = (beats % 2 == 0 and b == beats // 2)
                    pen = QPen(
                        mid_beat_color if is_half_bar else beat_color,
                        0.9 if is_half_bar else 0.7,
                        Qt.PenStyle.DashLine if is_half_bar else Qt.PenStyle.DotLine
                    )
                    painter.setPen(pen)
                    if moving:
                        painter.drawLine(QLineF(sub_x, origin_y + 22, sub_x, target_rect.bottom()))
                    else:
                        painter.drawLine(int(round(sub_x)), int(origin_y + 22), int(round(sub_x)), int(target_rect.bottom()))

        tab_font = self._make_px_font(self.tab_font_family, font_px, bold=True)
        acc_font = self._make_px_font("Sans", max(10, int(font_px * 0.78)), bold=True)
        fm = QFontMetrics(tab_font)
        compact = self.compact_holes and self.tab_display_mode == "holes" and not is_printing
        widths = self._label_widths.setdefault((self.tab_font_family, font_px, compact), {})
        if compact:
            glyphs = self._hole_glyphs.setdefault((self.tab_font_family, font_px), {})
            sign_font = self._make_px_font(self.tab_font_family, round(font_px * 0.62), bold=True)
        box_h = max(row_height * self.tab_height_scale, fm.height() + 3)

        cur_ms = override_playhead_ms if override_playhead_ms is not None else self.playhead_ms
        # Derive history from the displayed time so a seek or repeat immediately
        # restores the original colors of notes ahead of the cursor.
        highlight_played = not is_printing and self.highlights_played_tabs
        at_rest = highlight_played and not self._playing and cur_ms <= 0
        next_change = math.inf
        items = []
        notes_list = self.project.notes
        start_note_idx = self._get_note_search_range(start_ms)
        for n_i in range(start_note_idx, len(notes_list)):
            ev = notes_list[n_i]
            if ev.start_ms >= end_ms:
                break
            if ev.track_idx not in self.project.visible_tracks:
                continue
            note_end = _print_end(ev) if is_printing else ev.start_ms + ev.duration_ms
            # Keep a zero-length MIDI attack on its own page only.
            if ev.start_ms < start_ms and note_end <= start_ms + 1e-6:
                continue
            note_prefer_flats = self._prefer_flats_for(ev)
            s_key = (ev.note, note_prefer_flats)
            staff_pos = self._staff_cache.get(s_key)
            if staff_pos is None:
                staff_pos = HarmonicaMapper.get_staff_position(ev.note, prefer_flats=note_prefer_flats)
                self._staff_cache[s_key] = staff_pos
            d_idx, accidental = staff_pos
            if not (min_d <= d_idx <= max_d):
                continue

            vis_start = max(ev.start_ms, start_ms)
            vis_end = min(note_end, end_ms)
            x = left_pad + (vis_start - start_ms) * px_per_ms
            if x >= right_edge:
                break
            y_center = (max_d - d_idx) * row_height + top_offset + row_height / 2
            y = y_center - box_h / 2

            t_key = (ev.note, self.harp_type, self.harp_key, self.tab_display_mode, note_prefer_flats)
            tab_info = self._tab_cache.get(t_key)
            if tab_info is None:
                tab_info = HarmonicaMapper.get_tab(
                    ev.note, self.harp_type, self.harp_key, self.tab_display_mode, prefer_flats=note_prefer_flats
                )
                self._tab_cache[t_key] = tab_info
            label = tab_info["label"]
            playable = tab_info["playable"]
            action = tab_info["action"]

            # The path shows the bend. The label always describes the attack.
            if ev.bend_points and self.color_mode == "action" and action in ("blow", "draw"):
                peak_bp = max(ev.bend_points, key=lambda b: abs(b.semitones))
                semi_delta = int(round(peak_bp.semitones))
                if semi_delta != 0:
                    action = "draw_bend" if semi_delta < 0 else "blow_bend"

            if label not in widths:
                if compact and playable and label.startswith(("+", "-")):
                    glyphs[label] = _CompactHole.create(label, tab_font, sign_font)
                    widths[label] = math.ceil(glyphs[label].width)
                else:
                    widths[label] = fm.horizontalAdvance(label)
            min_label_w = widths[label] + 6
            dur_w = (vis_end - vis_start) * px_per_ms
            raw_w = max(4.0, dur_w)

            is_hi = is_printing or self.highlighted_track is None or ev.track_idx == self.highlighted_track
            is_active = (
                not is_printing
                and not at_rest
                and is_hi
                and ev.start_ms <= cur_ms < note_end
            )
            if is_active:
                next_change = min(next_change, note_end)
            elif (is_hi or highlight_played) and ev.start_ms > cur_ms:
                next_change = min(next_change, ev.start_ms)

            path = None
            if ev.bend_points and vis_end > vis_start:
                path = self._build_bent_note_path(
                    ev, start_ms, vis_end, left_pad, px_per_ms, y_center, box_h, row_height
                )
                # A continued note can already be bent at the left edge.
                y = path.elementAt(0).y
            items.append(_Tab(ev, QRectF(x, y, raw_w, box_h), QRectF(x, y, min_label_w, box_h),
                              label, action, accidental, playable, is_hi, is_active, path))

        painter.setFont(tab_font)

        for tab in _layout_tabs(items, is_printing):
            ev, label, action, accidental = tab.event, tab.label, tab.action, tab.accidental
            playable, is_hi, is_active = tab.playable, tab.highlighted, tab.active
            x, y, raw_w, _ = tab.box.getRect()
            track_opacity = self.project.track_opacities.get(ev.track_idx, 1.0)
            if highlight_played and not at_rest and ev.start_ms <= cur_ms:
                # Keep the active outline, but use the same fill before and
                # after release, including bends and out-of-range notes.
                block_color = QColor(self.theme["played_tabs"])
                block_color.setAlphaF(track_opacity * (1.0 if is_hi else 0.35))
            else:
                if self.color_mode == "track":
                    base_color = self.project.track_colors.get(ev.track_idx, self.theme["blow"])
                else:
                    base_color = self.theme.get(action, self.theme["blow"])
                block_color = QColor(base_color)
                if not is_hi:
                    block_color = self._dim_unselected_track_color(block_color)
                elif not playable:
                    block_color = self._dim_out_of_range_color(block_color, is_printing=is_printing)
                if is_active:
                    block_color = block_color.lighter(132)
                opacity = 1.0 if is_hi and playable else block_color.alphaF()
                block_color.setAlphaF(opacity * track_opacity)

            if not is_hi:
                border_c = block_color.darker(130)
                border_c.setAlphaF(block_color.alphaF())
                border_pen = QPen(border_c, 0.8)
            elif playable:
                if is_active or (not is_printing and self.highlighted_track == ev.track_idx):
                    b_col = QColor("#FFFFFF")
                    b_col.setAlphaF(track_opacity)
                    border_pen = QPen(b_col, 2.6 if is_active else 1.8)
                else:
                    b_col = block_color.darker(165)
                    b_col.setAlphaF(track_opacity)
                    border_pen = QPen(b_col, 1.2)
            else:
                if is_active:
                    b_col = QColor("#FFFFFF")
                    b_col.setAlphaF(track_opacity)
                    border_pen = QPen(b_col, 2.4, Qt.PenStyle.DashLine)
                else:
                    b_col = block_color.darker(140)
                    b_col.setAlphaF(block_color.alphaF())
                    border_pen = QPen(b_col, 1.0, Qt.PenStyle.DashLine)

            painter.setBrush(QBrush(block_color))
            painter.setPen(border_pen)
            if tab.path is not None:
                painter.drawPath(tab.path)
            elif is_printing:
                painter.drawRect(tab.box)
            else:
                radius = 2.5 if raw_w >= 8.0 else 1.0
                painter.drawRoundedRect(tab.box, radius, radius)

            if accidental and is_hi:
                painter.setFont(acc_font)
                acc_c = QColor("#111111") if is_printing else QColor(self.theme["bar_text"])
                acc_c.setAlphaF(track_opacity)
                painter.setPen(QPen(acc_c))
                if moving:
                    painter.drawText(QPointF(x + 1, y - 2), accidental)
                else:
                    painter.drawText(int(x + 1), int(y - 2), accidental)
                painter.setFont(tab_font)

            label_h = tab.label_box.height()
            hole = glyphs.get(label) if compact else None
            shrink_label = hole is None and label_h < box_h and label_h < fm.height() + 3
            if shrink_label:
                # Shrink only this label when the exposed strip cannot fit the selected font.
                size = int(tab_font.pixelSize() * (label_h - 3) / fm.height())
                painter.setFont(self._make_px_font(self.tab_font_family, size, bold=True))

            label_w = tab.label_box.width()
            if is_printing:
                label_w = min(label_w, right_edge - x - 1)
            clip_rect = QRectF(x, y, label_w, box_h)
            inset = min(3.0 if raw_w >= 10.0 else 1.5, label_w * 0.12)
            text_width = max(1.0, label_w - inset)
            text_rect = QRectF(x + inset, tab.label_box.top(), text_width, label_h)
            # Keep the chosen height. A narrow attack must still show the
            # final hole number, including on the right edge of a page.
            advance = painter.fontMetrics().horizontalAdvance(label) if shrink_label else widths[label]
            condense = hole is None and advance + 1 > text_width
            if condense and advance:
                stretch = max(1, int(100 * (text_width - 1) / advance))
                painter.setFont(self._make_px_font(self.tab_font_family, size if shrink_label else font_px,
                                                   bold=True, stretch=stretch))

            is_light_canvas = is_printing or (self.theme["bg"].lightnessF() > 0.55)
            txt_alpha = (0.43 if not is_hi else (1.0 if (playable or is_active) else 0.78)) * track_opacity

            inside_color = QColor("#111111") if (is_printing or block_color.lightnessF() > 0.68) else QColor("#FFFFFF")
            inside_color.setAlphaF(txt_alpha)

            outside_color = QColor("#111418") if is_light_canvas else QColor("#FFFFFF")
            outside_color.setAlphaF(txt_alpha)

            if hole is not None:
                path = hole.fit(text_rect)
                painter.save()
                painter.setClipRect(tab.label_box, Qt.ClipOperation.IntersectClip)
                if label_w > raw_w + 0.5:
                    # The portion beyond a short note needs contrast against
                    # the staff, while the portion on the tab keeps its color.
                    painter.save()
                    painter.setClipRect(tab.box, Qt.ClipOperation.IntersectClip)
                    painter.fillPath(path, inside_color)
                    painter.restore()
                    painter.setClipRect(QRectF(x + raw_w, y, label_w - raw_w, box_h),
                                        Qt.ClipOperation.IntersectClip)
                    if is_hi:
                        outline = QColor(self.theme["bg"])
                        outline.setAlphaF(0.88 * track_opacity)
                        painter.strokePath(path, QPen(outline, 2.0))
                    painter.fillPath(path, outside_color)
                else:
                    painter.fillPath(path, inside_color)
                painter.restore()
                continue

            # Print the full label once. The two clipped screen passes would
            # duplicate text objects when selecting or extracting PDF text.
            if not is_printing and label_w > raw_w + 0.5 and inside_color != outside_color:
                painter.save()
                painter.setClipRect(QRectF(x, y, raw_w, box_h), Qt.ClipOperation.IntersectClip)
                painter.setPen(QPen(inside_color))
                painter.drawText(text_rect, _LABEL_ALIGN, label)
                painter.restore()

                painter.save()
                painter.setClipRect(QRectF(x + raw_w, y, label_w - raw_w, box_h), Qt.ClipOperation.IntersectClip)
                if not is_printing and is_hi:
                    sh_c = QColor(self.theme["bg"])
                    sh_c.setAlpha(int(225 * track_opacity))
                    painter.setPen(QPen(sh_c))
                    for dx, dy in ((1, 1), (-1, 0), (1, 0), (0, 1), (0, -1)):
                        painter.drawText(text_rect.translated(dx, dy), _LABEL_ALIGN, label)
                painter.setPen(QPen(outside_color))
                painter.drawText(text_rect, _LABEL_ALIGN, label)
                painter.restore()
            else:
                painter.save()
                painter.setClipRect(clip_rect, Qt.ClipOperation.IntersectClip)
                if not is_printing and is_hi and label_w > raw_w + 0.5:
                    sh_c = QColor(self.theme["bg"])
                    sh_c.setAlpha(int(215 * track_opacity))
                    painter.setPen(QPen(sh_c))
                    for dx, dy in ((1, 1), (-1, 0), (1, 0), (0, 1), (0, -1)):
                        painter.drawText(text_rect.translated(dx, dy), _LABEL_ALIGN, label)
                painter.setPen(QPen(inside_color))
                painter.drawText(text_rect, _LABEL_ALIGN, label)
                painter.restore()
            if shrink_label or condense:
                painter.setFont(tab_font)

        painter.fillRect(QRectF(origin_x, origin_y, self.left_margin - 8, target_rect.height()), bg_color)
        octave_font = self._make_px_font("Sans", 12 if is_printing else max(10, int(row_height * 0.52)), bold=True)
        painter.setFont(octave_font)
        for d_idx in range(min_d, max_d + 1):
            if d_idx % 7 == 0:
                y_center = (max_d - d_idx) * row_height + top_offset + row_height / 2
                octave = d_idx // 7
                painter.setPen(QPen(bar_text_color))
                painter.drawText(int(origin_x + 8), int(y_center + 4), f"C{octave}")

        # The fallback music font varies by OS. Fit both glyphs between the
        # octave labels and the first note without moving the time origin.
        clefs = (("𝄞", 32, 0.32), ("𝄢", 24, 0.28))
        clef_px = 46 if is_printing else int(row_height * 4.2)
        clef_metrics = QFontMetrics(self._make_px_font("Serif", clef_px))
        widest = max(clef_metrics.tightBoundingRect(g).width() for g, _, _ in clefs)
        available = self.left_margin - QFontMetrics(octave_font).horizontalAdvance("C8") - 16
        if widest > available:
            clef_px = max(7, int(clef_px * available / widest))
        clef_font = self._make_px_font("Serif", clef_px)
        painter.setFont(clef_font)
        painter.setPen(QPen(staff_color))
        for glyph, step, baseline in clefs:
            if min_d <= step <= max_d:
                bounds = QFontMetrics(clef_font).tightBoundingRect(glyph)
                x = left_pad - 4 - bounds.right()
                y = (max_d - step) * row_height + top_offset + row_height / 2
                painter.drawText(int(x), int(y + clef_px * baseline), glyph)

        painter.restore()
        return next_change, max(widths.values(), default=0) + 12

    def _print_bounds(self, notes):
        # Use one staff across pages, including bends and pitches outside the
        # scrollable screen range. Reserve room for accidentals and borders.
        low, high = math.inf, -math.inf
        for note in notes:
            step, _ = HarmonicaMapper.get_staff_position(note.note, self._prefer_flats_for(note))
            low, high = min(low, step), max(high, step)
            for point in note.bend_points:
                if note.start_ms + point.offset_ms >= _print_end(note):
                    break
                bent = step + point.semitones * _BEND_STEPS_PER_SEMITONE
                low, high = min(low, bent), max(high, bent)
        bottom, top = math.floor(low) - 2, math.ceil(high) + 2
        mid = (bottom + top) // 2
        return min(bottom, mid - 6), max(top, mid + 6)

    def _print_content(self):
        notes = [n for n in self.project.notes if n.track_idx in self.project.visible_tracks]
        if not notes:
            return [], []
        last_end = max(map(_print_end, notes))
        last_attack = notes[-1].start_ms
        bars = [m for m in self.project.measures if m.ms <= last_attack or m.ms < last_end - 1e-6]
        return notes, bars

    def print_page_count(self):
        _, bars = self._print_content()
        return math.ceil(len(bars) / self.BARS_PER_PAGE)

    def export_multipage_pdf(self, device, progress_callback=None) -> bool:
        notes, bars = self._print_content()
        if not bars:
            return False
        count = math.ceil(len(bars) / self.BARS_PER_PAGE)
        ranges = device.pageRanges()
        pages = [i for i in range(count) if ranges.isEmpty() or ranges.contains(i + 1)]
        if not pages:
            return False

        painter = QPainter()
        if not painter.begin(device):
            return False
        ok = False
        try:
            ok = self._draw_pages(painter, device, progress_callback, notes, bars, pages)
        finally:
            if isinstance(device, QPrinter) and not ok:
                device.abort()
            ended = painter.end()
        return ok and ended

    def _draw_pages(self, painter, device, progress_callback, visible_notes, active_measures, pages):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        virtual_w, virtual_h = 1600, 1050
        # Preserve proportions even if the driver changes paper or orientation.
        area = painter.viewport()
        ratio = min(area.width() / virtual_w, area.height() / virtual_h)
        width, height = round(virtual_w * ratio), round(virtual_h * ratio)
        painter.setViewport(area.x() + (area.width() - width) // 2,
                            area.y() + (area.height() - height) // 2, width, height)
        painter.setWindow(0, 0, virtual_w, virtual_h)
        min_d, max_d = self._print_bounds(visible_notes)
        bars_per_page = self.BARS_PER_PAGE
        total_bars = len(active_measures)
        num_pages = math.ceil(total_bars / bars_per_page)

        # A short final note can start right against the closing line.
        usable_w = virtual_w - self.left_margin - 48
        content_top = 44
        content_h = virtual_h - content_top - 10
        diatonic_span = max(1, (max_d - min_d + 1))
        pdf_row_h = min(32.0, (content_h - 32) / diatonic_span)
        staff_h = pdf_row_h * diatonic_span + 32
        header_y = (content_h - staff_h) / 2
        header_rect = QRectF(0, header_y, virtual_w, 34)
        content_rect = QRectF(0, header_y + content_top, virtual_w, staff_h)

        for printed, page_idx in enumerate(pages):
            QCoreApplication.processEvents()
            if progress_callback is not None and not progress_callback(printed + 1, len(pages)):
                return False
            if printed and not device.newPage():
                return False

            start_bar_i = page_idx * bars_per_page
            end_bar_i = min(total_bars, (page_idx + 1) * bars_per_page)

            start_ms = active_measures[start_bar_i].ms
            end_ms = active_measures[end_bar_i - 1].end_ms

            slice_duration = end_ms - start_ms
            pdf_px_per_ms = usable_w / slice_duration

            painter.setFont(self._make_px_font("Sans", 18, bold=True))
            painter.setPen(QPen(QColor("#1E272E")))
            first_bar_num = active_measures[start_bar_i].bar_number
            last_bar_num = active_measures[end_bar_i - 1].bar_number
            bar_range = str(first_bar_num) if first_bar_num == last_bar_num else f"{first_bar_num}–{last_bar_num}"
            painter.drawText(
                header_rect,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"{self.harp_type}  |  Key: {self.harp_key}  |  {self.bar_label_prefix} {bar_range}"
            )
            painter.drawText(
                header_rect,
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"HarmoTab  |  {page_idx + 1} / {num_pages}"
            )

            self.render_viewport_slice(
                painter,
                start_ms=start_ms,
                end_ms=end_ms,
                target_rect=content_rect,
                px_per_ms=pdf_px_per_ms,
                row_height=pdf_row_h,
                font_px=min(19, max(10, int(pdf_row_h * 0.7))),
                is_printing=True,
                diatonic_bounds=(min_d, max_d)
            )
            painter.setPen(QPen(QColor("#2C3E50"), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(content_rect)

        return True
