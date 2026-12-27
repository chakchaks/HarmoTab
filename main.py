import os
import sys
import json
import logging
from string import Formatter
from time import perf_counter
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter,
    QPushButton, QFileDialog, QComboBox, QLabel, QScrollBar, QColorDialog,
    QSlider, QTableWidget, QTableWidgetItem, QHeaderView, QGroupBox, QMenu,
    QFontComboBox, QSpinBox, QToolBar, QGridLayout, QAbstractItemView,
    QMessageBox, QDialog, QFormLayout, QDialogButtonBox, QSizePolicy, QProgressDialog
)
from PyQt6.QtCore import QSignalBlocker, QIODevice, QSaveFile, Qt, QTimer, pyqtSignal, QEvent, QSettings, QByteArray, QStandardPaths, QMarginsF
from PyQt6.QtPrintSupport import QPrinter, QPrintDialog
from PyQt6.QtGui import QColor, QAction, QBrush, QFont, QKeySequence, QShortcut, QActionGroup, QPageLayout, QPageSize, QPdfWriter
from midi_engine import MidiProject, ReliableAudioEngine, GM_INSTRUMENTS
from harmonica_models import HarmonicaMapper
from midi_timing import RepeatRange
from canvas_widget import ModernTabCanvas, TimelineMinimapBar, KaraokeBarWidget


BUILTIN_TRANSLATIONS = {
    "uk": {
        "_lang_name": "Українська",
        "window_title": "HarmoTab",
        "practice": "Практика",
        "practice_exit": "Вийти з практики",
        "practice_tip": "Перемкнути компактний режим для гри (F8)",
        "main_toolbar": "Відтворення",
        "view_toolbar": "Вигляд",
        "btn_file": "📂 Файл",
        "btn_file_tip": "Меню файлу: Відкрити, Друк, Останні файли, Вихід",
        "pdf_replace": "Замінити наявний файл {path}?",
        "pdf_empty": "Немає видимих нот для експорту.",
        "print_empty": "Немає видимих нот для друку.",
        "pdf_failed": "Не вдалося зберегти PDF.",
        "open_failed": "Не вдалося відкрити файл MIDI / KAR.",
        "file_missing": "Файл не знайдено. Перевірте, чи його не перемістили.",
        "file_incomplete": "Файл обривається. Спробуйте відкрити повну копію.",
        "file_invalid": "Перевірте формат і цілісність MIDI або KAR.",
        "file_denied": "Немає доступу до файлу. Перевірте права на читання.",
        "lang_failed": "Не вдалося зберегти шаблони перекладу.",
        "render_failed": "Не вдалося сформувати сторінки. Перевірте місце збереження або принтер.",
        "btn_cancel": "Скасувати",
        "act_open": "📂 Відкрити MIDI / KAR...",
        "act_export_pdf": "📄 Експорт у PDF...",
        "act_print": "🖨 Друк...",
        "dlg_pdf_title": "Зберегти табулатуру у PDF",
        "pdf_progress": "Формування сторінки {cur} з {total}...",
        "act_recent_empty": "(Немає останніх файлів)",
        "act_clear_recent": "Очистити список останніх",
        "act_exit": "🚪 Вихід",
        "btn_prev_tip": "На початок треку (або початок виділення)",
        "btn_play_tip": "Старт / Пауза (Пробіл)",
        "btn_stop_tip": "Стоп",
        "btn_loop_tip": "Повторювати відтворення (усього треку або виділеного фрагмента на лінійці тактів)",
        "loop_beats": "По долях",
        "loop_free": "Вільно",
        "loop_mode_tip": "Виділення на лінійці тактів. Утримуйте Shift на початку виділення для іншого режиму. Права кнопка змінює найближчу межу.",
        "btn_count_in_tip": "Відрахувати один такт у темпі й розмірі точки старту",
        "btn_metronome_tip": "Метроном (відбиває долі такту)",
        "lbl_speed": "Темп: {val}%",
        "slider_speed_tip": "Швидкість відтворення музики (подвійний клік — скинути на 100%)",
        "lbl_scroll": "Прокрутка:",
        "scroll_smooth": "Плавна",
        "scroll_page": "Посторінкова",
        "scroll_off": "Вимкнена",
        "lbl_harp": "Гармоніка:",
        "key_tip": "Тональність за нотою +1. На Melody Maker і Natural Minor звірте перший видих із таблицею виробника.",
        "lbl_midi_out": "MIDI Out:",
        "midi_out_tip": "Пристрій виводу звуку (FluidSynth або системний/віртуальний MIDI порт)",
        "btn_tools": "🛠 Інструменти",
        "menu_transpose": "Транспонувати (Transpose)",
        "menu_accidentals": "Знаки альтерації на стані (♯ / ♭)",
        "acc_auto": "Авто (за тональністю твору)",
        "acc_flats": "Бемолі (♭ — Ab, Bb, Eb)",
        "acc_sharps": "Дієзи (♯ — G#, A#, D#)",
        "menu_language": "🌐 Мова інтерфейсу (Language)",
        "act_all_up": "Усі доріжки +1 півтон",
        "act_all_down": "Усі доріжки -1 півтон",
        "act_all_oct_up": "Усі доріжки +1 октава",
        "act_all_oct_down": "Усі доріжки -1 октава",
        "act_vis_oct_up": "Видимі доріжки +1 октава",
        "act_vis_oct_down": "Видимі доріжки -1 октава",
        "act_sel_oct_up": "Вибрану доріжку +1 октава (не чіпаючи інші)",
        "act_sel_oct_down": "Вибрану доріжку -1 октава (не чіпаючи інші)",
        "act_undo_transpose": "↩ Скасувати останнє транспонування (Ctrl+Z)",
        "act_tr_reset": "Скинути транспонування",
        "act_clear_loop": "Скинути виділення фрагмента (Loop)",
        "act_export_lang": "Експортувати файл перекладу (lang/*.json)",
        "follow": "До курсора",
        "follow_tip": "Показати поточну ноту (Ctrl+Home)",
        "browse_tip": "Ручний перегляд. Відновити стеження за курсором (Ctrl+Home)",
        "btn_tracks": "◧ Доріжки",
        "btn_tracks_tip": "Показати / приховати панель доріжок (Tab)",
        "btn_appearance": "⚙ Налаштування",
        "btn_appearance_tip": "Налаштування вигляду, шрифту та синхронізації аудіо",
        "btn_fullscreen_tip": "Повноекранний режим (F11)",
        "lbl_meta": "Такт: {num}/{denom} | {bpm} BPM | Тональність: {key}",
        "lbl_meta_empty": "Такт: — | — BPM | Тональність: —",
        "key_auto_suffix": " (авто)",
        "lbl_tab_view": "Вигляд табів:",
        "view_holes": "Отвори (+4 / -3'')",
        "view_holes_compact": "Отвори (⁺5< / ⁻3)",
        "lbl_hole_style": "Підписи отворів на екрані",
        "holes_classic": "Класичні (+<5)",
        "holes_compact": "Компактні (⁺5<)",
        "view_notes": "Назви нот (C4 / G5)",
        "lbl_color": "Колір:",
        "color_track": "За доріжкою",
        "color_action": "За дією (+ / - / <)",
        "btn_theme": "🎨 Тема",
        "theme_bg": "Фон робочого вікна",
        "theme_staff": "Лінії нотного стану",
        "theme_ledger": "Сітка півтонів",
        "theme_bar": "Тактові лінії",
        "theme_blow": "Дія: Видих (+)",
        "theme_draw": "Дія: Вдих (-)",
        "theme_bend": "Дія: Бенд (')",
        "theme_blow_slide": "Дія: Видих зі слайдером (+<)",
        "theme_draw_slide": "Дія: Вдих зі слайдером (-<)",
        "theme_playhead": "Курсор часу",
        "theme_played_tabs": "Відіграні та поточні таби",
        "preset_dark": "Пресет: Темна студія",
        "preset_classic": "Пресет: Світлий класичний",
        "lbl_font": "Шрифт табів:",
        "lbl_font_size": "Розмір шрифту:",
        "lbl_height": "Висота блоків табів:",
        "lbl_playhead": "Курсор відтворення",
        "playhead_vertical": "Вертикальна лінія",
        "playhead_bar": "Горизонтальний прогрес",
        "playhead_both": "Вертикальна лінія та прогрес",
        "playhead_highlight": "Лише підсвічування табів",
        "playhead_progress_tabs": "Смуга прогресу та підсвічування табів",
        "lbl_progress_line": "Смуга прогресу",
        "progress_below": "Під номерами тактів",
        "progress_above": "Над номерами тактів",
        "progress_width": "Товщина смуги",
        "lbl_zoom_x": "Горизонтальний зум (X):",
        "lbl_zoom_y": "Вертикальний крок стану (Y):",
        "zoom_x_tip": "Масштаб по осі X (подвійний клік — скинути на стандартний)",
        "zoom_y_tip": "Масштаб по осі Y (подвійний клік — скинути на стандартний)",
        "group_tracks": "Доріжки (Tracks)",
        "btn_show_all": "👁 Всі",
        "btn_show_none": "👁 Жодної",
        "btn_play_all": "🔊 Всі",
        "btn_play_none": "🔊 Тиша",
        "col_track": "Доріжка",
        "bar_prefix": "Такт",
        "empty_hint": "Натисніть «📂 Файл» (Ctrl+O) або перетягніть MIDI / KAR файл у вікно",
        "dlg_open_title": "Відкрити файл",
        "dlg_color_track": "Оберіть колір доріжки",
        "dlg_color_theme": "Вибір кольору",
        "dlg_appearance_title": "Налаштування програми",
        "lbl_audio_latency": "Затримка аудіо (синхрон):",
        "lbl_audio_latency_suffix": " мс",
        "lbl_audio_latency_hint": "Збільште (+), якщо курсор випереджає звук; зменште (-), якщо відстає (подвійний клік — 0 мс)",
        "dlg_track_title": "Налаштування доріжки: {name}",
        "lbl_track_inst": "Інструмент (GM 0–127):",
        "lbl_track_vol": "Гучність MIDI (0–127):",
        "lbl_track_opacity": "Рівень прозорості:",
        "btn_reset_track_midi": "Відновити керування з MIDI",
        "track_sources": "Канал {ch} · Інструмент — {program} · Гучність — {volume}",
        "track_manual": "вручну",
        "drums_channel": "Ударні (канал 10)",
        "no_output": "Немає MIDI-виходу",
        "builtin_sf2": "FluidSynth (вбудований SF2)",
        "track_route_hint": "Зміни діють на канали {channels}, зокрема на інших доріжках із цими каналами. Інструмент ударних зберігається.",
        "btn_close": "Закрити",
        "track_gear_tip": "Налаштування доріжки: інструмент, гучність (0–127) та прозорість",
        "track_hint": "Клік — виділити доріжку на канвасі (повторний клік — скинути); Подвійний клік — показати тільки цю доріжку",
        "lang_exported_title": "Переклад збережено",
        "lang_exported_msg": "Файли перекладів створено в папці:\n{path}\n\nВи можете редагувати їх або додавати нові мови (наприклад, de.json, pl.json)."
    },
    "en": {
        "_lang_name": "English",
        "window_title": "HarmoTab",
        "practice": "Practice",
        "practice_exit": "Exit practice",
        "practice_tip": "Toggle compact practice view (F8)",
        "main_toolbar": "Playback",
        "view_toolbar": "View",
        "btn_file": "📂 File",
        "btn_file_tip": "File menu: Open, Print, Recent files, Exit",
        "pdf_replace": "Replace the existing file {path}?",
        "pdf_empty": "No visible notes to export.",
        "print_empty": "No visible notes to print.",
        "pdf_failed": "Could not save PDF.",
        "open_failed": "Could not open the MIDI / KAR file.",
        "file_missing": "File not found. Check whether it has moved.",
        "file_incomplete": "The file ends unexpectedly. Try opening a complete copy.",
        "file_invalid": "Check the format and integrity of the MIDI or KAR file.",
        "file_denied": "Access denied. Check your read permissions.",
        "lang_failed": "Could not save translation templates.",
        "render_failed": "Could not render the pages. Check the destination or printer.",
        "btn_cancel": "Cancel",
        "act_open": "📂 Open MIDI / KAR...",
        "act_export_pdf": "📄 Export to PDF...",
        "act_print": "🖨 Print...",
        "dlg_pdf_title": "Save Tablature as PDF",
        "pdf_progress": "Rendering page {cur} of {total}...",
        "act_recent_empty": "(No recent files)",
        "act_clear_recent": "Clear recent files",
        "act_exit": "🚪 Exit",
        "btn_prev_tip": "Rewind to start (or loop start)",
        "btn_play_tip": "Play / Pause (Space)",
        "btn_stop_tip": "Stop",
        "btn_loop_tip": "Loop playback (entire track or selected ruler region)",
        "loop_beats": "Snap to beat",
        "loop_free": "Free",
        "loop_mode_tip": "Ruler selection. Hold Shift when starting a selection to switch modes temporarily. Right-click to adjust the nearest edge.",
        "btn_count_in_tip": "Count in one bar using the tempo and meter at the start position",
        "btn_metronome_tip": "Metronome (clicks on beats)",
        "lbl_speed": "Speed: {val}%",
        "slider_speed_tip": "Playback speed (double-click to reset to 100%)",
        "lbl_scroll": "Scroll:",
        "scroll_smooth": "Smooth",
        "scroll_page": "Page",
        "scroll_off": "Off",
        "lbl_harp": "Harmonica:",
        "key_tip": "Key by the +1 note. For Melody Maker and Natural Minor, check the first blow on the maker's chart.",
        "lbl_midi_out": "MIDI Out:",
        "midi_out_tip": "MIDI output device (built-in FluidSynth or OS/virtual MIDI port)",
        "btn_tools": "🛠 Tools",
        "menu_transpose": "Transpose",
        "menu_accidentals": "Staff Accidentals (♯ / ♭)",
        "acc_auto": "Auto (by song key)",
        "acc_flats": "Flats (♭ — Ab, Bb, Eb)",
        "acc_sharps": "Sharps (♯ — G#, A#, D#)",
        "menu_language": "🌐 Language",
        "act_all_up": "All tracks +1 semitone",
        "act_all_down": "All tracks -1 semitone",
        "act_all_oct_up": "All tracks +1 octave",
        "act_all_oct_down": "All tracks -1 octave",
        "act_vis_oct_up": "Visible tracks +1 octave",
        "act_vis_oct_down": "Visible tracks -1 octave",
        "act_sel_oct_up": "Selected track +1 octave (keep others)",
        "act_sel_oct_down": "Selected track -1 octave (keep others)",
        "act_undo_transpose": "↩ Undo last transpose (Ctrl+Z)",
        "act_tr_reset": "Reset transpose",
        "act_clear_loop": "Clear loop selection",
        "act_export_lang": "Export translation files (lang/*.json)",
        "follow": "To playhead",
        "follow_tip": "Show the current note (Ctrl+Home)",
        "browse_tip": "Browsing the score. Resume following the playhead (Ctrl+Home)",
        "btn_tracks": "◧ Tracks",
        "btn_tracks_tip": "Show / hide tracks panel (Tab)",
        "btn_appearance": "⚙ Settings",
        "btn_appearance_tip": "Configure appearance, font, grid zoom and audio sync",
        "btn_fullscreen_tip": "Fullscreen mode (F11)",
        "lbl_meta": "Time: {num}/{denom} | {bpm} BPM | Key: {key}",
        "lbl_meta_empty": "Time: — | — BPM | Key: —",
        "key_auto_suffix": " (est.)",
        "lbl_tab_view": "Tab view:",
        "view_holes": "Holes (+4 / -3'')",
        "view_holes_compact": "Holes (⁺5< / ⁻3)",
        "lbl_hole_style": "On-screen hole labels",
        "holes_classic": "Classic (+<5)",
        "holes_compact": "Compact (⁺5<)",
        "view_notes": "Note names (C4 / G5)",
        "lbl_color": "Color:",
        "color_track": "By track",
        "color_action": "By action (+ / - / <)",
        "btn_theme": "🎨 Theme",
        "theme_bg": "Canvas background",
        "theme_staff": "Staff lines",
        "theme_ledger": "Semitone grid",
        "theme_bar": "Bar lines",
        "theme_blow": "Action: Blow (+)",
        "theme_draw": "Action: Draw (-)",
        "theme_bend": "Action: Bend (')",
        "theme_blow_slide": "Action: Blow with slide (+<)",
        "theme_draw_slide": "Action: Draw with slide (-<)",
        "theme_playhead": "Playhead cursor",
        "theme_played_tabs": "Played and current tabs",
        "preset_dark": "Preset: Dark Studio",
        "preset_classic": "Preset: Light Classic",
        "lbl_font": "Tab font:",
        "lbl_font_size": "Font size:",
        "lbl_height": "Tab block height:",
        "lbl_playhead": "Playback cursor",
        "playhead_vertical": "Vertical line",
        "playhead_bar": "Horizontal progress",
        "playhead_both": "Vertical line and progress",
        "playhead_highlight": "Tab highlights only",
        "playhead_progress_tabs": "Progress line and tab highlights",
        "lbl_progress_line": "Progress line",
        "progress_below": "Below bar numbers",
        "progress_above": "Above bar numbers",
        "progress_width": "Line thickness",
        "lbl_zoom_x": "Horizontal zoom (X):",
        "lbl_zoom_y": "Vertical staff step (Y):",
        "zoom_x_tip": "Horizontal zoom along X axis (double-click to reset)",
        "zoom_y_tip": "Vertical zoom along Y axis (double-click to reset)",
        "group_tracks": "Tracks",
        "btn_show_all": "👁 All",
        "btn_show_none": "👁 None",
        "btn_play_all": "🔊 All",
        "btn_play_none": "🔊 Mute",
        "col_track": "Track",
        "bar_prefix": "Bar",
        "empty_hint": "Click «📂 File» (Ctrl+O) or drag & drop a MIDI / KAR file here",
        "dlg_open_title": "Open File",
        "dlg_color_track": "Choose Track Color",
        "dlg_color_theme": "Choose Color",
        "dlg_appearance_title": "Application Settings",
        "lbl_audio_latency": "Audio sync offset:",
        "lbl_audio_latency_suffix": " ms",
        "lbl_audio_latency_hint": "Increase (+) if playhead leads audio; decrease (-) if it lags (double-click to reset to 0 ms)",
        "dlg_track_title": "Track Settings: {name}",
        "lbl_track_inst": "Instrument (GM 0–127):",
        "lbl_track_vol": "MIDI Volume (0–127):",
        "lbl_track_opacity": "Opacity level:",
        "btn_reset_track_midi": "Restore MIDI controls",
        "track_sources": "Channel {ch} · Instrument — {program} · Volume — {volume}",
        "track_manual": "manual",
        "drums_channel": "Drums (Channel 10)",
        "no_output": "(No MIDI Output)",
        "builtin_sf2": "FluidSynth (Built-in SF2)",
        "track_route_hint": "Changes affect channels {channels}, including other tracks sharing them. Drum instruments are preserved.",
        "btn_close": "Close",
        "track_gear_tip": "Track settings: instrument, MIDI volume (0–127), and opacity",
        "track_hint": "Single-click: highlight track on canvas (click again to clear); Double-click: solo visible track",
        "lang_exported_title": "Translations Exported",
        "lang_exported_msg": "Translation files saved to:\n{path}\n\nYou can edit them or add new languages (e.g. de.json, pl.json)."
    }
}


def _valid_translation(template: str, value: object) -> bool:
    """A partial language pack may reorder the named fields used by the UI."""
    if not isinstance(value, str) or not value.strip():
        return False
    if "{" not in template:
        return True
    expected = {name for _, name, _, _ in Formatter().parse(template) if name}
    try:
        fields = [(name, spec, conv) for _, name, spec, conv in Formatter().parse(value) if name is not None]
    except ValueError:
        return False
    return {name for name, _, _ in fields} == expected and all(
        not spec and conv is None for _, spec, conv in fields
    )


class MidiOutputComboBox(QComboBox):
    about_to_open = pyqtSignal()

    def showPopup(self):
        self.about_to_open.emit()
        super().showPopup()


class ResettableSlider(QSlider):
    """Слайдер, який при подвійному кліку миші скидається на значення за замовчуванням."""
    double_clicked = pyqtSignal()

    def __init__(self, orientation, default_value: int = 100, parent=None):
        super().__init__(orientation, parent)
        self.default_value = default_value
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setValue(self.default_value)
            self.double_clicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class TrackSettingsDialog(QDialog):
    """Окреме вікно налаштування конкретної доріжки: інструмент, MIDI-гучність (0..127) та прозорість."""

    def __init__(self, app_window, track_idx: int):
        super().__init__(app_window)
        self.app_win = app_window
        self.track_idx = track_idx
        self.project = app_window.project
        self.engine = app_window.engine

        t_name = self.project.tracks_info.get(track_idx, f"Track {track_idx}")
        self.setWindowTitle(app_window.tr_text("dlg_track_title").format(name=f"[{track_idx}] {t_name}"))
        self.setMinimumWidth(410)
        self.setStyleSheet("""
            QDialog { background-color: #21252B; color: #E6E6E6; }
            QLabel { color: #D8DEE9; font-size: 13px; }
            QComboBox, QSpinBox {
                background-color: #2C313A; color: #F0F0F0;
                border: 1px solid #3E4451; border-radius: 4px; padding: 4px 8px;
            }
            QPushButton {
                background-color: #2C313A; color: #E6E6E6;
                border: 1px solid #3E4451; border-radius: 4px; padding: 5px 12px;
            }
            QPushButton:hover { background-color: #3A404B; border-color: #528BFF; }
        """)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(12)

        ch = self.project.track_channels[track_idx]
        self.sources = QLabel()
        self.sources.setToolTip(app_window.tr_text("track_route_hint").format(
            channels=", ".join(str(c + 1) for c in self.project.track_routes[track_idx])))
        layout.addWidget(self.sources)
        self.inst_combo = QComboBox()
        if ch == 9:
            self.inst_combo.addItem(app_window.tr_text("drums_channel"), 0)
            self.inst_combo.setEnabled(False)
        else:
            for p_idx, p_name in enumerate(GM_INSTRUMENTS):
                self.inst_combo.addItem(p_name, p_idx)
            self.inst_combo.currentIndexChanged.connect(self._on_inst_changed)
        form.addRow(app_window.tr_text("lbl_track_inst"), self.inst_combo)

        vol_row = QHBoxLayout()
        self.vol_slider = QSlider(Qt.Orientation.Horizontal)
        self.vol_slider.setRange(0, 127)

        self.vol_spin = QSpinBox()
        self.vol_spin.setRange(0, 127)
        self.vol_spin.setFixedWidth(68)

        self.vol_slider.valueChanged.connect(self.vol_spin.setValue)
        self.vol_spin.valueChanged.connect(self.vol_slider.setValue)
        self.vol_slider.valueChanged.connect(self._on_vol_changed)

        vol_row.addWidget(self.vol_slider)
        vol_row.addWidget(self.vol_spin)
        form.addRow(app_window.tr_text("lbl_track_vol"), vol_row)

        op_row = QHBoxLayout()
        cur_op_pct = int(round(self.project.track_opacities.get(track_idx, 1.0) * 100))
        self.op_slider = QSlider(Qt.Orientation.Horizontal)
        self.op_slider.setRange(15, 100)
        self.op_slider.setValue(cur_op_pct)

        self.op_lbl = QLabel(f"{cur_op_pct}%")
        self.op_lbl.setFixedWidth(48)
        self.op_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.op_slider.valueChanged.connect(self._on_opacity_changed)
        op_row.addWidget(self.op_slider)
        op_row.addWidget(self.op_lbl)
        form.addRow(app_window.tr_text("lbl_track_opacity"), op_row)

        layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_reset = QPushButton(app_window.tr_text("btn_reset_track_midi"))
        btn_reset.clicked.connect(self._reset_defaults)
        btn_close = QPushButton(app_window.tr_text("btn_close"))
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_reset)
        btn_row.addStretch()
        btn_row.addWidget(btn_close)
        layout.addLayout(btn_row)

        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(100)
        self._sync_timer.timeout.connect(self._sync_midi_controls)
        self._sync_midi_controls()

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_timer.start()

    def hideEvent(self, event):
        self._sync_timer.stop()
        super().hideEvent(event)

    def _on_inst_changed(self):
        prog = self.inst_combo.currentData()
        if prog is not None:
            self.engine.set_track_program(self.track_idx, int(prog))

    def _on_vol_changed(self, val: int):
        self.engine.set_track_volume(self.track_idx, val)

    def _on_opacity_changed(self, val: int):
        self.op_lbl.setText(f"{val}%")
        self.project.track_opacities[self.track_idx] = val / 100.0
        self.app_win.canvas.invalidate_cache()

    def _sync_midi_controls(self):
        ch = self.project.track_channels[self.track_idx]
        program, volume, manual_inst, manual_vol = self.engine.channel_settings(ch)
        tr = self.app_win.tr_text
        self.sources.setText(tr("track_sources").format(
            ch=ch + 1, program=tr("track_manual") if manual_inst else "MIDI",
            volume=tr("track_manual") if manual_vol else "MIDI"))
        # Display updates must not turn file events into manual edits.
        with QSignalBlocker(self.inst_combo), QSignalBlocker(self.vol_slider), QSignalBlocker(self.vol_spin):
            if self.inst_combo.isEnabled() and not self.inst_combo.view().isVisible():
                self.inst_combo.setCurrentIndex(program)
            if not self.vol_slider.isSliderDown():
                self.vol_slider.setValue(volume)
                if not self.vol_spin.hasFocus() or self.vol_spin.value() != volume:
                    self.vol_spin.setValue(volume)

    def _reset_defaults(self):
        self.engine.reset_track_settings(self.track_idx)
        self._sync_midi_controls()
        self.op_slider.setValue(100)


class AppearanceSettingsDialog(QDialog):
    """Окремий діалог налаштувань шрифту, розміру табів та масштабу сітки."""

    def __init__(self, app_window):
        super().__init__(app_window)
        self.app_win = app_window
        self.canvas = app_window.canvas
        self.setWindowTitle(app_window.tr_text("dlg_appearance_title"))
        self.setMinimumWidth(420)
        self.setStyleSheet("""
            QDialog { background-color: #21252B; color: #E6E6E6; }
            QLabel { color: #D8DEE9; font-size: 13px; }
            QComboBox, QSpinBox {
                background-color: #2C313A; color: #F0F0F0;
                border: 1px solid #3E4451; border-radius: 4px; padding: 4px 8px;
            }
            QComboBox:disabled, QSpinBox:disabled { color: #8E96A4; }
            QPushButton {
                background-color: #2C313A; color: #E6E6E6;
                border: 1px solid #3E4451; border-radius: 4px; padding: 5px 14px;
            }
            QPushButton:hover { background-color: #3A404B; border-color: #528BFF; }
        """)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(12)

        self.hole_style_combo = QComboBox()
        self.hole_style_combo.addItem(app_window.tr_text("holes_classic"), False)
        self.hole_style_combo.addItem(app_window.tr_text("holes_compact"), True)
        self.hole_style_combo.setCurrentIndex(int(self.canvas.compact_holes))
        self.hole_style_combo.currentIndexChanged.connect(self._on_hole_style_changed)
        form.addRow(app_window.tr_text("lbl_hole_style"), self.hole_style_combo)

        self.font_combo = QFontComboBox()
        if self.font_combo.lineEdit():
            self.font_combo.lineEdit().setReadOnly(True)
        self.font_combo.setCurrentFont(QFont(self.canvas.tab_font_family))
        self.font_combo.currentFontChanged.connect(self._on_font_changed)
        form.addRow(app_window.tr_text("lbl_font"), self.font_combo)

        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(8, 30)
        self.font_size_spin.setValue(self.canvas.tab_font_size)
        self.font_size_spin.setSuffix(" pt")
        self.font_size_spin.valueChanged.connect(self._on_font_size_changed)
        form.addRow(app_window.tr_text("lbl_font_size"), self.font_size_spin)

        h_row = QHBoxLayout()
        cur_h = int(round(self.canvas.tab_height_scale * 100))
        self.slider_tab_h = QSlider(Qt.Orientation.Horizontal)
        self.slider_tab_h.setRange(80, 240)
        self.slider_tab_h.setValue(cur_h)
        self.lbl_tab_h_val = QLabel(f"{cur_h}%")
        self.lbl_tab_h_val.setFixedWidth(48)
        self.slider_tab_h.valueChanged.connect(self._on_tab_h_changed)
        h_row.addWidget(self.slider_tab_h)
        h_row.addWidget(self.lbl_tab_h_val)
        form.addRow(app_window.tr_text("lbl_height"), h_row)

        self.playhead_combo = QComboBox()
        for mode in self.canvas.PLAYHEAD_MODES:
            self.playhead_combo.addItem(app_window.tr_text(f"playhead_{mode}"), mode)
        self.playhead_combo.setCurrentIndex(self.playhead_combo.findData(self.canvas.playhead_mode))
        form.addRow(app_window.tr_text("lbl_playhead"), self.playhead_combo)

        progress_row = QHBoxLayout()
        self.progress_combo = QComboBox()
        for pos in self.canvas.PROGRESS_POSITIONS:
            self.progress_combo.addItem(app_window.tr_text(f"progress_{pos}"), pos)
        self.progress_combo.setCurrentIndex(self.progress_combo.findData(self.canvas.progress_position))
        self.progress_spin = QSpinBox()
        self.progress_spin.setRange(2, 5)
        self.progress_spin.setSuffix(" px")
        self.progress_spin.setValue(self.canvas.progress_width)
        self.progress_spin.setToolTip(app_window.tr_text("progress_width"))
        self.progress_spin.setAccessibleName(app_window.tr_text("progress_width"))
        progress_row.addWidget(self.progress_combo, 1)
        progress_row.addWidget(self.progress_spin)
        form.addRow(app_window.tr_text("lbl_progress_line"), progress_row)
        self.playhead_combo.currentIndexChanged.connect(self._on_playhead_changed)
        self.progress_combo.currentIndexChanged.connect(self._on_playhead_changed)
        self.progress_spin.valueChanged.connect(self._on_playhead_changed)
        self._on_playhead_changed()

        zx_row = QHBoxLayout()
        cur_zx = int(round(self.canvas.px_per_ms * 100))
        self.slider_x = QSlider(Qt.Orientation.Horizontal)
        self.slider_x.setRange(3, 35)
        self.slider_x.setValue(cur_zx)
        self.lbl_zx_val = QLabel(f"{cur_zx}")
        self.lbl_zx_val.setFixedWidth(48)
        self.slider_x.valueChanged.connect(self._on_zx_changed)
        zx_row.addWidget(self.slider_x)
        zx_row.addWidget(self.lbl_zx_val)
        form.addRow(app_window.tr_text("lbl_zoom_x"), zx_row)

        zy_row = QHBoxLayout()
        cur_zy = int(self.canvas.row_height)
        self.slider_y = QSlider(Qt.Orientation.Horizontal)
        self.slider_y.setRange(14, 38)
        self.slider_y.setValue(cur_zy)
        self.lbl_zy_val = QLabel(f"{cur_zy} px")
        self.lbl_zy_val.setFixedWidth(48)
        self.slider_y.valueChanged.connect(self._on_zy_changed)
        zy_row.addWidget(self.slider_y)
        zy_row.addWidget(self.lbl_zy_val)
        form.addRow(app_window.tr_text("lbl_zoom_y"), zy_row)

        lat_row = QHBoxLayout()
        cur_lat = int(getattr(app_window, "audio_latency_ms", 0))
        self.slider_latency = ResettableSlider(Qt.Orientation.Horizontal, default_value=0)
        self.slider_latency.setRange(-600, 600)
        self.slider_latency.setSingleStep(5)
        self.slider_latency.setPageStep(25)
        self.slider_latency.setValue(max(-600, min(600, cur_lat)))

        self.spin_latency = QSpinBox()
        self.spin_latency.setRange(-600, 600)
        self.spin_latency.setSingleStep(5)
        self.spin_latency.setValue(max(-600, min(600, cur_lat)))
        self.spin_latency.setSuffix(app_window.tr_text("lbl_audio_latency_suffix"))
        self.spin_latency.setFixedWidth(82)

        self.slider_latency.valueChanged.connect(self.spin_latency.setValue)
        self.spin_latency.valueChanged.connect(self.slider_latency.setValue)
        self.slider_latency.valueChanged.connect(self._on_latency_changed)

        lat_row.addWidget(self.slider_latency)
        lat_row.addWidget(self.spin_latency)
        form.addRow(app_window.tr_text("lbl_audio_latency"), lat_row)

        self.lbl_latency_hint = QLabel(app_window.tr_text("lbl_audio_latency_hint"))
        self.lbl_latency_hint.setWordWrap(True)
        self.lbl_latency_hint.setStyleSheet("color: #8E96A4; font-size: 11px;")
        form.addRow("", self.lbl_latency_hint)

        layout.addLayout(form)

        buttons = QDialogButtonBox()
        btn_close = buttons.addButton(app_window.tr_text("btn_close"), QDialogButtonBox.ButtonRole.AcceptRole)
        btn_close.clicked.connect(self.accept)
        layout.addWidget(buttons)

    def _on_hole_style_changed(self):
        self.canvas.compact_holes = self.hole_style_combo.currentData()
        self.app_win._update_hole_mode_label()
        self.canvas.invalidate_cache()

    def _on_font_changed(self, font: QFont):
        self.canvas.tab_font_family = font.family()
        self.canvas.invalidate_cache()

    def _on_playhead_changed(self):
        self.canvas.playhead_mode = self.playhead_combo.currentData()
        self.canvas.progress_position = self.progress_combo.currentData()
        self.canvas.progress_width = self.progress_spin.value()
        show_progress = self.canvas.shows_progress_line
        self.progress_combo.setEnabled(show_progress)
        self.progress_spin.setEnabled(show_progress)
        self.canvas.update()

    def _on_font_size_changed(self, size: int):
        self.canvas.tab_font_size = size
        self.canvas.invalidate_cache()

    def _on_tab_h_changed(self, val: int):
        self.lbl_tab_h_val.setText(f"{val}%")
        self.canvas.tab_height_scale = val / 100.0
        self.canvas.invalidate_cache()

    def _on_zx_changed(self, val: int):
        self.lbl_zx_val.setText(str(val))
        self.app_win.slider_zoom_x.setValue(val)

    def _on_zy_changed(self, val: int):
        self.lbl_zy_val.setText(f"{val} px")
        self.app_win.slider_zoom_y.setValue(val)

    def _on_latency_changed(self, val: int):
        self.app_win.audio_latency_ms = int(val)


def _configure_page(device):
    device.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    device.setPageOrientation(QPageLayout.Orientation.Landscape)
    device.setPageMargins(QMarginsF(10, 10, 10, 10), QPageLayout.Unit.Millimeter)


def _write_pdf(path, render, printer=None):
    """Commit only a complete PDF. Return file errors, leaving render errors to the UI."""
    target = QSaveFile(path)
    if not target.open(QIODevice.OpenModeFlag.WriteOnly):
        return target.errorString()
    writer = QPdfWriter(target)
    writer.setResolution(96)
    if printer is None:
        _configure_page(writer)
    else:
        writer.setPageLayout(printer.pageLayout())
        writer.setPageRanges(printer.pageRanges())
    try:
        ok = render(writer)
    finally:
        del writer  # Finalize before committing the temporary file.
    if not ok:
        target.cancelWriting()
    elif not target.commit():
        return target.errorString()
    return None


class HarmoTabApp(QMainWindow):
    MAX_RECENT_FILES = 10

    def __init__(self, *, settings=None, start_audio=True):
        super().__init__()
        self.resize(1540, 880)
        self.setAcceptDrops(True)

        self.settings = settings if settings is not None else QSettings("HarmoTab", "Studio")
        self.translations = {k: dict(v) for k, v in BUILTIN_TRANSLATIONS.items()}
        self.current_lang = "uk"
        self.recent_files: list[str] = []
        self._load_external_translations()

        self.project = MidiProject()
        self.engine = ReliableAudioEngine(self.project, start_audio=start_audio)
        self.scroll_mode = "smooth"
        self._browsing = False
        self._smooth_anchor_ratio = 0.35
        self.audio_latency_ms = 0
        self._shown_metadata = None

        self._count_in_active = False
        self._count_in_remaining = 0
        self._count_in_beats = 0
        self._count_in_beat_ms = 0.0
        self._count_in_deadline = 0.0
        self._count_in_timer = QTimer()
        self._count_in_timer.setSingleShot(True)
        self._count_in_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._count_in_timer.timeout.connect(self._on_count_in_tick)

        self._was_maximized_before_fs = False
        self.ui_timer = QTimer()
        self.ui_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.ui_timer.setInterval(16)
        self.ui_timer.timeout.connect(self.on_tick)

        self.init_ui()
        self.load_settings()
        self.apply_language(self.current_lang)

        QApplication.instance().installEventFilter(self)
        QTimer.singleShot(50, self._init_viewport_position)

    def _get_app_dir(self) -> str:
        if getattr(sys, "frozen", False):
            return os.path.dirname(sys.executable)
        return os.path.dirname(os.path.abspath(__file__))

    def _get_lang_dirs(self) -> list[str]:
        dirs = []
        app_dir = self._get_app_dir()
        for sub in ("lang", "translations"):
            dirs.append(os.path.join(app_dir, sub))
        data_dir = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        if data_dir:
            dirs.append(os.path.join(data_dir, "lang"))
        return dirs

    def _load_external_translations(self):
        for lang_dir in self._get_lang_dirs():
            try:
                files = sorted(os.listdir(lang_dir))
            except FileNotFoundError:
                continue
            except OSError as exc:
                logging.warning("Cannot list translations: %s", exc)
                continue
            for fname in files:
                if not fname.lower().endswith(".json"):
                    continue
                code = os.path.splitext(fname)[0].lower()
                fpath = os.path.join(lang_dir, fname)
                try:
                    with open(fpath, "r", encoding="utf-8-sig") as f:
                        data = json.load(f)
                except (OSError, ValueError, RecursionError) as exc:
                    logging.warning("Cannot read translation %s: %s", fpath, exc)
                    continue
                if not isinstance(data, dict):
                    continue
                base = self.translations.setdefault(code, dict(BUILTIN_TRANSLATIONS["en"], _lang_name=code.upper()))
                for key, value in data.items():
                    if key in base and _valid_translation(BUILTIN_TRANSLATIONS["en"][key], value):
                        base[key] = value

    def export_translation_templates(self):
        data_dir = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        errors = []
        for root in dict.fromkeys((self._get_app_dir(), data_dir)):
            if not root:
                continue
            lang_dir = os.path.join(root, "lang")
            try:
                os.makedirs(lang_dir, exist_ok=True)
                for code, mapping in BUILTIN_TRANSLATIONS.items():
                    path = os.path.join(lang_dir, f"{code}.json")
                    if not os.path.isfile(path):
                        with open(path, "x", encoding="utf-8") as f:
                            json.dump(mapping, f, ensure_ascii=False, indent=2)
                break
            except OSError as exc:
                errors.append(str(exc))
        else:
            QMessageBox.warning(self, self.tr_text("lang_failed"), "\n".join(errors))
            return

        self._load_external_translations()
        self._rebuild_language_menu()
        QMessageBox.information(
            self,
            self.tr_text("lang_exported_title"),
            self.tr_text("lang_exported_msg").format(path=lang_dir)
        )
        self.canvas.setFocus()

    def tr_text(self, key: str) -> str:
        lang_dict = self.translations.get(self.current_lang, BUILTIN_TRANSLATIONS["uk"])
        return lang_dict.get(key, BUILTIN_TRANSLATIONS["uk"].get(key, key))

    def _add_recent_file(self, filepath: str):
        norm_path = os.path.abspath(filepath)
        self.recent_files = [p for p in self.recent_files if os.path.abspath(p) != norm_path]
        self.recent_files.insert(0, norm_path)
        self.recent_files = self.recent_files[:self.MAX_RECENT_FILES]
        self.settings.setValue("recent_files", self.recent_files)
        self._rebuild_file_menu()

    def _clear_recent_files(self):
        self.recent_files.clear()
        self.settings.setValue("recent_files", self.recent_files)
        self._rebuild_file_menu()

    def _open_recent_file(self, filepath: str):
        if not os.path.exists(filepath):
            QMessageBox.warning(self, self.tr_text("open_failed"), f"{self.tr_text('file_missing')}\n{filepath}")
            self.recent_files = [p for p in self.recent_files if p != filepath]
            self.settings.setValue("recent_files", self.recent_files)
            self._rebuild_file_menu()
            return
        self.load_midi_path(filepath)

    def _rebuild_file_menu(self):
        if not hasattr(self, "file_menu"):
            return
        self.file_menu.clear()

        self.act_open = QAction(self.tr_text("act_open"), self.file_menu)
        self.act_open.setShortcut(QKeySequence("Ctrl+O"))
        self.act_open.triggered.connect(self.open_file)
        self.file_menu.addAction(self.act_open)

        self.act_export_pdf = QAction(self.tr_text("act_export_pdf"), self.file_menu)
        self.act_export_pdf.setShortcut(QKeySequence("Ctrl+E"))
        self.act_export_pdf.triggered.connect(self.export_pdf_file)
        self.file_menu.addAction(self.act_export_pdf)

        self.act_print = QAction(self.tr_text("act_print"), self.file_menu)
        self.act_print.setShortcut(QKeySequence("Ctrl+P"))
        self.act_print.triggered.connect(self.print_tabs)
        self.file_menu.addAction(self.act_print)

        self.file_menu.addSeparator()

        valid_recent = [p for p in self.recent_files if os.path.exists(p)][:self.MAX_RECENT_FILES]
        if valid_recent:
            for idx, path in enumerate(valid_recent, start=1):
                fname = os.path.basename(path)
                act = QAction(f"{idx}. {fname}", self.file_menu)
                act.setToolTip(path)
                act.triggered.connect(lambda checked, p=path: self._open_recent_file(p))
                self.file_menu.addAction(act)

            self.file_menu.addSeparator()
            act_clear = QAction(self.tr_text("act_clear_recent"), self.file_menu)
            act_clear.triggered.connect(self._clear_recent_files)
            self.file_menu.addAction(act_clear)
        else:
            act_none = QAction(self.tr_text("act_recent_empty"), self.file_menu)
            act_none.setEnabled(False)
            self.file_menu.addAction(act_none)

        self.file_menu.addSeparator()

        self.act_exit = QAction(self.tr_text("act_exit"), self.file_menu)
        self.act_exit.setShortcut(QKeySequence("Ctrl+Q"))
        self.act_exit.triggered.connect(self.close)
        self.file_menu.addAction(self.act_exit)

    def _refresh_meta_label(self, *, cursor_only=False):
        if self.project.notes or self.project.lyrics:
            ms = self.canvas.playhead_ms
            num, denom = self.project.signature_at_ms(ms)
            bpm = round(self.project.tempo_map.bpm_at_ms(ms), 1)
            key_display, estimated = self.project.key_info_at_ms(ms)
            metadata = (num, denom, bpm, key_display, estimated)
            if cursor_only and self._shown_metadata == metadata:
                return
            self._shown_metadata = metadata
            if estimated:
                key_display += self.tr_text("key_auto_suffix")
            self.lbl_meta.setText(
                self.tr_text("lbl_meta").format(num=num, denom=denom, bpm=bpm, key=key_display)
            )
        else:
            self.lbl_meta.setText(self.tr_text("lbl_meta_empty"))

    def eventFilter(self, obj, event):
        etype = event.type()
        if etype == QEvent.Type.MouseButtonPress and obj in (self.canvas, self.minimap, self.karaoke_bar):
            fw = QApplication.focusWidget()
            if fw is not None and fw is not self.canvas:
                fw.clearFocus()
            self.canvas.setFocus()

        if etype not in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
            return super().eventFilter(obj, event)
        if (not isinstance(obj, QWidget) or obj.window() is not self
                or QApplication.activeModalWidget() or QApplication.activePopupWidget()):
            return super().eventFilter(obj, event)

        key, mods = event.key(), event.modifiers()
        play = key == Qt.Key.Key_Space and mods == Qt.KeyboardModifier.NoModifier
        scroll = (key in (Qt.Key.Key_Left, Qt.Key.Key_Right)
                  and mods in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier)
                  and not isinstance(obj, (QSlider, QSpinBox, QComboBox)))
        if not (play or scroll):
            return super().eventFilter(obj, event)
        event.accept()
        if etype == QEvent.Type.ShortcutOverride:
            return True
        self.canvas.setFocus()
        if play:
            if not event.isAutoRepeat():
                self.toggle_play()
        else:
            step = 0.45 if mods == Qt.KeyboardModifier.ShiftModifier else 0.14
            delta = self.canvas.get_visible_duration_ms() * step
            self.canvas.browse_to(self.canvas.view_start_ms + (delta if key == Qt.Key.Key_Right else -delta))
        return True

    def _init_viewport_position(self):
        self._sync_scrollbars()
        target_y = (ModernTabCanvas.MAX_DIATONIC - 35) * self.canvas.row_height - 120
        self.vbar.setValue(max(0, target_y))
        self.canvas.setFocus()

    def _sync_scrollbars(self, force_minimap: bool = True):
        if not hasattr(self, "hbar"):
            return

        total_ms = max(1.0, self.project.total_duration_ms + 500.0)
        vis_ms = self.canvas.get_visible_duration_ms()
        max_h_ms = max(0, int(total_ms - vis_ms * 0.5))

        # Qt scrollbars use signed 32-bit integers. Keep song time in ms.
        maximum = min(max_h_ms, 2**31 - 1)
        scale = max_h_ms / maximum if maximum else 1.0
        self._hbar_ms_per_unit = scale
        with QSignalBlocker(self.hbar):
            self.hbar.setRange(0, maximum)
            self.hbar.setPageStep(max(1, int(max(100, vis_ms * 0.85) / scale)))
            self.hbar.setSingleStep(max(1, int(max(50, vis_ms * 0.1) / scale)))
            self.hbar.setValue(min(maximum, round(self.canvas.view_start_ms / scale)))

        total_h = self.canvas.get_total_content_height()
        vis_h = max(100, self.canvas.height())
        max_v = max(0, total_h - vis_h)

        self.vbar.blockSignals(True)
        if self.vbar.maximum() != max_v:
            self.vbar.setRange(0, max_v)
            self.vbar.setPageStep(vis_h)
            self.vbar.setSingleStep(self.canvas.row_height * 2)
        # Range changes clamp the blocked scrollbar without notifying the canvas.
        if self.canvas.scroll_y > max_v:
            self.canvas.set_scroll_y(max_v)
        new_v_val = int(self.canvas.scroll_y)
        if self.vbar.value() != new_v_val:
            self.vbar.setValue(new_v_val)
        self.vbar.blockSignals(False)

        self._update_minimap_cursor(force_minimap)

    def _update_minimap_cursor(self, force_minimap=False):
        duration = max(1.0, self.project.total_duration_ms)
        mm_px = round(self.canvas.playhead_ms / duration * self.minimap.width())
        if force_minimap or getattr(self, "_last_minimap_px", -1) != mm_px:
            self._last_minimap_px = mm_px
            self.minimap.update()

    def _on_hbar_moved(self, val: int):
        target_ms = val * self._hbar_ms_per_unit
        if abs(target_ms - self.canvas.view_start_ms) >= 1.0:
            self.canvas.browse_to(target_ms)

    def _on_vbar_moved(self, val: int):
        self.canvas.set_scroll_y(val)

    def _follow_page(self, visible_ms: float, previous_ms: float = 0.0):
        c = self.canvas
        # Expanding the canvas must not postpone a turn already due on the old
        # page. When shrinking, the cursor must fit the new page immediately.
        span = min(previous_ms, visible_ms) if previous_ms else visible_ms
        if not c.view_start_ms <= c.playhead_ms < c.view_start_ms + span * 0.94:
            c.view_start_ms = max(0.0, c.playhead_ms - visible_ms * 0.04)

    def _on_canvas_resized(self, previous_ms: float):
        if (self.scroll_mode == "page" and self.ui_timer.isActive()
                and not self._browsing and not self.canvas.selecting_loop):
            # The audio clock can advance while Qt is changing the window layout.
            position = self.engine.playback_position()
            self._set_cursor_ms(position.display_ms(self.audio_latency_ms, self.project.total_duration_ms))
            self._follow_page(self.canvas.get_visible_duration_ms(), previous_ms)
        self._sync_scrollbars()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.toLocalFile().lower().endswith((".mid", ".midi", ".kar")):
                    event.acceptProposedAction()
                    return

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith((".mid", ".midi", ".kar")):
                self.load_midi_path(path)
                break

    def _rebuild_language_menu(self):
        self.lang_menu.clear()
        for code, mapping in self.translations.items():
            name = mapping.get("_lang_name", code.upper())
            act = QAction(name, self.lang_menu)
            act.setData(code)
            act.setCheckable(True)
            act.setChecked(code == self.current_lang)
            act.triggered.connect(lambda checked, c=code: self.apply_language(c))
            self.lang_group.addAction(act)
            self.lang_menu.addAction(act)

        self.lang_menu.addSeparator()
        self.act_export_lang = QAction(self.tr_text("act_export_lang"), self.lang_menu)
        self.act_export_lang.triggered.connect(self.export_translation_templates)
        self.lang_menu.addAction(self.act_export_lang)

    def init_ui(self):
        self.setStyleSheet("""
            QToolBar {
                spacing: 5px;
                padding: 4px 6px;
                background-color: #21252B;
                border-bottom: 1px solid #181A1F;
                color: #E6E6E6;
            }
            QToolBar::separator {
                width: 1px;
                background-color: #3E4451;
                margin: 3px 5px;
            }
            QToolBar QLabel {
                color: #ABB2BF;
                font-size: 12px;
            }
            QPushButton {
                background-color: #2C313A;
                color: #E6E6E6;
                border: 1px solid #3E4451;
                border-radius: 4px;
                padding: 4px 8px;
                font-size: 12px;
            }
            QPushButton:hover {
                background-color: #3A404B;
                border-color: #528BFF;
            }
            QPushButton:checked {
                background-color: #2B5B84;
                border-color: #61AFEF;
                color: #FFFFFF;
                font-weight: bold;
            }
            QPushButton:disabled {
                color: #636B78;
                background-color: #22262E;
                border-color: #2E3440;
            }
            QPushButton#PlayerTransportBtn {
                font-size: 14px;
                font-weight: bold;
                padding: 3px 0px;
                min-width: 34px;
                max-width: 34px;
            }
            QPushButton#TrackGearBtn {
                font-size: 14px;
                padding: 1px 0px;
                min-width: 26px;
                max-width: 26px;
                min-height: 22px;
                max-height: 22px;
            }
            QComboBox {
                background-color: #2C313A;
                color: #F0F0F0;
                border: 1px solid #3E4451;
                border-radius: 4px;
                padding: 3px 8px;
                font-size: 12px;
            }
            QComboBox:hover {
                border-color: #528BFF;
            }
            QComboBox QAbstractItemView {
                background-color: #21252B;
                color: #F0F0F0;
                border: 1px solid #528BFF;
                selection-background-color: #2B5B84;
                selection-color: #FFFFFF;
                outline: 0px;
                padding: 4px;
            }
            QComboBox QAbstractItemView::item {
                min-height: 24px;
                padding: 3px 8px;
            }
            QComboBox QAbstractItemView::item:hover {
                background-color: #323842;
                color: #FFFFFF;
            }
            QMenu {
                background-color: #21252B;
                color: #F0F0F0;
                border: 1px solid #528BFF;
                padding: 4px;
            }
            QMenu::item {
                padding: 5px 20px 5px 12px;
                border-radius: 3px;
            }
            QMenu::item:selected {
                background-color: #2B5B84;
                color: #FFFFFF;
            }
            QMenu::item:disabled {
                color: #636B78;
            }
            QMenu::separator {
                height: 1px;
                background: #3E4451;
                margin: 4px 6px;
            }
            QPushButton#FollowButton {
                font-size: 12px;
                font-weight: bold;
                padding: 0px 10px;
                border-radius: 0;
            }
            QScrollBar:horizontal#StudioHBar {
                background: #14161A;
                height: 16px;
                border-top: 1px solid #2C313A;
            }
            QScrollBar::handle:horizontal#StudioHBar {
                background: #2ECC71;
                min-width: 45px;
                border-radius: 6px;
                margin: 2px;
            }
            QScrollBar::handle:horizontal#StudioHBar:hover {
                background: #58D68D;
            }
            QScrollBar:vertical#StudioVBar {
                background: #14161A;
                width: 16px;
                border-left: 1px solid #2C313A;
            }
            QScrollBar::handle:vertical#StudioVBar {
                background: #3498DB;
                min-height: 45px;
                border-radius: 6px;
                margin: 2px;
            }
            QScrollBar::handle:vertical#StudioVBar:hover {
                background: #5DADE2;
            }
            QScrollBar::add-line#StudioHBar, QScrollBar::sub-line#StudioHBar,
            QScrollBar::add-line#StudioVBar, QScrollBar::sub-line#StudioVBar {
                width: 0px;
                height: 0px;
            }
        """)

        # --- Верхня панель 1 ---
        tb_main = self.main_toolbar = QToolBar()
        tb_main.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb_main)

        self.btn_file = QPushButton()
        self.btn_file.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.file_menu = QMenu(self)
        self.file_menu.setToolTipsVisible(True)
        self._rebuild_file_menu()
        self.btn_file.setMenu(self.file_menu)
        tb_main.addWidget(self.btn_file)

        self.practice_button = QPushButton()
        self.practice_button.setCheckable(True)
        self.practice_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.practice_button.toggled.connect(self._toggle_practice)
        tb_main.addWidget(self.practice_button)

        self.lbl_meta = QLabel()
        self.lbl_meta.setStyleSheet("font-weight: bold; color: #61AFEF; margin-left: 6px;")
        tb_main.addWidget(self.lbl_meta)

        left_spacer = QWidget()
        left_spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb_main.addWidget(left_spacer)

        self.btn_prev = QPushButton("⏮")
        self.btn_prev.setObjectName("PlayerTransportBtn")
        self.btn_prev.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_prev.clicked.connect(self.rewind_to_start)
        tb_main.addWidget(self.btn_prev)

        self.btn_play = QPushButton("▶")
        self.btn_play.setObjectName("PlayerTransportBtn")
        self.btn_play.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_play.clicked.connect(self.toggle_play)
        tb_main.addWidget(self.btn_play)

        self.btn_stop = QPushButton("⏹")
        self.btn_stop.setObjectName("PlayerTransportBtn")
        self.btn_stop.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_stop.clicked.connect(self.stop_playback)
        tb_main.addWidget(self.btn_stop)

        self.btn_loop = QPushButton("🔁")
        self.btn_loop.setObjectName("PlayerTransportBtn")
        self.btn_loop.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_loop.setCheckable(True)
        tb_main.addWidget(self.btn_loop)

        self.loop_mode_combo = QComboBox()
        self.loop_mode_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.loop_mode_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.loop_mode_combo.addItems(["", ""])
        tb_main.addWidget(self.loop_mode_combo)

        self.btn_count_in = QPushButton("123")
        self.btn_count_in.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_count_in.setCheckable(True)
        self.btn_count_in.toggled.connect(self._on_count_in_toggled)
        self.btn_count_in.setFixedWidth(38)
        tb_main.addWidget(self.btn_count_in)

        self.btn_metronome = QPushButton("⏱")
        self.btn_metronome.setObjectName("PlayerTransportBtn")
        self.btn_metronome.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_metronome.setCheckable(True)
        self.btn_metronome.toggled.connect(self.on_metronome_toggled)
        tb_main.addWidget(self.btn_metronome)

        tb_main.addSeparator()

        self.lbl_speed = QLabel()
        self.lbl_speed.setFixedWidth(82)
        tb_main.addWidget(self.lbl_speed)

        self.slider_speed = ResettableSlider(Qt.Orientation.Horizontal, default_value=100)
        self.slider_speed.setFixedWidth(95)
        self.slider_speed.setRange(25, 175)
        self.slider_speed.setValue(100)
        self.slider_speed.valueChanged.connect(self.on_speed_changed)
        tb_main.addWidget(self.slider_speed)

        right_spacer = QWidget()
        right_spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb_main.addWidget(right_spacer)

        self.btn_toggle_tracks = QPushButton()
        self.btn_toggle_tracks.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_toggle_tracks.setCheckable(True)
        self.btn_toggle_tracks.setChecked(True)
        self.btn_toggle_tracks.toggled.connect(self.toggle_tracks_panel)
        tb_main.addWidget(self.btn_toggle_tracks)

        self.btn_fullscreen = QPushButton("⛶")
        self.btn_fullscreen.setObjectName("PlayerTransportBtn")
        self.btn_fullscreen.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_fullscreen.setCheckable(True)
        self.btn_fullscreen.toggled.connect(self.toggle_fullscreen)
        tb_main.addWidget(self.btn_fullscreen)

        # Reuse the transport widgets and their state in both layouts.
        normal_only = (self.btn_file, self.lbl_meta, self.btn_prev, self.btn_metronome,
                       self.btn_toggle_tracks, self.btn_fullscreen)
        self._normal_actions = [a for a in tb_main.actions() if tb_main.widgetForAction(a) in normal_only]

        # Toolbar overflow hides buttons and disables their widget shortcuts.
        self.tracks_shortcut = QShortcut(QKeySequence("Tab"), self)
        self.tracks_shortcut.setAutoRepeat(False)
        self.tracks_shortcut.activated.connect(self.btn_toggle_tracks.click)
        for key, button in (("F8", self.practice_button), ("F11", self.btn_fullscreen)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(button.click)

        # --- Верхня панель 2 ---
        self.addToolBarBreak(Qt.ToolBarArea.TopToolBarArea)
        tb_view = self.view_toolbar = QToolBar()
        tb_view.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb_view)

        self.lbl_harp = QLabel()
        tb_view.addWidget(self.lbl_harp)
        self.harp_combo = QComboBox()
        self.harp_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.harp_combo.addItems(HarmonicaMapper.HARP_TYPES)
        self.harp_combo.currentTextChanged.connect(self.on_harp_changed)
        tb_view.addWidget(self.harp_combo)

        self.key_combo = QComboBox()
        self.key_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for index, (key, shift) in enumerate(HarmonicaMapper.KEY_SHIFTS.items()):
            self.key_combo.addItem(key)
            note = HarmonicaMapper.midi_to_note_name(60 + shift, key in HarmonicaMapper.FLAT_KEYS)
            self.key_combo.setItemData(index, f"+1 = {note}", Qt.ItemDataRole.ToolTipRole)
        self.key_combo.currentTextChanged.connect(self.on_key_changed)
        tb_view.addWidget(self.key_combo)

        self.lbl_midi_out = QLabel()
        tb_view.addWidget(self.lbl_midi_out)
        self.midi_out_combo = MidiOutputComboBox()
        self.midi_out_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.midi_out_combo.setMinimumWidth(155)
        self.midi_out_combo.setMaximumWidth(230)
        self._populate_midi_out_combo()
        self.midi_out_combo.about_to_open.connect(self._populate_midi_out_combo)
        self.midi_out_combo.currentIndexChanged.connect(self.on_midi_out_changed)
        tb_view.addWidget(self.midi_out_combo)

        tb_view.addSeparator()

        self.lbl_tab_view = QLabel()
        tb_view.addWidget(self.lbl_tab_view)
        self.tab_display_combo = QComboBox()
        self.tab_display_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tab_display_combo.addItem("", "holes")
        self.tab_display_combo.addItem("", "notes")
        self.tab_display_combo.currentIndexChanged.connect(self.on_tab_display_mode_changed)
        tb_view.addWidget(self.tab_display_combo)

        self.lbl_color = QLabel()
        tb_view.addWidget(self.lbl_color)
        self.color_mode_combo = QComboBox()
        self.color_mode_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.color_mode_combo.addItem("", "track")
        self.color_mode_combo.addItem("", "action")
        self.color_mode_combo.currentIndexChanged.connect(self.on_color_mode_changed)
        tb_view.addWidget(self.color_mode_combo)

        self.lbl_scroll = QLabel()
        tb_view.addWidget(self.lbl_scroll)
        self.scroll_mode_combo = QComboBox()
        self.scroll_mode_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll_mode_combo.addItem("", "smooth")
        self.scroll_mode_combo.addItem("", "page")
        self.scroll_mode_combo.addItem("", "off")
        self.scroll_mode_combo.currentIndexChanged.connect(self.on_scroll_mode_changed)
        tb_view.addWidget(self.scroll_mode_combo)

        tb_view.addSeparator()

        self.lbl_toolbar_zx = QLabel("X:")
        self.lbl_toolbar_zx.setStyleSheet("font-weight: bold; color: #2ECC71;")
        tb_view.addWidget(self.lbl_toolbar_zx)

        self.slider_zoom_x = ResettableSlider(Qt.Orientation.Horizontal, default_value=9)
        self.slider_zoom_x.setFixedWidth(78)
        self.slider_zoom_x.setRange(3, 35)
        self.slider_zoom_x.setValue(9)
        self.slider_zoom_x.valueChanged.connect(self.on_zoom_x)
        tb_view.addWidget(self.slider_zoom_x)

        self.lbl_toolbar_zy = QLabel("Y:")
        self.lbl_toolbar_zy.setStyleSheet("font-weight: bold; color: #3498DB; margin-left: 4px;")
        tb_view.addWidget(self.lbl_toolbar_zy)

        self.slider_zoom_y = ResettableSlider(Qt.Orientation.Horizontal, default_value=22)
        self.slider_zoom_y.setFixedWidth(78)
        self.slider_zoom_y.setRange(14, 38)
        self.slider_zoom_y.setValue(22)
        self.slider_zoom_y.valueChanged.connect(self.on_zoom_y)
        tb_view.addWidget(self.slider_zoom_y)

        tb_view.addSeparator()

        self.btn_tools = QPushButton()
        self.btn_tools.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        tools_menu = QMenu(self)
        self.transpose_menu = tools_menu.addMenu("")

        self.act_all_up = QAction(self)
        self.act_all_up.setShortcut(QKeySequence("Ctrl+U"))
        self.act_all_up.triggered.connect(lambda: self.transpose_scope(1, "all"))
        self.transpose_menu.addAction(self.act_all_up)

        self.act_all_down = QAction(self)
        self.act_all_down.setShortcut(QKeySequence("Ctrl+D"))
        self.act_all_down.triggered.connect(lambda: self.transpose_scope(-1, "all"))
        self.transpose_menu.addAction(self.act_all_down)

        self.transpose_menu.addSeparator()

        self.act_all_oct_up = QAction(self)
        self.act_all_oct_up.setShortcut(QKeySequence("Alt+Shift+U"))
        self.act_all_oct_up.triggered.connect(lambda: self.transpose_scope(12, "all"))
        self.transpose_menu.addAction(self.act_all_oct_up)

        self.act_all_oct_down = QAction(self)
        self.act_all_oct_down.setShortcut(QKeySequence("Alt+Shift+D"))
        self.act_all_oct_down.triggered.connect(lambda: self.transpose_scope(-12, "all"))
        self.transpose_menu.addAction(self.act_all_oct_down)

        self.transpose_menu.addSeparator()

        self.act_vis_oct_up = QAction(self)
        self.act_vis_oct_up.setShortcut(QKeySequence("Alt+U"))
        self.act_vis_oct_up.triggered.connect(lambda: self.transpose_scope(12, "visible"))
        self.transpose_menu.addAction(self.act_vis_oct_up)

        self.act_vis_oct_down = QAction(self)
        self.act_vis_oct_down.setShortcut(QKeySequence("Alt+D"))
        self.act_vis_oct_down.triggered.connect(lambda: self.transpose_scope(-12, "visible"))
        self.transpose_menu.addAction(self.act_vis_oct_down)

        self.transpose_menu.addSeparator()

        self.act_sel_oct_up = QAction(self)
        self.act_sel_oct_up.triggered.connect(lambda: self.transpose_scope(12, "selected"))
        self.transpose_menu.addAction(self.act_sel_oct_up)

        self.act_sel_oct_down = QAction(self)
        self.act_sel_oct_down.triggered.connect(lambda: self.transpose_scope(-12, "selected"))
        self.transpose_menu.addAction(self.act_sel_oct_down)

        self.transpose_menu.addSeparator()

        self.act_undo_transpose = QAction(self)
        self.act_undo_transpose.setShortcut(QKeySequence("Ctrl+Z"))
        self.act_undo_transpose.setEnabled(False)
        self.act_undo_transpose.triggered.connect(self.undo_last_transpose)
        self.transpose_menu.addAction(self.act_undo_transpose)

        self.act_tr_reset = QAction(self)
        self.act_tr_reset.triggered.connect(self.reset_all_transpose)
        self.transpose_menu.addAction(self.act_tr_reset)

        tools_menu.addSeparator()
        self.acc_menu = tools_menu.addMenu("")
        acc_group = QActionGroup(self)
        acc_group.setExclusive(True)
        self.acc_actions = {}
        for mode_id, tr_key in (("auto", "acc_auto"), ("flats", "acc_flats"), ("sharps", "acc_sharps")):
            act = QAction(self)
            act.setCheckable(True)
            act.setChecked(mode_id == "auto")
            act.triggered.connect(lambda checked, m=mode_id: self.on_accidental_mode_changed(m))
            acc_group.addAction(act)
            self.acc_menu.addAction(act)
            self.acc_actions[mode_id] = (act, tr_key)

        tools_menu.addSeparator()
        self.act_clear_loop = QAction(self)
        self.act_clear_loop.triggered.connect(lambda: self.canvas.clear_loop())
        tools_menu.addAction(self.act_clear_loop)

        tools_menu.addSeparator()
        self.lang_menu = tools_menu.addMenu("")
        self.lang_group = QActionGroup(self.lang_menu)
        self._rebuild_language_menu()

        self.btn_tools.setMenu(tools_menu)
        tb_view.addWidget(self.btn_tools)
        # A toolbar can move its menu button into overflow on smaller screens.
        # Keep the same shortcuts active for the whole main window.
        self.addActions([action for action in self.transpose_menu.actions() if not action.shortcut().isEmpty()])

        self.btn_undo_tr = QPushButton("↩")
        self.btn_undo_tr.setObjectName("PlayerTransportBtn")
        self.btn_undo_tr.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_undo_tr.setEnabled(False)
        self.btn_undo_tr.clicked.connect(self.undo_last_transpose)
        tb_view.addWidget(self.btn_undo_tr)

        tb_view.addSeparator()

        self.btn_colors = QPushButton()
        self.btn_colors.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        color_menu = QMenu(self)
        self.theme_actions = {}
        color_items = [
            ("theme_bg", "bg"),
            ("theme_staff", "staff_line"),
            ("theme_ledger", "ledger_line"),
            ("theme_bar", "bar_line"),
            ("theme_blow", "blow"),
            ("theme_draw", "draw"),
            ("theme_bend", "draw_bend"),
            ("theme_blow_slide", "blow_slide"),
            ("theme_draw_slide", "draw_slide"),
            ("theme_playhead", "playhead"),
            ("theme_played_tabs", "played_tabs"),
        ]
        for tr_key, theme_key in color_items:
            act = QAction(self)
            act.triggered.connect(lambda checked, k=theme_key: self.pick_theme_color(k))
            color_menu.addAction(act)
            self.theme_actions[tr_key] = act

        color_menu.addSeparator()
        self.act_dark = QAction(self)
        self.act_dark.triggered.connect(lambda: self.apply_preset("dark"))
        self.act_classic = QAction(self)
        self.act_classic.triggered.connect(lambda: self.apply_preset("classic"))
        color_menu.addAction(self.act_dark)
        color_menu.addAction(self.act_classic)
        self.btn_colors.setMenu(color_menu)
        tb_view.addWidget(self.btn_colors)

        self.btn_appearance = QPushButton()
        self.btn_appearance.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_appearance.clicked.connect(self.open_appearance_dialog)
        tb_view.addWidget(self.btn_appearance)

        # --- Центральна зона ---
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(4, 4, 4, 4)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)

        self.track_box = QGroupBox()
        track_layout = QVBoxLayout(self.track_box)

        btn_row1 = QHBoxLayout()
        self.btn_show_all = QPushButton()
        self.btn_show_all.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_show_all.clicked.connect(lambda: self.set_column_state(0, True))
        self.btn_show_none = QPushButton()
        self.btn_show_none.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_show_none.clicked.connect(lambda: self.set_column_state(0, False))
        btn_row1.addWidget(self.btn_show_all)
        btn_row1.addWidget(self.btn_show_none)
        track_layout.addLayout(btn_row1)

        btn_row2 = QHBoxLayout()
        self.btn_play_all = QPushButton()
        self.btn_play_all.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_play_all.clicked.connect(lambda: self.set_column_state(1, True))
        self.btn_play_none = QPushButton()
        self.btn_play_none.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_play_none.clicked.connect(lambda: self.set_column_state(1, False))
        btn_row2.addWidget(self.btn_play_all)
        btn_row2.addWidget(self.btn_play_none)
        track_layout.addLayout(btn_row2)

        self.track_table = QTableWidget(0, 5)
        self.track_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.track_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.track_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.track_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.track_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.track_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.track_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.track_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.track_table.verticalHeader().setVisible(False)
        self.track_table.itemChanged.connect(self.on_track_table_changed)
        self.track_table.cellClicked.connect(self.on_track_cell_clicked)
        self.track_table.cellDoubleClicked.connect(self.on_track_cell_double_clicked)
        track_layout.addWidget(self.track_table)
        self.track_box.setMinimumWidth(280)
        self.track_box.setMaximumWidth(340)

        canvas_container = QWidget()
        grid = QGridLayout(canvas_container)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(0)

        self.canvas = ModernTabCanvas(self.project)
        self.canvas.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.canvas.seek_requested.connect(self.on_canvas_seek)
        self.canvas.viewport_changed.connect(self._sync_scrollbars)
        self.canvas.viewport_resized.connect(self._on_canvas_resized)

        self.vbar = QScrollBar(Qt.Orientation.Vertical)
        self.vbar.setObjectName("StudioVBar")
        self.vbar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.vbar.valueChanged.connect(self._on_vbar_moved)

        self.karaoke_bar = KaraokeBarWidget(self.project)
        self.karaoke_bar.setVisible(False)

        self._hbar_ms_per_unit = 1.0
        self.hbar = QScrollBar(Qt.Orientation.Horizontal)
        self.hbar.setObjectName("StudioHBar")
        self.hbar.setFixedHeight(20)
        self.hbar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.hbar.valueChanged.connect(self._on_hbar_moved)

        self.minimap = TimelineMinimapBar(self.project, self.canvas)
        self.minimap.seek_requested.connect(self.on_minimap_seek)
        self.canvas.loop_changed.connect(self._refresh_selection)
        self.canvas.loop_preview.connect(self._refresh_selection)
        self.canvas.loop_changed.connect(self._sync_repeat)
        self.loop_mode_combo.currentIndexChanged.connect(self.on_loop_mode_changed)
        self.btn_loop.toggled.connect(self._sync_repeat)

        grid.addWidget(self.canvas, 0, 0)
        grid.addWidget(self.vbar, 0, 1)
        grid.addWidget(self.karaoke_bar, 1, 0, 1, 2)
        self.follow_button = QPushButton()
        self.follow_button.setObjectName("FollowButton")
        self.follow_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.follow_button.setCheckable(True)
        self.follow_button.setEnabled(False)
        self.follow_button.setFixedHeight(self.hbar.height())
        self.follow_button.clicked.connect(self.show_playhead)
        self.canvas.browsed.connect(self._begin_browse)
        follow = QShortcut(QKeySequence("Ctrl+Home"), self)
        follow.setAutoRepeat(False)
        follow.activated.connect(self.show_playhead)
        navigation = QHBoxLayout()
        navigation.setSpacing(0)
        # Keep the caption stationary and accessible when a loop scrolls off screen.
        self.selection_caption = QLabel()
        self.selection_caption.setStyleSheet("background: #145C49; color: white; padding: 0 5px; font: bold 12px;")
        self.clear_selection = QPushButton("×")
        self.clear_selection.setFixedSize(24, self.hbar.height())
        self.clear_selection.setStyleSheet("padding: 0; border-radius: 0; font: bold 14px;")
        self.clear_selection.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clear_selection.clicked.connect(self.canvas.clear_loop)
        navigation.addWidget(self.selection_caption)
        navigation.addWidget(self.clear_selection)
        navigation.addWidget(self.hbar, 1)
        navigation.addWidget(self.follow_button)
        grid.addLayout(navigation, 2, 0, 1, 2)
        grid.addWidget(self.minimap, 3, 0, 1, 2)
        grid.setRowStretch(0, 1)
        grid.setColumnStretch(0, 1)

        self.splitter.addWidget(self.track_box)
        self.splitter.addWidget(canvas_container)
        self.splitter.setStretchFactor(1, 1)

        main_layout.addWidget(self.splitter)

    def apply_language(self, lang_code: str):
        if lang_code not in self.translations:
            lang_code = "uk"
        self.current_lang = lang_code

        self.setWindowTitle(self.tr_text("window_title"))
        self.main_toolbar.setWindowTitle(self.tr_text("main_toolbar"))
        self._update_practice_label()
        self.view_toolbar.setWindowTitle(self.tr_text("view_toolbar"))
        self.btn_file.setText(self.tr_text("btn_file"))
        self.btn_file.setToolTip(self.tr_text("btn_file_tip"))
        self._rebuild_file_menu()

        self.btn_prev.setToolTip(self.tr_text("btn_prev_tip"))
        self.btn_play.setToolTip(self.tr_text("btn_play_tip"))
        self.btn_stop.setToolTip(self.tr_text("btn_stop_tip"))
        self.btn_loop.setToolTip(self.tr_text("btn_loop_tip"))
        self.loop_mode_combo.setItemText(0, self.tr_text("loop_beats"))
        self.loop_mode_combo.setItemText(1, self.tr_text("loop_free"))
        self.loop_mode_combo.setToolTip(self.tr_text("loop_mode_tip"))
        self.btn_count_in.setToolTip(self.tr_text("btn_count_in_tip"))
        self.btn_metronome.setToolTip(self.tr_text("btn_metronome_tip"))

        self.lbl_speed.setText(self.tr_text("lbl_speed").format(val=self.slider_speed.value()))
        self.slider_speed.setToolTip(self.tr_text("slider_speed_tip"))

        self.lbl_scroll.setText(self.tr_text("lbl_scroll"))
        self.scroll_mode_combo.setItemText(0, self.tr_text("scroll_smooth"))
        self.scroll_mode_combo.setItemText(1, self.tr_text("scroll_page"))
        self.scroll_mode_combo.setItemText(2, self.tr_text("scroll_off"))

        self.slider_zoom_x.setToolTip(self.tr_text("zoom_x_tip"))
        self.slider_zoom_y.setToolTip(self.tr_text("zoom_y_tip"))

        self.lbl_harp.setText(self.tr_text("lbl_harp"))
        self.key_combo.setToolTip(self.tr_text("key_tip"))
        self.lbl_midi_out.setText(self.tr_text("lbl_midi_out"))
        self.midi_out_combo.setToolTip(self.tr_text("midi_out_tip"))
        self._translate_output_labels()

        self.btn_tools.setText(self.tr_text("btn_tools"))
        self.transpose_menu.setTitle(self.tr_text("menu_transpose"))
        self.acc_menu.setTitle(self.tr_text("menu_accidentals"))
        for mode_id, (act, tr_key) in self.acc_actions.items():
            act.setText(self.tr_text(tr_key))
            act.setChecked(self.canvas.accidental_mode == mode_id)
        self.lang_menu.setTitle(self.tr_text("menu_language"))
        self.act_all_up.setText(self.tr_text("act_all_up"))
        self.act_all_down.setText(self.tr_text("act_all_down"))
        self.act_all_oct_up.setText(self.tr_text("act_all_oct_up"))
        self.act_all_oct_down.setText(self.tr_text("act_all_oct_down"))
        self.act_vis_oct_up.setText(self.tr_text("act_vis_oct_up"))
        self.act_vis_oct_down.setText(self.tr_text("act_vis_oct_down"))
        self.act_sel_oct_up.setText(self.tr_text("act_sel_oct_up"))
        self.act_sel_oct_down.setText(self.tr_text("act_sel_oct_down"))
        self.act_undo_transpose.setText(self.tr_text("act_undo_transpose"))
        self.btn_undo_tr.setToolTip(self.tr_text("act_undo_transpose"))
        self.act_tr_reset.setText(self.tr_text("act_tr_reset"))
        self.act_clear_loop.setText(self.tr_text("act_clear_loop"))
        self.act_export_lang.setText(self.tr_text("act_export_lang"))
        for action in self.lang_group.actions():
            action.setChecked(action.data() == lang_code)

        self.follow_button.setText(self.tr_text("follow"))
        self._set_browsing(self._browsing)
        self.btn_toggle_tracks.setText(self.tr_text("btn_tracks"))
        self.btn_toggle_tracks.setToolTip(self.tr_text("btn_tracks_tip"))
        self.btn_appearance.setText(self.tr_text("btn_appearance"))
        self.btn_appearance.setToolTip(self.tr_text("btn_appearance_tip"))
        self.btn_fullscreen.setToolTip(self.tr_text("btn_fullscreen_tip"))

        self._refresh_meta_label()

        self.lbl_tab_view.setText(self.tr_text("lbl_tab_view"))
        self._update_hole_mode_label()
        self.tab_display_combo.setItemText(1, self.tr_text("view_notes"))

        self.lbl_color.setText(self.tr_text("lbl_color"))
        self.color_mode_combo.setItemText(0, self.tr_text("color_track"))
        self.color_mode_combo.setItemText(1, self.tr_text("color_action"))

        self.btn_colors.setText(self.tr_text("btn_theme"))
        for tr_key, act in self.theme_actions.items():
            act.setText(self.tr_text(tr_key))
        self.act_dark.setText(self.tr_text("preset_dark"))
        self.act_classic.setText(self.tr_text("preset_classic"))

        self.track_box.setTitle(self.tr_text("group_tracks"))
        self.btn_show_all.setText(self.tr_text("btn_show_all"))
        self.btn_show_none.setText(self.tr_text("btn_show_none"))
        self.btn_play_all.setText(self.tr_text("btn_play_all"))
        self.btn_play_none.setText(self.tr_text("btn_play_none"))
        self.track_table.setHorizontalHeaderLabels(["👁", "🔊", "🎨", self.tr_text("col_track"), "⚙"])
        self.track_table.setToolTip(self.tr_text("track_hint"))
        for row in range(self.track_table.rowCount()):
            self.track_table.item(row, 2).setToolTip(self.tr_text("dlg_color_track"))
            self.track_table.cellWidget(row, 4).setToolTip(self.tr_text("track_gear_tip"))

        self.canvas.bar_label_prefix = self.tr_text("bar_prefix")
        self.clear_selection.setToolTip(self.tr_text("act_clear_loop"))
        self.clear_selection.setAccessibleName(self.tr_text("act_clear_loop"))
        self._refresh_selection()
        self.canvas.empty_hint_text = self.tr_text("empty_hint")
        self.canvas.update()
        self.canvas.setFocus()

    def save_settings(self):
        s = self.settings
        s.setValue("geometry", self.saveGeometry())
        s.setValue("language", self.current_lang)
        s.setValue("recent_files", self.recent_files)
        s.setValue("harp_type", self.harp_combo.currentText())
        s.setValue("harp_key", self.key_combo.currentText())
        s.setValue("midi_out_device", self.midi_out_combo.currentData() or "auto")
        s.setValue("scroll_mode", self.scroll_mode_combo.currentData())
        s.setValue("tab_display_mode", self.tab_display_combo.currentData())
        s.setValue("compact_holes", self.canvas.compact_holes)
        s.setValue("playhead_mode", self.canvas.playhead_mode)
        s.setValue("progress_position", self.canvas.progress_position)
        s.setValue("progress_width", self.canvas.progress_width)
        s.setValue("accidental_mode", self.canvas.accidental_mode)
        s.setValue("color_mode", self.color_mode_combo.currentData())
        s.setValue("font_family", self.canvas.tab_font_family)
        s.setValue("font_size", self.canvas.tab_font_size)
        s.setValue("tab_height_scale", int(round(self.canvas.tab_height_scale * 100)))
        s.setValue("zoom_x", self.slider_zoom_x.value())
        s.setValue("zoom_y", self.slider_zoom_y.value())
        s.setValue("audio_latency_ms", int(self.audio_latency_ms))
        s.setValue("loop_enabled", self.btn_loop.isChecked())
        s.setValue("snap_to_beats", self.canvas.snap_to_beats)
        s.setValue("count_in_enabled", self.btn_count_in.isChecked())
        s.setValue("metronome_enabled", self.btn_metronome.isChecked())
        s.setValue("tracks_visible", self.btn_toggle_tracks.isChecked())
        for k, col in self.canvas.theme.items():
            s.setValue(f"theme/{k}", col.name())

    def load_settings(self):
        s = self.settings
        # INI profiles can contain either native Qt values or their text form.
        def text(key, default=""):
            value = s.value(key)
            return value if isinstance(value, str) and value.strip() else default

        def flag(key, default):
            value = str(s.value(key)).strip().lower()
            return {"true": True, "1": True, "false": False, "0": False}.get(value, default)

        def number(key, default, low, high):
            try:
                value = int(str(s.value(key, default)))
            except ValueError:
                return default
            return max(low, min(high, value))

        geom = s.value("geometry")
        if isinstance(geom, QByteArray):
            self.restoreGeometry(geom)

        lang = text("language", "uk")
        if lang in self.translations:
            self.current_lang = lang

        raw_recent = s.value("recent_files", [])
        if isinstance(raw_recent, str):
            raw_recent = [raw_recent]
        if isinstance(raw_recent, list):
            paths = (path for path in raw_recent if isinstance(path, str) and path.strip() and "\0" not in path)
            self.recent_files = list(dict.fromkeys(paths))[:self.MAX_RECENT_FILES]

        harp = text("harp_type")
        if harp and self.harp_combo.findText(harp) >= 0:
            self.harp_combo.setCurrentText(harp)

        key = text("harp_key")
        if key and self.key_combo.findText(key) >= 0:
            self.key_combo.setCurrentText(key)

        saved_out = text("midi_out_device", "auto")
        if saved_out and saved_out != "none":
            out_idx = self.midi_out_combo.findData(saved_out)
            if out_idx >= 0:
                self.midi_out_combo.setCurrentIndex(out_idx)
            elif saved_out != "auto":
                self.engine.set_output_device(saved_out)
                self._populate_midi_out_combo()

        sm = text("scroll_mode", "smooth")
        idx = self.scroll_mode_combo.findData(sm)
        if idx >= 0:
            self.scroll_mode_combo.setCurrentIndex(idx)

        self.canvas.compact_holes = flag("compact_holes", False)
        mode = text("playhead_mode")
        self.canvas.playhead_mode = mode if mode in self.canvas.PLAYHEAD_MODES else "vertical"
        position = text("progress_position")
        self.canvas.progress_position = position if position in self.canvas.PROGRESS_POSITIONS else "below"
        self.canvas.progress_width = number("progress_width", 3, 2, 5)

        tdm = text("tab_display_mode", "holes")
        idx = self.tab_display_combo.findData(tdm)
        if idx >= 0:
            self.tab_display_combo.setCurrentIndex(idx)
        else:
            self.tab_display_combo.setCurrentIndex(0)

        cm = text("color_mode", "track")
        idx = self.color_mode_combo.findData(cm)
        if idx >= 0:
            self.color_mode_combo.setCurrentIndex(idx)

        acc_mode = text("accidental_mode", "auto")
        if acc_mode in ("auto", "flats", "sharps"):
            self.canvas.accidental_mode = acc_mode
            if acc_mode in self.acc_actions:
                self.acc_actions[acc_mode][0].setChecked(True)

        self.canvas.tab_font_family = text("font_family", "JetBrains Mono")
        self.canvas.tab_font_size = number("font_size", 12, 8, 30)
        self.canvas.tab_height_scale = number("tab_height_scale", 112, 80, 240) / 100
        for slider, key in ((self.slider_zoom_x, "zoom_x"), (self.slider_zoom_y, "zoom_y")):
            slider.setValue(number(key, slider.default_value, slider.minimum(), slider.maximum()))
        self.audio_latency_ms = number("audio_latency_ms", 0, -600, 600)

        self.btn_loop.setChecked(flag("loop_enabled", False))
        self.loop_mode_combo.setCurrentIndex(0 if flag("snap_to_beats", True) else 1)
        self.btn_count_in.setChecked(flag("count_in_enabled", False))
        self.btn_metronome.setChecked(flag("metronome_enabled", False))
        self.btn_toggle_tracks.setChecked(flag("tracks_visible", True))

        # Older profiles shared one slide color. Keep it for blows on upgrade.
        if not s.contains("theme/blow_slide"):
            previous = QColor(text("theme/slide", ""))
            if previous.isValid():
                if previous == self.canvas.theme["draw_slide"]:
                    self.canvas.theme["draw_slide"] = self.canvas.theme["blow_slide"]
                self.canvas.theme["blow_slide"] = previous

        for k in list(self.canvas.theme.keys()):
            hex_val = text(f"theme/{k}")
            if hex_val and QColor(hex_val).isValid():
                self.canvas.theme[k] = QColor(hex_val)

        self.canvas.invalidate_cache()
        self.canvas.setFocus()

    def open_appearance_dialog(self):
        dlg = AppearanceSettingsDialog(self)
        dlg.exec()
        dlg.deleteLater()
        self.canvas.setFocus()

    def open_track_settings_dialog(self, track_idx: int):
        dlg = TrackSettingsDialog(self, track_idx)
        dlg.exec()
        dlg.deleteLater()
        self.canvas.setFocus()

    def _update_practice_label(self):
        button = self.practice_button
        active = button.isChecked()
        # The :checked stylesheet paints bold text but sizeHint uses the widget font.
        font = button.font()
        font.setBold(active)
        button.setFont(font)
        button.setText(self.tr_text("practice_exit" if active else "practice"))
        button.setMinimumWidth(button.sizeHint().width())
        button.setToolTip(self.tr_text("practice_tip"))

    def _toggle_practice(self, active: bool):
        if active:
            self._previous_bars = (not self.main_toolbar.isHidden(), not self.view_toolbar.isHidden())
        transport, settings = (True, False) if active else self._previous_bars
        self.main_toolbar.setVisible(transport)
        self.view_toolbar.setVisible(settings)
        for action in self._normal_actions:
            action.setVisible(not active)
        self.tracks_shortcut.setEnabled(not active)
        self.toggle_tracks_panel(self.btn_toggle_tracks.isChecked())
        self._update_practice_label()
        self.canvas.setFocus()

    def toggle_tracks_panel(self, visible: bool):
        self.track_box.setVisible(visible and not self.practice_button.isChecked())

    def toggle_fullscreen(self, full: bool):
        QTimer.singleShot(0, lambda: self._apply_fullscreen_state(full))

    def _apply_fullscreen_state(self, full: bool):
        if full:
            if not self.isFullScreen():
                self._was_maximized_before_fs = self.isMaximized()
                self.showFullScreen()
        else:
            if self.isFullScreen():
                if self._was_maximized_before_fs:
                    self.showMaximized()
                else:
                    self.showNormal()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            is_fs = self.isFullScreen()
            if hasattr(self, "btn_fullscreen") and self.btn_fullscreen.isChecked() != is_fs:
                self.btn_fullscreen.blockSignals(True)
                self.btn_fullscreen.setChecked(is_fs)
                self.btn_fullscreen.blockSignals(False)

    def on_loop_mode_changed(self, index):
        self.canvas.snap_to_beats = index == 0
        self.canvas.setFocus()

    def on_scroll_mode_changed(self):
        self.scroll_mode = self.scroll_mode_combo.currentData()
        self._set_browsing(False)
        self.canvas.setFocus()

    def on_metronome_toggled(self, checked: bool):
        self.engine.metronome_enabled = checked
        self.canvas.setFocus()

    def _update_hole_mode_label(self):
        key = "view_holes_compact" if self.canvas.compact_holes else "view_holes"
        self.tab_display_combo.setItemText(0, self.tr_text(key))

    def on_tab_display_mode_changed(self):
        self.canvas.tab_display_mode = self.tab_display_combo.currentData()
        self.canvas.invalidate_cache()
        self.canvas.setFocus()

    def on_accidental_mode_changed(self, mode: str):
        self.canvas.accidental_mode = mode
        self.canvas.invalidate_cache()
        self.canvas.setFocus()

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, self.tr_text("dlg_open_title"), "", "MIDI/Karaoke (*.mid *.midi *.kar)"
        )
        if path:
            self.load_midi_path(path)
        self.canvas.setFocus()

    def _update_undo_transpose_state(self):
        has_hist = len(self.project.transpose_history) > 0
        self.act_undo_transpose.setEnabled(has_hist)
        self.btn_undo_tr.setEnabled(has_hist)

    def load_midi_path(self, path: str):
        try:
            candidate = MidiProject.from_file(path)
        except (OSError, EOFError, ValueError, IndexError, KeyError) as exc:
            reason = "file_invalid"
            if isinstance(exc, FileNotFoundError):
                reason = "file_missing"
            elif isinstance(exc, PermissionError):
                reason = "file_denied"
            elif isinstance(exc, EOFError):
                reason = "file_incomplete"
            detail = f"\n{exc}" if str(exc) else ""
            QMessageBox.warning(self, self.tr_text("open_failed"), f"{self.tr_text(reason)}\n{path}{detail}")
            return
        self.stop_playback()
        self.project.replace_with(candidate)
        self.canvas.clear_loop()
        self.canvas.set_highlighted_track(None)
        self.canvas.invalidate_cache()
        self._add_recent_file(path)
        self._update_undo_transpose_state()
        self._refresh_meta_label()

        has_lyrics = len(self.project.lyrics) > 0
        self.karaoke_bar.setVisible(has_lyrics)
        self.karaoke_bar.set_time_ms(0.0)
        self.karaoke_bar.update()

        self.track_table.blockSignals(True)
        self.track_table.setRowCount(0)
        for row, (t_idx, name) in enumerate(self.project.tracks_info.items()):
            self.track_table.insertRow(row)

            chk_vis = QTableWidgetItem()
            chk_vis.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            chk_vis.setCheckState(Qt.CheckState.Checked)
            chk_vis.setData(Qt.ItemDataRole.UserRole, t_idx)

            chk_aud = QTableWidgetItem()
            chk_aud.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            chk_aud.setCheckState(Qt.CheckState.Checked)
            chk_aud.setData(Qt.ItemDataRole.UserRole, t_idx)

            color_cell = QTableWidgetItem("  ■  ")
            color_cell.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            color_cell.setData(Qt.ItemDataRole.UserRole, t_idx)
            color_cell.setForeground(QBrush(self.project.track_colors[t_idx]))
            color_cell.setToolTip(self.tr_text("dlg_color_track"))

            lbl_name = QTableWidgetItem(f"[{t_idx}] {name}")
            lbl_name.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            lbl_name.setData(Qt.ItemDataRole.UserRole, t_idx)

            gear_btn = QPushButton("⚙")
            gear_btn.setObjectName("TrackGearBtn")
            gear_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            gear_btn.setToolTip(self.tr_text("track_gear_tip"))
            gear_btn.clicked.connect(lambda checked, tr=t_idx: self.open_track_settings_dialog(tr))

            self.track_table.setItem(row, 0, chk_vis)
            self.track_table.setItem(row, 1, chk_aud)
            self.track_table.setItem(row, 2, color_cell)
            self.track_table.setItem(row, 3, lbl_name)
            self.track_table.setCellWidget(row, 4, gear_btn)

        self.track_table.blockSignals(False)

        self.rewind_to_start()
        self._sync_scrollbars()
        self.canvas.setFocus()

    def _sync_visibility_checkboxes(self):
        self.track_table.blockSignals(True)
        for row in range(self.track_table.rowCount()):
            item = self.track_table.item(row, 0)
            if item:
                t_idx = item.data(Qt.ItemDataRole.UserRole)
                is_vis = t_idx in self.project.visible_tracks
                item.setCheckState(Qt.CheckState.Checked if is_vis else Qt.CheckState.Unchecked)
        self.track_table.blockSignals(False)

    def on_track_cell_clicked(self, row: int, col: int):
        item = self.track_table.item(row, 0)
        if not item:
            return
        t_idx = item.data(Qt.ItemDataRole.UserRole)

        if col == 2:
            color_item = self.track_table.item(row, 2)
            curr = self.project.track_colors[t_idx]
            new_c = QColorDialog.getColor(curr, self, self.tr_text("dlg_color_track"))
            if new_c.isValid():
                self.project.track_colors[t_idx] = new_c
                color_item.setForeground(QBrush(new_c))
                self.canvas.invalidate_cache()
            self.canvas.setFocus()
            return

        if col != 3:
            return

        if self.canvas.highlighted_track == t_idx:
            self.canvas.set_highlighted_track(None)
            self.track_table.clearSelection()
        else:
            if t_idx not in self.project.visible_tracks:
                self.project.visible_tracks.add(t_idx)
                self._sync_visibility_checkboxes()
            self.canvas.set_highlighted_track(t_idx)
        self.canvas.setFocus()

    def on_track_cell_double_clicked(self, row: int, col: int):
        if col != 3:
            return
        item = self.track_table.item(row, 0)
        if not item:
            return
        t_idx = item.data(Qt.ItemDataRole.UserRole)

        self.project.visible_tracks = {t_idx}
        self._sync_visibility_checkboxes()
        self.canvas.set_highlighted_track(None)
        self.canvas.invalidate_cache()
        self.canvas.setFocus()

    def on_track_table_changed(self, item: QTableWidgetItem):
        col = item.column()
        t_idx = item.data(Qt.ItemDataRole.UserRole)
        checked = (item.checkState() == Qt.CheckState.Checked)

        if col == 0:
            if checked:
                self.project.visible_tracks.add(t_idx)
            else:
                self.project.visible_tracks.discard(t_idx)
                if self.canvas.highlighted_track == t_idx:
                    self.canvas.set_highlighted_track(None)
            self.canvas.invalidate_cache()
        elif col == 1:
            self.engine.set_tracks_audible([t_idx], checked)
        self.canvas.setFocus()

    def set_column_state(self, col: int, checked: bool):
        self.track_table.blockSignals(True)
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for row in range(self.track_table.rowCount()):
            item = self.track_table.item(row, col)
            item.setCheckState(state)
            t_idx = item.data(Qt.ItemDataRole.UserRole)
            if col == 0:
                if checked:
                    self.project.visible_tracks.add(t_idx)
                else:
                    self.project.visible_tracks.clear()
        if col == 1:
            self.engine.set_tracks_audible(self.project.tracks_info, checked)
        self.track_table.blockSignals(False)
        if col == 0:
            self.canvas.set_highlighted_track(None)
            self.canvas.invalidate_cache()
        self.canvas.setFocus()

    def _start_engine_immediately(self):
        vis_ms = max(1.0, self.canvas.get_visible_duration_ms())
        rel_pos = (self.canvas.playhead_ms - self.canvas.view_start_ms) / vis_ms
        if 0.05 <= rel_pos <= 0.85:
            self._smooth_anchor_ratio = rel_pos
        else:
            self._smooth_anchor_ratio = 0.35

        # Only explicit navigation seeks. The displayed cursor includes audio latency.
        self.engine.play()
        self.canvas.set_playback_active(True)
        self.ui_timer.start()
        self.btn_play.setText("⏸")

    def _schedule_count_in(self):
        # Schedule against the clock so rounding each interval cannot accumulate.
        wait_ms = (self._count_in_deadline - perf_counter()) * 1000
        self._count_in_timer.start(max(1, round(wait_ms)))

    def _on_count_in_toggled(self, enabled: bool):
        if not enabled and self._count_in_active:
            self._cancel_count_in()

    def _cancel_count_in(self):
        self._count_in_active = False
        self._count_in_remaining = 0
        self._count_in_timer.stop()
        self.btn_count_in.setText("123")
        self.btn_play.setText("▶")

    def _on_count_in_tick(self):
        if not self._count_in_active:
            self._count_in_timer.stop()
            return
        if self._count_in_remaining > 0:
            is_first_beat = self._count_in_remaining == self._count_in_beats
            self.engine.play_metronome_click(strong=is_first_beat)
            self.btn_count_in.setText(str(self._count_in_remaining))
            self._count_in_remaining -= 1
            interval = self._count_in_beat_ms / (1000 * self.engine.speed)
            now = perf_counter()
            # Absorb normal jitter, but never compress the next beat below half length.
            if now - self._count_in_deadline > interval / 2:
                self._count_in_deadline = now
            self._count_in_deadline += interval
            self._schedule_count_in()
        else:
            self._cancel_count_in()
            self._start_engine_immediately()

    def _refresh_selection(self):
        text = self.canvas._loop_caption()
        self.selection_caption.setText(text)
        self.selection_caption.setVisible(bool(text))
        self.clear_selection.setVisible(bool(text))
        self.minimap.update()

    def _sync_repeat(self) -> RepeatRange | None:
        enabled = self.btn_loop.isChecked() and self.project.total_duration_ms > 0
        repeat = self.canvas.selected_repeat() if enabled else None
        self.canvas.set_playback_repeat(repeat)
        if enabled and repeat is None:
            repeat = RepeatRange(0.0, self.project.total_duration_ms)
        if self._count_in_active and repeat and not repeat.contains(self.engine.get_current_ms()):
            self._cancel_count_in()
        self.engine.set_repeat(repeat)
        return repeat

    def toggle_play(self):
        if not self.project.notes and not self.project.lyrics:
            return

        if self._count_in_active:
            self._cancel_count_in()
            return

        if not self.engine.is_playing():
            repeat = self._sync_repeat()
            if repeat and not repeat.contains(self.engine.get_current_ms()):
                self._seek_to(repeat.start_ms)

            if self.btn_count_in.isChecked():
                position = self.engine.get_current_ms()
                self._count_in_beats, self._count_in_beat_ms = self.project.count_in_at_ms(position)
                self._count_in_active = True
                self._count_in_remaining = self._count_in_beats
                self._count_in_deadline = perf_counter()
                self.btn_play.setText("⏸")
                self._on_count_in_tick()
            else:
                self._start_engine_immediately()
        else:
            self.engine.pause()
            self.ui_timer.stop()
            self.canvas.set_playback_active(False)
            # The last Qt frame may precede the actual pause by several beats.
            self.on_tick()
            self.btn_play.setText("▶")

    def stop_playback(self):
        self._cancel_count_in()
        if self.engine.is_playing():
            self.engine.pause()
        self.ui_timer.stop()
        self.canvas.set_playback_active(False)
        self.rewind_to_start()

    def _set_cursor_ms(self, ms: float):
        self.canvas.playhead_ms = ms
        self.karaoke_bar.set_time_ms(ms)
        self._refresh_meta_label(cursor_only=True)
        self.canvas.update()

    def _seek_to(self, ms: float) -> float:
        if self._count_in_active:
            self._cancel_count_in()
        selection = self.canvas.selected_repeat() if self.btn_loop.isChecked() else None
        target = self.engine.seek(min(ms, self.project.total_duration_ms), selection=selection)
        self._set_cursor_ms(target)
        return target

    def _set_browsing(self, active: bool):
        self._browsing = active
        self.follow_button.setChecked(active)
        self.follow_button.setToolTip(self.tr_text("browse_tip" if active else "follow_tip"))

    def _begin_browse(self):
        if self.scroll_mode != "off" and not self._browsing and self.project.total_duration_ms:
            self._set_browsing(True)

    def show_playhead(self):
        """Reposition only the viewport, using the latency-adjusted display time."""
        self._set_browsing(False)
        if self.project.total_duration_ms:
            self._smooth_anchor_ratio = 0.35
            anchor = 0.04 if self.scroll_mode == "page" else self._smooth_anchor_ratio
            self.canvas.set_view_start_ms(self.canvas.playhead_ms - anchor * self.canvas.get_visible_duration_ms())
            self.canvas.setFocus()

    def rewind_to_start(self):
        self.follow_button.setEnabled(self.project.total_duration_ms > 0)
        self._set_browsing(False)
        selection = self.canvas.selected_repeat()
        start_target = self._seek_to(selection.start_ms if selection else 0.0)
        self._smooth_anchor_ratio = 0.35
        vis_ms = self.canvas.get_visible_duration_ms()
        self.canvas.set_view_start_ms(max(0.0, start_target - vis_ms * 0.1))
        self._sync_scrollbars()
        self.canvas.update()

    def on_canvas_seek(self, target_ms: float):
        self._set_browsing(False)
        target_ms = self._seek_to(target_ms)
        vis_ms = max(1.0, self.canvas.get_visible_duration_ms())
        rel_pos = (target_ms - self.canvas.view_start_ms) / vis_ms
        if 0.05 <= rel_pos <= 0.85:
            self._smooth_anchor_ratio = rel_pos
        else:
            self._smooth_anchor_ratio = 0.35
        self.minimap.update()

    def on_minimap_seek(self, target_ms: float):
        self._seek_to(target_ms)
        self.show_playhead()
        self.minimap.update()

    def on_speed_changed(self, val: int):
        speed = val / 100.0
        self.lbl_speed.setText(self.tr_text("lbl_speed").format(val=val))
        old_speed = self.engine.speed
        self.engine.set_speed(speed)
        if self._count_in_active:
            now = perf_counter()
            remaining = max(0.0, self._count_in_deadline - now)
            self._count_in_deadline = now + remaining * old_speed / self.engine.speed
            self._schedule_count_in()

    def on_tick(self):
        if self.engine.output_id == "none" and self.midi_out_combo.currentData() != "none":
            self._populate_midi_out_combo()
        position = self.engine.playback_position()
        duration = self.project.total_duration_ms
        # Only a non-repeating song has a post-roll. Allow the delayed
        # cursor to reach the end and the last word to remain for 400 ms.
        visual_ms = position.display_ms(self.audio_latency_ms, duration + 400)
        if position.repeat is None and position.ms >= duration + 400:
            last_word_end = self.project.lyrics[-1].ms + 400 if self.project.lyrics else 0.0
            if visual_ms >= max(duration, last_word_end):
                self.stop_playback()
                return

        current_ms = min(duration, visual_ms)
        self._set_cursor_ms(current_ms)
        if self.canvas.selecting_loop:
            # Keep the ruler under the pointer until the gesture is complete.
            return
        if self._browsing:
            self._update_minimap_cursor()
            return
        vis_ms = self.canvas.get_visible_duration_ms()

        if self.scroll_mode == "smooth":
            anchor_ms = vis_ms * self._smooth_anchor_ratio
            if current_ms > self.canvas.view_start_ms + anchor_ms:
                self.canvas.view_start_ms = max(0.0, current_ms - anchor_ms)
            elif current_ms < self.canvas.view_start_ms:
                self.canvas.view_start_ms = max(0.0, current_ms - vis_ms * 0.15)
        elif self.scroll_mode == "page":
            self._follow_page(vis_ms)

        self._sync_scrollbars(force_minimap=False)

    def on_harp_changed(self, text):
        self.canvas.harp_type = text
        self.canvas.invalidate_cache()
        self.canvas.setFocus()

    def _translate_output_labels(self):
        for device, key in (("none", "no_output"), ("fluidsynth", "builtin_sf2")):
            index = self.midi_out_combo.findData(device)
            if index >= 0:
                self.midi_out_combo.setItemText(index, self.tr_text(key))

    def _populate_midi_out_combo(self):
        self.midi_out_combo.blockSignals(True)
        self.midi_out_combo.clear()
        outputs = self.engine.get_available_outputs()
        selected_idx = 0
        for idx, (dev_id, label) in enumerate(outputs):
            self.midi_out_combo.addItem(label, dev_id)
            if dev_id == self.engine.output_id:
                selected_idx = idx
        self._translate_output_labels()
        self.midi_out_combo.setCurrentIndex(selected_idx)
        self.midi_out_combo.blockSignals(False)

    def on_midi_out_changed(self, idx: int):
        dev_id = self.midi_out_combo.itemData(idx)
        if dev_id:
            self.engine.set_output_device(dev_id)
            self._populate_midi_out_combo()
        self.canvas.setFocus()

    def on_key_changed(self, key):
        self.canvas.harp_key = key
        self.canvas.invalidate_cache()
        self.canvas.setFocus()

    def on_color_mode_changed(self, idx: int):
        self.canvas.color_mode = self.color_mode_combo.currentData()
        self.canvas.invalidate_cache()
        self.canvas.setFocus()

    def transpose_scope(self, semitones: int, scope: str):
        if not self.project.notes:
            return
        target_tracks: set[int] | None = None
        if scope == "visible":
            target_tracks = set(self.project.visible_tracks)
        elif scope == "selected":
            if self.canvas.highlighted_track is not None:
                target_tracks = {self.canvas.highlighted_track}
            else:
                row = self.track_table.currentRow()
                if row >= 0:
                    item = self.track_table.item(row, 0)
                    if item:
                        target_tracks = {item.data(Qt.ItemDataRole.UserRole)}
            if not target_tracks:
                return

        was_playing = self.engine.is_playing()
        if was_playing:
            self.engine.pause()
        self.project.transpose_tracks(semitones, target_tracks, record_history=True)
        self._update_undo_transpose_state()
        self._refresh_meta_label()
        self.canvas.invalidate_cache()
        if was_playing:
            self.engine.play()
        self.canvas.setFocus()

    def undo_last_transpose(self):
        if not self.project.transpose_history:
            return
        was_playing = self.engine.is_playing()
        if was_playing:
            self.engine.pause()
        self.project.undo_transpose()
        self._update_undo_transpose_state()
        self._refresh_meta_label()
        self.canvas.invalidate_cache()
        if was_playing:
            self.engine.play()
        self.canvas.setFocus()

    def reset_all_transpose(self):
        was_playing = self.engine.is_playing()
        if was_playing:
            self.engine.pause()
        self.project.reset_transpose()
        self._update_undo_transpose_state()
        self._refresh_meta_label()
        self.canvas.invalidate_cache()
        if was_playing:
            self.engine.play()
        self.canvas.setFocus()

    def pick_theme_color(self, key):
        color = QColorDialog.getColor(self.canvas.theme[key], self, self.tr_text("dlg_color_theme"))
        if color.isValid():
            self.canvas.theme[key] = color
            self.canvas.invalidate_cache()
            self.minimap.update()
        self.canvas.setFocus()

    def apply_preset(self, preset: str):
        if preset == "classic":
            self.canvas.theme.update({
                "bg": QColor("#F5F6FA"),
                "staff_line": QColor("#2F3640"),
                "ledger_line": QColor("#E1E4E8"),
                "bar_line": QColor("#7F8FA6"),
                "bar_text": QColor("#2F3640"),
                "text": QColor("#FFFFFF"),
            })
        else:
            self.canvas.theme.update({
                "bg": QColor("#181A1F"),
                "staff_line": QColor("#5A6275"),
                "ledger_line": QColor("#252932"),
                "bar_line": QColor("#4B5363"),
                "bar_text": QColor("#9AA4B8"),
                "text": QColor("#FFFFFF"),
            })
        self.canvas.invalidate_cache()
        self.minimap.update()
        self.canvas.setFocus()

    def on_zoom_x(self, val):
        self.canvas.px_per_ms = val / 100.0
        vis_ms = self.canvas.get_visible_duration_ms()
        start = self.canvas.view_start_ms if self._browsing else self.canvas.playhead_ms - vis_ms * self._smooth_anchor_ratio
        self.canvas.set_view_start_ms(start)
        self._sync_scrollbars()
        self.canvas.update()

    def on_zoom_y(self, val):
        self.canvas.row_height = val
        self._sync_scrollbars()
        self.canvas.update()

    def _run_paged_export(self, device, title: str) -> bool:
        prog = QProgressDialog(self.tr_text("pdf_progress").format(cur=1, total="?"), self.tr_text("btn_cancel"), 0, 100, self)
        prog.setWindowTitle(title)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)
        prog.setValue(0)

        def on_page(cur: int, total: int) -> bool:
            if prog.wasCanceled():
                return False
            prog.setMaximum(total)
            prog.setValue(cur - 1)
            prog.setLabelText(self.tr_text("pdf_progress").format(cur=cur, total=total))
            return not prog.wasCanceled()

        try:
            ok = self.canvas.export_multipage_pdf(device, progress_callback=on_page)
            # The last page can process a cancel event after its progress callback.
            if prog.wasCanceled():
                return False
        except (OSError, RuntimeError, ValueError, OverflowError) as exc:
            logging.warning("Page rendering failed: %s", exc)
            ok = False
        finally:
            prog.close()
            prog.deleteLater()
        if not ok:
            QMessageBox.warning(self, title, self.tr_text("render_failed"))
        return ok

    def export_pdf_file(self):
        if not self.project.measures or not any(
            note.track_idx in self.project.visible_tracks for note in self.project.notes
        ):
            QMessageBox.information(self, self.tr_text("dlg_pdf_title"), self.tr_text("pdf_empty"))
            return
        path, _ = QFileDialog.getSaveFileName(
            self, self.tr_text("dlg_pdf_title"), "HarmoTab.pdf", "PDF (*.pdf)"
        )
        if path:
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
                # The file dialog only confirmed the path without the suffix.
                if os.path.exists(path):
                    answer = QMessageBox.question(
                        self, self.tr_text("dlg_pdf_title"), self.tr_text("pdf_replace").format(path=path),
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No,
                    )
                    if answer != QMessageBox.StandardButton.Yes:
                        return
            error = _write_pdf(path, lambda writer: self._run_paged_export(writer, self.tr_text("dlg_pdf_title")))
            if error:
                QMessageBox.warning(self, self.tr_text("pdf_failed"), error)
        self.canvas.setFocus()

    def print_tabs(self):
        count = self.canvas.print_page_count()
        if not count:
            QMessageBox.information(self, self.tr_text("act_print"), self.tr_text("print_empty"))
            return
        printer = QPrinter(QPrinter.PrinterMode.ScreenResolution)
        _configure_page(printer)
        dialog = QPrintDialog(printer, self)
        dialog.setMinMax(1, count)
        dialog.setOption(QPrintDialog.PrintDialogOption.PrintPageRange, True)
        if dialog.exec() == QPrintDialog.DialogCode.Accepted:
            title = self.tr_text("act_print")
            if printer.outputFormat() == QPrinter.OutputFormat.PdfFormat and printer.outputFileName():
                error = _write_pdf(printer.outputFileName(), lambda writer: self._run_paged_export(writer, title), printer)
                if error:
                    QMessageBox.warning(self, self.tr_text("pdf_failed"), error)
            else:
                self._run_paged_export(printer, title)
        dialog.deleteLater()
        self.canvas.setFocus()

    def closeEvent(self, event):
        self.save_settings()
        self._cancel_count_in()
        self.ui_timer.stop()
        self.engine.shutdown()
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    if sys.argv[1:2] == ["--self-test"]:
        from release_check import run_check
        sys.exit(run_check(app, HarmoTabApp, _write_pdf, sys.argv[2:]))
    window = HarmoTabApp()
    window.show()
    sys.exit(app.exec())
