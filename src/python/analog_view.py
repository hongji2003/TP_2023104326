import cmath
import csv
import logging
import math
import os
import platform
import random
import time
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox

from matplotlib.backend_bases import ResizeEvent
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
import matplotlib as mpl
import matplotlib.ticker as mticker

from schematic_canvas import SchematicCanvas, format_eng

# OS별 기본 한글 폰트 지정 및 findfont 콘솔 경고 억제
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
if platform.system() == "Darwin":
    mpl.rcParams["font.family"] = ["AppleGothic", "DejaVu Sans"]
elif platform.system() == "Windows":
    mpl.rcParams["font.family"] = ["Malgun Gothic", "DejaVu Sans"]
else:
    mpl.rcParams["font.family"] = ["NanumGothic", "DejaVu Sans"]
mpl.rcParams["axes.unicode_minus"] = False
mpl.rcParams["axes.formatter.use_mathtext"] = False
mpl.rcParams["mathtext.fontset"] = "stix"


def _fmt_freq_tick(x, _pos=None):
    """mathtext($...$) 없이 순수 텍스트로 주파수 로그 축 눈금을 포맷하여 U+2212 경고 원천 차단"""
    if x <= 0:
        return ""
    if x >= 1e6:
        v = x / 1e6
        return f"{int(round(v))}M" if abs(v - round(v)) < 1e-6 else f"{v:g}M"
    if x >= 1e3:
        v = x / 1e3
        return f"{int(round(v))}k" if abs(v - round(v)) < 1e-6 else f"{v:g}k"
    return f"{int(round(x))}" if abs(x - round(x)) < 1e-6 else f"{x:g}"


def _fmt_sci_plain(x, _pos=None):
    """mathtext($...$) 없이 순수 ASCII 하이픈(-)으로 지수/소수 로그 축 눈금을 포맷"""
    if x <= 0:
        return ""
    exp = math.log10(x)
    if abs(exp - round(exp)) < 1e-6:
        e_int = int(round(exp))
        if -3 <= e_int <= 3:
            val = 10 ** e_int
            return f"{val:g}"
        return f"1e{e_int}"
    return f"{x:.2g}"

AMP_MAP = {
    "OPAMP (일반)": "OPAMP",
    "차동 증폭기 (Differential)": "Differential",
    "계측 증폭기 (Instrumentation)": "Instrumentation",
    "가산 증폭기 (Summing)": "Summing",
    "감산 증폭기 (Subtractor)": "Subtractor",
}

FILTER_MAP = {
    "LPF - 1차 수동 RC": "LPF_1ST",
    "LPF - 2차 Sallen-Key": "LPF_SK",
    "LPF - 2차 MFB": "LPF_MFB",
    "HPF - 1차 수동 RC": "HPF_1ST",
    "HPF - 2차 Sallen-Key": "HPF_SK",
    "HPF - 2차 MFB": "HPF_MFB",
    "BPF - 1차 수동 RC (2단 직렬)": "BPF_1ST",
    "BPF - 2차 Sallen-Key": "BPF_SK",
    "BPF - 2차 MFB": "BPF_MFB",
}

GRAPH_CATEGORIES = [
    (
        "freq_stab",
        "주파수 · 안정성",
        [
            ("freq", "주파수 영역 (Bode)"),
            ("pz", "Pole-Zero Map"),
        ],
    ),
    (
        "time_wave",
        "시간 영역 파형",
        [
            ("time_signal", "시간 영역 (V1/V2)"),
            ("step", "Step 응답 (RK4)"),
            ("sine_noise", "노이즈 필터링"),
        ],
    ),
    (
        "adv_opt",
        "통계 · 수치 · 최적화",
        [
            ("mc", "몬테카를로(MC)"),
            ("bench_lsm", "SNR & LSM"),
            ("gd", "GD 최적화"),
        ],
    ),
]

E24_BASE = (
    1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0,
    2.2, 2.4, 2.7, 3.0, 3.3, 3.6, 3.9, 4.3,
    4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1,
)

K_R_AREA_OHM = 0.018
K_C_AREA_F = 1.5e12
AREA_OPAMP = 450.0
V_RAIL = 15.0


def _snap_e24(val: float) -> float:
    if val <= 0.0 or math.isnan(val) or math.isinf(val):
        return 1000.0
    exp = math.floor(math.log10(val))
    best = E24_BASE[0] * (10.0 ** exp)
    min_diff = abs(val - best)
    for d in (-1, 0, 1):
        dec = 10.0 ** (exp + d)
        for b in E24_BASE:
            cand = b * dec
            diff = abs(val - cand)
            if diff < min_diff:
                min_diff = diff
                best = cand
    return best


def _round_sig(val: float, sig: int = 3) -> float:
    if val <= 0:
        return 100.0
    exp = math.floor(math.log10(val))
    factor = 10.0 ** (sig - 1 - exp)
    return round(val * factor) / factor


def _avg_abs_dc_ac(i_dc: float, i_pk: float) -> float:
    a = abs(i_dc)
    b = abs(i_pk)
    if b < 1e-15 or a >= b:
        return a
    theta = math.asin(a / b)
    return (2.0 / math.pi) * (a * theta + b * math.cos(theta))


class HighDpiFigureCanvasTkAgg(FigureCanvasTkAgg):
    """Windows High-DPI 환경에서 Figure 크기와 Tk Canvas 픽셀 크기를 1:1로 고정하는 캔버스"""

    def _sync_canvas_size(self, w: int, h: int) -> bool:
        if w <= 10 or h <= 10:
            return False
        self._set_device_pixel_ratio(1.0)
        dpival = self.figure.dpi
        target_w_in = w / dpival
        target_h_in = h / dpival
        cur_w_in, cur_h_in = self.figure.get_size_inches()
        size_changed = (
            abs(cur_w_in - target_w_in) > 1e-3
            or abs(cur_h_in - target_h_in) > 1e-3
        )
        photo_changed = (
            self._tkphoto.width() != w
            or self._tkphoto.height() != h
        )
        if size_changed:
            self.figure.set_size_inches(target_w_in, target_h_in, forward=False)
        if size_changed or photo_changed:
            self._tkcanvas.delete("all")
            self._tkphoto = tk.PhotoImage(master=self._tkcanvas, width=w, height=h)
            self._tkcanvas.create_image(0, 0, anchor="nw", image=self._tkphoto)
            ResizeEvent("resize_event", self)._process()
            return True
        return False

    def _update_device_pixel_ratio(self, event=None):
        self._set_device_pixel_ratio(1.0)
        self._sync_canvas_size(
            self._tkcanvas.winfo_width(), self._tkcanvas.winfo_height()
        )
        self.draw_idle()

    def resize(self, event):
        w, h = int(event.width), int(event.height)
        self._sync_canvas_size(w, h)
        self.draw_idle()

    def draw(self):
        self._sync_canvas_size(
            self._tkcanvas.winfo_width(), self._tkcanvas.winfo_height()
        )
        super().draw()


class AnalogView(tk.Frame):
    def __init__(self, master, bridge, results_dir, on_back_to_select=None):
        super().__init__(master, bg="#F8FAFC")
        self.bridge = bridge
        self.results_dir = results_dir
        self.on_back_to_select = on_back_to_select

        # 2단 계층 그래프 탭 상태 (3개 대분류 -> 각 2~3개 세부 그래프)
        self.graph_category = "freq_stab"
        self.graph_view = "freq"
        self._cat_last_view = {
            "freq_stab": "freq",
            "time_wave": "time_signal",
            "adv_opt": "mc",
        }
        self.opt_mode = "performance"  # "performance" | "area" | "power"
        self.edit_mode = False
        self.last_result = None
        self._updating_sliders = False
        self._slider_job = None
        self._entry_job = None
        self._last_drag_ts = 0.0
        self._pending_gd_filter = None

        # EE370 추가 기능 파라미터 (5주차 MC / 7주차 GD)
        self.mc_tol_var = tk.StringVar(value="5.0")
        self.mc_trials_var = tk.StringVar(value="1000")
        self.mc_seed_var = tk.StringVar(value="42")
        self.gd_lr_var = tk.StringVar(value="0.08")
        self.gd_epochs_var = tk.StringVar(value="120")

        self._build_ui()
        self._on_amp_or_filter_change()
        self._on_spec_mode_change(auto_run=False)

    def _sync_sliders_from_vars(self):
        self._updating_sliders = True
        try:
            for var, sld in (
                (self.r1_var, self.sld_r1),
                (self.rf_var, self.sld_rf),
                (self.rg_var, self.sld_rg),
            ):
                val = self._safe_float(var.get(), 10000.0, 100.0)
                lg = max(2.0, min(6.3, math.log10(max(100.0, val))))
                sld.set(lg)
        finally:
            self._updating_sliders = False

    def _on_r_slider_move(self, key: str, raw_log_val: str):
        if self._updating_sliders:
            return
        try:
            r_val = _round_sig(10.0 ** float(raw_log_val), sig=3)
        except ValueError:
            return

        var_map = {"R1": self.r1_var, "Rf": self.rf_var, "Rg": self.rg_var}
        txt = str(int(r_val)) if r_val >= 100.0 else f"{r_val:.1f}"
        var_map[key].set(txt)

        if self._slider_job is not None:
            self.after_cancel(self._slider_job)
            self._slider_job = None

        now = time.monotonic()
        if (now - self._last_drag_ts) >= 0.065:
            self._last_drag_ts = now
            self.run_simulation(manual_override=True, use_target_spec=False, keep_filter_from_last=True)
        else:
            self._slider_job = self.after(65, self._run_live_r_drag)

    def _run_live_r_drag(self):
        self._slider_job = None
        self._last_drag_ts = time.monotonic()
        self.run_simulation(manual_override=True, use_target_spec=False, keep_filter_from_last=True)

    def _schedule_live_param_run(self, use_target_spec=False, keep_filter=False):
        if self._entry_job is not None:
            self.after_cancel(self._entry_job)
        self._entry_job = self.after(
            140,
            lambda: self._execute_live_param_run(use_target_spec=use_target_spec, keep_filter=keep_filter)
        )

    def _execute_live_param_run(self, use_target_spec=False, keep_filter=False):
        self._entry_job = None
        self.run_simulation(
            manual_override=not use_target_spec and keep_filter,
            use_target_spec=use_target_spec,
            keep_filter_from_last=keep_filter,
        )

    def apply_initial_config(self, cfg: dict):
        if "amp_label" in cfg:
            self.amp_var.set(cfg["amp_label"])
        if "opamp_mode" in cfg:
            self.op_mode_var.set(cfg["opamp_mode"])
        if "filter_label" in cfg:
            self.filter_var.set(cfg["filter_label"])
        if "R1" in cfg:
            self.r1_var.set(str(cfg["R1"]))
        if "Rf" in cfg:
            self.rf_var.set(str(cfg["Rf"]))
        if "Rg" in cfg:
            self.rg_var.set(str(cfg["Rg"]))
        if "target_gain" in cfg:
            self.target_gain_var.set(str(cfg["target_gain"]))
        if "spec_mode" in cfg:
            self.spec_mode_var.set(cfg["spec_mode"])
        if "fc1" in cfg:
            self.fc1_var.set(str(cfg["fc1"]))
        if "fc2" in cfg:
            self.fc2_var.set(str(cfg["fc2"]))
        if "pole_sigma" in cfg:
            self.pole_sigma_var.set(str(cfg["pole_sigma"]))
        if "pole_wd" in cfg:
            self.pole_wd_var.set(str(cfg["pole_wd"]))
        if "v1_ac" in cfg:
            self.v1_ac_var.set(str(cfg["v1_ac"]))
        if "v1_freq" in cfg:
            self.v1_freq_var.set(str(cfg["v1_freq"]))

        self.edit_mode = False
        self.schematic.set_edit_mode(False)
        self._on_amp_or_filter_change()
        self._on_spec_mode_change(auto_run=False)
        use_spec = bool(cfg.get("use_target_spec", False))
        self.run_simulation(manual_override=False, use_target_spec=use_spec)

    def _build_ui(self):
        # Left Scrollable Parameter Panel
        left_outer = tk.Frame(self, bg="#FFFFFF", width=326, highlightbackground="#CBD5E1", highlightthickness=1)
        left_outer.pack(side=tk.LEFT, fill=tk.Y, padx=(10, 6), pady=10)
        left_outer.pack_propagate(False)

        left_canvas = tk.Canvas(left_outer, bg="#FFFFFF", highlightthickness=0)
        left_sb = ttk.Scrollbar(left_outer, orient="vertical", command=left_canvas.yview)
        left = tk.Frame(left_canvas, bg="#FFFFFF")

        left_win = left_canvas.create_window((0, 0), window=left, anchor="nw")
        left_canvas.configure(yscrollcommand=left_sb.set)

        left_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        left_sb.pack(side=tk.RIGHT, fill=tk.Y)

        left.bind("<Configure>", lambda e: left_canvas.configure(scrollregion=left_canvas.bbox("all")))
        left_canvas.bind("<Configure>", lambda e: left_canvas.itemconfig(left_win, width=e.width))

        def _on_left_wheel(event):
            left_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        left_canvas.bind("<Enter>", lambda e: left_canvas.bind_all("<MouseWheel>", _on_left_wheel))
        left_canvas.bind("<Leave>", lambda e: left_canvas.unbind_all("<MouseWheel>"))

        top_hdr = tk.Frame(left, bg="#FFFFFF")
        top_hdr.pack(fill=tk.X, padx=10, pady=(8, 4))
        tk.Label(top_hdr, text="아날로그 설계 설정", font=("Malgun Gothic", 11, "bold"), bg="#FFFFFF", fg="#0F172A").pack(side=tk.LEFT)

        # ----------------------------------------------------------------------
        # 1. 목표 Performance Spec 입력 및 자동 합성
        # ----------------------------------------------------------------------
        self._sec_label(left, "1. 목표 성능 사양 (Spec-Driven Synthesis)")
        self.target_gain_var = self._add_live_row(left, "목표 이득 |Av| (V/V)", "3.0", use_target_spec=True, keep_filter=False)
        self.p_max_var = self._add_live_row(left, "최대 전력 P_max (μW)", "3000", use_target_spec=False, keep_filter=True)
        self.a_max_var = self._add_live_row(left, "최대 면적 A_max (μm²)", "25000", use_target_spec=False, keep_filter=True)

        # Filter Spec Mode: fc vs Pole (-sigma +/- j*wd)
        spec_mode_row = tk.Frame(left, bg="#F8FAFC", highlightbackground="#E2E8F0", highlightthickness=1)
        spec_mode_row.pack(fill=tk.X, padx=10, pady=(4, 2))
        tk.Label(spec_mode_row, text="필터 목표:", font=("Malgun Gothic", 8, "bold"), bg="#F8FAFC", fg="#334155").pack(side=tk.LEFT, padx=(6, 4), pady=3)
        self.spec_mode_var = tk.StringVar(value="fc")
        ttk.Radiobutton(
            spec_mode_row, text="차단주파수 fc", variable=self.spec_mode_var, value="fc",
            command=lambda: self._on_spec_mode_change(auto_run=True)
        ).pack(side=tk.LEFT, padx=2)
        ttk.Radiobutton(
            spec_mode_row, text="Pole 위치", variable=self.spec_mode_var, value="pole",
            command=lambda: self._on_spec_mode_change(auto_run=True)
        ).pack(side=tk.LEFT, padx=2)

        # Container for fc vs pole inputs
        self.spec_input_box = tk.Frame(left, bg="#FFFFFF")
        self.spec_input_box.pack(fill=tk.X)

        self.fc_box = tk.Frame(self.spec_input_box, bg="#FFFFFF")
        self.fc1_var = self._add_live_row(self.fc_box, "차단주파수 fc1 (Hz)", "1000", use_target_spec=False, keep_filter=False)
        self.fc2_row, self.fc2_var = self._add_live_row_with_frame(self.fc_box, "상한주파수 fc2 (Hz)", "5000", use_target_spec=False, keep_filter=False)

        self.pole_box = tk.Frame(self.spec_input_box, bg="#FFFFFF")
        self.pole_sigma_var = self._add_live_row(self.pole_box, "Pole 실수부 σ (rad/s)", "4443", use_target_spec=False, keep_filter=False)
        self.pole_wd_var = self._add_live_row(self.pole_box, "Pole 허수부 ωd (rad/s)", "4443", use_target_spec=False, keep_filter=False)
        self.pole_preview_lbl = tk.Label(
            self.pole_box, text="s = -4443 ± j4443  (fn=1000Hz, ζ=0.71, Q=0.71)",
            font=("Consolas", 7), bg="#EFF6FF", fg="#0F4C81", anchor="w", padx=6, pady=2
        )
        self.pole_preview_lbl.pack(fill=tk.X, padx=10, pady=(2, 2))
        self.pole_sigma_var.trace_add("write", lambda *_: self._update_pole_preview())
        self.pole_wd_var.trace_add("write", lambda *_: self._update_pole_preview())

        # Optimization Priority Toggle (Performance vs Area vs Power)
        tk.Label(
            left, text="최적화 기준 (클릭 시 E24 자동 합성)",
            font=("Malgun Gothic", 8, "bold"), bg="#FFFFFF", fg="#475569"
        ).pack(anchor="w", padx=10, pady=(4, 1))

        opt_box = tk.Frame(left, bg="#F1F5F9", padx=3, pady=3, highlightbackground="#CBD5E1", highlightthickness=1)
        opt_box.pack(fill=tk.X, padx=10, pady=(1, 4))
        opt_box.columnconfigure(0, weight=4)
        opt_box.columnconfigure(1, weight=3)
        opt_box.columnconfigure(2, weight=3)

        self.btn_opt_perf = tk.Button(
            opt_box, text="Performance 최우선", font=("Malgun Gothic", 8, "bold"),
            bg="#0F4C81", fg="#FFFFFF", relief="flat", pady=5, cursor="hand2",
            command=lambda: self.set_opt_mode("performance")
        )
        self.btn_opt_perf.grid(row=0, column=0, sticky="ew", padx=(0, 2))

        self.btn_opt_area = tk.Button(
            opt_box, text="Area 최우선", font=("Malgun Gothic", 8, "bold"),
            bg="#E2E8F0", fg="#334155", relief="flat", pady=5, cursor="hand2",
            command=lambda: self.set_opt_mode("area")
        )
        self.btn_opt_area.grid(row=0, column=1, sticky="ew", padx=1)

        self.btn_opt_power = tk.Button(
            opt_box, text="Power 최우선", font=("Malgun Gothic", 8, "bold"),
            bg="#E2E8F0", fg="#334155", relief="flat", pady=5, cursor="hand2",
            command=lambda: self.set_opt_mode("power")
        )
        self.btn_opt_power.grid(row=0, column=2, sticky="ew", padx=(2, 0))

        # ----------------------------------------------------------------------
        # 2. AMP 단 설정 + 실시간 R 드래그 슬라이더
        # ----------------------------------------------------------------------
        self._sec_label(left, "2. AMP 단 설정 (드래그로 실시간 조절)")
        self.amp_var = tk.StringVar(value="OPAMP (일반)")
        cb_amp = ttk.Combobox(left, textvariable=self.amp_var, values=list(AMP_MAP.keys()), state="readonly")
        cb_amp.pack(fill=tk.X, padx=10, pady=2)
        cb_amp.bind("<<ComboboxSelected>>", lambda e: self._on_amp_or_filter_change(auto_run=True))

        self.op_mode_frame = tk.Frame(left, bg="#FFFFFF")
        self.op_mode_frame.pack(fill=tk.X, padx=10, pady=2)
        self.op_mode_var = tk.StringVar(value="Non-Inverting")
        ttk.Radiobutton(
            self.op_mode_frame, text="비반전", variable=self.op_mode_var, value="Non-Inverting",
            command=lambda: self.run_simulation(manual_override=True, use_target_spec=False, keep_filter_from_last=True)
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Radiobutton(
            self.op_mode_frame, text="반전", variable=self.op_mode_var, value="Inverting",
            command=lambda: self.run_simulation(manual_override=True, use_target_spec=False, keep_filter_from_last=True)
        ).pack(side=tk.LEFT)

        self.r1_row, self.r1_var, self.ent_r1, self.sld_r1 = self._add_resistor_slider_row(left, "R1 (Ω)", "10000", "R1")
        self.rf_row, self.rf_var, self.ent_rf, self.sld_rf = self._add_resistor_slider_row(left, "Rf (Ω)", "20000", "Rf")
        self.rg_row, self.rg_var, self.ent_rg, self.sld_rg = self._add_resistor_slider_row(left, "Rg (Ω)", "10000", "Rg")

        # ----------------------------------------------------------------------
        # 3. 필터 토폴로지 선택
        # ----------------------------------------------------------------------
        self.flt_sec_lbl = self._sec_label(left, "3. 필터 단 토폴로지")
        self.filter_var = tk.StringVar(value="LPF - 2차 Sallen-Key")
        cb_flt = ttk.Combobox(left, textvariable=self.filter_var, values=list(FILTER_MAP.keys()), state="readonly")
        cb_flt.pack(fill=tk.X, padx=10, pady=2)
        cb_flt.bind("<<ComboboxSelected>>", lambda e: self._on_amp_or_filter_change(auto_run=True))

        # ----------------------------------------------------------------------
        # 4. 입력 신호 (V1 / V2) & Op-Amp 바이어스 전류
        # ----------------------------------------------------------------------
        self.v2_sec_lbl = self._sec_label(left, "4. 입력 신호 & Op-Amp 설정")
        self.v1_dc_var = self._add_live_row(left, "V1 DC (V)", "0.0", use_target_spec=False, keep_filter=True)
        self.v1_ac_var = self._add_live_row(left, "V1 AC 진폭 (V)", "1.0", use_target_spec=False, keep_filter=True)
        self.v1_freq_var = tk.StringVar(value="200")
        self.sld_v1_freq = None

        self.v2_frame = tk.Frame(left, bg="#FFFFFF")
        self.v2_frame.pack(fill=tk.X)
        self.v2_dc_var = self._add_live_row(self.v2_frame, "V2 DC (V)", "0.0", use_target_spec=False, keep_filter=True)
        self.v2_ac_var = self._add_live_row(self.v2_frame, "V2 AC 진폭 (V)", "0.5", use_target_spec=False, keep_filter=True)
        self.v2_freq_var = tk.StringVar(value="200")
        self.sld_v2_freq = None

        self.iq_var = self._add_live_row(left, "Op-Amp Iq (μA/ea)", "1.0", use_target_spec=False, keep_filter=True)

        # Bottom spacer
        self.bottom_spacer = tk.Frame(left, bg="#FFFFFF", height=10)
        self.bottom_spacer.pack(fill=tk.X)

        # ----------------------------------------------------------------------
        # Right Area: Schematic + Metrics + 5-Button Graph Card
        # ----------------------------------------------------------------------
        right = tk.Frame(self, bg="#F8FAFC")
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(4, 10), pady=10)

        self.schematic = SchematicCanvas(right, on_commit_callback=lambda: self.run_simulation(manual_override=True))
        self.schematic.pack(fill=tk.X, pady=(0, 6))

        # Quantitative Metrics Summary Bar
        self.metric_bar = tk.Frame(right, bg="#FFFFFF", highlightbackground="#CBD5E1", highlightthickness=1)
        self.metric_bar.pack(fill=tk.X, pady=(0, 6))

        self.metric_lbl = tk.Label(
            self.metric_bar, text="계산 대기 중...", font=("Malgun Gothic", 9, "bold"),
            bg="#FFFFFF", fg="#0F172A", anchor="w", padx=10, pady=3
        )
        self.metric_lbl.pack(fill=tk.X)

        self.ppa_lbl = tk.Label(
            self.metric_bar, text="레이아웃 면적 (Area): - μm²   |   예상 소모 전력 (Power): - μW",
            font=("Malgun Gothic", 8, "bold"), bg="#F8FAFC", fg="#0F4C81", anchor="w", padx=10, pady=3
        )
        self.ppa_lbl.pack(fill=tk.X)

        # Graph Card + 2단 계층형 탭 (1단: 3개 대분류 / 2단: 선택 대분류의 2~3개 세부 그래프)
        graph_card = tk.Frame(right, bg="#FFFFFF", highlightbackground="#CBD5E1", highlightthickness=1)
        graph_card.pack(fill=tk.BOTH, expand=True)

        # Tier 1: 그래프 제목 (좌측) + 3개 대분류 카테고리 탭 (우측)
        top_bar = tk.Frame(graph_card, bg="#FFFFFF")
        top_bar.pack(fill=tk.X, padx=10, pady=(6, 3))

        self.graph_title_lbl = tk.Label(
            top_bar, text="주파수 영역 응답 (Bode Plot)",
            font=("Malgun Gothic", 9, "bold"), bg="#FFFFFF", fg="#0F172A"
        )
        self.graph_title_lbl.pack(side=tk.LEFT)

        self.cat_btns = {}
        for cat_key, cat_label, _items in reversed(GRAPH_CATEGORIES):
            c_btn = tk.Button(
                top_bar, text=cat_label, font=("Malgun Gothic", 8, "bold"),
                bg="#0F4C81" if cat_key == "freq_stab" else "#E2E8F0",
                fg="#FFFFFF" if cat_key == "freq_stab" else "#334155",
                relief="flat", padx=11, pady=3, cursor="hand2",
                command=lambda ck=cat_key: self.set_graph_category(ck)
            )
            c_btn.pack(side=tk.RIGHT, padx=(4, 0))
            self.cat_btns[cat_key] = c_btn

        # Tier 2: 선택된 대분류의 세부 그래프 탭 바 (비활성 버튼은 모두 동일한 연회색으로 통일)
        self.sub_tab_bar = tk.Frame(graph_card, bg="#F8FAFC", highlightbackground="#E2E8F0", highlightthickness=1)
        self.sub_tab_bar.pack(fill=tk.X, padx=8, pady=(0, 3))

        tk.Label(
            self.sub_tab_bar, text="세부 보기:", font=("Malgun Gothic", 8, "bold"),
            bg="#F8FAFC", fg="#64748B"
        ).pack(side=tk.LEFT, padx=(8, 6), pady=3)

        self.view_btns = {}
        self._view_to_cat = {}
        for cat_key, _cat_label, items in GRAPH_CATEGORIES:
            for key, label in items:
                self._view_to_cat[key] = cat_key
                btn = tk.Button(
                    self.sub_tab_bar, text=label, font=("Malgun Gothic", 8, "bold"),
                    bg="#0F4C81" if key == "freq" else "#E2E8F0",
                    fg="#FFFFFF" if key == "freq" else "#334155",
                    relief="flat", padx=11, pady=3, cursor="hand2",
                    command=lambda k=key: self.set_graph_view(k)
                )
                self.view_btns[key] = btn

        # 초기 대분류("freq_stab")의 세부 탭만 표시
        for key, _label in GRAPH_CATEGORIES[0][2]:
            self.view_btns[key].pack(side=tk.LEFT, padx=(0, 4), pady=3)

        # Contextual bottom control bar container (switches by active tab)
        self.bottom_ctrl_host = tk.Frame(graph_card, bg="#F8FAFC", highlightbackground="#E2E8F0", highlightthickness=1)
        self.bottom_ctrl_host.pack(side=tk.BOTTOM, fill=tk.X, padx=8, pady=(0, 6))

        # (1) Default Frequency Bar (for freq / pz / time_signal / step / sine_noise)
        self.freq_bar = tk.Frame(self.bottom_ctrl_host, bg="#F8FAFC")
        self._v1_freq_ctrl, self.sld_v1_freq = self._add_compact_freq_ctrl(
            self.freq_bar, "V1 주파수", self.v1_freq_var, "v1_freq_var"
        )
        self._v1_freq_ctrl.pack(side=tk.LEFT, padx=(6, 12), pady=3)

        self._v2_freq_ctrl, self.sld_v2_freq = self._add_compact_freq_ctrl(
            self.freq_bar, "V2 주파수", self.v2_freq_var, "v2_freq_var"
        )
        self._v2_freq_ctrl.pack(side=tk.LEFT, padx=(6, 6), pady=3)
        self.freq_bar.pack(fill=tk.X)

        # (2) Monte-Carlo Tolerance Control Bar (EE370 5주차 Random Processing)
        self.mc_bar = tk.Frame(self.bottom_ctrl_host, bg="#F8FAFC")
        tk.Label(self.mc_bar, text="소자 공차(±%):", font=("Malgun Gothic", 8, "bold"), bg="#F8FAFC", fg="#0F4C81").pack(side=tk.LEFT, padx=(6, 3), pady=3)
        ent_tol = ttk.Entry(self.mc_bar, textvariable=self.mc_tol_var, width=5, justify="right")
        ent_tol.pack(side=tk.LEFT, padx=(0, 4))
        for t_val, t_lbl in (("1.0", "±1%"), ("5.0", "±5%"), ("10.0", "±10%")):
            tk.Button(
                self.mc_bar, text=t_lbl, font=("Consolas", 7, "bold"),
                bg="#E2E8F0", fg="#0F172A", relief="flat", padx=4, pady=1, cursor="hand2",
                command=lambda tv=t_val: self._apply_mc_tol(tv)
            ).pack(side=tk.LEFT, padx=(0, 2))
        tk.Label(self.mc_bar, text="시행 N:", font=("Malgun Gothic", 8, "bold"), bg="#F8FAFC", fg="#334155").pack(side=tk.LEFT, padx=(10, 3))
        ent_n = ttk.Entry(self.mc_bar, textvariable=self.mc_trials_var, width=6, justify="right")
        ent_n.pack(side=tk.LEFT, padx=(0, 8))
        tk.Label(self.mc_bar, text="Seed:", font=("Malgun Gothic", 8, "bold"), bg="#F8FAFC", fg="#334155").pack(side=tk.LEFT, padx=(2, 3))
        ent_seed = ttk.Entry(self.mc_bar, textvariable=self.mc_seed_var, width=5, justify="right")
        ent_seed.pack(side=tk.LEFT, padx=(0, 8))
        tk.Button(
            self.mc_bar, text="몬테카를로 재실행", font=("Malgun Gothic", 8, "bold"),
            bg="#0F4C81", fg="#FFFFFF", relief="flat", padx=9, pady=2, cursor="hand2",
            command=lambda: self.run_simulation(manual_override=True, use_target_spec=False, keep_filter_from_last=True)
        ).pack(side=tk.RIGHT, padx=(4, 6), pady=2)
        for ent_w in (ent_tol, ent_n, ent_seed):
            ent_w.bind("<Return>", lambda _e: self.run_simulation(manual_override=True, use_target_spec=False, keep_filter_from_last=True))

        # (3) SNR & LSM Control Bar (EE370 3주차 + 4-2주차)
        self.lsm_bar = tk.Frame(self.bottom_ctrl_host, bg="#F8FAFC")
        tk.Label(
            self.lsm_bar,
            text="dt = T·2^-k 이진 스텝 SNR(dB) vs chrono 연산시간 벤치마크  |  LSM 정규방정식 (A^T A)^-1 A^T z 지수 감쇠 피팅",
            font=("Malgun Gothic", 8, "bold"), bg="#F8FAFC", fg="#0F4C81"
        ).pack(side=tk.LEFT, padx=(8, 6), pady=4)
        tk.Button(
            self.lsm_bar, text="벤치마크 · LSM 재측정", font=("Malgun Gothic", 8, "bold"),
            bg="#0F4C81", fg="#FFFFFF", relief="flat", padx=9, pady=2, cursor="hand2",
            command=self._rerun_lsm_benchmark
        ).pack(side=tk.RIGHT, padx=(4, 6), pady=2)

        # (4) Gradient Descent Control Bar (EE370 7주차 Machine Learning)
        self.gd_bar = tk.Frame(self.bottom_ctrl_host, bg="#F8FAFC")
        tk.Label(self.gd_bar, text="학습률 α:", font=("Malgun Gothic", 8, "bold"), bg="#F8FAFC", fg="#0F4C81").pack(side=tk.LEFT, padx=(6, 3), pady=3)
        ent_lr = ttk.Entry(self.gd_bar, textvariable=self.gd_lr_var, width=6, justify="right")
        ent_lr.pack(side=tk.LEFT, padx=(0, 8))
        tk.Label(self.gd_bar, text="Epochs:", font=("Malgun Gothic", 8, "bold"), bg="#F8FAFC", fg="#334155").pack(side=tk.LEFT, padx=(2, 3))
        ent_ep = ttk.Entry(self.gd_bar, textvariable=self.gd_epochs_var, width=5, justify="right")
        ent_ep.pack(side=tk.LEFT, padx=(0, 8))
        self.gd_summary_lbl = tk.Label(
            self.gd_bar, text="", font=("Consolas", 8, "bold"), bg="#F8FAFC", fg="#334155"
        )
        self.gd_summary_lbl.pack(side=tk.LEFT, padx=(4, 6))
        tk.Button(
            self.gd_bar, text="GD 최적값 회로에 적용", font=("Malgun Gothic", 8, "bold"),
            bg="#059669", fg="#FFFFFF", relief="flat", padx=10, pady=2, cursor="hand2",
            command=self._apply_gd_solution
        ).pack(side=tk.RIGHT, padx=(4, 6), pady=2)
        tk.Button(
            self.gd_bar, text="GD 재실행", font=("Malgun Gothic", 8, "bold"),
            bg="#0F4C81", fg="#FFFFFF", relief="flat", padx=9, pady=2, cursor="hand2",
            command=lambda: self.run_simulation(manual_override=True, use_target_spec=False, keep_filter_from_last=True)
        ).pack(side=tk.RIGHT, padx=(4, 2), pady=2)
        for ent_w in (ent_lr, ent_ep):
            ent_w.bind("<Return>", lambda _e: self.run_simulation(manual_override=True, use_target_spec=False, keep_filter_from_last=True))

        plot_holder = tk.Frame(graph_card, bg="#FFFFFF")
        plot_holder.pack(fill=tk.BOTH, expand=True, padx=6, pady=(2, 4))
        plot_holder.pack_propagate(False)

        self.fig = Figure(figsize=(8.0, 3.0), dpi=100, facecolor="#FFFFFF")
        self.ax_main = self.fig.add_subplot(111)
        self.ax_phase = None

        self.mpl_canvas = HighDpiFigureCanvasTkAgg(self.fig, master=plot_holder)
        self.canvas_widget = self.mpl_canvas.get_tk_widget()
        self.canvas_widget.pack(fill=tk.BOTH, expand=True)
        self.mpl_canvas.mpl_connect("resize_event", lambda _ev: self._apply_layout())

    def _apply_layout(self):
        try:
            self.fig.tight_layout(pad=0.85)
        except Exception:
            if self.graph_view == "freq":
                self.fig.subplots_adjust(left=0.075, right=0.915, top=0.90, bottom=0.14)
            else:
                self.fig.subplots_adjust(left=0.075, right=0.965, top=0.90, bottom=0.14)

    def _sec_label(self, parent, txt):
        lbl = tk.Label(parent, text=txt, font=("Malgun Gothic", 9, "bold"), bg="#FFFFFF", fg="#0F4C81")
        lbl.pack(anchor="w", padx=10, pady=(7, 2))
        return lbl

    def _sync_freq_sliders_from_vars(self):
        self._updating_sliders = True
        try:
            for var_name, sld_name in (
                ("v1_freq_var", "sld_v1_freq"),
                ("v2_freq_var", "sld_v2_freq"),
            ):
                var = getattr(self, var_name, None)
                sld = getattr(self, sld_name, None)
                if var is not None and sld is not None:
                    f_val = self._safe_float(var.get(), 200.0, 1.0)
                    lg = max(1.0, min(5.3, math.log10(max(10.0, f_val))))
                    sld.set(lg)
        finally:
            self._updating_sliders = False

    def _on_freq_slider_move(self, var_name: str, raw_log_val: str):
        if self._updating_sliders:
            return
        try:
            f_val = _round_sig(10.0 ** float(raw_log_val), sig=3)
        except ValueError:
            return
        f_val = max(10.0, min(200000.0, f_val))
        txt = str(int(f_val)) if f_val >= 100.0 else f"{f_val:.1f}"
        var = getattr(self, var_name, None)
        if var is not None:
            var.set(txt)

        if self._entry_job is not None:
            self.after_cancel(self._entry_job)
            self._entry_job = None

        now = time.monotonic()
        if (now - self._last_drag_ts) >= 0.065:
            self._last_drag_ts = now
            self.run_simulation(manual_override=True, use_target_spec=False, keep_filter_from_last=True)
        else:
            self._entry_job = self.after(
                65,
                lambda: self.run_simulation(manual_override=True, use_target_spec=False, keep_filter_from_last=True),
            )

    def _add_compact_freq_ctrl(self, parent, label, var: tk.StringVar, target_var_name: str):
        box = tk.Frame(parent, bg="#F8FAFC")
        tk.Label(box, text=label, font=("Malgun Gothic", 8, "bold"), bg="#F8FAFC", fg="#0F4C81").pack(side=tk.LEFT, padx=(0, 4))
        ent = ttk.Entry(box, textvariable=var, width=7, justify="right")
        ent.pack(side=tk.LEFT, padx=(0, 2))
        tk.Label(box, text="Hz", font=("Consolas", 8), bg="#F8FAFC", fg="#475569").pack(side=tk.LEFT, padx=(0, 5))

        sld = ttk.Scale(
            box, from_=1.0, to=5.3, length=108, orient="horizontal",
            command=lambda val, vn=target_var_name: self._on_freq_slider_move(vn, val)
        )
        sld.pack(side=tk.LEFT, padx=(0, 5))
        self._updating_sliders = True
        sld.set(math.log10(max(10.0, float(var.get() or 200.0))))
        self._updating_sliders = False

        for p_hz, p_txt in ((200, "200Hz"), (2000, "2kHz"), (10000, "10kHz")):
            tk.Button(
                box, text=p_txt, font=("Consolas", 7, "bold"),
                bg="#E2E8F0", fg="#0F172A", relief="flat", padx=4, pady=1, cursor="hand2",
                command=lambda hz=p_hz, v=var: self._apply_quick_freq(v, hz)
            ).pack(side=tk.LEFT, padx=(0, 2))

        def _on_freq_live(_e=None):
            self._sync_freq_sliders_from_vars()
            self._schedule_live_param_run(use_target_spec=False, keep_filter=True)

        def _on_freq_commit(_e=None):
            if self._entry_job is not None:
                self.after_cancel(self._entry_job)
                self._entry_job = None
            self._sync_freq_sliders_from_vars()
            self.run_simulation(manual_override=True, use_target_spec=False, keep_filter_from_last=True)

        ent.bind("<KeyRelease>", _on_freq_live)
        ent.bind("<FocusOut>", _on_freq_commit)
        ent.bind("<Return>", _on_freq_commit)
        return box, sld

    def _apply_quick_freq(self, var: tk.StringVar, hz: int):
        var.set(str(hz))
        self._sync_freq_sliders_from_vars()
        self.run_simulation(manual_override=True, use_target_spec=False, keep_filter_from_last=True)

    def _add_live_row(self, parent, label, default, use_target_spec=False, keep_filter=True):
        _, var, _ = self._add_live_row_full(parent, label, default, use_target_spec=use_target_spec, keep_filter=keep_filter)
        return var

    def _add_row_with_frame(self, parent, label, default):
        return self._add_live_row_with_frame(parent, label, default, use_target_spec=False, keep_filter=False)

    def _add_live_row_with_frame(self, parent, label, default, use_target_spec=False, keep_filter=False):
        row, var, _ = self._add_live_row_full(parent, label, default, use_target_spec=use_target_spec, keep_filter=keep_filter)
        return row, var

    def _add_live_row_full(self, parent, label, default, use_target_spec=False, keep_filter=True):
        row = tk.Frame(parent, bg="#FFFFFF")
        row.pack(fill=tk.X, padx=10, pady=2)
        tk.Label(row, text=label, font=("Malgun Gothic", 8), bg="#FFFFFF", fg="#334155").pack(side=tk.LEFT)
        var = tk.StringVar(value=default)
        ent = ttk.Entry(row, textvariable=var, width=11, justify="right")
        ent.pack(side=tk.RIGHT)

        def _commit_now(_e=None):
            if self._entry_job is not None:
                self.after_cancel(self._entry_job)
                self._entry_job = None
            self.run_simulation(
                manual_override=(not use_target_spec and keep_filter),
                use_target_spec=use_target_spec,
                keep_filter_from_last=keep_filter,
            )

        ent.bind("<KeyRelease>", lambda e: self._schedule_live_param_run(use_target_spec=use_target_spec, keep_filter=keep_filter))
        ent.bind("<FocusOut>", _commit_now)
        ent.bind("<Return>", _commit_now)
        return row, var, ent

    def _add_resistor_slider_row(self, parent, label, default, key):
        box = tk.Frame(parent, bg="#FFFFFF")
        box.pack(fill=tk.X, padx=10, pady=(2, 1))

        top = tk.Frame(box, bg="#FFFFFF")
        top.pack(fill=tk.X)
        tk.Label(top, text=label, font=("Malgun Gothic", 8, "bold"), bg="#FFFFFF", fg="#1E293B").pack(side=tk.LEFT)
        var = tk.StringVar(value=default)
        ent = ttk.Entry(top, textvariable=var, width=11, justify="right")
        ent.pack(side=tk.RIGHT)

        sld = ttk.Scale(
            box, from_=2.0, to=6.3, orient="horizontal",
            command=lambda val, k=key: self._on_r_slider_move(k, val)
        )
        sld.pack(fill=tk.X, pady=(1, 2))
        self._updating_sliders = True
        sld.set(math.log10(float(default)))
        self._updating_sliders = False

        def _on_entry_live(_e=None):
            self._sync_sliders_from_vars()
            self._schedule_live_param_run(use_target_spec=False, keep_filter=True)

        def _on_entry_commit(_e=None):
            if self._entry_job is not None:
                self.after_cancel(self._entry_job)
                self._entry_job = None
            self._sync_sliders_from_vars()
            self.run_simulation(manual_override=True, use_target_spec=False, keep_filter_from_last=True)

        ent.bind("<KeyRelease>", _on_entry_live)
        ent.bind("<FocusOut>", _on_entry_commit)
        ent.bind("<Return>", _on_entry_commit)
        return box, var, ent, sld

    def _update_pole_preview(self):
        sig = self._safe_float(self.pole_sigma_var.get(), 4443.0, 1.0)
        wd = self._safe_float(self.pole_wd_var.get(), 4443.0, 0.0)
        wn = math.hypot(sig, wd)
        fn = wn / (2.0 * math.pi)
        zeta = sig / max(1e-9, wn)
        q = 1.0 / max(1e-6, 2.0 * zeta)
        damp_tag = "Under" if zeta < 0.98 else ("Crit" if zeta <= 1.02 else "Over")
        self.pole_preview_lbl.config(
            text=f"s=-{sig:.0f}±j{wd:.0f} | fn={fn:.0f}Hz, ζ={zeta:.2f}({damp_tag}), Q={q:.2f}"
        )

    def _on_spec_mode_change(self, auto_run=True):
        mode = self.spec_mode_var.get()
        flt_code = FILTER_MAP[self.filter_var.get()]
        if mode == "fc":
            self.pole_box.pack_forget()
            self.fc_box.pack(fill=tk.X)
            if flt_code in ("BPF_1ST", "BPF_SK", "BPF_MFB"):
                self.fc2_row.pack(fill=tk.X, padx=10, pady=2)
            else:
                self.fc2_row.pack_forget()
        else:
            self.fc_box.pack_forget()
            self.pole_box.pack(fill=tk.X)
            self._update_pole_preview()

        if auto_run:
            self.run_simulation(manual_override=False, use_target_spec=False)

    def _on_amp_or_filter_change(self, auto_run=False):
        amp_code = AMP_MAP[self.amp_var.get()]
        flt_code = FILTER_MAP[self.filter_var.get()]

        if amp_code == "OPAMP":
            self.op_mode_frame.pack(fill=tk.X, padx=10, pady=2, before=self.r1_row)
        else:
            self.op_mode_frame.pack_forget()

        if amp_code == "Instrumentation":
            self.rg_row.pack(fill=tk.X, padx=10, pady=(2, 1), before=self.flt_sec_lbl)
        else:
            self.rg_row.pack_forget()

        if amp_code in ("Differential", "Instrumentation", "Summing", "Subtractor"):
            self.v2_frame.pack(fill=tk.X, before=self.bottom_spacer)
            if hasattr(self, '_v2_freq_ctrl'):
                self._v2_freq_ctrl.pack(side=tk.LEFT, padx=(6, 6), pady=3)
        else:
            self.v2_frame.pack_forget()
            if hasattr(self, '_v2_freq_ctrl'):
                self._v2_freq_ctrl.pack_forget()

        if self.spec_mode_var.get() == "fc":
            if flt_code in ("BPF_1ST", "BPF_SK", "BPF_MFB"):
                self.fc2_row.pack(fill=tk.X, padx=10, pady=2)
            else:
                self.fc2_row.pack_forget()

        if auto_run:
            self.run_simulation(manual_override=False, use_target_spec=False)

    def _on_click_spec_synthesize(self):
        self.run_simulation(manual_override=False, use_target_spec=True)

    def update_opt_buttons(self, mode: str):
        self.opt_mode = mode
        btn_map = {
            "performance": self.btn_opt_perf,
            "area": self.btn_opt_area,
            "power": self.btn_opt_power,
        }
        for k, btn in btn_map.items():
            if k == mode:
                btn.config(bg="#0F4C81", fg="#FFFFFF")
            else:
                btn.config(bg="#E2E8F0", fg="#334155")

    def set_opt_mode(self, mode: str):
        self.update_opt_buttons(mode)
        self.run_simulation(manual_override=False, use_target_spec=True)

    def _apply_mc_tol(self, tol_str: str):
        self.mc_tol_var.set(tol_str)
        self.run_simulation(manual_override=True, use_target_spec=False, keep_filter_from_last=True)

    def _rerun_lsm_benchmark(self):
        cur_seed = int(self._safe_float(self.mc_seed_var.get(), 42, 1))
        self.mc_seed_var.set(str((cur_seed % 999) + 1))
        self.run_simulation(manual_override=True, use_target_spec=False, keep_filter_from_last=True)

    def _apply_gd_solution(self):
        if not self.last_result or "gd_opt_R1" not in self.last_result:
            return
        res = self.last_result
        self.r1_var.set(str(int(res["gd_opt_R1"])) if res["gd_opt_R1"] >= 100 else f"{res['gd_opt_R1']:.1f}")
        self.rf_var.set(str(int(res["gd_opt_Rf"])) if res["gd_opt_Rf"] >= 100 else f"{res['gd_opt_Rf']:.1f}")
        self.rg_var.set(str(int(res["gd_opt_Rg"])) if res["gd_opt_Rg"] >= 100 else f"{res['gd_opt_Rg']:.1f}")
        self._sync_sliders_from_vars()
        self._pending_gd_filter = (
            float(res["gd_opt_Rf1"]),
            float(res["gd_opt_Cf1"]),
            float(res["gd_opt_Rf2"]),
            float(res["gd_opt_Cf2"]),
        )
        self.run_simulation(manual_override=True, use_target_spec=False, keep_filter_from_last=True)

    def set_graph_category(self, cat_key: str):
        target_view = self._cat_last_view.get(cat_key)
        if not target_view:
            for ck, _cl, items in GRAPH_CATEGORIES:
                if ck == cat_key and items:
                    target_view = items[0][0]
                    break
        if target_view:
            self.set_graph_view(target_view)

    def set_graph_view(self, view: str):
        self.graph_view = view
        cat_key = self._view_to_cat.get(view, "freq_stab")
        self.graph_category = cat_key
        self._cat_last_view[cat_key] = view

        title_map = {
            "freq": "주파수 영역 응답 (Bode Plot)",
            "pz": "s-Plane Pole-Zero Map (목표 극점 × vs 실제 E24 극점 ○)",
            "time_signal": "시간 영역 응답 (사용자 설정 입력 신호 V1/V2 기준)",
            "step": "Step 응답 (RK4 과도 해석 — 실제 합성 Pole/ζ 반영)",
            "sine_noise": "사인파 + 고주파 노이즈 필터링 응답",
            "mc": "몬테카를로(Monte-Carlo) 소자 공차 분포 & 스펙 수율(Yield) 분석",
            "bench_lsm": "수치적분 SNR(dB) vs 연산시간 벤치마크 & LSM 파라미터 역추정",
            "gd": "경사하강법(Gradient Descent) 회로 소자 최적화 & Loss 수렴 곡선",
        }
        self.graph_title_lbl.config(text=title_map.get(view, "응답 그래프"))

        # 1단 대분류 탭 스타일 갱신 (선택: 남색, 비선택: 통일된 연회색)
        for ck, c_btn in self.cat_btns.items():
            if ck == cat_key:
                c_btn.config(bg="#0F4C81", fg="#FFFFFF")
            else:
                c_btn.config(bg="#E2E8F0", fg="#334155")

        # 2단 세부 그래프 탭 재구성 (현재 대분류 항목만 표시, 비선택은 모두 연회색 통일)
        for btn in self.view_btns.values():
            btn.pack_forget()
        for ck, _cl, items in GRAPH_CATEGORIES:
            if ck == cat_key:
                for k, _lbl in items:
                    btn = self.view_btns[k]
                    if k == view:
                        btn.config(bg="#0F4C81", fg="#FFFFFF")
                    else:
                        btn.config(bg="#E2E8F0", fg="#334155")
                    btn.pack(side=tk.LEFT, padx=(0, 4), pady=3)
                break

        for bar in (self.freq_bar, self.mc_bar, self.lsm_bar, self.gd_bar):
            bar.pack_forget()
        if view == "mc":
            self.mc_bar.pack(fill=tk.X)
        elif view == "bench_lsm":
            self.lsm_bar.pack(fill=tk.X)
        elif view == "gd":
            self.gd_bar.pack(fill=tk.X)
        else:
            self.freq_bar.pack(fill=tk.X)

        if view in ("freq", "pz", "time_signal", "mc", "bench_lsm", "gd"):
            if self.last_result:
                self._plot_results(self.last_result)
        else:
            self.run_simulation(manual_override=True, use_target_spec=False, keep_filter_from_last=True)

    def _safe_float(self, s, default, min_val=None):
        try:
            v = float(s)
            if min_val is not None and v < min_val:
                return default
            return v
        except (ValueError, TypeError):
            return default

    # --------------------------------------------------------------------------
    # Exact Python MNA/Pole/Power Post-Processor (Ensures full accuracy even if
    # Windows circuit_engine.exe is an older binary without new JSON fields)
    # --------------------------------------------------------------------------
    def _synth_amp_e24_py(self, amp_code: str, op_mode: str, opt_mode: str, target_gain: float):
        target_gain = max(0.1, abs(target_gain))
        r1_min = 100e3 if opt_mode == "power" else (2.2e3 if opt_mode == "performance" else 4.7e3)
        r1_max = 1.0e6 if opt_mode == "power" else (470e3 if opt_mode == "performance" else 22e3)
        r_grid = [
            b * (10.0 ** dec)
            for dec in range(3, 7)
            for b in E24_BASE
            if r1_min <= b * (10.0 ** dec) <= r1_max
        ] or [10000.0]

        best_score = 1e30
        best = (10000.0, 20000.0, 10000.0)
        for r1 in r_grid:
            rf_ideal = r1 * target_gain
            rg_cand = r1
            if amp_code == "OPAMP" and op_mode == "Non-Inverting":
                rf_ideal = r1 * max(0.05, target_gain - 1.0)
            elif amp_code == "Instrumentation":
                g_b = 2.0 if target_gain >= 4.0 else 1.0
                rf_ideal = r1 * g_b
                g_a = max(1.1, target_gain / g_b)
                rg_cand = max(200.0, min(2.0e6, _snap_e24(2.0 * r1 / max(0.05, g_a - 1.0))))
            rf = _snap_e24(max(100.0, min(10.0e6, rf_ideal)))
            if amp_code == "OPAMP" and op_mode == "Non-Inverting":
                g_act = 1.0 + rf / r1
            elif amp_code == "Instrumentation":
                g_act = (1.0 + 2.0 * r1 / rg_cand) * (rf / r1)
            else:
                g_act = rf / r1
            rel_err = abs(g_act - target_gain) / target_gain
            if opt_mode == "performance":
                mid_tie = abs(math.log10(r1) - math.log10(15000.0))
                score = rel_err * 1000.0 + mid_tie * 0.01
            elif opt_mode == "power":
                score = rel_err * 100.0 + ((1.0 / (r1 + rf)) * 1e4) * 0.20
            else:
                score = rel_err * 100.0 + ((r1 + rf) / 1e6) * 0.20
            if score < best_score:
                best_score = score
                best = (r1, rf, rg_cand)
        return best

    def _synth_filter_pole_py(self, flt_code: str, opt_mode: str, sigma: float, wd: float, fc2_bpf: float):
        sigma = max(1.0, sigma)
        wd = max(0.0, wd)
        wn = math.hypot(sigma, wd)
        tau = 1.0 / max(1.0, wn)
        is_bpf = flt_code in ("BPF_1ST", "BPF_SK", "BPF_MFB")

        if opt_mode == "performance":
            r_cands = [
                b * (10.0 ** dec)
                for dec in (3, 4, 5)
                for b in E24_BASE
                if 2.2e3 <= b * (10.0 ** dec) <= 220e3
            ]
            best_score = 1e30
            best = (10000.0, 10e-9, 10000.0, 10e-9)
            for rb in r_cands:
                if flt_code in ("LPF_1ST", "HPF_1ST"):
                    cb = _snap_e24(1.0 / (sigma * rb))
                    err = abs((1.0 / (rb * cb)) - sigma) / sigma
                    cand = (rb, cb, rb, cb)
                elif flt_code == "LPF_SK":
                    c1 = _snap_e24(1.0 / (sigma * rb))
                    c2 = _snap_e24(sigma / (wn * wn * rb))
                    wn_a = 1.0 / math.sqrt(rb * rb * c1 * c2)
                    sig_a = (1.0 / rb) / c1
                    wd_a = math.sqrt(max(0.0, wn_a * wn_a - sig_a * sig_a)) if sig_a < wn_a else 0.0
                    err = math.hypot(sig_a - sigma, wd_a - wd) / wn
                    cand = (rb, c1, rb, c2)
                elif flt_code == "HPF_SK":
                    cb = _snap_e24(tau / rb)
                    r1 = _snap_e24(max(100.0, sigma / (wn * wn * cb)))
                    r2 = _snap_e24(max(100.0, 1.0 / (sigma * cb)))
                    wn_a = 1.0 / math.sqrt(r1 * r2 * cb * cb)
                    sig_a = 1.0 / (r2 * cb)
                    wd_a = math.sqrt(max(0.0, wn_a * wn_a - sig_a * sig_a)) if sig_a < wn_a else 0.0
                    err = math.hypot(sig_a - sigma, wd_a - wd) / wn
                    cand = (r1, cb, r2, cb)
                elif flt_code == "LPF_MFB":
                    c1 = _snap_e24(1.5 / (sigma * rb))
                    c2 = _snap_e24((2.0 * sigma) / (3.0 * wn * wn * rb))
                    wn_a = 1.0 / math.sqrt(rb * rb * c1 * c2)
                    sig_a = (1.5 / rb) / c1
                    wd_a = math.sqrt(max(0.0, wn_a * wn_a - sig_a * sig_a)) if sig_a < wn_a else 0.0
                    err = math.hypot(sig_a - sigma, wd_a - wd) / wn
                    cand = (rb, c1, rb, c2)
                elif flt_code == "HPF_MFB":
                    cb = _snap_e24(tau / rb)
                    r1 = _snap_e24(max(100.0, (2.0 * sigma) / (3.0 * wn * wn * cb)))
                    r2 = _snap_e24(max(100.0, 1.5 / (sigma * cb)))
                    wn_a = 1.0 / math.sqrt(r1 * r2 * cb * cb)
                    sig_a = 1.5 / (r2 * cb)
                    wd_a = math.sqrt(max(0.0, wn_a * wn_a - sig_a * sig_a)) if sig_a < wn_a else 0.0
                    err = math.hypot(sig_a - sigma, wd_a - wd) / wn
                    cand = (r1, cb, r2, cb)
                else:
                    c1 = _snap_e24(1.0 / (wn * rb))
                    err = abs((1.0 / (rb * c1)) - wn) / wn
                    cand = (rb, c1, rb, c1)
                score = err + 1e-4 * abs(math.log10(rb) - math.log10(20000.0))
                if score < best_score:
                    best_score = score
                    best = cand
            if is_bpf:
                wn2 = 2.0 * math.pi * max(10.0, fc2_bpf)
                best_e2 = 1e30
                b_r2, b_c2 = best[2], best[3]
                for rb2 in r_cands:
                    cb2 = _snap_e24(1.0 / (wn2 * rb2))
                    e2 = abs((1.0 / (rb2 * cb2)) - wn2) / wn2 + 1e-4 * abs(math.log10(rb2) - math.log10(20000.0))
                    if e2 < best_e2:
                        best_e2 = e2
                        b_r2, b_c2 = rb2, cb2
                best = (best[0], best[1], b_r2, b_c2)
            return best

        r_opt = math.sqrt((K_C_AREA_F / K_R_AREA_OHM) * tau)
        if opt_mode == "power":
            r_opt = min(2.2e6, max(r_opt * 6.0, 220e3))
        else:
            r_opt = max(1.0e3, min(220e3, r_opt))

        if flt_code in ("LPF_1ST", "HPF_1ST"):
            rb = _snap_e24(r_opt)
            cb = _snap_e24(1.0 / (sigma * rb))
            return rb, cb, rb, cb
        elif flt_code == "LPF_SK":
            rb = _snap_e24(r_opt)
            return rb, _snap_e24(1.0 / (sigma * rb)), rb, _snap_e24(sigma / (wn * wn * rb))
        elif flt_code == "HPF_SK":
            cb = _snap_e24(tau / r_opt)
            return _snap_e24(max(100.0, sigma / (wn * wn * cb))), cb, _snap_e24(max(100.0, 1.0 / (sigma * cb))), cb
        elif flt_code == "LPF_MFB":
            rb = _snap_e24(r_opt)
            return rb, _snap_e24(1.5 / (sigma * rb)), rb, _snap_e24((2.0 * sigma) / (3.0 * wn * wn * rb))
        elif flt_code == "HPF_MFB":
            cb = _snap_e24(tau / r_opt)
            return _snap_e24(max(100.0, (2.0 * sigma) / (3.0 * wn * wn * cb))), cb, _snap_e24(max(100.0, 1.5 / (sigma * cb))), cb
        else:
            r1_b = _snap_e24(r_opt)
            c1_b = _snap_e24(1.0 / (wn * r1_b))
            wn2 = 2.0 * math.pi * max(10.0, fc2_bpf)
            r2_opt = math.sqrt((K_C_AREA_F / K_R_AREA_OHM) / wn2)
            r2_opt = min(2.2e6, max(r2_opt * 6.0, 220e3)) if opt_mode == "power" else max(1.0e3, min(220e3, r2_opt))
            r2_b = _snap_e24(r2_opt)
            c2_b = _snap_e24(1.0 / (wn2 * r2_b))
            return r1_b, c1_b, r2_b, c2_b

    def _postprocess_analog_result(self, res: dict, payload: dict) -> dict:
        """C++ 바이너리가 구버전이거나 특정 필드가 누락된 경우에도 Pole/Power/Bode를 100% 정밀 보정"""
        amp_code = payload["amp_type"]
        op_mode = payload["opamp_mode"]
        flt_code = payload["filter_type"]
        opt_mode = payload["opt_mode"]
        spec_mode = payload["spec_mode"]

        is_1st = flt_code in ("LPF_1ST", "HPF_1ST")
        is_bpf = flt_code in ("BPF_1ST", "BPF_SK", "BPF_MFB")

        fc1 = payload["fc1"]
        fc2 = payload["fc2"]
        pole_sigma = payload["pole_sigma"]
        pole_wd = payload["pole_wd"]

        if spec_mode == "fc":
            wn_t = 2.0 * math.pi * fc1
            pole_sigma = wn_t if is_1st else wn_t * 0.70710678
            pole_wd = 0.0 if is_1st else wn_t * 0.70710678
        else:
            wn_t = math.hypot(pole_sigma, pole_wd)
            if is_1st:
                pole_wd = 0.0
                fc1 = pole_sigma / (2.0 * math.pi)
            else:
                fc1 = wn_t / (2.0 * math.pi)
            if fc2 <= fc1 + 10.0:
                fc2 = fc1 * 5.0

        # If C++ binary was stale (missing p_static_uw or actual_poles_re), compute exact synthesis & Bode & Power
        needs_py_sync = ("p_static_uw" not in res) or ("actual_poles_re" not in res) or ("mc_fc_samples" not in res)
        if needs_py_sync:
            if not payload["manual_override"] and payload["use_target_spec"]:
                R1, Rf, Rg = self._synth_amp_e24_py(amp_code, op_mode, opt_mode, payload["target_gain"])
            else:
                R1, Rf, Rg = payload["R1"], payload["Rf"], payload["Rg"]

            if payload["manual_override"] and "Rf1" in payload:
                Rf1, Cf1, Rf2, Cf2 = payload["Rf1"], payload["Cf1"], payload["Rf2"], payload["Cf2"]
            else:
                Rf1, Cf1, Rf2, Cf2 = self._synth_filter_pole_py(flt_code, opt_mode, pole_sigma, pole_wd, fc2)

            res["R1"], res["Rf"], res["Rg"] = R1, Rf, Rg
            res["Rf1"], res["Cf1"], res["Rf2"], res["Cf2"] = Rf1, Cf1, Rf2, Cf2
        else:
            R1, Rf, Rg = res["R1"], res["Rf"], res["Rg"]
            Rf1, Cf1, Rf2, Cf2 = res["Rf1"], res["Cf1"], res["Rf2"], res["Cf2"]

        # Exact Pole & Frequency Extraction from E24 values
        t_re, t_im, a_re, a_im = [], [], [], []
        if is_1st:
            sigma_act = 1.0 / (Rf1 * Cf1)
            wn_act = sigma_act
            wd_act = 0.0
            zeta_act = 1.0
            q_act = 0.5
            fc1_act = wn_act / (2.0 * math.pi)
            fc2_act = fc1_act
            a_re, a_im = [-sigma_act], [0.0]
            t_re, t_im = [-pole_sigma], [0.0]
        elif not is_bpf:
            wn_act = 1.0 / math.sqrt(Rf1 * Rf2 * Cf1 * Cf2)
            if flt_code == "LPF_SK":
                sigma_act = 0.5 * (1.0 / Rf1 + 1.0 / Rf2) / Cf1
            elif flt_code == "HPF_SK":
                sigma_act = 0.5 * (Cf1 + Cf2) / (Rf2 * Cf1 * Cf2)
            elif flt_code == "LPF_MFB":
                sigma_act = 0.5 * (2.0 / Rf1 + 1.0 / Rf2) / Cf1
            else:
                sigma_act = 0.5 * (2.0 * Cf1 + Cf2) / (Rf2 * Cf1 * Cf2)
            zeta_act = sigma_act / max(1e-9, wn_act)
            q_act = 1.0 / max(1e-6, 2.0 * zeta_act)
            fc1_act = wn_act / (2.0 * math.pi)
            fc2_act = fc1_act
            if sigma_act < wn_act:
                wd_act = math.sqrt(wn_act * wn_act - sigma_act * sigma_act)
                a_re = [-sigma_act, -sigma_act]
                a_im = [wd_act, -wd_act]
            else:
                disc = math.sqrt(max(0.0, sigma_act * sigma_act - wn_act * wn_act))
                wd_act = 0.0
                a_re = [-sigma_act + disc, -sigma_act - disc]
                a_im = [0.0, 0.0]
            if pole_wd > 1e-6:
                t_re = [-pole_sigma, -pole_sigma]
                t_im = [pole_wd, -pole_wd]
            else:
                t_re = [-pole_sigma, -pole_sigma]
                t_im = [0.0, 0.0]
        else:
            fc1_act = 1.0 / (2.0 * math.pi * Rf1 * Cf1)
            fc2_act = 1.0 / (2.0 * math.pi * Rf2 * Cf2)
            wn_act = 2.0 * math.pi * fc1_act
            wn2_act = 2.0 * math.pi * fc2_act
            if flt_code == "BPF_1ST":
                sigma_act, wd_act, zeta_act, q_act = wn_act, 0.0, 1.0, 0.5
                a_re, a_im = [-wn_act, -wn2_act], [0.0, 0.0]
                t_re, t_im = [-2.0 * math.pi * fc1, -2.0 * math.pi * fc2], [0.0, 0.0]
            else:
                sigma_act = wn_act * 0.70710678
                wd_act = wn_act * 0.70710678
                zeta_act, q_act = 0.70710678, 0.70710678
                a_re = [-sigma_act, -sigma_act, -wn2_act * 0.70710678, -wn2_act * 0.70710678]
                a_im = [wd_act, -wd_act, wn2_act * 0.70710678, -wn2_act * 0.70710678]
                t_re = [-pole_sigma, -pole_sigma]
                t_im = [pole_wd, -pole_wd]

        wn_target = math.hypot(pole_sigma, pole_wd)
        pole_dist = math.hypot(sigma_act - pole_sigma, wd_act - pole_wd)
        pole_err_pct = (pole_dist / wn_target * 100.0) if wn_target > 1e-6 else 0.0
        fc_err_pct = abs(fc1_act - fc1) / max(1.0, fc1) * 100.0
        if is_bpf:
            fc_err_pct = 0.5 * (fc_err_pct + abs(fc2_act - fc2) / max(1.0, fc2) * 100.0)

        os_pct = (math.exp(-math.pi * zeta_act / math.sqrt(1.0 - zeta_act * zeta_act)) * 100.0) if zeta_act < 0.999 else 0.0

        res["fc1_actual"] = fc1_act
        res["fc2_actual"] = fc2_act
        res["fc_error_pct"] = fc_err_pct
        res["pole_target_sigma"] = pole_sigma
        res["pole_target_wd"] = pole_wd
        res["pole_actual_sigma"] = sigma_act
        res["pole_actual_wd"] = wd_act
        res["pole_error_pct"] = pole_err_pct
        res["zeta_actual"] = zeta_act
        res["q_actual"] = q_act
        res["overshoot_pct"] = os_pct
        res["actual_poles_re"] = a_re
        res["actual_poles_im"] = a_im
        res["target_poles_re"] = t_re
        res["target_poles_im"] = t_im

        # Gain & Area & Rigorous MNA Power Breakdown
        if amp_code == "OPAMP":
            g_act = (1.0 + Rf / R1) if op_mode == "Non-Inverting" else (Rf / R1)
        elif amp_code == "Instrumentation":
            g_act = (1.0 + 2.0 * R1 / Rg) * (Rf / R1)
        else:
            g_act = Rf / R1
        gain_err_pct = abs(g_act - payload["target_gain"]) / max(1e-6, payload["target_gain"]) * 100.0
        res["gain_actual"] = g_act
        res["gain_error_pct"] = gain_err_pct

        n_opamps_amp = 3 if amp_code == "Instrumentation" else 1
        n_opamps_flt = 0 if flt_code in ("LPF_1ST", "HPF_1ST", "BPF_1ST") else (2 if flt_code in ("BPF_SK", "BPF_MFB") else 1)
        n_opamps = n_opamps_amp + n_opamps_flt

        r_tot = R1 + Rf + (Rg if amp_code == "Instrumentation" else 0.0)
        if flt_code in ("LPF_1ST", "HPF_1ST"):
            r_tot += Rf1
            c_tot = Cf1
        elif flt_code == "LPF_MFB":
            r_tot += 2.0 * Rf1 + Rf2
            c_tot = Cf1 + Cf2
        elif flt_code == "HPF_MFB":
            r_tot += Rf1 + Rf2
            c_tot = 2.0 * Cf1 + Cf2
        else:
            r_tot += Rf1 + Rf2
            c_tot = Cf1 + Cf2

        est_area = n_opamps * AREA_OPAMP + K_R_AREA_OHM * r_tot + K_C_AREA_F * c_tot
        res["est_area_um2"] = est_area

        if needs_py_sync:
            iq_ua = payload["iq_ua"]
            v1_dc, v1_ac, v1_freq = payload["v1_dc"], payload["v1_ac"], payload["v1_freq"]
            v2_dc, v2_ac = payload["v2_dc"], payload["v2_ac"]

            p_static_w = n_opamps * (2.0 * V_RAIL) * (iq_ua * 1e-6)
            v1_rms2 = v1_dc * v1_dc + 0.5 * v1_ac * v1_ac
            v2_rms2 = v2_dc * v2_dc + 0.5 * v2_ac * v2_ac

            if amp_code == "OPAMP" and op_mode == "Non-Inverting":
                vout1_dc = (1.0 + Rf / R1) * v1_dc
                vout1_pk = (1.0 + Rf / R1) * v1_ac
            elif amp_code == "OPAMP":
                vout1_dc = -(Rf / R1) * v1_dc
                vout1_pk = (Rf / R1) * v1_ac
            elif amp_code in ("Differential", "Subtractor"):
                vout1_dc = (Rf / R1) * (v2_dc - v1_dc)
                vout1_pk = (Rf / R1) * (v1_ac + v2_ac)
            elif amp_code == "Summing":
                vout1_dc = -(Rf / R1) * (v1_dc + v2_dc)
                vout1_pk = (Rf / R1) * (v1_ac + v2_ac)
            else:
                gi = (1.0 + 2.0 * R1 / Rg) * (Rf / R1)
                vout1_dc = gi * (v2_dc - v1_dc)
                vout1_pk = gi * (v1_ac + v2_ac)

            vout1_dc = max(-V_RAIL, min(V_RAIL, vout1_dc))
            vout1_pk = min(max(0.0, V_RAIL - abs(vout1_dc)), vout1_pk)
            vout1_rms2 = vout1_dc * vout1_dc + 0.5 * vout1_pk * vout1_pk

            if amp_code == "OPAMP" and op_mode == "Non-Inverting":
                p_res_amp_w = vout1_rms2 / (R1 + Rf)
                i_fb_dc, i_fb_pk = vout1_dc / (R1 + Rf), vout1_pk / (R1 + Rf)
            elif amp_code == "OPAMP":
                p_res_amp_w = v1_rms2 / R1 + vout1_rms2 / Rf
                i_fb_dc, i_fb_pk = vout1_dc / Rf, vout1_pk / Rf
            elif amp_code in ("Differential", "Subtractor"):
                k_div = Rf / (R1 + Rf)
                vp_dc, vp_ac = k_div * v2_dc, k_div * v2_ac
                p_res_amp_w = (
                    v2_rms2 / (R1 + Rf)
                    + ((v1_dc - vp_dc) ** 2 + 0.5 * (v1_ac ** 2 + vp_ac ** 2)) / R1
                    + ((vout1_dc - vp_dc) ** 2 + 0.5 * (vout1_pk ** 2 + vp_ac ** 2)) / Rf
                )
                i_fb_dc, i_fb_pk = (vout1_dc - vp_dc) / Rf, (vout1_pk + vp_ac) / Rf
            elif amp_code == "Summing":
                p_res_amp_w = v1_rms2 / R1 + v2_rms2 / R1 + vout1_rms2 / Rf
                i_fb_dc, i_fb_pk = vout1_dc / Rf, vout1_pk / Rf
            else:
                dv_dc = v1_dc - v2_dc
                dv_rms2 = dv_dc * dv_dc + 0.5 * (v1_ac ** 2 + v2_ac ** 2)
                i_rg_rms2 = dv_rms2 / (Rg * Rg)
                p_res_amp_w = i_rg_rms2 * (Rg + 2.0 * R1) + vout1_rms2 / Rf + dv_rms2 * ((1.0 + 2.0 * R1 / Rg) ** 2) / (R1 + Rf)
                i_fb_dc, i_fb_pk = vout1_dc / Rf + dv_dc / Rg, vout1_pk / Rf + math.sqrt(2.0 * i_rg_rms2)

            p_res_flt_w = vout1_rms2 / max(100.0, Rf1 + Rf2)
            w_sig = 2.0 * math.pi * v1_freq
            i_flt_in_pk = vout1_pk * (1.0 / max(100.0, Rf1) + w_sig * Cf1)
            p_sup_amp = V_RAIL * _avg_abs_dc_ac(abs(i_fb_dc), abs(i_fb_pk) + i_flt_in_pk)
            p_sup_flt = (V_RAIL * _avg_abs_dc_ac(0.0, vout1_pk * w_sig * (Cf1 + Cf2))) if n_opamps_flt > 0 else 0.0
            p_out_loss_w = max(0.0, (p_sup_amp + p_sup_flt) - 0.5 * (p_res_amp_w + p_res_flt_w))
            p_tot_w = p_static_w + p_res_amp_w + p_res_flt_w + p_out_loss_w

            res["p_static_uw"] = p_static_w * 1e6
            res["p_res_amp_uw"] = p_res_amp_w * 1e6
            res["p_res_flt_uw"] = p_res_flt_w * 1e6
            res["p_opamp_out_uw"] = p_out_loss_w * 1e6
            res["est_power_uw"] = p_tot_w * 1e6

            # Also synthesize accurate Bode Plot curves matching E24 poles & gain
            freqs = res.get("freq", [])
            if freqs:
                new_mag, new_phase, new_ideal = [], [], []
                prev_ph = 0.0
                for idx, f in enumerate(freqs):
                    w = 2.0 * math.pi * f
                    s = complex(0.0, w)
                    # Non-ideal Op-Amp GBW=2MHz rolloff
                    h_amp = g_act / (1.0 + s / (2.0 * math.pi * 2.0e6 / max(1.0, g_act)))
                    if amp_code == "OPAMP" and op_mode == "Inverting":
                        h_amp = -h_amp
                    if flt_code == "LPF_1ST":
                        h_flt = wn_act / (s + wn_act)
                    elif flt_code == "HPF_1ST":
                        h_flt = s / (s + wn_act)
                    elif flt_code in ("LPF_SK", "LPF_MFB"):
                        sgn = -1.0 if flt_code == "LPF_MFB" else 1.0
                        h_flt = sgn * (wn_act ** 2) / (s * s + 2.0 * sigma_act * s + wn_act ** 2)
                    elif flt_code in ("HPF_SK", "HPF_MFB"):
                        sgn = -1.0 if flt_code == "HPF_MFB" else 1.0
                        h_flt = sgn * (s * s) / (s * s + 2.0 * sigma_act * s + wn_act ** 2)
                    else:
                        w_hp = 2.0 * math.pi * fc1_act
                        w_lp = 2.0 * math.pi * fc2_act
                        if flt_code == "BPF_1ST":
                            h_flt = (s / (s + w_hp)) * (w_lp / (s + w_lp))
                        else:
                            h_flt = ((s * s) / (s * s + 1.4142 * w_hp * s + w_hp * w_hp)) * ((w_lp * w_lp) / (s * s + 1.4142 * w_lp * s + w_lp * w_lp))
                    h_tot = h_amp * h_flt
                    mdb = 20.0 * math.log10(max(1e-12, abs(h_tot)))
                    idb = 20.0 * math.log10(max(1e-12, g_act * abs(h_flt)))
                    ph = math.degrees(cmath.phase(h_tot))
                    if idx > 0:
                        while ph - prev_ph > 180.0:
                            ph -= 360.0
                        while ph - prev_ph < -180.0:
                            ph += 360.0
                    prev_ph = ph
                    new_mag.append(mdb)
                    new_ideal.append(idb)
                    new_phase.append(ph)
                res["mag_db"] = new_mag
                res["ideal_mag_db"] = new_ideal
                res["phase_deg"] = new_phase

        res["pass_gain"] = (gain_err_pct <= 5.0)
        res["pass_pole"] = (pole_err_pct <= 8.0)
        res["pass_power"] = (res.get("est_power_uw", 0.0) <= payload["p_max_uw"])
        res["pass_area"] = (est_area <= payload["a_max_um2"])
        res["pass_spec"] = res["pass_gain"] and res["pass_pole"] and res["pass_power"] and res["pass_area"]
        self._ensure_ee370_analytics_fallback(res, payload)
        return res

    def _ensure_ee370_analytics_fallback(self, res: dict, payload: dict):
        """C++ 바이너리가 구버전(MC/SNR&LSM/GD 필드 미포함)일 때도 동일한 알고리즘으로 완벽 보완"""
        amp_code = payload["amp_type"]
        op_mode = payload["opamp_mode"]
        flt_code = payload["filter_type"]
        opt_mode = payload["opt_mode"]
        is_bpf = flt_code in ("BPF_1ST", "BPF_SK", "BPF_MFB")

        R1, Rf, Rg = float(res["R1"]), float(res["Rf"]), float(res["Rg"])
        Rf1, Cf1, Rf2, Cf2 = float(res["Rf1"]), float(res["Cf1"]), float(res["Rf2"]), float(res["Cf2"])
        fc1_act = max(1.0, float(res.get("fc1_actual", payload["fc1"])))
        fc1_tgt = max(1.0, float(payload["fc1"]))
        g_tgt = max(0.1, float(payload["target_gain"]))
        g_act = max(0.1, float(res.get("gain_actual", g_tgt)))

        mc_tol_pct = max(0.1, min(30.0, float(payload.get("mc_tol_pct", 5.0))))
        mc_trials = int(max(100, min(5000, int(payload.get("mc_trials", 1000)))))
        mc_seed = int(max(1, int(payload.get("mc_seed", 42))))

        # 1. Monte-Carlo Gaussian Tolerance & Yield Fallback
        if "mc_fc_samples" not in res or len(res.get("mc_fc_samples", [])) < 50:
            rng = random.Random(mc_seed)
            sigma_rel = (mc_tol_pct / 100.0) / 3.0
            fc_samples, g_samples = [], []
            sum_fc = sum_fc2 = sum_g = sum_g2 = 0.0
            pass_both = pass_g = pass_f = 0

            for _ in range(mc_trials):
                r1_s = R1 * max(0.2, rng.gauss(1.0, sigma_rel))
                rf_s = Rf * max(0.2, rng.gauss(1.0, sigma_rel))
                rg_s = Rg * max(0.2, rng.gauss(1.0, sigma_rel))
                rf1_s = Rf1 * max(0.2, rng.gauss(1.0, sigma_rel))
                cf1_s = Cf1 * max(0.2, rng.gauss(1.0, sigma_rel))
                rf2_s = Rf2 * max(0.2, rng.gauss(1.0, sigma_rel))
                cf2_s = Cf2 * max(0.2, rng.gauss(1.0, sigma_rel))

                if amp_code == "OPAMP":
                    g_s = (1.0 + rf_s / r1_s) if op_mode == "Non-Inverting" else (rf_s / r1_s)
                elif amp_code == "Instrumentation":
                    g_s = (1.0 + 2.0 * r1_s / rg_s) * (rf_s / r1_s)
                else:
                    g_s = rf_s / r1_s

                if flt_code in ("LPF_1ST", "HPF_1ST") or is_bpf:
                    fc_s = 1.0 / (2.0 * math.pi * rf1_s * cf1_s)
                else:
                    fc_s = 1.0 / (2.0 * math.pi * math.sqrt(rf1_s * rf2_s * cf1_s * cf2_s))

                fc_samples.append(fc_s)
                g_samples.append(g_s)
                sum_fc += fc_s
                sum_fc2 += fc_s * fc_s
                sum_g += g_s
                sum_g2 += g_s * g_s

                ok_g = abs(g_s - g_tgt) / g_tgt <= 0.05
                ok_f = abs(fc_s - fc1_tgt) / fc1_tgt <= 0.10
                if ok_g:
                    pass_g += 1
                if ok_f:
                    pass_f += 1
                if ok_g and ok_f:
                    pass_both += 1

            fc_mean = sum_fc / mc_trials
            fc_var = max(0.0, sum_fc2 / mc_trials - fc_mean * fc_mean)
            g_mean = sum_g / mc_trials
            g_var = max(0.0, sum_g2 / mc_trials - g_mean * g_mean)

            res["mc_tol_pct"] = mc_tol_pct
            res["mc_trials"] = mc_trials
            res["mc_fc_mean"] = fc_mean
            res["mc_fc_var"] = fc_var
            res["mc_fc_std"] = math.sqrt(fc_var)
            res["mc_gain_mean"] = g_mean
            res["mc_gain_var"] = g_var
            res["mc_gain_std"] = math.sqrt(g_var)
            res["mc_yield_pct"] = 100.0 * pass_both / mc_trials
            res["mc_yield_gain_pct"] = 100.0 * pass_g / mc_trials
            res["mc_yield_fc_pct"] = 100.0 * pass_f / mc_trials
            res["mc_fc_samples"] = fc_samples
            res["mc_gain_samples"] = g_samples

        # 3. SNR vs Elapsed Time Benchmark (dt = T * 2^-k) & LSM Exponential Fit Fallback
        if "bench_k" not in res or "lsm_t_ms" not in res:
            tau_true = 1.0 / max(1.0, 2.0 * math.pi * fc1_act)
            T_bench = 4.0 * tau_true
            bk, bdt, snr_e_arr, snr_r_arr, t_e_arr, t_r_arr = [], [], [], [], [], []
            reps = 12
            for k in range(4, 11):
                n_steps = 1 << k
                h = T_bench / n_steps

                t0 = time.perf_counter()
                sp_e = np_e = 0.0
                for rep in range(reps):
                    y = 0.0
                    for i in range(1, n_steps + 1):
                        y += h * ((1.0 - y) / tau_true)
                        if rep == 0:
                            y_ex = 1.0 - math.exp(-(i * h) / tau_true)
                            sp_e += y_ex * y_ex
                            np_e += (y - y_ex) ** 2
                us_e = (time.perf_counter() - t0) * 1e6 / reps
                snr_e = 10.0 * math.log10(max(1e-18, sp_e) / max(1e-18, np_e))

                t1 = time.perf_counter()
                sp_r = np_r = 0.0
                for rep in range(reps):
                    y = 0.0
                    for i in range(1, n_steps + 1):
                        k1 = (1.0 - y) / tau_true
                        k2 = (1.0 - (y + 0.5 * h * k1)) / tau_true
                        k3 = (1.0 - (y + 0.5 * h * k2)) / tau_true
                        k4 = (1.0 - (y + h * k3)) / tau_true
                        y += (h / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
                        if rep == 0:
                            y_ex = 1.0 - math.exp(-(i * h) / tau_true)
                            sp_r += y_ex * y_ex
                            np_r += (y - y_ex) ** 2
                us_r = (time.perf_counter() - t1) * 1e6 / reps
                snr_r = 10.0 * math.log10(max(1e-18, sp_r) / max(1e-18, np_r))

                bk.append(k)
                bdt.append(h * 1000.0)
                snr_e_arr.append(min(160.0, snr_e))
                snr_r_arr.append(min(160.0, snr_r))
                t_e_arr.append(max(0.05, us_e))
                t_r_arr.append(max(0.05, us_r))

            n_lsm = 40
            rng_lsm = random.Random(mc_seed + 101)
            v0_lsm = min(12.0, max(1.0, g_act))
            lsm_t, lsm_y = [], []
            s_t = s_t2 = s_z = s_tz = 0.0
            for i in range(n_lsm):
                t_sec = (2.2 * tau_true) * i / (n_lsm - 1)
                y_clean = v0_lsm * math.exp(-t_sec / tau_true)
                y_obs = max(0.02 * v0_lsm, y_clean * (1.0 + rng_lsm.gauss(0.0, 0.035)))
                lsm_t.append(t_sec)
                lsm_y.append(y_obs)
                z = math.log(y_obs)
                s_t += t_sec
                s_t2 += t_sec * t_sec
                s_z += z
                s_tz += t_sec * z

            det = s_t2 * n_lsm - s_t * s_t
            a_hat = ((n_lsm * s_tz - s_t * s_z) / det) if abs(det) > 1e-24 else (-1.0 / tau_true)
            lnb_hat = ((s_t2 * s_z - s_t * s_tz) / det) if abs(det) > 1e-24 else math.log(v0_lsm)
            b_hat = math.exp(lnb_hat)
            tau_est = (-1.0 / a_hat) if a_hat < -1e-12 else tau_true
            fc_est = 1.0 / (2.0 * math.pi * tau_est)
            lsm_err = abs(fc_est - fc1_act) / fc1_act * 100.0

            y_mean = sum(lsm_y) / n_lsm
            lsm_yf = [b_hat * math.exp(a_hat * ts) for ts in lsm_t]
            ss_res = sum((ym - yf) ** 2 for ym, yf in zip(lsm_y, lsm_yf))
            ss_tot = sum((ym - y_mean) ** 2 for ym in lsm_y)
            lsm_r2 = max(0.0, 1.0 - ss_res / ss_tot) if ss_tot > 1e-15 else 1.0

            res["bench_k"] = bk
            res["bench_dt_ms"] = bdt
            res["bench_snr_euler_db"] = snr_e_arr
            res["bench_snr_rk4_db"] = snr_r_arr
            res["bench_time_euler_us"] = t_e_arr
            res["bench_time_rk4_us"] = t_r_arr
            res["lsm_t_ms"] = [ts * 1000.0 for ts in lsm_t]
            res["lsm_y_meas"] = lsm_y
            res["lsm_y_fit"] = lsm_yf
            res["lsm_tau_true_ms"] = tau_true * 1000.0
            res["lsm_tau_est_ms"] = tau_est * 1000.0
            res["lsm_fc_true_hz"] = fc1_act
            res["lsm_fc_est_hz"] = fc_est
            res["lsm_fc_err_pct"] = lsm_err
            res["lsm_r2"] = lsm_r2

        # 4. Gradient Descent (GD) Circuit Optimizer Fallback
        if "gd_loss" not in res or len(res.get("gd_loss", [])) < 10:
            gd_lr = max(0.005, min(0.5, float(payload.get("gd_lr", 0.08))))
            gd_epochs = int(max(20, min(400, int(payload.get("gd_epochs", 120)))))
            n_opamps = (3 if amp_code == "Instrumentation" else 1) + (
                0 if flt_code in ("LPF_1ST", "HPF_1ST", "BPF_1ST") else (2 if flt_code in ("BPF_SK", "BPF_MFB") else 1)
            )
            cf2_ratio = Cf2 / max(1e-15, Cf1)
            rf2_ratio = Rf2 / max(1.0, Rf1)
            v1_ac = max(0.1, float(payload.get("v1_ac", 1.0)))
            iq_ua = float(payload.get("iq_ua", 1.0))
            p_max_uw = max(100.0, float(payload.get("p_max_uw", 3000.0)))
            a_max_um2 = max(1000.0, float(payload.get("a_max_um2", 25000.0)))

            def eval_gd(lr1, lrf, lrf1, lcf1):
                c_r1, c_rf, c_rf1, c_cf1 = math.exp(lr1), math.exp(lrf), math.exp(lrf1), math.exp(lcf1)
                if amp_code == "OPAMP":
                    cg = (1.0 + c_rf / c_r1) if op_mode == "Non-Inverting" else (c_rf / c_r1)
                elif amp_code == "Instrumentation":
                    cg = (1.0 + 2.0 * c_r1 / max(100.0, Rg)) * (c_rf / c_r1)
                else:
                    cg = c_rf / c_r1
                c_rf2, c_cf2 = c_rf1 * rf2_ratio, c_cf1 * cf2_ratio
                if flt_code in ("LPF_1ST", "HPF_1ST") or is_bpf:
                    cfc = 1.0 / (2.0 * math.pi * c_rf1 * c_cf1)
                else:
                    cfc = 1.0 / (2.0 * math.pi * math.sqrt(c_rf1 * c_rf2 * c_cf1 * c_cf2))
                ca = n_opamps * AREA_OPAMP + K_R_AREA_OHM * (c_r1 + c_rf + c_rf1 + c_rf2) + K_C_AREA_F * (c_cf1 + c_cf2)
                v_rms2 = 0.5 * (min(V_RAIL, cg * v1_ac) ** 2)
                cp = (n_opamps * 2.0 * V_RAIL * iq_ua) + (v_rms2 / max(200.0, c_r1 + c_rf) + v_rms2 / max(200.0, c_rf1 + c_rf2)) * 1e6
                eg = (cg - g_tgt) / g_tgt
                ef = (cfc - fc1_tgt) / fc1_tgt
                ppa = 0.0 if opt_mode == "performance" else 0.015 * (cp / p_max_uw if opt_mode == "power" else ca / a_max_um2)
                return eg * eg + ef * ef + ppa, cg, cfc, ca, cp

            u_r1 = math.log(max(1000.0, R1 * 0.72))
            u_rf = math.log(max(1000.0, Rf * 1.38))
            u_rf1 = math.log(max(1000.0, Rf1 * 1.45))
            u_cf1 = math.log(max(1e-12, Cf1 * 1.25))
            eps_fd = 1e-4

            ep_arr, loss_arr, g_hist, fc_hist = [], [], [], []
            init_g = init_fc = final_g = final_fc = opt_a = opt_p = 0.0
            for ep in range(gd_epochs + 1):
                loss_now, cg, cfc, ca, cp = eval_gd(u_r1, u_rf, u_rf1, u_cf1)
                if ep == 0:
                    init_g, init_fc = cg, cfc
                final_g, final_fc, opt_a, opt_p = cg, cfc, ca, cp
                ep_arr.append(ep)
                loss_arr.append(loss_now)
                g_hist.append(cg)
                fc_hist.append(cfc)
                if ep == gd_epochs:
                    break
                g_r1 = (eval_gd(u_r1 + eps_fd, u_rf, u_rf1, u_cf1)[0] - eval_gd(u_r1 - eps_fd, u_rf, u_rf1, u_cf1)[0]) / (2.0 * eps_fd)
                g_rf = (eval_gd(u_r1, u_rf + eps_fd, u_rf1, u_cf1)[0] - eval_gd(u_r1, u_rf - eps_fd, u_rf1, u_cf1)[0]) / (2.0 * eps_fd)
                g_rf1 = (eval_gd(u_r1, u_rf, u_rf1 + eps_fd, u_cf1)[0] - eval_gd(u_r1, u_rf, u_rf1 - eps_fd, u_cf1)[0]) / (2.0 * eps_fd)
                g_cf1 = (eval_gd(u_r1, u_rf, u_rf1, u_cf1 + eps_fd)[0] - eval_gd(u_r1, u_rf, u_rf1, u_cf1 - eps_fd)[0]) / (2.0 * eps_fd)

                u_r1 = max(math.log(500.0), min(math.log(2.0e6), u_r1 - gd_lr * max(-4.0, min(4.0, g_r1))))
                u_rf = max(math.log(500.0), min(math.log(5.0e6), u_rf - gd_lr * max(-4.0, min(4.0, g_rf))))
                u_rf1 = max(math.log(500.0), min(math.log(2.2e6), u_rf1 - gd_lr * max(-4.0, min(4.0, g_rf1))))
                u_cf1 = max(math.log(1e-11), min(math.log(1e-5), u_cf1 - gd_lr * max(-4.0, min(4.0, g_cf1))))

            res["gd_epochs"] = ep_arr
            res["gd_loss"] = loss_arr
            res["gd_gain_hist"] = g_hist
            res["gd_fc_hist"] = fc_hist
            res["gd_init_gain"] = init_g
            res["gd_final_gain"] = final_g
            res["gd_init_fc"] = init_fc
            res["gd_final_fc"] = final_fc
            res["gd_opt_R1"] = _snap_e24(math.exp(u_r1))
            res["gd_opt_Rf"] = _snap_e24(math.exp(u_rf))
            res["gd_opt_Rg"] = Rg
            res["gd_opt_Rf1"] = _snap_e24(math.exp(u_rf1))
            res["gd_opt_Cf1"] = _snap_e24(math.exp(u_cf1))
            res["gd_opt_Rf2"] = _snap_e24(math.exp(u_rf1) * rf2_ratio)
            res["gd_opt_Cf2"] = _snap_e24(math.exp(u_cf1) * cf2_ratio)
            res["gd_opt_area_um2"] = opt_a
            res["gd_opt_power_uw"] = opt_p

    def _simulate_clean_time_signal(self, res: dict, amp_code: str, flt_code: str,
                                    v1_dc: float, v1_ac: float, v1_freq: float,
                                    v2_dc: float, v2_ac: float, v2_freq: float):
        R1 = max(1.0, float(res.get("R1", 10000.0)))
        Rf = max(1.0, float(res.get("Rf", 20000.0)))
        Rg = max(1.0, float(res.get("Rg", 10000.0)))
        op_mode = self.op_mode_var.get()

        if amp_code == "OPAMP":
            g1 = (1.0 + Rf / R1) if op_mode == "Non-Inverting" else (-Rf / R1)
            g2 = 0.0
        elif amp_code in ("Differential", "Subtractor"):
            g1 = -Rf / R1
            g2 = Rf / R1
        elif amp_code == "Instrumentation":
            gain_inst = (1.0 + 2.0 * R1 / Rg) * (Rf / R1)
            g1 = gain_inst
            g2 = -gain_inst
        else:
            g1 = -Rf / R1
            g2 = -Rf / R1

        freqs = res["freq"]
        mags_db = res["mag_db"]
        phases_deg = res["phase_deg"]

        def interp_tf(f_hz):
            if f_hz <= 0.0:
                if "HPF" in flt_code or "BPF" in flt_code:
                    return 0.0, 0.0
                return 10.0 ** (mags_db[0] / 20.0), 0.0
            if f_hz <= freqs[0]:
                return 10.0 ** (mags_db[0] / 20.0), math.radians(phases_deg[0])
            if f_hz >= freqs[-1]:
                return 10.0 ** (mags_db[-1] / 20.0), math.radians(phases_deg[-1])
            for i in range(len(freqs) - 1):
                if freqs[i] <= f_hz <= freqs[i + 1]:
                    r = (math.log10(f_hz) - math.log10(freqs[i])) / max(1e-9, math.log10(freqs[i + 1]) - math.log10(freqs[i]))
                    mdb = mags_db[i] + r * (mags_db[i + 1] - mags_db[i])
                    pdeg = phases_deg[i] + r * (phases_deg[i + 1] - phases_deg[i])
                    return 10.0 ** (mdb / 20.0), math.radians(pdeg)
            return 1.0, 0.0

        amp_dc_mag = max(1e-9, abs(g1) if amp_code == "OPAMP" else abs(g2 if abs(g2) > 0 else g1))
        amp_sign_1 = 1.0 if g1 >= 0 else -1.0
        amp_sign_2 = 1.0 if g2 >= 0 else -1.0

        mag0, _ = interp_tf(0.0)
        flt_dc = mag0 / amp_dc_mag
        mag1, ph1 = interp_tf(v1_freq)
        flt_m1 = mag1 / amp_dc_mag
        mag2, ph2 = interp_tf(v2_freq)
        flt_m2 = mag2 / amp_dc_mag

        f_ref = max(1.0, v1_freq)
        t_end = 3.0 / f_ref
        n_pts = 450
        t_ms, vin_arr, vout_arr = [], [], []

        for i in range(n_pts):
            t = t_end * i / (n_pts - 1)
            t_ms.append(t * 1000.0)
            v1_t = v1_dc + v1_ac * math.sin(2.0 * math.pi * v1_freq * t)
            v2_t = v2_dc + v2_ac * math.sin(2.0 * math.pi * v2_freq * t)
            if amp_code == "OPAMP":
                vin_disp = v1_t
            elif amp_code in ("Differential", "Subtractor", "Instrumentation"):
                vin_disp = v2_t - v1_t
            else:
                vin_disp = v1_t + v2_t

            y_dc = (g1 * v1_dc + g2 * v2_dc) * flt_dc
            y_ac1 = abs(g1) * v1_ac * flt_m1 * math.sin(2.0 * math.pi * v1_freq * t + ph1 + (0.0 if amp_sign_1 > 0 else math.pi))
            y_ac2 = abs(g2) * v2_ac * flt_m2 * math.sin(2.0 * math.pi * v2_freq * t + ph2 + (0.0 if amp_sign_2 > 0 else math.pi))
            y_t = max(-15.0, min(15.0, y_dc + y_ac1 + y_ac2))
            vin_arr.append(vin_disp)
            vout_arr.append(y_t)

        return t_ms, vin_arr, vout_arr

    def run_simulation(self, manual_override=False, use_target_spec=False, keep_filter_from_last=False):
        amp_code = AMP_MAP[self.amp_var.get()]
        flt_code = FILTER_MAP[self.filter_var.get()]

        R1 = self._safe_float(self.r1_var.get(), 10000.0, 1.0)
        Rf = self._safe_float(self.rf_var.get(), 20000.0, 1.0)
        Rg = self._safe_float(self.rg_var.get(), 10000.0, 1.0)
        fc1 = self._safe_float(self.fc1_var.get(), 1000.0, 1.0)
        fc2 = self._safe_float(self.fc2_var.get(), 5000.0, fc1 + 10.0)

        target_gain = self._safe_float(self.target_gain_var.get(), 3.0, 0.1)
        p_max_uw = self._safe_float(self.p_max_var.get(), 3000.0, 1.0)
        a_max_um2 = self._safe_float(self.a_max_var.get(), 25000.0, 100.0)
        pole_sigma = self._safe_float(self.pole_sigma_var.get(), 4443.0, 1.0)
        pole_wd = self._safe_float(self.pole_wd_var.get(), 4443.0, 0.0)
        iq_ua = self._safe_float(self.iq_var.get(), 1.0, 0.1)

        v1_dc = self._safe_float(self.v1_dc_var.get(), 0.0)
        v1_ac = self._safe_float(self.v1_ac_var.get(), 1.0)
        v1_freq = self._safe_float(self.v1_freq_var.get(), 200.0, 1.0)
        v2_dc = self._safe_float(self.v2_dc_var.get(), 0.0)
        v2_ac = self._safe_float(self.v2_ac_var.get(), 0.5)
        v2_freq = self._safe_float(self.v2_freq_var.get(), 200.0, 1.0)

        cpp_time_mode = "sine_noise" if self.graph_view == "sine_noise" else "step"

        payload = {
            "domain": "analog",
            "amp_type": amp_code,
            "opamp_mode": self.op_mode_var.get(),
            "filter_type": flt_code,
            "time_mode": cpp_time_mode,
            "opt_mode": self.opt_mode,
            "spec_mode": self.spec_mode_var.get(),
            "use_target_spec": bool(use_target_spec),
            "manual_override": bool(manual_override),
            "target_gain": target_gain,
            "p_max_uw": p_max_uw,
            "a_max_um2": a_max_um2,
            "pole_sigma": pole_sigma,
            "pole_wd": pole_wd,
            "iq_ua": iq_ua,
            "R1": R1,
            "Rf": Rf,
            "Rg": Rg,
            "fc1": fc1,
            "fc2": fc2,
            "v1_dc": v1_dc,
            "v1_ac": v1_ac,
            "v1_freq": v1_freq,
            "v2_dc": v2_dc,
            "v2_ac": v2_ac,
            "v2_freq": v2_freq,
            "mc_tol_pct": self._safe_float(self.mc_tol_var.get(), 5.0, 0.1),
            "mc_trials": int(self._safe_float(self.mc_trials_var.get(), 1000.0, 100.0)),
            "mc_seed": int(self._safe_float(self.mc_seed_var.get(), 42.0, 1.0)),
            "gd_lr": self._safe_float(self.gd_lr_var.get(), 0.08, 0.005),
            "gd_epochs": int(self._safe_float(self.gd_epochs_var.get(), 120.0, 20.0)),
        }

        if self._pending_gd_filter is not None:
            payload["Rf1"], payload["Cf1"], payload["Rf2"], payload["Cf2"] = self._pending_gd_filter
            self._pending_gd_filter = None
        elif manual_override and self.last_result and keep_filter_from_last:
            payload["Rf1"] = self.last_result["Rf1"]
            payload["Cf1"] = self.last_result["Cf1"]
            payload["Rf2"] = self.last_result["Rf2"]
            payload["Cf2"] = self.last_result["Cf2"]

        try:
            res = self.bridge.run(payload)
        except Exception as exc:
            messagebox.showerror("시뮬레이션 오류", str(exc))
            return

        res = self._postprocess_analog_result(res, payload)

        sig_t, sig_vin, sig_vout = self._simulate_clean_time_signal(
            res, amp_code, flt_code, v1_dc, v1_ac, v1_freq, v2_dc, v2_ac, v2_freq
        )
        res["sig_time_ms"] = sig_t
        res["sig_vin"] = sig_vin
        res["sig_vout"] = sig_vout
        self.last_result = res

        # Update left R entries & sliders cleanly when auto-synthesized
        self._sync_freq_sliders_from_vars()
        if use_target_spec:
            self.r1_var.set(str(int(res["R1"])) if res["R1"] >= 100 else f"{res['R1']:.1f}")
            self.rf_var.set(str(int(res["Rf"])) if res["Rf"] >= 100 else f"{res['Rf']:.1f}")
            self.rg_var.set(str(int(res["Rg"])) if res["Rg"] >= 100 else f"{res['Rg']:.1f}")
            self._sync_sliders_from_vars()

        self.schematic.render({
            "domain": "analog",
            "amp_type": amp_code,
            "amp_label": self.amp_var.get(),
            "opamp_mode": self.op_mode_var.get(),
            "filter_type": flt_code,
            "filter_label": self.filter_var.get(),
            "R1": res["R1"],
            "Rf": res["Rf"],
            "Rg": res["Rg"],
            "Rf1": res["Rf1"],
            "Cf1": res["Cf1"],
            "Rf2": res["Rf2"],
            "Cf2": res["Cf2"],
            "fc1": res["fc1_actual"],
            "fc2": res["fc2_actual"],
        })

        mode_tag = {"performance": "[Performance 최우선]", "area": "[Area 최우선]", "power": "[Power 최우선]"}.get(self.opt_mode, "[Performance 최우선]")
        clip_txt = "⚠ ±15V 클리핑" if res["is_clipped"] else "정상 (±15V 이내)"
        p_sig = res.get("pole_actual_sigma", 0.0)
        p_wd = res.get("pole_actual_wd", 0.0)
        zeta = res.get("zeta_actual", 0.707)
        os_pct = res.get("overshoot_pct", 0.0)
        gain_act = res.get("gain_actual", abs(res.get("gain1_ideal", 1.0)))
        gain_err = res.get("gain_error_pct", 0.0)
        pole_err = res.get("pole_error_pct", res.get("fc_error_pct", 0.0))

        pole_str = f"-{p_sig:.0f}±j{p_wd:.0f}" if p_wd > 1.0 else f"-{p_sig:.0f}"
        self.metric_lbl.config(
            text=(
                f"{mode_tag}  |Av|={gain_act:.2f} (오차 {gain_err:.1f}%)  |  "
                f"Pole: {pole_str} (오차 {pole_err:.1f}%, ζ={zeta:.2f}, OS={os_pct:.1f}%)  |  "
                f"RK4 RMSE: {res['rk4_rmse']:.2e} V  |  {clip_txt}"
            ),
            fg="#DC2626" if res["is_clipped"] else "#0F172A",
        )

        area_um2 = res.get("est_area_um2", 0.0)
        p_tot = res.get("est_power_uw", 0.0)
        p_stat = res.get("p_static_uw", 0.0)
        p_ramp = res.get("p_res_amp_uw", 0.0)
        p_rflt = res.get("p_res_flt_uw", 0.0)
        p_out = res.get("p_opamp_out_uw", 0.0)

        a_badge = "PASS" if res.get("pass_area", True) else "OVER"
        p_badge = "PASS" if res.get("pass_power", True) else "OVER"
        all_ok = res.get("pass_area", True) and res.get("pass_power", True)

        self.ppa_lbl.config(
            text=(
                f"Area: {area_um2:,.1f} μm² [{a_badge}]   |   "
                f"Power: {p_tot:,.1f} μW [{p_badge}] "
                f"(Static {p_stat:.0f} + AMP_R {p_ramp:.1f} + FLT_R {p_rflt:.1f} + OpOut {p_out:.1f} μW)"
            ),
            fg="#047857" if all_ok else "#B45309",
        )

        if hasattr(self, "gd_summary_lbl") and "gd_opt_R1" in res:
            self.gd_summary_lbl.config(
                text=(
                    f"E24 추천: R1={format_eng(res['gd_opt_R1'], 'Ω')}, "
                    f"Rf={format_eng(res['gd_opt_Rf'], 'Ω')}, "
                    f"Rf1={format_eng(res['gd_opt_Rf1'], 'Ω')}, "
                    f"Cf1={format_eng(res['gd_opt_Cf1'], 'F')}"
                )
            )
        self._plot_results(res)

    def _plot_results(self, res):
        self.fig.clear()
        self.ax_main = self.fig.add_subplot(111)

        if self.graph_view == "freq":
            self.ax_phase = self.ax_main.twinx()
            self.ax_phase.yaxis.set_label_position("right")
            self.ax_phase.yaxis.tick_right()

            freq = res["freq"]
            mag = res["mag_db"]
            ideal_mag = res["ideal_mag_db"]
            phase = res["phase_deg"]

            l1 = self.ax_main.semilogx(freq, mag, color="#0F4C81", lw=2.2, label="MNA 정밀 이득 (dB)")
            l2 = self.ax_main.semilogx(freq, ideal_mag, color="#94A3B8", lw=1.4, ls="--", label="이상적 이득 (dB)")
            l3 = self.ax_phase.semilogx(freq, phase, color="#0284C7", lw=1.4, alpha=0.85, label="위상 Phase (deg)")
            self.ax_main.xaxis.set_major_formatter(mticker.FuncFormatter(_fmt_freq_tick))
            self.ax_main.xaxis.set_minor_formatter(mticker.NullFormatter())
            self.ax_phase.xaxis.set_major_formatter(mticker.FuncFormatter(_fmt_freq_tick))
            self.ax_phase.xaxis.set_minor_formatter(mticker.NullFormatter())

            self.ax_main.axvline(res["fc1_actual"], color="#DC2626", lw=1.1, ls=":")
            self.ax_main.set_title("Bode Plot (Gain & Phase)", fontsize=9.5, fontweight="bold")
            self.ax_main.set_xlabel("Frequency (Hz)", fontsize=8.5)
            self.ax_main.set_ylabel("Magnitude (dB)", fontsize=8.5, color="#0F4C81")
            self.ax_main.grid(True, which="both", ls=":", alpha=0.5)
            self.ax_main.tick_params(axis="both", labelsize=8)
            self.ax_main.tick_params(axis="y", colors="#0F4C81")

            self.ax_phase.set_ylabel("Phase (deg)", fontsize=8.5, color="#0284C7")
            self.ax_phase.tick_params(axis="y", labelsize=8, colors="#0284C7")

            lines = l1 + l2 + l3
            labels = [l.get_label() for l in lines]
            self.ax_main.legend(lines, labels, loc="lower left", fontsize=7.5)

        elif self.graph_view == "pz":
            self.ax_phase = None
            t_re = res.get("target_poles_re", [-res.get("pole_target_sigma", 4443.0)])
            t_im = res.get("target_poles_im", [res.get("pole_target_wd", 4443.0)])
            a_re = res.get("actual_poles_re", [-res.get("pole_actual_sigma", 4443.0)])
            a_im = res.get("actual_poles_im", [res.get("pole_actual_wd", 4443.0)])

            all_x = list(t_re) + list(a_re) + [0.0]
            all_y = list(t_im) + list(a_im) + [0.0]
            max_r = max(100.0, max(abs(x) for x in all_x), max(abs(y) for y in all_y))

            wn_t = math.hypot(res.get("pole_target_sigma", 4443.0), res.get("pole_target_wd", 4443.0))
            if wn_t > 1.0:
                ang = [math.pi * 0.5 + math.pi * k / 120.0 for k in range(121)]
                self.ax_main.plot(
                    [wn_t * math.cos(a) for a in ang],
                    [wn_t * math.sin(a) for a in ang],
                    color="#CBD5E1", lw=1.0, ls="--", label=f"목표 |s|=ωn ({wn_t:.0f} rad/s)"
                )

            self.ax_main.axvline(0.0, color="#64748B", lw=1.2)
            self.ax_main.axhline(0.0, color="#64748B", lw=1.0)

            self.ax_main.scatter(t_re, t_im, marker="x", s=95, linewidths=2.2, color="#DC2626", zorder=5, label="목표 Pole (Target)")
            self.ax_main.scatter(a_re, a_im, marker="o", s=110, facecolors="none", edgecolors="#0F4C81", linewidths=2.2, zorder=6, label="실제 E24 합성 Pole")

            if a_re:
                self.ax_main.plot([0.0, a_re[0]], [0.0, a_im[0]], color="#0284C7", lw=1.0, ls=":")

            self.ax_main.set_xlim(-max_r * 1.25, max_r * 0.25)
            self.ax_main.set_ylim(-max_r * 1.25, max_r * 1.25)
            self.ax_main.set_title(
                f"s-Plane Pole-Zero Map (fc1={res.get('fc1_actual', 1000.0):.1f}Hz, ζ={res.get('zeta_actual', 0.707):.3f}, 오차 {res.get('pole_error_pct', 0.0):.2f}%)",
                fontsize=9.5, fontweight="bold"
            )
            self.ax_main.set_xlabel("Real Axis σ (rad/s)  [Left-Half Plane = Stable]", fontsize=8.5)
            self.ax_main.set_ylabel("Imaginary Axis jω (rad/s)", fontsize=8.5)
            self.ax_main.grid(True, ls=":", alpha=0.55)
            self.ax_main.tick_params(labelsize=8)
            self.ax_main.legend(loc="upper right", fontsize=7.5)

        elif self.graph_view == "mc":
            self.fig.clear()
            self.ax_phase = None
            ax1 = self.fig.add_subplot(121)
            ax2 = self.fig.add_subplot(122)
            self.ax_main = ax1

            fc_s = res.get("mc_fc_samples", [])
            g_s = res.get("mc_gain_samples", [])
            fc_m = float(res.get("mc_fc_mean", 1000.0))
            fc_sd = max(1e-6, float(res.get("mc_fc_std", 10.0)))
            g_m = float(res.get("mc_gain_mean", 3.0))
            g_sd = max(1e-6, float(res.get("mc_gain_std", 0.05)))
            y_all = float(res.get("mc_yield_pct", 0.0))
            y_fc = float(res.get("mc_yield_fc_pct", 0.0))
            y_g = float(res.get("mc_yield_gain_pct", 0.0))
            tol = float(res.get("mc_tol_pct", 5.0))
            n_tr = int(res.get("mc_trials", len(fc_s)))

            fc_tgt = self._safe_float(self.fc1_var.get(), fc_m, 1.0)
            g_tgt = self._safe_float(self.target_gain_var.get(), g_m, 0.1)

            # Left: fc1 distribution + Gaussian PDF curve
            ax1.hist(fc_s, bins=26, density=True, color="#60A5FA", alpha=0.72, edgecolor="#1E40AF", lw=0.6, label=f"N={n_tr} 샘플")
            xs1 = [fc_m - 3.5 * fc_sd + (7.0 * fc_sd) * i / 120.0 for i in range(121)]
            pdf1 = [math.exp(-0.5 * ((x - fc_m) / fc_sd) ** 2) / (fc_sd * math.sqrt(2.0 * math.pi)) for x in xs1]
            ax1.plot(xs1, pdf1, color="#0F4C81", lw=2.0, label=f"Gaussian N({fc_m:.0f}, {fc_sd:.1f}²)")
            ax1.axvline(fc_tgt * 0.90, color="#DC2626", ls="--", lw=1.2, label="스펙 한계 (±10%)")
            ax1.axvline(fc_tgt * 1.10, color="#DC2626", ls="--", lw=1.2)
            ax1.set_title(f"차단주파수 fc1 분포 (공차 ±{tol:.1f}%, fc 수율 {y_fc:.1f}%)", fontsize=8.8, fontweight="bold")
            ax1.set_xlabel("Cutoff Frequency fc1 (Hz)", fontsize=8)
            ax1.set_ylabel("Probability Density", fontsize=8)
            ax1.grid(True, ls=":", alpha=0.5)
            ax1.tick_params(labelsize=7.5)
            ax1.legend(loc="upper right", fontsize=7)

            # Right: Gain |Av| distribution + Gaussian PDF curve
            ax2.hist(g_s, bins=26, density=True, color="#34D399", alpha=0.72, edgecolor="#047857", lw=0.6, label=f"E[|Av|]={g_m:.3f}")
            xs2 = [g_m - 3.5 * g_sd + (7.0 * g_sd) * i / 120.0 for i in range(121)]
            pdf2 = [math.exp(-0.5 * ((x - g_m) / g_sd) ** 2) / (g_sd * math.sqrt(2.0 * math.pi)) for x in xs2]
            ax2.plot(xs2, pdf2, color="#065F46", lw=2.0, label=f"σ={g_sd:.3f} (Var={g_sd**2:.4f})")
            ax2.axvline(g_tgt * 0.95, color="#DC2626", ls="--", lw=1.2, label="스펙 한계 (±5%)")
            ax2.axvline(g_tgt * 1.05, color="#DC2626", ls="--", lw=1.2)
            ax2.set_title(f"전압 이득 |Av| 분포 (이득 수율 {y_g:.1f}% | 종합 수율 {y_all:.1f}%)", fontsize=8.8, fontweight="bold")
            ax2.set_xlabel("Voltage Gain |Av| (V/V)", fontsize=8)
            ax2.set_ylabel("Probability Density", fontsize=8)
            ax2.grid(True, ls=":", alpha=0.5)
            ax2.tick_params(labelsize=7.5)
            ax2.legend(loc="upper right", fontsize=7)

        elif self.graph_view == "bench_lsm":
            self.fig.clear()
            self.ax_phase = None
            ax1 = self.fig.add_subplot(121)
            ax2 = self.fig.add_subplot(122)
            self.ax_main = ax1

            bk = res.get("bench_k", [])
            snr_e = res.get("bench_snr_euler_db", [])
            snr_r = res.get("bench_snr_rk4_db", [])
            t_e = res.get("bench_time_euler_us", [])
            t_r = res.get("bench_time_rk4_us", [])

            ax1.semilogx(t_e, snr_e, "o--", color="#D97706", lw=1.8, ms=5, label="Euler (1차 적분)")
            ax1.semilogx(t_r, snr_r, "s-", color="#0F4C81", lw=2.1, ms=5, label="RK4 (4차 적분)")
            ax1.xaxis.set_major_formatter(mticker.FuncFormatter(_fmt_sci_plain))
            ax1.xaxis.set_minor_formatter(mticker.NullFormatter())
            for idx_k, kv in enumerate(bk):
                if idx_k in (0, len(bk) // 2, len(bk) - 1):
                    ax1.annotate(f"2^-{int(kv)}", (t_r[idx_k], snr_r[idx_k]), textcoords="offset points", xytext=(0, 6), fontsize=7, color="#0F4C81", ha="center")
            ax1.set_title("수치적분 정확도(SNR) vs 연산시간 (dt = T·2^-k)", fontsize=8.8, fontweight="bold")
            ax1.set_xlabel("Computation Time (μs, log scale)", fontsize=8)
            ax1.set_ylabel("Accuracy SNR (dB)", fontsize=8)
            ax1.grid(True, which="both", ls=":", alpha=0.5)
            ax1.tick_params(labelsize=7.5)
            ax1.legend(loc="lower right", fontsize=7.5)

            lsm_t = res.get("lsm_t_ms", [])
            lsm_ym = res.get("lsm_y_meas", [])
            lsm_yf = res.get("lsm_y_fit", [])
            fc_true = float(res.get("lsm_fc_true_hz", 1000.0))
            fc_est = float(res.get("lsm_fc_est_hz", 1000.0))
            fc_err = float(res.get("lsm_fc_err_pct", 0.0))
            r2 = float(res.get("lsm_r2", 0.99))

            ax2.scatter(lsm_t, lsm_ym, s=18, color="#64748B", alpha=0.8, label="노이즈 측정 파형 (Observed)")
            ax2.plot(lsm_t, lsm_yf, color="#DC2626", lw=2.2, label=f"LSM 지수 피팅 (R²={r2:.4f})")
            ax2.set_title(f"LSM 역추정: 실제 fc={fc_true:.1f}Hz vs 추정 {fc_est:.1f}Hz (오차 {fc_err:.2f}%)", fontsize=8.6, fontweight="bold")
            ax2.set_xlabel("Time (ms)", fontsize=8)
            ax2.set_ylabel("Transient Decay Voltage (V)", fontsize=8)
            ax2.grid(True, ls=":", alpha=0.5)
            ax2.tick_params(labelsize=7.5)
            ax2.legend(loc="upper right", fontsize=7.5)

        elif self.graph_view == "gd":
            self.fig.clear()
            self.ax_phase = None
            ax1 = self.fig.add_subplot(121)
            ax2 = self.fig.add_subplot(122)
            self.ax_main = ax1

            ep = res.get("gd_epochs", [])
            loss = res.get("gd_loss", [])
            g_hist = res.get("gd_gain_hist", [])
            fc_hist = res.get("gd_fc_hist", [])
            g_tgt = self._safe_float(self.target_gain_var.get(), 3.0, 0.1)
            fc_tgt = self._safe_float(self.fc1_var.get(), 1000.0, 1.0)
            lr_val = self._safe_float(self.gd_lr_var.get(), 0.08, 0.005)

            loss_safe = [max(1e-8, float(v)) for v in loss]
            ax1.semilogy(ep, loss_safe, color="#DC2626", lw=2.1, label="Cost J(w) = MSE + PPA Penalty")
            ax1.yaxis.set_major_formatter(mticker.FuncFormatter(_fmt_sci_plain))
            ax1.yaxis.set_minor_formatter(mticker.NullFormatter())
            ax1.set_title(f"경사하강법 Cost 수렴 곡선 (α={lr_val:g}, Loss: {loss_safe[0]:.3f}→{loss_safe[-1]:.4f})", fontsize=8.6, fontweight="bold")
            ax1.set_xlabel("Epoch", fontsize=8)
            ax1.set_ylabel("Cost Loss (log scale)", fontsize=8)
            ax1.grid(True, which="both", ls=":", alpha=0.5)
            ax1.tick_params(labelsize=7.5)
            ax1.legend(loc="upper right", fontsize=7.5)

            ax2_r = ax2.twinx()
            l1 = ax2.plot(ep, g_hist, color="#0F4C81", lw=2.0, label=f"|Av| 궤적 ({res.get('gd_init_gain',0):.2f}→{res.get('gd_final_gain',0):.2f})")
            ax2.axhline(g_tgt, color="#0F4C81", ls=":", lw=1.1)
            l2 = ax2_r.plot(ep, fc_hist, color="#059669", lw=1.9, ls="--", label=f"fc1 궤적 ({res.get('gd_init_fc',0):.0f}→{res.get('gd_final_fc',0):.0f}Hz)")
            ax2_r.axhline(fc_tgt, color="#059669", ls=":", lw=1.1)

            ax2.set_title(f"목표 사양 수렴 궤적 (목표 |Av|={g_tgt:g}, fc1={fc_tgt:.0f}Hz)", fontsize=8.6, fontweight="bold")
            ax2.set_xlabel("Epoch", fontsize=8)
            ax2.set_ylabel("Gain |Av| (V/V)", fontsize=8, color="#0F4C81")
            ax2_r.set_ylabel("Cutoff fc1 (Hz)", fontsize=8, color="#059669")
            ax2.tick_params(axis="y", colors="#0F4C81", labelsize=7.5)
            ax2_r.tick_params(axis="y", colors="#059669", labelsize=7.5)
            ax2.tick_params(axis="x", labelsize=7.5)
            ax2.grid(True, ls=":", alpha=0.5)
            lines = l1 + l2
            ax2.legend(lines, [l.get_label() for l in lines], loc="center right", fontsize=7)

        elif self.graph_view == "time_signal":
            self.ax_phase = None
            t_ms = res["sig_time_ms"]
            vin = res["sig_vin"]
            vout = res["sig_vout"]

            self.ax_main.plot(t_ms, vin, color="#94A3B8", lw=1.5, label="입력 신호 Vin (V)")
            self.ax_main.plot(t_ms, vout, color="#DC2626", lw=2.1, label="출력 신호 Vout (V)")
            self.ax_main.axhline(15.0, color="#64748B", lw=1.0, ls="--", label="전원 한계 (±15V)")
            self.ax_main.axhline(-15.0, color="#64748B", lw=1.0, ls="--")

            self.ax_main.set_title(f"시간 영역 입출력 파형 (V1 freq={self.v1_freq_var.get()}Hz)", fontsize=9.5, fontweight="bold")
            self.ax_main.set_xlabel("Time (ms)", fontsize=8.5)
            self.ax_main.set_ylabel("Voltage (V)", fontsize=8.5)
            self.ax_main.grid(True, ls=":", alpha=0.5)
            self.ax_main.tick_params(labelsize=8)
            self.ax_main.legend(loc="upper right", fontsize=7.5)

        else:
            self.ax_phase = None
            t_ms = res["time_ms"]
            vin = res["vin"]
            vout = res["vout"]

            self.ax_main.plot(t_ms, vin, color="#94A3B8", lw=1.3, label="입력 Vin (V)")
            self.ax_main.plot(t_ms, vout, color="#DC2626", lw=2.0, label="출력 Vout (V)")
            self.ax_main.axhline(15.0, color="#64748B", lw=1.0, ls="--", label="전원 한계 (±15V)")
            self.ax_main.axhline(-15.0, color="#64748B", lw=1.0, ls="--")

            if self.graph_view == "step":
                title_str = f"Step 응답 (RK4, ζ={res.get('zeta_actual', 0.707):.2f}, Overshoot={res.get('overshoot_pct', 0.0):.1f}%)"
            else:
                title_str = f"사인파 + 고주파 노이즈 필터링 (Noise={res['f_noise']:.0f}Hz)"
            self.ax_main.set_title(title_str, fontsize=9.5, fontweight="bold")
            self.ax_main.set_xlabel("Time (ms)", fontsize=8.5)
            self.ax_main.set_ylabel("Voltage (V)", fontsize=8.5)
            self.ax_main.grid(True, ls=":", alpha=0.5)
            self.ax_main.tick_params(labelsize=8)
            self.ax_main.legend(loc="upper right", fontsize=7.5)

        self._apply_layout()
        self.mpl_canvas.draw_idle()

    def export_results(self):
        if not self.last_result:
            return
        os.makedirs(self.results_dir, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        png_path = os.path.join(self.results_dir, f"analog_result_{self.opt_mode}_{self.graph_view}_{ts}.png")
        csv_path = os.path.join(self.results_dir, f"analog_result_{self.opt_mode}_{ts}.csv")

        self.fig.savefig(png_path, dpi=180, bbox_inches="tight", pad_inches=0.15)
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow([
                "opt_mode", "est_area_um2", "est_power_uw",
                "p_static_uw", "p_res_amp_uw", "p_res_flt_uw", "p_opamp_out_uw",
                "pole_actual_sigma", "pole_actual_wd", "zeta_actual",
                "mc_yield_pct", "lsm_fc_est_hz", "lsm_r2", "gd_final_loss",
                "freq_hz", "mna_mag_db", "ideal_mag_db", "phase_deg", "time_ms", "vin_v", "vout_v"
            ])
            n = max(len(self.last_result["freq"]), len(self.last_result["time_ms"]))
            for i in range(n):
                row = [
                    self.opt_mode if i == 0 else "",
                    f"{self.last_result['est_area_um2']:.2f}" if i == 0 else "",
                    f"{self.last_result['est_power_uw']:.4f}" if i == 0 else "",
                    f"{self.last_result.get('p_static_uw', 0.0):.4f}" if i == 0 else "",
                    f"{self.last_result.get('p_res_amp_uw', 0.0):.4f}" if i == 0 else "",
                    f"{self.last_result.get('p_res_flt_uw', 0.0):.4f}" if i == 0 else "",
                    f"{self.last_result.get('p_opamp_out_uw', 0.0):.4f}" if i == 0 else "",
                    f"{self.last_result.get('pole_actual_sigma', 0.0):.2f}" if i == 0 else "",
                    f"{self.last_result.get('pole_actual_wd', 0.0):.2f}" if i == 0 else "",
                    f"{self.last_result.get('zeta_actual', 0.707):.4f}" if i == 0 else "",
                    f"{self.last_result.get('mc_yield_pct', 0.0):.2f}" if i == 0 else "",
                    f"{self.last_result.get('lsm_fc_est_hz', 0.0):.2f}" if i == 0 else "",
                    f"{self.last_result.get('lsm_r2', 0.0):.5f}" if i == 0 else "",
                    f"{(self.last_result.get('gd_loss', [0.0])[-1]):.6f}" if i == 0 else "",
                    self.last_result["freq"][i] if i < len(self.last_result["freq"]) else "",
                    self.last_result["mag_db"][i] if i < len(self.last_result["mag_db"]) else "",
                    self.last_result["ideal_mag_db"][i] if i < len(self.last_result["ideal_mag_db"]) else "",
                    self.last_result["phase_deg"][i] if i < len(self.last_result["phase_deg"]) else "",
                    self.last_result["time_ms"][i] if i < len(self.last_result["time_ms"]) else "",
                    self.last_result["vin"][i] if i < len(self.last_result["vin"]) else "",
                    self.last_result["vout"][i] if i < len(self.last_result["vout"]) else "",
                ]
                writer.writerow(row)
        messagebox.showinfo("결과 저장 완료", f"저장 경로:\n{png_path}\n{csv_path}")
