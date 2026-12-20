import os
import sys
import time
import math
import threading
import subprocess
import tempfile
from pathlib import Path
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, QSettings, QObject, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QLabel, QPushButton, QVBoxLayout,
    QHBoxLayout, QFrame, QSpinBox, QCheckBox, QLineEdit, QFileDialog,
    QMessageBox, QStackedWidget
)
from pynput import keyboard

APP_NAME = "ClipDoodle"
APP_VERSION = "0.1.0"
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
FFMPEG = ROOT / "ffmpeg.exe"
APPDATA = Path(os.environ.get("APPDATA", Path.home()))
DATA_DIR = APPDATA / APP_NAME
BUFFER_DIR = DATA_DIR / "Buffer"
DEFAULT_SAVE_DIR = Path.home() / "Videos" / APP_NAME
DATA_DIR.mkdir(parents=True, exist_ok=True)
BUFFER_DIR.mkdir(parents=True, exist_ok=True)

def display_hotkey(value):
    return value.replace("<ctrl>", "CTRL").replace("<shift>", "SHIFT").replace("<alt>", "ALT").replace("<", "").replace(">", "").upper().replace("+", " + ")

class Signals(QObject):
    status = Signal(str, str)
    error = Signal(str)
    saved = Signal(str)
    saving = Signal(bool)

class Recorder:
    def __init__(self, signals):
        self.signals = signals
        self.process = None
        self.running = False
        self.saving = False
        self.started_at = 0
        self.duration = 60
        self.discard_incomplete = True
        self.lock = threading.Lock()

    def start(self, duration, discard):
        if self.running:
            return
        if not FFMPEG.exists():
            self.signals.error.emit("ClipDoodle couldn't find ffmpeg.exe. Reinstall the app or place ffmpeg.exe beside the application.")
            return
        self.duration = duration
        self.discard_incomplete = discard
        for item in BUFFER_DIR.glob("segment_*.mp4"):
            try: item.unlink()
            except OSError: pass
        command = [
            str(FFMPEG), "-hide_banner", "-loglevel", "error", "-y",
            "-f", "gdigrab", "-framerate", "30", "-draw_mouse", "1",
            "-i", "desktop", "-an", "-c:v", "libx264", "-preset", "ultrafast",
            "-crf", "27", "-pix_fmt", "yuv420p", "-g", "30",
            "-keyint_min", "30", "-sc_threshold", "0", "-f", "segment",
            "-segment_time", "1", "-reset_timestamps", "1", "-segment_format", "mp4",
            str(BUFFER_DIR / "segment_%06d.mp4")
        ]
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self.process = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
            self.running = True
            self.started_at = time.time()
            self.signals.status.emit("Replay buffer is running", "green")
            threading.Thread(target=self._monitor, daemon=True).start()
            threading.Thread(target=self._cleanup, daemon=True).start()
        except Exception as exc:
            self.running = False
            self.signals.error.emit(f"Couldn't start screen capture:\n{exc}")

    def _monitor(self):
        process = self.process
        process.wait()
        if self.process is process:
            self.running = False
            if process.returncode not in (0, 1):
                self.signals.error.emit("FFmpeg stopped unexpectedly. Check Windows screen-capture permissions.")
            self.signals.status.emit("Replay buffer stopped", "red")

    def _cleanup(self):
        while self.running:
            cutoff = time.time() - self.duration - 12
            for item in BUFFER_DIR.glob("segment_*.mp4"):
                try:
                    if item.stat().st_mtime < cutoff: item.unlink()
                except OSError: pass
            time.sleep(2)

    def stop(self):
        process = self.process
        self.running = False
        if process and process.poll() is None:
            process.terminate()

    def save(self, save_dir):
        if not self.running:
            self.signals.error.emit("The replay buffer is stopped. Close and reopen ClipDoodle to start it again.")
            return
        if self.saving:
            self.signals.error.emit("A clip is already being saved. Please wait.")
            return
        self.saving = True
        self.signals.saving.emit(True)
        threading.Thread(target=self._save_worker, args=(Path(save_dir),), daemon=True).start()

    def _save_worker(self, save_dir):
        try:
            with self.lock:
                time.sleep(1.4)
                elapsed = time.time() - self.started_at
                files = sorted(BUFFER_DIR.glob("segment_*.mp4"), key=lambda p: p.stat().st_mtime)
                files = [p for p in files if time.time() - p.stat().st_mtime >= 1.0]
                needed = math.ceil(self.duration) + 2
                if self.discard_incomplete and (elapsed < self.duration + 1 or len(files) < needed):
                    self.signals.error.emit(f"Not enough replay history yet. Wait until the buffer has collected {self.duration} seconds.")
                    return
                if not files:
                    self.signals.error.emit("No completed recording segments are available yet.")
                    return
                selected = files[-needed:]
                save_dir.mkdir(parents=True, exist_ok=True)
                stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
                output = save_dir / f"ClipDoodle_{stamp}.mp4"
                with tempfile.TemporaryDirectory() as tmp:
                    concat = Path(tmp) / "segments.txt"
                    with concat.open("w", encoding="utf-8") as handle:
                        for item in selected:
                            path = str(item.resolve()).replace("\\", "/").replace("'", "'\\''")
                            handle.write(f"file '{path}'\n")
                    temp_output = save_dir / f".{output.stem}.tmp.mp4"
                    cmd = [str(FFMPEG), "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "concat", "-safe", "0", "-i", str(concat),
                        "-sseof", f"-{self.duration}", "-t", str(self.duration),
                        "-an", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
                        "-pix_fmt", "yuv420p", str(temp_output)]
                    result = subprocess.run(cmd, capture_output=True, text=True,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    if result.returncode or not temp_output.exists() or temp_output.stat().st_size == 0:
                        temp_output.unlink(missing_ok=True)
                        raise RuntimeError((result.stderr or "FFmpeg produced an empty clip.")[-1500:])
                    temp_output.replace(output)
                self.signals.saved.emit(str(output))
        except Exception as exc:
            self.signals.error.emit(f"Couldn't save the clip:\n{exc}")
        finally:
            self.saving = False
            self.signals.saving.emit(False)

class HotkeyField(QLineEdit):
    changed = Signal(str)
    def __init__(self, initial):
        super().__init__()
        self.value = initial
        self.capture = False
        self.setReadOnly(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setText(display_hotkey(initial))
    def begin(self):
        self.capture = True
        self.setText("PRESS A KEY COMBINATION")
        self.setFocus()
    def keyPressEvent(self, event):
        if not self.capture: return
        if event.key() == Qt.Key.Key_Escape:
            self.capture = False
            self.setText(display_hotkey(self.value))
            return
        mods = []
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier: mods.append("<ctrl>")
        if event.modifiers() & Qt.KeyboardModifier.AltModifier: mods.append("<alt>")
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier: mods.append("<shift>")
        if event.modifiers() & Qt.KeyboardModifier.MetaModifier: mods.append("<cmd>")
        key = event.text().lower()
        if not key:
            names = {Qt.Key.Key_F1:"f1",Qt.Key.Key_F2:"f2",Qt.Key.Key_F3:"f3",Qt.Key.Key_F4:"f4",Qt.Key.Key_F5:"f5",Qt.Key.Key_F6:"f6",Qt.Key.Key_F7:"f7",Qt.Key.Key_F8:"f8",Qt.Key.Key_F9:"f9",Qt.Key.Key_F10:"f10",Qt.Key.Key_F11:"f11",Qt.Key.Key_F12:"f12"}
            key = names.get(event.key(), "")
        if not key or key in ("\x00",): return
        self.value = "+".join(mods + ([f"<{key}>" if len(key)>1 else key]))
        self.capture = False
        self.setText(display_hotkey(self.value))
        self.changed.emit(self.value)

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("ClipDoodle", "ClipDoodle")
        self.save_dir = Path(self.settings.value("save_folder", str(DEFAULT_SAVE_DIR)))
        self.save_dir.mkdir(parents=True, exist_ok=True)
        self.hotkey = self.settings.value("hotkey", "<ctrl>+<shift>+<f9>")
        self.signals = Signals()
        self.recorder = Recorder(self.signals)
        self.listener = None
        self.signals.status.connect(self.set_status)
        self.signals.error.connect(self.show_error)
        self.signals.saved.connect(self.clip_saved)
        self.signals.saving.connect(self.set_saving)
        self.setWindowTitle("ClipDoodle")
        self.setMinimumSize(850, 610)
        self.resize(980, 690)
        self.setStyleSheet("""
            QMainWindow,QWidget { background:#0d111b; color:#edf1fb; font-family:'Segoe UI'; font-size:10pt; }
            QFrame#side { background:#111827; border-right:1px solid #263247; }
            QFrame#card { background:#151f2f; border:1px solid #293950; border-radius:14px; }
            QLabel#brand { font-size:17pt; font-weight:800; color:white; }
            QLabel#title { font-size:25pt; font-weight:800; color:white; }
            QLabel#muted { color:#91a0b8; }
            QPushButton { background:#6475ef; color:white; border:0; border-radius:9px; padding:12px 16px; font-weight:700; }
            QPushButton:hover { background:#7887ff; }
            QPushButton:disabled { background:#303b50; color:#8995a8; }
            QPushButton#secondary { background:#202d41; border:1px solid #35465f; }
            QSpinBox,QLineEdit { background:#0e1725; border:1px solid #34445d; border-radius:8px; padding:10px; color:white; }
            QCheckBox { spacing:9px; }
        """)
        self._build()
        self._install_hotkey(self.hotkey)
        self.duration.setValue(self.settings.value("duration", 60, type=int))
        self.discard.setChecked(self.settings.value("discard_incomplete", True, type=bool))
        self.duration.valueChanged.connect(lambda v:self.settings.setValue("duration",v))
        self.discard.toggled.connect(lambda v:self.settings.setValue("discard_incomplete",v))
        QTimer.singleShot(900, self.start_buffer)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1000)

    def _build(self):
        root=QWidget(); row=QHBoxLayout(root); row.setContentsMargins(0,0,0,0); row.setSpacing(0); self.setCentralWidget(root)
        side=QFrame(); side.setObjectName("side"); side.setFixedWidth(205); sl=QVBoxLayout(side); sl.setContentsMargins(18,25,18,20)
        brand=QLabel("◈  CLIPDOODLE"); brand.setObjectName("brand"); sl.addWidget(brand); sl.addSpacing(30)
        self.nav_dash=QPushButton("Dashboard"); self.nav_settings=QPushButton("Settings"); self.nav_settings.setObjectName("secondary")
        self.nav_dash.clicked.connect(lambda:self.pages.setCurrentIndex(0)); self.nav_settings.clicked.connect(lambda:self.pages.setCurrentIndex(1))
        sl.addWidget(self.nav_dash); sl.addWidget(self.nav_settings); sl.addStretch()
        sl.addWidget(QLabel("REPLAY BUFFER")); self.side_status=QLabel("● Starting…"); sl.addWidget(self.side_status)
        sl.addWidget(QLabel("Version 0.1.0",objectName="muted")); row.addWidget(side)
        content=QWidget(); cl=QVBoxLayout(content); cl.setContentsMargins(30,26,30,24); self.pages=QStackedWidget()
        self.pages.addWidget(self._dashboard()); self.pages.addWidget(self._settings()); cl.addWidget(self.pages); row.addWidget(content,1)

    def _dashboard(self):
        page=QWidget(); l=QVBoxLayout(page); l.setSpacing(16)
        title=QLabel("Dashboard"); title.setObjectName("title"); l.addWidget(title)
        sub=QLabel("Capture the moments worth keeping."); sub.setObjectName("muted"); l.addWidget(sub)
        hero=QFrame(); hero.setObjectName("card"); h=QVBoxLayout(hero); h.setContentsMargins(24,22,24,22)
        a=QLabel("INSTANT REPLAY"); a.setStyleSheet("color:#aab7ff;font-weight:800;letter-spacing:2px"); h.addWidget(a)
        b=QLabel("Your replay buffer starts automatically."); b.setStyleSheet("font-size:19pt;font-weight:800"); h.addWidget(b)
        c=QLabel("ClipDoodle continuously keeps a rolling desktop video buffer. Press your hotkey to save the recent moments."); c.setWordWrap(True); c.setObjectName("muted"); h.addWidget(c)
        buttons=QHBoxLayout(); self.stop_button=QPushButton("Stop replay buffer"); self.stop_button.setObjectName("secondary"); self.stop_button.clicked.connect(self.stop_buffer); buttons.addWidget(self.stop_button); buttons.addStretch(); h.addLayout(buttons); l.addWidget(hero)
        metrics=QHBoxLayout()
        d=QFrame(); d.setObjectName("card"); dl=QVBoxLayout(d); dl.addWidget(QLabel("CLIP LENGTH")); self.duration_metric=QLabel("60 seconds"); self.duration_metric.setStyleSheet("font-size:22pt;font-weight:800"); dl.addWidget(self.duration_metric)
        k=QFrame(); k.setObjectName("card"); kl=QVBoxLayout(k); kl.addWidget(QLabel("SAVE HOTKEY")); self.hotkey_metric=QLabel(display_hotkey(self.hotkey)); self.hotkey_metric.setStyleSheet("font-size:16pt;font-weight:800"); kl.addWidget(self.hotkey_metric)
        metrics.addWidget(d); metrics.addWidget(k); l.addLayout(metrics)
        save=QFrame(); save.setObjectName("card"); sr=QHBoxLayout(save); st=QVBoxLayout(); st.addWidget(QLabel("SAVE THE LAST MOMENTS")); st.addWidget(QLabel("Save the configured replay duration.",objectName="muted")); sr.addLayout(st); sr.addStretch()
        self.save_button=QPushButton("Save last clip"); self.save_button.clicked.connect(self.save_clip); sr.addWidget(self.save_button); l.addWidget(save)
        bottom=QHBoxLayout(); self.clock=QLabel("Starting replay buffer…"); self.clock.setObjectName("muted"); bottom.addWidget(self.clock); bottom.addStretch()
        open_btn=QPushButton("Open clips folder"); open_btn.setObjectName("secondary"); open_btn.clicked.connect(self.open_folder); bottom.addWidget(open_btn); l.addLayout(bottom); l.addStretch()
        return page

    def _settings(self):
        page=QWidget(); l=QVBoxLayout(page); title=QLabel("Settings"); title.setObjectName("title"); l.addWidget(title)
        card=QFrame(); card.setObjectName("card"); v=QVBoxLayout(card); v.setContentsMargins(22,20,22,20)
        v.addWidget(QLabel("REPLAY CONFIGURATION")); v.addWidget(QLabel("Clip duration"))
        self.duration=QSpinBox(); self.duration.setRange(5,600); self.duration.setSuffix(" seconds"); v.addWidget(self.duration)
        self.discard=QCheckBox("Discard clips when the full requested duration isn't available"); v.addWidget(self.discard); l.addWidget(card)
        hot=QFrame(); hot.setObjectName("card"); hv=QVBoxLayout(hot); hv.setContentsMargins(22,20,22,20); hv.addWidget(QLabel("SAVE HOTKEY"))
        hr=QHBoxLayout(); self.hotkey_field=HotkeyField(self.hotkey); self.hotkey_field.changed.connect(self.change_hotkey); hr.addWidget(self.hotkey_field,1)
        cap=QPushButton("Change"); cap.setObjectName("secondary"); cap.clicked.connect(self.hotkey_field.begin); hr.addWidget(cap); hv.addLayout(hr); l.addWidget(hot)
        folder=QFrame(); folder.setObjectName("card"); fv=QVBoxLayout(folder); fv.setContentsMargins(22,20,22,20); fv.addWidget(QLabel("CLIP SAVE LOCATION"))
        self.folder_label=QLabel(str(self.save_dir)); self.folder_label.setWordWrap(True); fv.addWidget(self.folder_label)
        choose=QPushButton("Choose folder"); choose.setObjectName("secondary"); choose.clicked.connect(self.choose_folder); fv.addWidget(choose); l.addWidget(folder); l.addStretch()
        return page

    def _install_hotkey(self, value):
        try:
            if self.listener: self.listener.stop()
            self.listener=keyboard.GlobalHotKeys({value:self.hotkey_pressed}); self.listener.start()
            self.hotkey=value
        except Exception as exc: self.show_error(f"Couldn't register the save hotkey:\n{exc}")

    def change_hotkey(self,value):
        old=self.hotkey
        try:
            if self.listener: self.listener.stop()
            self.listener=keyboard.GlobalHotKeys({value:self.hotkey_pressed}); self.listener.start()
            self.hotkey=value; self.settings.setValue("hotkey",value); self.hotkey_metric.setText(display_hotkey(value))
        except Exception as exc:
            self._install_hotkey(old); self.hotkey_field.value=old; self.hotkey_field.setText(display_hotkey(old)); self.show_error(str(exc))

    def hotkey_pressed(self):
        if self.recorder.running: self.save_clip()

    def start_buffer(self):
        self.recorder.start(self.duration.value(),self.discard.isChecked())
        QTimer.singleShot(800,self.refresh)

    def stop_buffer(self):
        self.recorder.stop(); self.refresh()

    def save_clip(self):
        self.recorder.save(self.save_dir)

    def set_status(self,message,colour):
        self.side_status.setText(("● " if colour=="green" else "● ")+message)
        self.side_status.setStyleSheet(f"color:{'#62d99b' if colour=='green' else '#ff8585'};font-weight:700")
        self.refresh()

    def set_saving(self,value):
        self.save_button.setEnabled(not value and self.recorder.running)
        if value: self.clock.setText("Saving your clip…")

    def refresh(self):
        running=self.recorder.running
        self.stop_button.setEnabled(running)
        self.save_button.setEnabled(running and not self.recorder.saving)
        self.duration_metric.setText(f"{self.duration.value()} seconds")
        self.hotkey_metric.setText(display_hotkey(self.hotkey))
        if running and not self.recorder.saving: self.clock.setText("Replay buffer active • "+datetime.now().strftime("%H:%M:%S"))
        elif not running: self.clock.setText("Replay buffer stopped. Reopen ClipDoodle to start again.")

    def choose_folder(self):
        chosen=QFileDialog.getExistingDirectory(self,"Choose clip folder",str(self.save_dir))
        if chosen:
            self.save_dir=Path(chosen); self.save_dir.mkdir(parents=True,exist_ok=True)
            self.settings.setValue("save_folder",str(self.save_dir)); self.folder_label.setText(str(self.save_dir))

    def open_folder(self):
        self.save_dir.mkdir(parents=True,exist_ok=True); os.startfile(str(self.save_dir))

    def clip_saved(self,path):
        self.clock.setText("Clip saved successfully.")
        QMessageBox.information(self,"Clip saved",f"Your clip has been saved:\n\n{path}")

    def show_error(self,message):
        QMessageBox.warning(self,"ClipDoodle",message)

    def closeEvent(self,event):
        self.recorder.stop()
        if self.listener:
            try: self.listener.stop()
            except Exception: pass
        event.accept()

if __name__=="__main__":
    if os.name!="nt":
        print("ClipDoodle currently supports Windows only.")
        raise SystemExit(1)
    app=QApplication(sys.argv); app.setApplicationName(APP_NAME); app.setOrganizationName(APP_NAME)
    app.setStyle("Fusion"); app.setFont(QFont("Segoe UI",10))
    window=MainWindow(); window.show()
    raise SystemExit(app.exec())
