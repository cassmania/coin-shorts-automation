"""코인 쇼츠 자동화 — 창 화면 (크기 조절 가능)."""
from __future__ import annotations

import datetime as dt
import os
import subprocess
import sys
import time
import traceback

try:  # 나미 음성 엔진(onnxruntime)은 PyQt5 보다 먼저 불러야 한다.
    # Qt 가 가져온 옛 VC 런타임 DLL 이 먼저 올라가면 onnxruntime 을 불러올 때 프로그램이 죽는다(access violation).
    import onnxruntime  # noqa: F401
except Exception:  # noqa: BLE001
    pass
from PyQt5.QtCore import QObject, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QFont, QPixmap
from PyQt5.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                             QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                             QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea,
                             QSlider, QSplitter, QTabWidget, QVBoxLayout, QWidget)

from . import connect, pipeline, tts, uploaders
from .config import DATA_DIR, DEFAULTS, load_settings, save_settings

QSS = """
* { font-family: 'Pretendard', 'Malgun Gothic'; font-size: 14px; color: #f5f5f7; }
QMainWindow, QWidget { background: #0b0b0f; }
QTabWidget::pane { border: 0; }
QTabBar::tab { background: #1c1c22; padding: 10px 22px; border-radius: 10px; margin: 4px; color: #a1a1aa; }
QTabBar::tab:selected { background: #2c2c34; color: #f5f5f7; }
QGroupBox { background: #16161c; border: 1px solid #26262e; border-radius: 14px; margin-top: 18px; padding: 14px; }
QGroupBox::title { subcontrol-origin: margin; left: 14px; color: #a1a1aa; }
QLineEdit, QComboBox, QDoubleSpinBox, QPlainTextEdit, QListWidget {
  background: #1c1c22; border: 1px solid #2c2c34; border-radius: 10px; padding: 8px; selection-background-color: #0a84ff; }
QPushButton { background: #2c2c34; border: 0; border-radius: 10px; padding: 10px 18px; }
QPushButton:hover { background: #3a3a44; }
QPushButton#primary { background: #0a84ff; font-weight: 700; }
QPushButton#primary:hover { background: #3399ff; }
QPushButton:disabled { color: #63636e; }
QProgressBar { background: #1c1c22; border: 0; border-radius: 6px; height: 12px; text-align: center; }
QProgressBar::chunk { background: #0a84ff; border-radius: 6px; }
QLabel#muted { color: #a1a1aa; }
QLabel, QCheckBox { background: transparent; }
QCheckBox::indicator { width: 18px; height: 18px; border: 1px solid #63636e; border-radius: 5px; background: #1c1c22; }
QCheckBox::indicator:checked { background: #0a84ff; border-color: #0a84ff; }
"""


class Worker(QObject):
    log = pyqtSignal(str)
    prog = pyqtSignal(float)
    done = pyqtSignal(object)
    fail = pyqtSignal(str)

    def __init__(self, fn, *a, **kw):
        super().__init__()
        self.fn, self.a, self.kw = fn, a, kw

    def run(self):
        try:
            res = self.fn(*self.a, log=self.log.emit, **self.kw)
            self.done.emit(res)
        except Exception as e:  # noqa: BLE001
            self.log.emit(traceback.format_exc())
            self.fail.emit(str(e))


def open_path(p):
    if os.name == "nt":
        os.startfile(p)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", p])
    else:
        subprocess.Popen(["xdg-open", p])


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.s = load_settings()
        self.setWindowTitle("코인 차트 쇼츠 자동화")
        self.resize(1100, 760)
        self.setMinimumSize(720, 520)
        self.threads = []
        self.queue = []
        self.current = None
        tabs = QTabWidget()
        tabs.addTab(self.make_tab(), "만들기")
        tabs.addTab(self.settings_tab(), "설정")
        tabs.addTab(self.upload_tab(), "업로드 연결")
        self.setCentralWidget(tabs)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(20_000)
        self.last_run = None

    # ---------- 만들기 ----------
    def make_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        top = QHBoxLayout()
        self.sym = QLineEdit(self.s.get("symbols", "BTC").split(",")[0].strip())
        self.sym.setPlaceholderText("코인 심볼 (예: BTC, ETH, XRP)")
        self.sym.returnPressed.connect(lambda: self.make())
        self.btn_make = QPushButton("영상 만들기")
        self.btn_make.setObjectName("primary")
        self.btn_make.clicked.connect(lambda: self.make())
        top.addWidget(QLabel("코인"))
        top.addWidget(self.sym, 1)
        top.addWidget(self.btn_make)
        lay.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)
        sp = QSplitter(Qt.Horizontal)
        # 왼쪽: 미리보기
        left = QWidget()
        ll = QVBoxLayout(left)
        self.thumb = QLabel("아직 만든 영상이 없습니다")
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setMinimumSize(200, 356)
        self.thumb.setObjectName("muted")
        ll.addWidget(self.thumb, 1)
        row = QHBoxLayout()
        self.btn_play = QPushButton("영상 보기")
        self.btn_play.clicked.connect(lambda: self.current and open_path(self.current["video"]))
        self.btn_dir = QPushButton("폴더 열기")
        self.btn_dir.clicked.connect(lambda: self.current and open_path(os.path.dirname(self.current["video"])))
        row.addWidget(self.btn_play)
        row.addWidget(self.btn_dir)
        ll.addLayout(row)
        self.btn_up = QPushButton("확인했어요, 올리기")
        self.btn_up.setObjectName("primary")
        self.btn_up.clicked.connect(lambda: self.upload_current(ask=True))
        ll.addWidget(self.btn_up)
        for b in (self.btn_play, self.btn_dir, self.btn_up):
            b.setEnabled(False)
        sp.addWidget(left)
        # 오른쪽: 대본·기록
        right = QWidget()
        rl = QVBoxLayout(right)
        self.title = QLineEdit()
        self.title.setPlaceholderText("제목")
        rl.addWidget(QLabel("제목 (올리기 전에 고칠 수 있어요)"))
        rl.addWidget(self.title)
        self.script_box = QPlainTextEdit()
        self.script_box.setReadOnly(True)
        rl.addWidget(QLabel("대본"))
        rl.addWidget(self.script_box, 2)
        rl.addWidget(QLabel("올리기를 기다리는 영상"))
        self.pending = QListWidget()
        self.pending.itemClicked.connect(lambda it: self.show_meta(it.data(Qt.UserRole)))
        rl.addWidget(self.pending, 1)
        self.logbox = QPlainTextEdit()
        self.logbox.setReadOnly(True)
        self.logbox.setMaximumBlockCount(2000)
        rl.addWidget(QLabel("진행 기록"))
        rl.addWidget(self.logbox, 2)
        sp.addWidget(right)
        sp.setStretchFactor(0, 2)
        sp.setStretchFactor(1, 3)
        lay.addWidget(sp, 1)
        note = QLabel("만든 영상은 '올리기 전 확인' 방식이 기본입니다. 영상을 보고 '확인했어요, 올리기'를 눌러야 올라갑니다.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        return w

    def log(self, msg):
        self.logbox.appendPlainText(f"[{dt.datetime.now():%H:%M:%S}] {msg}")

    def run_bg(self, fn, on_done, *a, **kw):
        th = QThread()
        wk = Worker(fn, *a, **kw)
        wk.moveToThread(th)
        th.started.connect(wk.run)
        wk.log.connect(self.log)
        wk.prog.connect(lambda v: self.bar.setValue(int(v * 1000)))
        wk.done.connect(on_done)
        wk.fail.connect(lambda e: (self.log("오류: " + e), QMessageBox.warning(self, "문제가 생겼어요", e),
                                   self.btn_make.setEnabled(True)))
        wk.done.connect(th.quit)
        wk.fail.connect(th.quit)
        th.finished.connect(lambda: self.threads.remove((th, wk)) if (th, wk) in self.threads else None)
        self.threads.append((th, wk))
        th.start()
        return wk

    def make(self, symbol=None, auto=False):
        sym = (symbol or self.sym.text()).strip()
        if not sym:
            return
        self.save_from_ui()
        self.btn_make.setEnabled(False)
        self.bar.setValue(0)
        wk_holder = {}

        def job(log):
            return pipeline.make_short(sym, self.s, log=log, progress=wk_holder["w"].prog.emit)

        wk = self.run_bg(job, lambda m: self.made(m, auto))
        wk_holder["w"] = wk

    def made(self, meta, auto=False):
        self.btn_make.setEnabled(True)
        self.show_meta(meta)
        it = QListWidgetItem(f"{meta['symbol']} · {meta['created']} · {meta['title'][:40]}")
        it.setData(Qt.UserRole, meta)
        self.pending.insertItem(0, it)
        if auto and self.s.get("upload_mode") == "auto":
            self.upload_current(ask=False)

    def show_meta(self, meta):
        self.current = meta
        self.title.setText(meta["title"])
        self.script_box.setPlainText("\n".join(p["text"] for p in meta["script"]) +
                                     f"\n\n({meta['engine']} · {meta['duration']}초 · {meta['source']})")
        pm = QPixmap(meta["thumbnail"])
        if not pm.isNull():
            self.thumb.setPixmap(pm.scaled(self.thumb.width(), self.thumb.height(), Qt.KeepAspectRatio,
                                           Qt.SmoothTransformation))
        for b in (self.btn_play, self.btn_dir, self.btn_up):
            b.setEnabled(True)

    def upload_current(self, ask=True):
        if not self.current:
            return
        self.save_from_ui()
        targets = [n for n, k in (("유튜브", "yt_on"), ("인스타그램", "ig_on"), ("쓰레드", "th_on"), ("X", "x_on"))
                   if self.s.get(k)]
        if not targets:
            QMessageBox.information(self, "올릴 곳이 없어요", "'업로드 연결' 탭에서 올릴 곳을 켜 주세요.")
            return
        self.current["title"] = self.title.text().strip() or self.current["title"]
        if ask:
            yt = f"\n유튜브 공개 범위: {self.s.get('yt_privacy')}" if self.s.get("yt_on") else ""
            r = QMessageBox.question(self, "올리기 확인",
                                     f"이 영상을 {', '.join(targets)}에 올립니다.{yt}\n\n제목: {self.current['title']}\n\n"
                                     "올린 뒤에는 각 앱에서 직접 지워야 합니다. 올릴까요?")
            if r != QMessageBox.Yes:
                return
        self.btn_up.setEnabled(False)
        meta = dict(self.current)
        self.run_bg(lambda log: uploaders.upload_all(meta, self.s, log), self.uploaded)

    def uploaded(self, res):
        self.btn_up.setEnabled(True)
        lines = [f"{k}: {v}" for k, v in res.items()]
        self.log("올리기 결과\n" + "\n".join(lines))
        QMessageBox.information(self, "올리기 결과", "\n".join(lines) or "올린 곳이 없습니다.")

    # ---------- 자동 실행 ----------
    def tick(self):
        if not self.s.get("schedule_on"):
            return
        now = dt.datetime.now()
        hm = now.strftime("%H:%M")
        times = [t.strip() for t in self.s.get("schedule_times", "").split(",") if t.strip()]
        if hm in times and self.last_run != (now.date(), hm):
            self.last_run = (now.date(), hm)
            syms = [x.strip() for x in self.s.get("symbols", "BTC").split(",") if x.strip()]
            self.log(f"예약 시간 {hm}: {', '.join(syms)} 영상을 만듭니다.")
            self.queue = syms[:]
            self.next_in_queue()

    def next_in_queue(self):
        if not self.queue:
            return
        sym = self.queue.pop(0)
        self.make(sym, auto=True)
        QTimer.singleShot(1000, self.wait_then_next)

    def wait_then_next(self):
        if self.btn_make.isEnabled():
            self.next_in_queue()
        else:
            QTimer.singleShot(3000, self.wait_then_next)

    # ---------- 설정 ----------
    def settings_tab(self):
        outer = QScrollArea()
        outer.setWidgetResizable(True)
        w = QWidget()
        lay = QVBoxLayout(w)
        g1 = QGroupBox("음성")
        f1 = QFormLayout(g1)
        self.eng = QComboBox()
        for k, t in tts.ENGINES.items():
            self.eng.addItem(t, k)
        self.eng.setCurrentIndex(max(0, self.eng.findData(self.s.get("tts_engine"))))
        self.voice = QComboBox()
        for k, v in tts.VOICES.items():
            self.voice.addItem(k, v)
        self.voice.setCurrentIndex(max(0, self.voice.findData(self.s.get("voice"))))
        self.voice.setEnabled(self.eng.currentData() == "edge")
        self.eng.currentIndexChanged.connect(lambda: self.voice.setEnabled(self.eng.currentData() == "edge"))
        f1.addRow("엔진", self.eng)
        f1.addRow("목소리 (edge)", self.voice)
        # 슬라이더: (설정 키, 이름, 최소, 최대, 정수→값, 값→정수, 보이는 글)
        self.sliders = {}
        specs = [("rate", "빠르기", -30, 30, lambda i: f"{i:+d}%", lambda v: tts.rate_pct(v), lambda i: f"{i:+d}%"),
                 ("pitch_st", "높낮이", -60, 60, lambda i: i / 10, lambda v: round(float(v) * 10),
                  lambda i: f"{i / 10:+.1f} 반음"),
                 ("volume_pct", "볼륨", 50, 150, lambda i: i, lambda v: int(v), lambda i: f"{i}%"),
                 ("pause_sec", "문장 사이 쉼", 10, 100, lambda i: i / 100, lambda v: round(float(v) * 100),
                  lambda i: f"{i / 100:.2f}초")]
        for key, name, lo, hi, to_v, from_v, show in specs:
            sl = QSlider(Qt.Horizontal)
            sl.setRange(lo, hi)
            sl.setValue(from_v(self.s.get(key, DEFAULTS[key])))
            lab = QLabel(show(sl.value()))
            lab.setMinimumWidth(90)
            sl.valueChanged.connect(lambda i, lab=lab, show=show: lab.setText(show(i)))
            row = QHBoxLayout()
            row.addWidget(sl, 1)
            row.addWidget(lab)
            f1.addRow(name, row)
            self.sliders[key] = (sl, to_v)
        bt = QHBoxLayout()
        self.btn_try = QPushButton("시험 듣기")
        self.btn_try.clicked.connect(self.try_voice)
        brs = QPushButton("기본값으로")
        brs.clicked.connect(lambda: [sl.setValue(fv(DEFAULTS[k])) for (k, _, _, _, _, fv, _), (sl, _) in
                                     zip(specs, self.sliders.values())])
        bt.addWidget(self.btn_try)
        bt.addWidget(brs)
        bt.addStretch(1)
        f1.addRow(bt)
        m = QLabel("시험 듣기와 만드는 영상은 같은 설정으로 만듭니다. 코인명 첫 언급만 1.5반음 낮게 읽습니다. "
                   "나미 음성은 처음 쓸 때 모델(약 145MB)을 한 번 받습니다.")
        m.setObjectName("muted")
        m.setWordWrap(True)
        f1.addRow(m)
        lay.addWidget(g1)

        g2 = QGroupBox("설명 문구")
        f2 = QFormLayout(g2)
        self.ref = QLineEdit(self.s.get("binance_referral_url", ""))
        self.ref.setPlaceholderText("비우면 설명 맨 위 레퍼럴 줄을 넣지 않음")
        f2.addRow("바이낸스 수수료 20% 할인 가입 링크", self.ref)
        lay.addWidget(g2)

        g3 = QGroupBox("영상")
        f3 = QFormLayout(g3)
        self.bgm = QLineEdit(self.s.get("bgm", ""))
        b = QPushButton("고르기")
        b.clicked.connect(lambda: self.pick_file(self.bgm, "음악 (*.mp3 *.wav *.m4a)"))
        h = QHBoxLayout()
        h.addWidget(self.bgm, 1)
        h.addWidget(b)
        self.bgmv = QDoubleSpinBox()
        self.bgmv.setRange(0, 1)
        self.bgmv.setSingleStep(0.02)
        self.bgmv.setValue(float(self.s.get("bgm_vol", 0.12)))
        self.outdir = QLineEdit(self.s.get("out_dir", ""))
        self.outdir.setPlaceholderText("비워 두면 프로그램 폴더의 '영상'")
        f3.addRow("배경음악 (저작권 없는 곡만)", h)
        f3.addRow("배경음악 크기", self.bgmv)
        f3.addRow("저장 폴더", self.outdir)
        lay.addWidget(g3)

        g4 = QGroupBox("자동 실행")
        f4 = QFormLayout(g4)
        self.syms = QLineEdit(self.s.get("symbols", ""))
        self.sch = QCheckBox("정해진 시각에 자동으로 만들기 (창을 켜 둔 동안)")
        self.sch.setChecked(bool(self.s.get("schedule_on")))
        self.times = QLineEdit(self.s.get("schedule_times", ""))
        self.mode = QComboBox()
        self.mode.addItem("올리기 전 확인 (추천)", "confirm")
        self.mode.addItem("만들자마자 자동으로 올리기", "auto")
        self.mode.setCurrentIndex(max(0, self.mode.findData(self.s.get("upload_mode"))))
        f4.addRow("코인 목록", self.syms)
        f4.addRow(self.sch)
        f4.addRow("시각 (예: 09:00, 21:00)", self.times)
        f4.addRow("올리기 방식", self.mode)
        lay.addWidget(g4)
        sv = QPushButton("설정 저장")
        sv.setObjectName("primary")
        sv.clicked.connect(lambda: (self.save_from_ui(), self.log("설정을 저장했습니다.")))
        lay.addWidget(sv)
        lay.addStretch(1)
        outer.setWidget(w)
        return outer

    def upload_tab(self):
        outer = QScrollArea()
        outer.setWidgetResizable(True)
        w = QWidget()
        lay = QVBoxLayout(w)
        top = QLabel("순서: ① '발급 페이지 열기'에서 토큰·키를 받는다 → ② 붙여넣는다 → ③ '연결 확인'을 누른다.\n"
                     "연결 확인이 사용자 ID 를 찾아 채우고, 올리기를 켜고, 저장까지 합니다. 자세한 건 '설명서' 폴더.")
        top.setWordWrap(True)
        lay.addWidget(top)
        g1 = QGroupBox("유튜브 쇼츠")
        f1 = QFormLayout(g1)
        self.yt_on = QCheckBox("유튜브에 올리기")
        self.yt_on.setChecked(bool(self.s.get("yt_on")))
        self.ytp = QComboBox()
        for t, v in (("비공개 (추천: 먼저 확인)", "private"), ("일부 공개", "unlisted"), ("공개", "public")):
            self.ytp.addItem(t, v)
        self.ytp.setCurrentIndex(max(0, self.ytp.findData(self.s.get("yt_privacy"))))
        bsec = QPushButton("client_secret.json 넣기")
        bsec.clicked.connect(self.load_yt_secret)
        f1.addRow(self.yt_on)
        f1.addRow("공개 범위", self.ytp)
        f1.addRow(bsec)
        self.conn_row(f1, "yt", lambda log: connect.youtube(log), lambda r: self.yt_on.setChecked(True))
        lay.addWidget(g1)

        g2 = QGroupBox("인스타그램 릴스 (프로페셔널 계정)")
        f2 = QFormLayout(g2)
        self.ig_on = QCheckBox("인스타그램에 올리기")
        self.ig_on.setChecked(bool(self.s.get("ig_on")))
        self.igtok = QLineEdit(self.s.get("ig_token", ""))
        self.igtok.setEchoMode(QLineEdit.Password)
        self.igtok.setPlaceholderText("IG… 또는 EAA… 로 시작하는 토큰")
        self.igid = QLineEdit(self.s.get("ig_user_id", ""))
        self.igid.setPlaceholderText("연결 확인을 누르면 자동으로 채워짐")
        self.igver = QLineEdit(self.s.get("ig_api_version", "v23.0"))
        f2.addRow(self.ig_on)
        f2.addRow("액세스 토큰", self.igtok)
        f2.addRow("인스타 사용자 ID", self.igid)
        f2.addRow("API 버전", self.igver)

        def ig_ok(r):
            self.igid.setText(r["id"])
            self.ig_on.setChecked(True)
            self.s["ig_refreshed"] = time.time()
        self.conn_row(f2, "ig", lambda log: connect.instagram(self.s["ig_token"], self.s["ig_api_version"]), ig_ok)
        lay.addWidget(g2)

        g4 = QGroupBox("쓰레드 (인스타 릴스 영상을 그대로 올림, 인스타를 안 쓰면 유튜브 링크를 올림)")
        f4 = QFormLayout(g4)
        self.th_on = QCheckBox("쓰레드에 올리기")
        self.th_on.setChecked(bool(self.s.get("th_on")))
        self.thtok = QLineEdit(self.s.get("th_token", ""))
        self.thtok.setEchoMode(QLineEdit.Password)
        self.thtok.setPlaceholderText("TH… 로 시작하는 토큰")
        self.thid = QLineEdit(self.s.get("th_user_id", ""))
        self.thid.setPlaceholderText("연결 확인을 누르면 자동으로 채워짐")
        f4.addRow(self.th_on)
        f4.addRow("액세스 토큰", self.thtok)
        f4.addRow("쓰레드 사용자 ID", self.thid)

        def th_ok(r):
            self.thid.setText(r["id"])
            self.th_on.setChecked(True)
            self.s["th_refreshed"] = time.time()
        self.conn_row(f4, "th", lambda log: connect.threads(self.s["th_token"]), th_ok)
        lay.addWidget(g4)

        g3 = QGroupBox("X (트위터)")
        f3 = QFormLayout(g3)
        self.x_on = QCheckBox("X 에 올리기")
        self.x_on.setChecked(bool(self.s.get("x_on")))
        self.xk = {}
        f3.addRow(self.x_on)
        for k, t in (("x_api_key", "API Key"), ("x_api_secret", "API Key Secret"),
                     ("x_access_token", "Access Token"), ("x_access_secret", "Access Token Secret")):
            e = QLineEdit(self.s.get(k, ""))
            e.setEchoMode(QLineEdit.Password)
            self.xk[k] = e
            f3.addRow(t, e)
        self.conn_row(f3, "x", lambda log: connect.x(self.s), lambda r: self.x_on.setChecked(True))
        lay.addWidget(g3)
        m = QLabel("키는 이 컴퓨터의 data/settings.json 에만 저장됩니다. 다른 사람에게 보내지 마세요. "
                   "인스타(IG…)·쓰레드 토큰은 올릴 때마다 60일씩 자동으로 연장됩니다.")
        m.setObjectName("muted")
        m.setWordWrap(True)
        lay.addWidget(m)
        sv = QPushButton("저장")
        sv.setObjectName("primary")
        sv.clicked.connect(lambda: (self.save_from_ui(), self.log("업로드 설정을 저장했습니다.")))
        lay.addWidget(sv)
        lay.addStretch(1)
        outer.setWidget(w)
        return outer

    def conn_row(self, form, kind, check, on_ok):
        """'발급 페이지 열기' · '연결 확인' 단추와 연결 상태 글씨 한 줄."""
        page = {"yt": "youtube", "ig": "instagram", "th": "threads", "x": "x"}[kind]
        name = self.s.get(kind + "_name")
        st = QLabel(f"✓ {name} 연결됨" if name else "아직 연결 안 됨")
        st.setObjectName("muted")
        bo = QPushButton("발급 페이지 열기")
        bo.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(connect.PAGES[page])))
        bc = QPushButton("연결 확인")

        def ok(r):
            on_ok(r)
            nm = f"@{r['name']}" if r.get("name") and kind != "yt" else (r.get("name") or "")
            self.s[kind + "_name"] = nm
            st.setText(f"✓ {nm} 연결됨")
            self.save_from_ui()
            self.log(f"{page} 연결됨 {nm}")
            bc.setEnabled(True)

        def go():
            self.save_from_ui()
            bc.setEnabled(False)
            st.setText("확인하는 중…")
            wk = self.run_bg(check, ok)
            wk.fail.connect(lambda e: (st.setText("연결 실패 — 진행 기록을 보세요"), bc.setEnabled(True)))
        bc.clicked.connect(go)
        h = QHBoxLayout()
        h.addWidget(bo)
        h.addWidget(bc)
        h.addWidget(st, 1)
        form.addRow(h)

    def try_voice(self):
        """지금 설정(엔진·빠르기·높낮이·볼륨·쉼)으로 시험 문장을 만들어 들려준다. 영상과 같은 함수를 쓴다."""
        self.save_from_ui()
        s = dict(self.s)
        self.btn_try.setEnabled(False)

        def job(log):
            import tempfile
            d = tempfile.mkdtemp(prefix="coinshorts_try_")
            parts = [{"scene": "hook", "text": t} for t in tts.SAMPLE]
            tts.synth(parts, d, s.get("tts_engine", "nami"), s.get("voice"), s.get("rate", "+0%"), log,
                      pitch=float(s.get("pitch_st", 0)), coin_name="비트코인")
            out = os.path.join(DATA_DIR, "시험듣기.wav")
            tts.join_audio(parts, out, gap=float(s.get("pause_sec", 0.28)), volume=float(s.get("volume_pct", 100)) / 100)
            import shutil
            shutil.rmtree(d, ignore_errors=True)
            return out

        def done(p):
            self.btn_try.setEnabled(True)
            self.log(f"시험 듣기: {p}")
            if os.name == "nt":
                import winsound
                winsound.PlaySound(p, winsound.SND_FILENAME | winsound.SND_ASYNC)
        wk = self.run_bg(job, done)
        wk.fail.connect(lambda e: self.btn_try.setEnabled(True))

    def pick_file(self, edit, flt):
        p, _ = QFileDialog.getOpenFileName(self, "파일 고르기", "", flt)
        if p:
            edit.setText(p)

    def load_yt_secret(self):
        p, _ = QFileDialog.getOpenFileName(self, "client_secret.json 고르기", "", "JSON (*.json)")
        if p:
            import shutil
            os.makedirs(DATA_DIR, exist_ok=True)
            shutil.copy(p, uploaders.YT_SECRET)
            self.log("유튜브 client_secret.json 을 넣었습니다.")

    def save_from_ui(self):
        s = self.s
        if hasattr(self, "eng"):
            s.update({"tts_engine": self.eng.currentData(), "voice": self.voice.currentData(),
                      **{k: fn(sl.value()) for k, (sl, fn) in self.sliders.items()},
                      "binance_referral_url": self.ref.text().strip(),
                      "bgm": self.bgm.text().strip(), "bgm_vol": self.bgmv.value(), "out_dir": self.outdir.text().strip(),
                      "symbols": self.syms.text().strip(), "schedule_on": self.sch.isChecked(),
                      "schedule_times": self.times.text().strip(), "upload_mode": self.mode.currentData()})
        if hasattr(self, "yt_on"):
            for k in ("ig", "th"):  # 새 토큰을 넣으면 연장 시각을 지금부터 다시 센다
                e = self.igtok if k == "ig" else self.thtok
                if e.text().strip() != s.get(k + "_token", ""):
                    s[k + "_refreshed"] = time.time()
                    s[k + "_name"] = ""
            s.update({"yt_on": self.yt_on.isChecked(), "yt_privacy": self.ytp.currentData(),
                      "ig_on": self.ig_on.isChecked(), "ig_user_id": self.igid.text().strip(),
                      "ig_token": self.igtok.text().strip(), "ig_api_version": self.igver.text().strip() or "v23.0",
                      "th_on": self.th_on.isChecked(), "th_user_id": self.thid.text().strip(),
                      "th_token": self.thtok.text().strip(),
                      "x_on": self.x_on.isChecked(), **{k: e.text().strip() for k, e in self.xk.items()}})
        save_settings(s)


def _qt_plugins_ascii_path():
    """Qt5 는 플러그인 경로에 한글이 있으면 창을 못 띄우고 말없이 꺼진다(예: 'D:\\내 자료\\CoinShorts').
    그럴 때만 플러그인 폴더를 영문 경로(%LOCALAPPDATA%\\CoinShorts)로 한 번 복사해 쓴다."""
    import shutil

    import PyQt5
    # QLibraryInfo 는 한글을 '?' 로 바꿔 돌려주므로 파이썬 쪽 경로로 판단한다
    src = os.path.join(os.path.dirname(PyQt5.__file__), "Qt5", "plugins")
    if src.isascii() or os.environ.get("QT_PLUGIN_PATH") or not os.path.isdir(src):
        return
    root = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or ""
    dst = os.path.join(root, "CoinShorts", "qtplugins")
    if not dst.isascii():
        dst = os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "CoinShorts", "qtplugins")
    try:
        if not os.path.isdir(os.path.join(dst, "platforms")):
            shutil.copytree(src, dst, dirs_exist_ok=True)
        os.environ["QT_PLUGIN_PATH"] = dst
    except OSError:
        pass


def main():
    _qt_plugins_ascii_path()
    if hasattr(Qt, "AA_EnableHighDpiScaling"):
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)
    app.setFont(QFont("Malgun Gothic", 10))
    from PyQt5.QtGui import QFontDatabase
    from .config import RES_DIR
    fdir = os.path.join(RES_DIR, "fonts")
    for fn in ("Pretendard-Regular.otf", "Pretendard-Bold.otf"):
        p = os.path.join(fdir, fn)
        if os.path.exists(p):
            QFontDatabase.addApplicationFont(p)
    from .config import SETTINGS, load_settings, save_settings
    first = not os.path.exists(SETTINGS)
    if first:
        save_settings(load_settings())   # 기본 설정을 바로 만들어 둔다
    w = Main()
    w.show()
    if load_settings().get("make_shortcuts", True):
        from . import shortcuts
        QTimer.singleShot(0, lambda: [w.logbox.appendPlainText(f"바로가기를 맞췄습니다: {p}")
                                      for p in shortcuts.ensure(log=w.logbox.appendPlainText)])
    if first:
        QTimer.singleShot(400, lambda: QMessageBox.information(
            w, "준비 완료",
            "바로 쓸 수 있게 설정해 두었어요.\n바탕화면과 시작 메뉴에 바로가기도 만들었어요.\n\n"
            "1) 만들기 탭의 코인 칸에 BTC 처럼 적고 '영상 만들기'를 누르세요.\n"
            "2) 1~2분 뒤 영상이 '영상' 폴더에 저장됩니다.\n"
            "3) 유튜브·인스타·X 에 올리려면 '업로드 연결' 탭에 내 키를 넣으세요.\n"
            "   (키 받는 법은 '설명서' 폴더에 있어요)\n\n"
            "올리기는 항상 영상을 확인하고 버튼을 눌러야 진행됩니다."))
    sys.exit(app.exec_())
