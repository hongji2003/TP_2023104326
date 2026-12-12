import csv
import logging
import os
import platform
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox

from matplotlib.backend_bases import ResizeEvent
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
import matplotlib as mpl

from schematic_canvas import SchematicCanvas

# OS별 기본 한글 폰트 지정 및 findfont 콘솔 경고 억제
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
if platform.system() == "Darwin":
    mpl.rcParams["font.family"] = ["AppleGothic", "DejaVu Sans"]
elif platform.system() == "Windows":
    mpl.rcParams["font.family"] = ["Malgun Gothic", "DejaVu Sans"]
else:
    mpl.rcParams["font.family"] = ["NanumGothic", "DejaVu Sans"]
mpl.rcParams["axes.unicode_minus"] = False

CIRCUIT_REGISTRY = {
    "조합논리": {
        "4-bit 리플 캐리 가산기 (RCA)": "rca4",
        "4-bit 자리올림 예측 가산기 (CLA)": "cla4",
        "4-bit 산술논리연산장치 (ALU)": "alu4",
        "2-bit 이진 곱셈기 (Multiplier)": "mul2",
        "가변 N:1 멀티플렉서 (2:1 MUX 트리)": "mux4",
        "K-Map 간소화 및 논리 합성 (2~5변수)": "kmap",
    },
    "순차논리": {
        "플립플롭 (D / JK / T Flip-Flop)": "ff",
        "4-bit 동기식 Up/Down 카운터": "counter4",
        "4-bit 시프트 레지스터 (SISO / SIPO / PISO)": "shiftreg",
        "유한 상태 머신 (FSM — 1011 검출기)": "fsm1011",
        "4-bit 링 / 존슨 카운터 (Ring & Johnson)": "ring_johnson",
    },
}

ALU_OP_OPTIONS = [
    "ADD (000)",
    "SUB (001)",
    "AND (010)",
    "OR  (011)",
    "XOR (100)",
    "SLT (101)",
]

MUX_SIZE_OPTIONS = {
    "2:1 MUX (2:1 x 1개, Depth 1)": 2,
    "4:1 MUX (2:1 x 3개, Depth 2)": 4,
    "8:1 MUX (2:1 x 7개, Depth 3)": 8,
    "16:1 MUX (2:1 x 15개, Depth 4)": 16,
}
MUX_SIZE_LABELS = {v: k for k, v in MUX_SIZE_OPTIONS.items()}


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


def _py_minimize_kmap(num_vars: int, cells: list):
    """2~5변수 Quine-McCluskey 논리식 최소화 (C++ 구버전 exe 실행 시 5변수 보완용)"""
    total = 1 << num_vars
    ones = [m for m in range(total) if m < len(cells) and cells[m] == 1]
    if not ones:
        return "0", []
    if len(ones) == total:
        return "1", ["1"]

    current = set()
    for m in range(total):
        v = cells[m] if m < len(cells) else 0
        if v in (1, 2):
            current.add((m, 0))

    primes = set()
    while current:
        next_round = set()
        used = set()
        cur_list = list(current)
        for i in range(len(cur_list)):
            b1, m1 = cur_list[i]
            for j in range(i + 1, len(cur_list)):
                b2, m2 = cur_list[j]
                if m1 == m2:
                    diff = b1 ^ b2
                    if diff and (diff & (diff - 1)) == 0:
                        used.add((b1, m1))
                        used.add((b2, m2))
                        next_round.add((b1 & ~diff, m1 | diff))
        for item in cur_list:
            if item not in used:
                primes.add(item)
        current = next_round

    prime_list = sorted(primes)
    cov = {}
    for idx, (bits, mask) in enumerate(prime_list):
        covered = set()
        for m in ones:
            if ((m ^ bits) & ~mask) == 0:
                covered.add(m)
        cov[idx] = covered

    uncovered = set(ones)
    selected = []
    # Essential primes
    for m in ones:
        holders = [idx for idx, s in cov.items() if m in s]
        if len(holders) == 1 and holders[0] not in selected:
            selected.append(holders[0])
            uncovered -= cov[holders[0]]

    # Greedy cover
    while uncovered:
        best_idx = max(cov.keys(), key=lambda i: len(cov[i] & uncovered))
        if not (cov[best_idx] & uncovered):
            break
        selected.append(best_idx)
        uncovered -= cov[best_idx]

    var_names = ["A", "B", "C", "D", "E"][:num_vars]
    terms = []
    for idx in selected:
        bits, mask = prime_list[idx]
        t = []
        for v_i in range(num_vars):
            bit_pos = num_vars - 1 - v_i
            if (mask >> bit_pos) & 1:
                continue
            val = (bits >> bit_pos) & 1
            t.append(var_names[v_i] + ("'" if val == 0 else ""))
        terms.append("".join(t) if t else "1")
    return " + ".join(terms), terms


class DigitalView(tk.Frame):
    def __init__(self, master, bridge, results_dir, on_back_to_select=None):
        super().__init__(master, bg="#F8FAFC")
        self.bridge = bridge
        self.results_dir = results_dir
        self.on_back_to_select = on_back_to_select
        self.edit_mode = False
        self.last_result = None
        self._live_job = None

        self.cat_var = tk.StringVar(value="조합논리")
        self.ckt_var = tk.StringVar(value="4-bit 리플 캐리 가산기 (RCA)")

        self.kmap_cells = [0, 1, 1, 0, 0, 1, 1, 1] + [0] * 24
        self.kmap_buttons = {}
        self.kmap_var_buttons = {}
        self.mux_bit_buttons = {}
        self.seq_bit_buttons = {}
        self.param_entries = []

        # Default 16-channel data bits for scalable N:1 MUX Tree
        self.mux_d_bits = [1, 0, 1, 1, 0, 1, 0, 1, 1, 1, 0, 0, 1, 0, 1, 0]
        # Default 8-bit serial input for Shift Register & 10-bit input stream for FSM 1011 detector
        self.sr_in_bits = [1, 0, 1, 1, 0, 1, 0, 0]
        self.fsm_in_bits = [1, 0, 1, 1, 0, 1, 1, 0, 1, 1]

        self.params = {
            "A": 5, "B": 3, "Cin": 0,
            "alu_op": "ADD (000)",
            "mux_n": 4, "sel": 2,
            "D0": 1, "D1": 0, "D2": 1, "D3": 1, "S1": 1, "S0": 0,
            "num_vars": 4, "C": 1, "D": 0, "E": 1,
            "ff_type": "D", "f_clk_mhz": 50.0, "q_init": 0, "in1": 1, "in2": 0,
            "direction": "UP",
            "sr_mode": "SIPO (직렬→병렬)",
            "sr_dir": "RIGHT (우측 →)",
            "sr_pload": 13,
            "fsm_type": "Mealy (상태+입력)",
            "fsm_overlap": "중첩 허용 (Overlap)",
            "rj_mode": "Johnson (8상태)",
            "rj_init": 0,
            "tpd_not": 1.0, "tpd_and": 1.5, "tpd_or": 1.5, "tpd_xor": 2.5,
            "t_cq": 2.0, "t_setup": 1.5, "t_comb": 3.5,
        }

        self._build_ui()
        self._on_category_change(auto_run=False)

    def _set_inputs_editable(self, editable: bool):
        for ent in self.param_entries:
            ent.config(state="normal")
        for btn in self.kmap_buttons.values():
            btn.config(state="normal")

    def _sync_left_to_schematic(self, key: str, var: tk.StringVar):
        if not self.edit_mode:
            return
        w = self.schematic.edit_widgets.get(key)
        if isinstance(w, tk.Entry):
            w.delete(0, tk.END)
            w.insert(0, var.get())

    def apply_initial_config(self, cfg: dict):
        if "category" in cfg:
            self.cat_var.set(cfg["category"])
        if "circuit_label" in cfg:
            lbl = cfg["circuit_label"]
            if lbl in CIRCUIT_REGISTRY.get(self.cat_var.get(), {}):
                self.ckt_var.set(lbl)
        if "mux_n" in cfg:
            mn = int(cfg["mux_n"])
            if mn in (2, 4, 8, 16):
                self.params["mux_n"] = mn
                self.params["sel"] = min(int(self.params.get("sel", 0)), mn - 1)
        if "params" in cfg:
            self.params.update(cfg["params"])
        if "kmap_cells" in cfg:
            self.kmap_cells = list(cfg["kmap_cells"])
            if len(self.kmap_cells) < 32:
                self.kmap_cells.extend([0] * (32 - len(self.kmap_cells)))

        self.edit_mode = False
        self.schematic.set_edit_mode(False)
        self._on_circuit_change(auto_run=True)

    def _build_ui(self):
        # Left Scrollable Parameter Panel
        left_outer = tk.Frame(self, bg="#FFFFFF", width=310, highlightbackground="#CBD5E1", highlightthickness=1)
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
        top_hdr.pack(fill=tk.X, padx=12, pady=(10, 6))
        tk.Label(top_hdr, text="디지털 설계 설정", font=("Malgun Gothic", 11, "bold"), bg="#FFFFFF", fg="#0F172A").pack(side=tk.LEFT)

        # Dynamic Parameter Container
        self.dyn_panel = tk.Frame(left, bg="#FFFFFF")
        self.dyn_panel.pack(fill=tk.X, padx=12, pady=(4, 8))

        # Right Workspace
        right = tk.Frame(self, bg="#F8FAFC")
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(4, 10), pady=10)

        self.schematic = SchematicCanvas(right, on_commit_callback=self._on_inline_commit)
        self.schematic.pack(fill=tk.X, pady=(0, 6))

        self.metric_bar = tk.Frame(right, bg="#FFFFFF", highlightbackground="#CBD5E1", highlightthickness=1)
        self.metric_bar.pack(fill=tk.X, pady=(0, 6))
        self.metric_lbl = tk.Label(
            self.metric_bar, text="논리 합성 대기 중...", font=("Malgun Gothic", 9, "bold"),
            bg="#FFFFFF", fg="#0F172A", anchor="w", padx=10, pady=4
        )
        self.metric_lbl.pack(fill=tk.X)

        self.timing_sub_lbl = tk.Label(
            self.metric_bar, text="게이트 수 (Area): -   |   임계 경로 지연 tpd: - ns   |   최대 동작 주파수 fmax: - MHz",
            font=("Malgun Gothic", 8, "bold"), bg="#F8FAFC", fg="#0F4C81", anchor="w", padx=10, pady=3
        )
        self.timing_sub_lbl.pack(fill=tk.X)

        bottom = tk.Frame(right, bg="#F8FAFC")
        bottom.pack(fill=tk.BOTH, expand=True)

        # Left Bottom: Truth / State Transition Table
        tbl_card = tk.Frame(bottom, bg="#FFFFFF", highlightbackground="#CBD5E1", highlightthickness=1, width=445)
        tbl_card.pack(side=tk.LEFT, fill=tk.BOTH, padx=(0, 6))
        tbl_card.pack_propagate(False)
        tk.Label(tbl_card, text="진리표 / 상태 천이표", font=("Malgun Gothic", 9, "bold"), bg="#FFFFFF", fg="#334155").pack(anchor="w", padx=8, pady=(6, 2))

        tree_wrap = tk.Frame(tbl_card, bg="#FFFFFF")
        tree_wrap.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        self.tree = ttk.Treeview(tree_wrap, show="headings", height=12)
        vsb = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        # Right Bottom: Timing / Logic Waveform
        wf_card = tk.Frame(bottom, bg="#FFFFFF", highlightbackground="#CBD5E1", highlightthickness=1)
        wf_card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tk.Label(wf_card, text="디지털 입출력 및 클록 타이밍 파형", font=("Malgun Gothic", 9, "bold"), bg="#FFFFFF", fg="#334155").pack(anchor="w", padx=8, pady=(6, 0))

        wf_plot_holder = tk.Frame(wf_card, bg="#FFFFFF")
        wf_plot_holder.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        wf_plot_holder.pack_propagate(False)

        self.fig = Figure(figsize=(5.2, 2.8), dpi=100, facecolor="#FFFFFF")
        self.ax_wf = self.fig.add_subplot(111)
        self.mpl_canvas = HighDpiFigureCanvasTkAgg(self.fig, master=wf_plot_holder)
        self.wf_canvas_widget = self.mpl_canvas.get_tk_widget()
        self.wf_canvas_widget.pack(fill=tk.BOTH, expand=True)
        self.mpl_canvas.mpl_connect("resize_event", lambda _ev: self._apply_wf_layout())

    def _apply_wf_layout(self):
        try:
            self.fig.tight_layout(pad=0.75)
        except Exception:
            self.fig.subplots_adjust(left=0.075, right=0.975, top=0.94, bottom=0.14)

    def _on_category_change(self, auto_run=True):
        cat = self.cat_var.get()
        items = list(CIRCUIT_REGISTRY[cat].keys())
        self.ckt_var.set(items[0])
        self._on_circuit_change(auto_run=auto_run)

    def _on_circuit_change(self, auto_run=True):
        for w in self.dyn_panel.winfo_children():
            w.destroy()
        self.kmap_buttons.clear()
        self.kmap_var_buttons.clear()
        self.mux_bit_buttons.clear()
        self.seq_bit_buttons.clear()
        self.param_entries.clear()

        cat = self.cat_var.get()
        ctype = CIRCUIT_REGISTRY[cat][self.ckt_var.get()]

        if ctype == "rca4":
            tk.Label(self.dyn_panel, text="1. 리플 캐리 가산기 입력 설정", font=("Malgun Gothic", 9, "bold"), bg="#FFFFFF", fg="#0F4C81").pack(anchor="w", pady=(2, 4))
            self._add_param_entry("입력 A (0~15)", "A")
            self._add_param_entry("입력 B (0~15)", "B")
            self._add_param_entry("캐리 Cin (0/1)", "Cin")
        elif ctype == "cla4":
            tk.Label(self.dyn_panel, text="1. 4-bit CLA 입력 설정", font=("Malgun Gothic", 9, "bold"), bg="#FFFFFF", fg="#0F4C81").pack(anchor="w", pady=(2, 4))
            self._add_param_entry("입력 A (0~15)", "A")
            self._add_param_entry("입력 B (0~15)", "B")
            self._add_param_entry("캐리 Cin (0/1)", "Cin")
            tk.Label(
                self.dyn_panel,
                text="Pi = Ai⊕Bi, Gi = Ai·Bi 병렬 예측으로\nRCA 대비 캐리 전파 지연을 단축합니다.",
                font=("Malgun Gothic", 8), bg="#EFF6FF", fg="#0F4C81",
                anchor="w", justify="left", padx=6, pady=4
            ).pack(fill=tk.X, pady=(6, 2))
        elif ctype == "alu4":
            tk.Label(self.dyn_panel, text="1. 4-bit ALU 연산 설정", font=("Malgun Gothic", 9, "bold"), bg="#FFFFFF", fg="#0F4C81").pack(anchor="w", pady=(2, 4))
            row = tk.Frame(self.dyn_panel, bg="#FFFFFF")
            row.pack(fill=tk.X, pady=2)
            tk.Label(row, text="연산 (Opcode)", font=("Malgun Gothic", 8, "bold"), bg="#FFFFFF", fg="#334155").pack(side=tk.LEFT)
            opv = tk.StringVar(value=self.params.get("alu_op", "ADD (000)"))
            cb = ttk.Combobox(row, textvariable=opv, values=ALU_OP_OPTIONS, width=11, state="readonly")
            cb.pack(side=tk.RIGHT)
            cb.bind("<<ComboboxSelected>>", lambda e: self._set_param("alu_op", opv.get(), refresh=True))
            self._add_param_entry("피연산자 A (0~15)", "A")
            self._add_param_entry("피연산자 B (0~15)", "B")
            tk.Label(
                self.dyn_panel,
                text="산술(ADD/SUB/SLT) · 논리(AND/OR/XOR)\n및 상태 플래그(Z, N, C, V)를 계산합니다.",
                font=("Malgun Gothic", 8), bg="#EFF6FF", fg="#0F4C81",
                anchor="w", justify="left", padx=6, pady=4
            ).pack(fill=tk.X, pady=(6, 2))
        elif ctype == "mul2":
            tk.Label(self.dyn_panel, text="1. 곱셈기 입력 설정", font=("Malgun Gothic", 9, "bold"), bg="#FFFFFF", fg="#0F4C81").pack(anchor="w", pady=(2, 4))
            self._add_param_entry("피승수 A (0~3)", "A")
            self._add_param_entry("승수 B (0~3)", "B")
        elif ctype == "mux4":
            self._build_mux_tree_panel()
        elif ctype == "kmap":
            n_vars = min(5, max(2, int(self.params.get("num_vars", 4))))
            self.params["num_vars"] = n_vars
            for vn in ("A", "B", "C", "D", "E"):
                self.params[vn] = int(self.params.get(vn, 0)) & 1

            tk.Label(self.dyn_panel, text="1. K-Map 논리식 간소화 설정", font=("Malgun Gothic", 9, "bold"), bg="#FFFFFF", fg="#0F4C81").pack(anchor="w", pady=(2, 4))
            row = tk.Frame(self.dyn_panel, bg="#FFFFFF")
            row.pack(fill=tk.X, pady=2)
            tk.Label(row, text="변수 개수 (2~5변수)", font=("Malgun Gothic", 8, "bold"), bg="#FFFFFF", fg="#334155").pack(side=tk.LEFT)
            nvar = tk.StringVar(value=str(n_vars))
            cb = ttk.Combobox(row, textvariable=nvar, values=["2", "3", "4", "5"], width=6, state="readonly")
            cb.pack(side=tk.RIGHT)
            cb.bind("<<ComboboxSelected>>", lambda e: self._change_kmap_vars(int(nvar.get())))
            self._build_kmap_input_toggles(n_vars)
            self._build_kmap_grid(n_vars)
        elif ctype == "ff":
            tk.Label(self.dyn_panel, text="1. 플립플롭 동작 설정", font=("Malgun Gothic", 9, "bold"), bg="#FFFFFF", fg="#0F4C81").pack(anchor="w", pady=(2, 4))
            row = tk.Frame(self.dyn_panel, bg="#FFFFFF")
            row.pack(fill=tk.X, pady=2)
            tk.Label(row, text="플립플롭 종류", font=("Malgun Gothic", 8), bg="#FFFFFF").pack(side=tk.LEFT)
            ffv = tk.StringVar(value=self.params["ff_type"])
            cb = ttk.Combobox(row, textvariable=ffv, values=["D", "JK", "T"], width=6, state="readonly")
            cb.pack(side=tk.RIGHT)
            cb.bind("<<ComboboxSelected>>", lambda e: self._set_param("ff_type", ffv.get(), refresh=True))
            self._add_param_entry("클록 주파수 (MHz)", "f_clk_mhz")
            self._add_param_entry("초기 상태 Q0 (0/1)", "q_init")
            self._add_param_entry("입력 J 또는 D/T (0/1)", "in1")
            if self.params["ff_type"] == "JK":
                self._add_param_entry("입력 K (0/1)", "in2")
        elif ctype == "counter4":
            tk.Label(self.dyn_panel, text="1. 동기식 카운터 설정", font=("Malgun Gothic", 9, "bold"), bg="#FFFFFF", fg="#0F4C81").pack(anchor="w", pady=(2, 4))
            row = tk.Frame(self.dyn_panel, bg="#FFFFFF")
            row.pack(fill=tk.X, pady=2)
            tk.Label(row, text="카운트 방향", font=("Malgun Gothic", 8), bg="#FFFFFF").pack(side=tk.LEFT)
            dv = tk.StringVar(value=self.params["direction"])
            cb = ttk.Combobox(row, textvariable=dv, values=["UP", "DOWN"], width=7, state="readonly")
            cb.pack(side=tk.RIGHT)
            cb.bind("<<ComboboxSelected>>", lambda e: self._set_param("direction", dv.get(), refresh=True))
            self._add_param_entry("클록 주파수 (MHz)", "f_clk_mhz")
            self._add_param_entry("초기 상태 Q0 (0~15)", "q_init")
        elif ctype == "shiftreg":
            self._build_shiftreg_panel()
        elif ctype == "fsm1011":
            self._build_fsm_panel()
        elif ctype == "ring_johnson":
            self._build_ring_johnson_panel()

        self._set_inputs_editable(True)

        if auto_run:
            self.run_simulation()

    def _build_mux_tree_panel(self):
        mux_n = int(self.params.get("mux_n", 4))
        if mux_n not in (2, 4, 8, 16):
            mux_n = 4
            self.params["mux_n"] = 4
        sel = int(self.params.get("sel", 0)) & (mux_n - 1)
        self.params["sel"] = sel

        depth = (mux_n).bit_length() - 1
        mux2_cnt = mux_n - 1

        tk.Label(
            self.dyn_panel, text="1. MUX 크기 및 2:1 MUX 개수 조절",
            font=("Malgun Gothic", 9, "bold"), bg="#FFFFFF", fg="#0F4C81"
        ).pack(anchor="w", pady=(2, 4))

        size_var = tk.StringVar(value=MUX_SIZE_LABELS.get(mux_n, MUX_SIZE_LABELS[4]))
        cb_size = ttk.Combobox(
            self.dyn_panel, textvariable=size_var,
            values=list(MUX_SIZE_OPTIONS.keys()), state="readonly"
        )
        cb_size.pack(fill=tk.X, pady=(0, 6))

        def _on_size_pick(_e=None):
            new_n = MUX_SIZE_OPTIONS[size_var.get()]
            self.params["mux_n"] = new_n
            self.params["sel"] = int(self.params.get("sel", 0)) & (new_n - 1)
            self._on_circuit_change(auto_run=True)

        cb_size.bind("<<ComboboxSelected>>", _on_size_pick)

        tk.Label(
            self.dyn_panel,
            text=f"2:1 MUX {mux2_cnt}개 · Depth {depth}단 · 선택선 S[{depth-1}:0]",
            font=("Malgun Gothic", 8, "bold"), bg="#EFF6FF", fg="#0F4C81",
            anchor="w", padx=6, pady=3
        ).pack(fill=tk.X, pady=(0, 6))

        sel_row = tk.Frame(self.dyn_panel, bg="#FFFFFF")
        sel_row.pack(fill=tk.X, pady=(0, 6))
        tk.Label(sel_row, text=f"선택 채널 S (0~{mux_n-1})", font=("Malgun Gothic", 8, "bold"), bg="#FFFFFF", fg="#334155").pack(side=tk.LEFT)
        sel_opts = [f"D{i} ({format(i, f'0{depth}b')})" for i in range(mux_n)]
        sel_var = tk.StringVar(value=sel_opts[sel])
        cb_sel = ttk.Combobox(sel_row, textvariable=sel_var, values=sel_opts, width=11, state="readonly")
        cb_sel.pack(side=tk.RIGHT)

        def _on_sel_pick(_e=None):
            idx = sel_opts.index(sel_var.get())
            self.params["sel"] = idx
            self.params["S1"] = (idx >> 1) & 1
            self.params["S0"] = idx & 1
            self.run_simulation()

        cb_sel.bind("<<ComboboxSelected>>", _on_sel_pick)

        tk.Label(
            self.dyn_panel, text="입력 데이터 비트 (클릭하여 0↔1 토글)",
            font=("Malgun Gothic", 8, "bold"), bg="#FFFFFF", fg="#334155"
        ).pack(anchor="w", pady=(2, 3))

        grid = tk.Frame(self.dyn_panel, bg="#FFFFFF")
        grid.pack(fill=tk.X, pady=(0, 4))

        cols = 2 if mux_n == 2 else 4
        for i in range(mux_n):
            v = self.mux_d_bits[i] & 1
            is_sel = (i == sel)
            btn = tk.Button(
                grid,
                text=f"D{i}={v}",
                width=6,
                font=("Consolas", 8, "bold"),
                relief="solid",
                bd=1,
                cursor="hand2",
                bg="#FEE2E2" if is_sel else ("#DBEAFE" if v == 1 else "#F8FAFC"),
                fg="#B91C1C" if is_sel else "#0F172A",
                command=lambda idx=i: self._toggle_mux_bit(idx),
            )
            btn.grid(row=i // cols, column=i % cols, padx=2, pady=2, sticky="ew")
            self.mux_bit_buttons[i] = btn
        for c in range(cols):
            grid.columnconfigure(c, weight=1)

    def _toggle_mux_bit(self, idx: int):
        self.mux_d_bits[idx] ^= 1
        if idx < 4:
            self.params[f"D{idx}"] = self.mux_d_bits[idx]
        self._refresh_mux_bit_styles()
        self.run_simulation()

    def _refresh_mux_bit_styles(self):
        sel = int(self.params.get("sel", 0))
        for idx, btn in self.mux_bit_buttons.items():
            v = self.mux_d_bits[idx] & 1
            is_sel = (idx == sel)
            btn.config(
                text=f"D{idx}={v}",
                bg="#FEE2E2" if is_sel else ("#DBEAFE" if v == 1 else "#F8FAFC"),
                fg="#B91C1C" if is_sel else "#0F172A",
            )

    def _build_shiftreg_panel(self):
        tk.Label(self.dyn_panel, text="1. 4-bit 시프트 레지스터 설정", font=("Malgun Gothic", 9, "bold"), bg="#FFFFFF", fg="#0F4C81").pack(anchor="w", pady=(2, 4))
        row_m = tk.Frame(self.dyn_panel, bg="#FFFFFF")
        row_m.pack(fill=tk.X, pady=2)
        tk.Label(row_m, text="동작 모드", font=("Malgun Gothic", 8, "bold"), bg="#FFFFFF", fg="#334155").pack(side=tk.LEFT)
        mv = tk.StringVar(value=self.params.get("sr_mode", "SIPO (직렬→병렬)"))
        cb_m = ttk.Combobox(row_m, textvariable=mv, values=["SIPO (직렬→병렬)", "SISO (직렬→직렬)", "PISO (병렬→직렬)"], width=15, state="readonly")
        cb_m.pack(side=tk.RIGHT)
        cb_m.bind("<<ComboboxSelected>>", lambda e: self._set_param("sr_mode", mv.get(), refresh=True))

        row_d = tk.Frame(self.dyn_panel, bg="#FFFFFF")
        row_d.pack(fill=tk.X, pady=2)
        tk.Label(row_d, text="시프트 방향", font=("Malgun Gothic", 8, "bold"), bg="#FFFFFF", fg="#334155").pack(side=tk.LEFT)
        dv = tk.StringVar(value=self.params.get("sr_dir", "RIGHT (우측 →)"))
        cb_d = ttk.Combobox(row_d, textvariable=dv, values=["RIGHT (우측 →)", "LEFT (좌측 ←)"], width=15, state="readonly")
        cb_d.pack(side=tk.RIGHT)
        cb_d.bind("<<ComboboxSelected>>", lambda e: self._set_param("sr_dir", dv.get(), refresh=True))

        self._add_param_entry("클록 주파수 (MHz)", "f_clk_mhz")
        if mv.get().startswith("PISO"):
            self._add_param_entry("병렬 로드 값 (0~15)", "sr_pload")
        else:
            tk.Label(
                self.dyn_panel, text="직렬 입력 시퀀스 Sin (클릭하여 0↔1 토글)",
                font=("Malgun Gothic", 8, "bold"), bg="#FFFFFF", fg="#334155"
            ).pack(anchor="w", pady=(6, 2))
            grid = tk.Frame(self.dyn_panel, bg="#FFFFFF")
            grid.pack(fill=tk.X, pady=(0, 4))
            for i in range(8):
                v = self.sr_in_bits[i] & 1
                btn = tk.Button(
                    grid, text=f"C{i}:{v}", width=5,
                    font=("Consolas", 8, "bold"), relief="solid", bd=1, cursor="hand2",
                    bg="#DBEAFE" if v == 1 else "#F8FAFC",
                    fg="#0F4C81" if v == 1 else "#0F172A",
                    command=lambda idx=i: self._toggle_seq_bit("sr", idx),
                )
                btn.grid(row=i // 4, column=i % 4, padx=2, pady=2, sticky="ew")
                self.seq_bit_buttons[("sr", i)] = btn
            for c in range(4):
                grid.columnconfigure(c, weight=1)

    def _build_fsm_panel(self):
        tk.Label(self.dyn_panel, text="1. FSM (1011 검출기) 설정", font=("Malgun Gothic", 9, "bold"), bg="#FFFFFF", fg="#0F4C81").pack(anchor="w", pady=(2, 4))
        row_t = tk.Frame(self.dyn_panel, bg="#FFFFFF")
        row_t.pack(fill=tk.X, pady=2)
        tk.Label(row_t, text="FSM 모델", font=("Malgun Gothic", 8, "bold"), bg="#FFFFFF", fg="#334155").pack(side=tk.LEFT)
        tv = tk.StringVar(value=self.params.get("fsm_type", "Mealy (상태+입력)"))
        cb_t = ttk.Combobox(row_t, textvariable=tv, values=["Mealy (상태+입력)", "Moore (상태만)"], width=15, state="readonly")
        cb_t.pack(side=tk.RIGHT)
        cb_t.bind("<<ComboboxSelected>>", lambda e: self._set_param("fsm_type", tv.get(), refresh=True))

        row_o = tk.Frame(self.dyn_panel, bg="#FFFFFF")
        row_o.pack(fill=tk.X, pady=2)
        tk.Label(row_o, text="검출 방식", font=("Malgun Gothic", 8, "bold"), bg="#FFFFFF", fg="#334155").pack(side=tk.LEFT)
        ov = tk.StringVar(value=self.params.get("fsm_overlap", "중첩 허용 (Overlap)"))
        cb_o = ttk.Combobox(row_o, textvariable=ov, values=["중첩 허용 (Overlap)", "비중첩 (Non-Overlap)"], width=15, state="readonly")
        cb_o.pack(side=tk.RIGHT)
        cb_o.bind("<<ComboboxSelected>>", lambda e: self._set_param("fsm_overlap", ov.get(), refresh=True))

        self._add_param_entry("클록 주파수 (MHz)", "f_clk_mhz")

        tk.Label(
            self.dyn_panel, text="입력 비트 스트림 X (10-bit, 클릭 토글)",
            font=("Malgun Gothic", 8, "bold"), bg="#FFFFFF", fg="#334155"
        ).pack(anchor="w", pady=(6, 2))
        grid = tk.Frame(self.dyn_panel, bg="#FFFFFF")
        grid.pack(fill=tk.X, pady=(0, 4))
        for i in range(10):
            v = self.fsm_in_bits[i] & 1
            btn = tk.Button(
                grid, text=f"{i}:{v}", width=4,
                font=("Consolas", 8, "bold"), relief="solid", bd=1, cursor="hand2",
                bg="#DBEAFE" if v == 1 else "#F8FAFC",
                fg="#0F4C81" if v == 1 else "#0F172A",
                command=lambda idx=i: self._toggle_seq_bit("fsm", idx),
            )
            btn.grid(row=i // 5, column=i % 5, padx=2, pady=2, sticky="ew")
            self.seq_bit_buttons[("fsm", i)] = btn
        for c in range(5):
            grid.columnconfigure(c, weight=1)

        tk.Label(
            self.dyn_panel,
            text="파형에서 Mealy와 Moore 출력의\n1클록 타이밍 차이를 동시에 비교합니다.",
            font=("Malgun Gothic", 8), bg="#EFF6FF", fg="#0F4C81",
            anchor="w", justify="left", padx=6, pady=4
        ).pack(fill=tk.X, pady=(4, 2))

    def _build_ring_johnson_panel(self):
        tk.Label(self.dyn_panel, text="1. 링 / 존슨 카운터 설정", font=("Malgun Gothic", 9, "bold"), bg="#FFFFFF", fg="#0F4C81").pack(anchor="w", pady=(2, 4))
        row_m = tk.Frame(self.dyn_panel, bg="#FFFFFF")
        row_m.pack(fill=tk.X, pady=2)
        tk.Label(row_m, text="카운터 종류", font=("Malgun Gothic", 8, "bold"), bg="#FFFFFF", fg="#334155").pack(side=tk.LEFT)
        mv = tk.StringVar(value=self.params.get("rj_mode", "Johnson (8상태)"))
        cb_m = ttk.Combobox(row_m, textvariable=mv, values=["Johnson (8상태)", "Ring (4상태 One-Hot)"], width=16, state="readonly")
        cb_m.pack(side=tk.RIGHT)

        def _on_rj_change(_e=None):
            m = mv.get()
            self.params["rj_mode"] = m
            self.params["rj_init"] = 0 if m.startswith("Johnson") else 8
            self._on_circuit_change(auto_run=True)

        cb_m.bind("<<ComboboxSelected>>", _on_rj_change)
        self._add_param_entry("클록 주파수 (MHz)", "f_clk_mhz")
        self._add_param_entry("초기 상태 Seed (0~15)", "rj_init")
        tk.Label(
            self.dyn_panel,
            text="Ring: Q0→D3 (N=4 상태, One-Hot)\nJohnson: Q0'→D3 (2N=8 상태, 글리치 프리)",
            font=("Malgun Gothic", 8), bg="#EFF6FF", fg="#0F4C81",
            anchor="w", justify="left", padx=6, pady=4
        ).pack(fill=tk.X, pady=(6, 2))

    def _toggle_seq_bit(self, kind: str, idx: int):
        arr = self.sr_in_bits if kind == "sr" else self.fsm_in_bits
        arr[idx] ^= 1
        v = arr[idx] & 1
        btn = self.seq_bit_buttons.get((kind, idx))
        if btn:
            prefix = f"C{idx}:" if kind == "sr" else f"{idx}:"
            btn.config(
                text=f"{prefix}{v}",
                bg="#DBEAFE" if v == 1 else "#F8FAFC",
                fg="#0F4C81" if v == 1 else "#0F172A",
            )
        self.run_simulation()

    def _set_param(self, key, val, refresh=False):
        self.params[key] = val
        if refresh:
            self._on_circuit_change(auto_run=True)

    def _schedule_live_run(self):
        if self._live_job is not None:
            self.after_cancel(self._live_job)
        self._live_job = self.after(140, self._run_live_now)

    def _run_live_now(self):
        self._live_job = None
        self.run_simulation()

    def _add_param_entry(self, label, key):
        row = tk.Frame(self.dyn_panel, bg="#FFFFFF")
        row.pack(fill=tk.X, pady=2)
        tk.Label(row, text=label, font=("Malgun Gothic", 8), bg="#FFFFFF", fg="#334155").pack(side=tk.LEFT)
        var = tk.StringVar(value=str(self.params[key]))
        ent = ttk.Entry(row, textvariable=var, width=9, justify="right")
        ent.pack(side=tk.RIGHT)
        self.param_entries.append(ent)

        def sync_and_run(immediate=True):
            raw = var.get().strip()
            if not raw:
                return
            try:
                new_val = float(raw) if "." in raw else int(raw)
                if self.params.get(key) != new_val:
                    self.params[key] = new_val
                    if immediate:
                        self.run_simulation()
                    else:
                        self._schedule_live_run()
            except ValueError:
                pass

        ent.bind("<KeyRelease>", lambda e: sync_and_run(immediate=False))
        ent.bind("<FocusOut>", lambda e: sync_and_run(immediate=True))
        ent.bind("<Return>", lambda e: sync_and_run(immediate=True))

    def _change_kmap_vars(self, n):
        self.params["num_vars"] = n
        total = 1 << n
        if len(self.kmap_cells) < total:
            self.kmap_cells.extend([0] * (total - len(self.kmap_cells)))
        self._on_circuit_change(auto_run=True)

    def _build_kmap_input_toggles(self, n: int):
        tk.Label(
            self.dyn_panel, text="입력 변수 값 (클릭하여 0↔1 토글)",
            font=("Malgun Gothic", 8, "bold"), bg="#FFFFFF", fg="#334155"
        ).pack(anchor="w", pady=(4, 2))
        bar = tk.Frame(self.dyn_panel, bg="#FFFFFF")
        bar.pack(fill=tk.X, pady=(0, 2))
        var_names = ["A", "B", "C", "D", "E"][:n]
        for idx, vn in enumerate(var_names):
            v = int(self.params.get(vn, 0)) & 1
            self.params[vn] = v
            btn = tk.Button(
                bar,
                text=f"{vn}={v}",
                width=4,
                font=("Consolas", 8, "bold"),
                relief="solid",
                bd=1,
                cursor="hand2",
                bg="#DBEAFE" if v == 1 else "#F8FAFC",
                fg="#0F4C81" if v == 1 else "#0F172A",
                command=lambda k=vn: self._toggle_kmap_var_bit(k),
            )
            btn.grid(row=0, column=idx, padx=2, pady=1, sticky="ew")
            self.kmap_var_buttons[vn] = btn
        for c in range(len(var_names)):
            bar.columnconfigure(c, weight=1)

    def _toggle_kmap_var_bit(self, vn: str):
        new_v = (int(self.params.get(vn, 0)) & 1) ^ 1
        self.params[vn] = new_v
        btn = self.kmap_var_buttons.get(vn)
        if btn:
            btn.config(
                text=f"{vn}={new_v}",
                bg="#DBEAFE" if new_v == 1 else "#F8FAFC",
                fg="#0F4C81" if new_v == 1 else "#0F172A",
            )
        self.run_simulation()

    def _build_kmap_grid(self, n):
        tk.Label(
            self.dyn_panel, text="K-Map 셀 클릭 (즉시 반영: 0→1→X)",
            font=("Malgun Gothic", 8, "bold"), bg="#FFFFFF", fg="#0F4C81"
        ).pack(anchor="w", pady=(6, 3))

        if n == 5:
            # 5변수 K-Map: A=0 (m0~m15) 및 A=1 (m16~m31) 두 개의 4x4 Gray-Code 맵
            row_bits = [0, 1, 3, 2]
            col_bits = [0, 1, 3, 2]
            r_lbl = ["00", "01", "11", "10"]
            c_lbl = ["00", "01", "11", "10"]
            for a_val in (0, 1):
                sub_title = f"[A = {a_val}]  (행: BC / 열: DE)"
                tk.Label(
                    self.dyn_panel, text=sub_title,
                    font=("Consolas", 8, "bold"), bg="#EFF6FF", fg="#0F4C81",
                    anchor="w", padx=6, pady=2
                ).pack(fill=tk.X, pady=(4, 2))
                grid = tk.Frame(self.dyn_panel, bg="#FFFFFF")
                grid.pack(pady=(0, 4))
                tk.Label(grid, text="BC\\DE", font=("Consolas", 7, "bold"), bg="#FFFFFF", fg="#64748B").grid(row=0, column=0, padx=2)
                for c_idx, cl in enumerate(c_lbl):
                    tk.Label(grid, text=cl, font=("Consolas", 8, "bold"), bg="#FFFFFF", fg="#475569").grid(row=0, column=c_idx + 1, padx=2)
                for r_idx, rb in enumerate(row_bits):
                    tk.Label(grid, text=r_lbl[r_idx], font=("Consolas", 8, "bold"), bg="#FFFFFF", fg="#475569").grid(row=r_idx + 1, column=0, padx=2)
                    for c_idx, cb in enumerate(col_bits):
                        m_idx = (a_val << 4) | (rb << 2) | cb
                        btn = tk.Button(
                            grid, text=self._cell_text(self.kmap_cells[m_idx]), width=3,
                            font=("Consolas", 8, "bold"), relief="solid", bd=1, cursor="hand2",
                            bg=self._cell_bg(self.kmap_cells[m_idx]),
                            command=lambda idx=m_idx: self._toggle_kmap_cell(idx)
                        )
                        btn.grid(row=r_idx + 1, column=c_idx + 1, padx=1, pady=1)
                        self.kmap_buttons[m_idx] = btn
            return

        grid = tk.Frame(self.dyn_panel, bg="#FFFFFF")
        grid.pack(pady=2)

        if n == 2:
            row_bits, col_bits = [0, 1], [0, 1]
            r_lbl, c_lbl = ["A=0", "A=1"], ["B=0", "B=1"]
            corner = "A\\B"
            shift = 1
        elif n == 3:
            row_bits, col_bits = [0, 1], [0, 1, 3, 2]
            r_lbl, c_lbl = ["A=0", "A=1"], ["00", "01", "11", "10"]
            corner = "A\\BC"
            shift = 2
        else:
            row_bits, col_bits = [0, 1, 3, 2], [0, 1, 3, 2]
            r_lbl, c_lbl = ["00", "01", "11", "10"], ["00", "01", "11", "10"]
            corner = "AB\\CD"
            shift = 2

        tk.Label(grid, text=corner, font=("Consolas", 7, "bold"), bg="#FFFFFF", fg="#64748B").grid(row=0, column=0, padx=2)
        for c_idx, cl in enumerate(c_lbl):
            tk.Label(grid, text=cl, font=("Consolas", 8, "bold"), bg="#FFFFFF", fg="#475569").grid(row=0, column=c_idx + 1, padx=2)

        for r_idx, rb in enumerate(row_bits):
            tk.Label(grid, text=r_lbl[r_idx], font=("Consolas", 8, "bold"), bg="#FFFFFF", fg="#475569").grid(row=r_idx + 1, column=0, padx=2)
            for c_idx, cb in enumerate(col_bits):
                m_idx = (rb << shift) | cb
                btn = tk.Button(
                    grid, text=self._cell_text(self.kmap_cells[m_idx]), width=3,
                    font=("Consolas", 8, "bold"), relief="solid", bd=1, cursor="hand2",
                    bg=self._cell_bg(self.kmap_cells[m_idx]),
                    command=lambda idx=m_idx: self._toggle_kmap_cell(idx)
                )
                btn.grid(row=r_idx + 1, column=c_idx + 1, padx=1, pady=1)
                self.kmap_buttons[m_idx] = btn

    def _cell_text(self, v):
        return "X" if v == 2 else str(v)

    def _cell_bg(self, v):
        return "#DBEAFE" if v == 1 else ("#FEF3C7" if v == 2 else "#F8FAFC")

    def _toggle_kmap_cell(self, idx):
        self.kmap_cells[idx] = (self.kmap_cells[idx] + 1) % 3
        btn = self.kmap_buttons.get(idx)
        if btn:
            btn.config(text=self._cell_text(self.kmap_cells[idx]), bg=self._cell_bg(self.kmap_cells[idx]))
        self.run_simulation()

    def _on_inline_commit(self):
        edited = self.schematic.collect_edited_values()
        for k, raw in edited.items():
            if k == "direction":
                up = raw.upper()
                if up in ("UP", "DOWN"):
                    self.params[k] = up
                continue
            try:
                val = float(raw) if "." in raw else int(raw)
                self.params[k] = val
            except ValueError:
                pass
        self._on_circuit_change(auto_run=True)

    def _get_col_width(self, header: str, total_cols: int) -> int:
        if header in ("Cin", "Cout", "CLK", "DIR", "RCO", "Q_next", "Cycle", "Sin", "Sout", "Bit", "입력 X"):
            return 46
        if header in ("S3", "S2", "S1", "S0", "D0", "D1", "D2", "D3", "Q3", "Q2", "Q1", "Q0",
                      "Ai", "Bi", "Pi", "Gi", "Ci", "Si", "Y", "F", "A", "B", "C", "D", "E",
                      "Q", "Q'", "Q+", "J", "K", "T", "m", "Z", "N", "V"):
            return 34
        if "[" in header or header in ("State", "현재상태", "다음상태", "현재 상태", "다음 상태", "출력 Y", "Q(t)", "Q(t+1)", "Mealy Z", "Moore Z", "Opcode", "연산"):
            return 62
        if "10진수" in header or "식" in header or "동작" in header or "채널" in header or "디코드" in header or "검출" in header:
            return 104
        return max(44, int(390 / max(1, total_cols)))

    def _ensure_mux_tree_fallback(self, res: dict, mux_n: int, sel: int, d_bits: list) -> dict:
        """C++ 바이너리가 구버전(고정 4:1 MUX)일 경우 가변 N:1 MUX 트리 결과·진리표·파형을 정확히 계산"""
        if res.get("mux_n") == mux_n and len(res.get("table_rows", [])) == mux_n:
            return res

        depth = mux_n.bit_length() - 1
        mux2_count = mux_n - 1
        sel = sel & (mux_n - 1)
        y_val = d_bits[sel] & 1

        tpd_not = max(0.1, float(self.params.get("tpd_not", 1.0)))
        tpd_and = max(0.1, float(self.params.get("tpd_and", 1.5)))
        tpd_or = max(0.1, float(self.params.get("tpd_or", 1.5)))

        gate_count = 3 * mux2_count + depth
        tpd_max = tpd_not + float(depth) * (tpd_and + tpd_or)
        fmax_mhz = 1000.0 / tpd_max

        headers = [f"S{b}" for b in range(depth - 1, -1, -1)] + ["선택 채널", "출력 Y"]
        rows = []
        for s in range(mux_n):
            row = [str((s >> b) & 1) for b in range(depth - 1, -1, -1)]
            row.append(f"D{s}")
            row.append(str(d_bits[s] & 1))
            rows.append(row)

        # Step 0: 현재 선택된 채널 S의 출력, Step 1..N: S=0 ~ N-1 전체 채널 순차 스윕
        wf_labels = [f"S{b}" for b in range(depth - 1, -1, -1)] + ["Y"]
        wf_data = [[] for _ in range(depth + 1)]
        sweep_seq = [sel] + list(range(mux_n))
        for ss in sweep_seq:
            for idx_b, b in enumerate(range(depth - 1, -1, -1)):
                wf_data[idx_b].append((ss >> b) & 1)
            wf_data[depth].append(d_bits[ss] & 1)

        if mux_n == 2:
            expr = "Y = S0'D0 + S0D1  (2:1 MUX x1, depth=1)"
        elif mux_n == 4:
            expr = "Y = S1'(S0'D0+S0D1) + S1(S0'D2+S0D3)  (2:1 MUX x3, depth=2)"
        else:
            expr = f"{mux_n}:1 MUX Tree = {mux2_count} x (2:1 MUX), depth={depth}, Y = D[S]"

        res["mux_n"] = mux_n
        res["mux2_count"] = mux2_count
        res["tree_depth"] = depth
        res["sel"] = sel
        res["d_bits"] = list(d_bits[:mux_n])
        res["expression"] = expr
        res["gate_count"] = gate_count
        res["tpd_max_ns"] = tpd_max
        res["fmax_mhz"] = fmax_mhz
        res["active_output"] = f"Y={y_val} (D{sel} 선택, 2:1 MUX {mux2_count}개)"
        res["y_val"] = y_val
        res["table_headers"] = headers
        res["table_rows"] = rows
        res["wf_labels"] = wf_labels
        res["wf_data"] = wf_data
        return res

    def _ensure_kmap_5var_fallback(self, res: dict, num_vars: int, cells: list) -> dict:
        """구버전 C++ exe가 5변수를 4변수로 클램프했을 경우 Python Quine-McCluskey로 즉시 보완"""
        total = 1 << num_vars
        if num_vars == 5 and len(res.get("table_rows", [])) < 32:
            sop, terms = _py_minimize_kmap(5, cells[:32])
            tpd_not = max(0.1, float(self.params.get("tpd_not", 1.0)))
            tpd_and = max(0.1, float(self.params.get("tpd_and", 1.5)))
            tpd_or = max(0.1, float(self.params.get("tpd_or", 1.5)))
            gate_cnt = 0 if sop in ("0", "1") else (len(terms) + (1 if len(terms) > 1 else 0) + 5)
            tpd_max = 0.5 if sop in ("0", "1") else (tpd_not + tpd_and + (tpd_or if len(terms) > 1 else 0.0))

            A = int(self.params.get("A", 1)) & 1
            B = int(self.params.get("B", 0)) & 1
            C = int(self.params.get("C", 1)) & 1
            D = int(self.params.get("D", 0)) & 1
            E = int(self.params.get("E", 1)) & 1
            def _eval_sop_py(m_idx: int) -> int:
                if sop == "0":
                    return 0
                if sop == "1":
                    return 1
                var_map = {"A": (m_idx >> 4) & 1, "B": (m_idx >> 3) & 1, "C": (m_idx >> 2) & 1, "D": (m_idx >> 1) & 1, "E": m_idx & 1}
                for term in terms:
                    i_c, ok = 0, True
                    while i_c < len(term):
                        ch = term[i_c]
                        if ch in var_map:
                            if i_c + 1 < len(term) and term[i_c + 1] == "'":
                                if var_map[ch] != 0:
                                    ok = False
                                i_c += 2
                            else:
                                if var_map[ch] != 1:
                                    ok = False
                                i_c += 1
                        else:
                            i_c += 1
                    if ok:
                        return 1
                return 0

            active_idx = (A << 4) | (B << 3) | (C << 2) | (D << 1) | E
            active_f = _eval_sop_py(active_idx)

            headers = ["Minterm", "A", "B", "C", "D", "E", "F(출력)"]
            rows = []
            for m in range(32):
                rows.append([
                    f"m{m}",
                    str((m >> 4) & 1), str((m >> 3) & 1), str((m >> 2) & 1),
                    str((m >> 1) & 1), str(m & 1),
                    "X" if cells[m] == 2 else str(cells[m])
                ])

            wf_labels = ["A", "B", "C", "D", "E", "F"]
            wf_data = [[] for _ in range(6)]
            for step in range(8):
                m = active_idx if step == 0 else ((active_idx + step * 3) % 32)
                for v in range(5):
                    wf_data[v].append((m >> (4 - v)) & 1)
                wf_data[5].append(_eval_sop_py(m))

            res["expression"] = f"F = {sop}"
            res["sop_terms"] = terms
            res["gate_count"] = gate_cnt
            res["tpd_max_ns"] = tpd_max
            res["fmax_mhz"] = 1000.0 / tpd_max
            res["active_output"] = f"F(m{active_idx}) = {active_f}"
            res["f_val"] = active_f
            res["table_headers"] = headers
            res["table_rows"] = rows
            res["wf_labels"] = wf_labels
            res["wf_data"] = wf_data
        return res

    def _solve_extended_digital(self, ctype: str) -> dict:
        """확장 디지털 회로 5종 (CLA, ALU, Shift Register, FSM 1011, Ring/Johnson) 정밀 시뮬레이터"""
        tpd_not = max(0.1, float(self.params.get("tpd_not", 1.0)))
        tpd_and = max(0.1, float(self.params.get("tpd_and", 1.5)))
        tpd_or = max(0.1, float(self.params.get("tpd_or", 1.5)))
        tpd_xor = max(0.1, float(self.params.get("tpd_xor", 2.5)))
        t_cq = max(0.1, float(self.params.get("t_cq", 2.0)))
        t_setup = max(0.1, float(self.params.get("t_setup", 1.5)))
        t_comb = max(0.1, float(self.params.get("t_comb", 3.5)))

        # ------------------------------------------------------------------
        # 1. 4-bit Carry Lookahead Adder (CLA)
        # ------------------------------------------------------------------
        if ctype == "cla4":
            A = int(self.params.get("A", 5)) & 0xF
            B = int(self.params.get("B", 3)) & 0xF
            Cin = int(self.params.get("Cin", 0)) & 1

            def eval_cla(av, bv, c0):
                p = [((av >> i) & 1) ^ ((bv >> i) & 1) for i in range(4)]
                g = [((av >> i) & 1) & ((bv >> i) & 1) for i in range(4)]
                c = [c0, 0, 0, 0, 0]
                c[1] = g[0] | (p[0] & c0)
                c[2] = g[1] | (p[1] & g[0]) | (p[1] & p[0] & c0)
                c[3] = g[2] | (p[2] & g[1]) | (p[2] & p[1] & g[0]) | (p[2] & p[1] & p[0] & c0)
                c[4] = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1]) | (p[3] & p[2] & p[1] & g[0]) | (p[3] & p[2] & p[1] & p[0] & c0)
                s = [p[i] ^ c[i] for i in range(4)]
                s_val = sum(s[i] << i for i in range(4))
                return p, g, c, s, s_val

            p, g, c, s, s_val = eval_cla(A, B, Cin)
            cout = c[4]
            total_val = A + B + Cin

            # CLA Gate Count: PG(4 XOR + 4 AND) + CLU(10 AND + 4 OR) + Sum(4 XOR) = 26 gates
            gate_count = 26
            tpd_cla = max(tpd_xor, tpd_and) + (tpd_and + tpd_or) + tpd_xor
            tpd_rca = tpd_xor + 4.0 * (tpd_and + tpd_or)
            speedup = tpd_rca / max(0.1, tpd_cla)

            headers = ["Bit", "Ai", "Bi", "Pi(⊕)", "Gi(·)", "Ci(예측)", "Si", "C_out"]
            rows = []
            for i in range(4):
                rows.append([
                    f"Bit {i}", str((A >> i) & 1), str((B >> i) & 1),
                    str(p[i]), str(g[i]), str(c[i]), str(s[i]), str(c[i + 1])
                ])
            rows.append([
                "합계", f"{A:04b}", f"{B:04b}", "-", "-", f"Cin={Cin}",
                f"{s_val:04b}({s_val})", f"Cout={cout}"
            ])

            # Waveform: Step 0 = current input, Steps 1..7 = carry propagation test vectors
            test_vecs = [
                (A, B, Cin),
                (A, B, Cin ^ 1),
                (0xF, 0x0, 1),   # full carry ripple/lookahead test (15+0+1)
                (0x7, 0x1, 0),   # mid carry test (7+1)
                (0xA, 0x5, 1),   # alternating propagate test (10+5+1)
                (0x9, 0x6, 0),
                (0xC, 0x4, 0),
                (0xF, 0xF, 1),   # max sum (15+15+1)
            ]
            wf_labels = ["Cin", "C1", "C2", "C3", "S0", "Cout"]
            wf_data = [[] for _ in wf_labels]
            for av, bv, cv in test_vecs:
                _, _, cc, ss, _ = eval_cla(av, bv, cv)
                wf_data[0].append(cv)
                wf_data[1].append(cc[1])
                wf_data[2].append(cc[2])
                wf_data[3].append(cc[3])
                wf_data[4].append(ss[0])
                wf_data[5].append(cc[4])

            return {
                "status": "ok",
                "expression": f"Ci+1 = Gi + Pi·Ci (병렬 2단 예측)  |  RCA 대비 {speedup:.2f}배 빠름",
                "active_output": f"{A} + {B} + {Cin} = {total_val} (S={s_val:04b}, Cout={cout})",
                "gate_count": gate_count,
                "tpd_max_ns": tpd_cla,
                "fmax_mhz": 1000.0 / tpd_cla,
                "cout_val": cout,
                "sum_val": s_val,
                "cla_c": c,
                "cla_p": p,
                "cla_g": g,
                "cla_s": s,
                "table_headers": headers,
                "table_rows": rows,
                "wf_labels": wf_labels,
                "wf_data": wf_data,
                "wf_xlabels": ["현재", "Cin반전", "F+0+1", "7+1", "A+5+1", "9+6", "C+4", "F+F+1"],
            }

        # ------------------------------------------------------------------
        # 2. 4-bit Arithmetic Logic Unit (ALU)
        # ------------------------------------------------------------------
        if ctype == "alu4":
            A = int(self.params.get("A", 5)) & 0xF
            B = int(self.params.get("B", 3)) & 0xF
            op_str = str(self.params.get("alu_op", "ADD (000)"))
            if op_str not in ALU_OP_OPTIONS:
                op_str = "ADD (000)"
                self.params["alu_op"] = op_str

            def eval_alu(av, bv, op_name):
                a_s = av - 16 if av >= 8 else av
                b_s = bv - 16 if bv >= 8 else bv
                c_out = 0
                v_flg = 0
                if op_name.startswith("ADD"):
                    full = av + bv
                    y = full & 0xF
                    c_out = (full >> 4) & 1
                    v_flg = ((~(av ^ bv) & (av ^ y)) >> 3) & 1
                    expr_s = "Y = A + B"
                    op_bits = (0, 0, 0)
                elif op_name.startswith("SUB"):
                    b_inv = (~bv) & 0xF
                    full = av + b_inv + 1
                    y = full & 0xF
                    c_out = (full >> 4) & 1
                    v_flg = (((av ^ bv) & (av ^ y)) >> 3) & 1
                    expr_s = "Y = A - B = A + B' + 1"
                    op_bits = (0, 0, 1)
                elif op_name.startswith("AND"):
                    y = av & bv
                    expr_s = "Y = A & B"
                    op_bits = (0, 1, 0)
                elif op_name.startswith("OR"):
                    y = av | bv
                    expr_s = "Y = A | B"
                    op_bits = (0, 1, 1)
                elif op_name.startswith("XOR"):
                    y = av ^ bv
                    expr_s = "Y = A ⊕ B"
                    op_bits = (1, 0, 0)
                else:  # SLT
                    y = 1 if a_s < b_s else 0
                    expr_s = "Y = (A_signed < B_signed) ? 1 : 0"
                    op_bits = (1, 0, 1)
                z_flg = 1 if y == 0 else 0
                n_flg = (y >> 3) & 1
                return y, z_flg, n_flg, c_out, v_flg, expr_s, op_bits

            y_cur, z_cur, n_cur, c_cur, v_cur, expr_cur, op_bits_cur = eval_alu(A, B, op_str)
            gate_count = 66
            tpd_alu = tpd_not + 3.0 * (tpd_and + tpd_or) + 2.0 * tpd_xor

            headers = ["Opcode", "연산", "결과 Y(2진)", "10진수", "Z", "C", "V"]
            rows = []
            for op_opt in ALU_OP_OPTIONS:
                yy, zz, _nn, cc, vv, _, _ = eval_alu(A, B, op_opt)
                short_name = op_opt.split()[0]
                code_str = op_opt.split("(")[1].rstrip(")")
                mark = "▶ " if op_opt == op_str else ""
                rows.append([f"{mark}{code_str}", short_name, f"{yy:04b}", str(yy), str(zz), str(cc), str(vv)])

            sweep_ops = [op_str] + ALU_OP_OPTIONS
            wf_labels = ["Op2", "Op1", "Op0", "Y3", "Y2", "Y1", "Y0", "Z(Zero)"]
            wf_data = [[] for _ in wf_labels]
            for op_i in sweep_ops:
                yy, zz, _, _, _, _, ob = eval_alu(A, B, op_i)
                wf_data[0].append(ob[0])
                wf_data[1].append(ob[1])
                wf_data[2].append(ob[2])
                wf_data[3].append((yy >> 3) & 1)
                wf_data[4].append((yy >> 2) & 1)
                wf_data[5].append((yy >> 1) & 1)
                wf_data[6].append(yy & 1)
                wf_data[7].append(zz)

            return {
                "status": "ok",
                "expression": f"{op_str}: {expr_cur}",
                "active_output": f"Y={y_cur:04b} ({y_cur})  [Z={z_cur}, N={n_cur}, C={c_cur}, V={v_cur}]",
                "gate_count": gate_count,
                "tpd_max_ns": tpd_alu,
                "fmax_mhz": 1000.0 / tpd_alu,
                "alu_y": y_cur,
                "alu_flags": {"Z": z_cur, "N": n_cur, "C": c_cur, "V": v_cur},
                "table_headers": headers,
                "table_rows": rows,
                "wf_labels": wf_labels,
                "wf_data": wf_data,
                "wf_xlabels": [f"현재\n({op_str.split()[0]})", "ADD", "SUB", "AND", "OR", "XOR", "SLT"],
            }

        # ------------------------------------------------------------------
        # 3. 4-bit Shift Register (SISO / SIPO / PISO)
        # ------------------------------------------------------------------
        if ctype == "shiftreg":
            mode = str(self.params.get("sr_mode", "SIPO (직렬→병렬)"))
            sdir = str(self.params.get("sr_dir", "RIGHT (우측 →)"))
            is_right = sdir.startswith("RIGHT")
            is_piso = mode.startswith("PISO")
            pload = int(self.params.get("sr_pload", 13)) & 0xF
            f_clk = max(0.1, float(self.params.get("f_clk_mhz", 50.0)))

            q = [(pload >> (3 - i)) & 1 for i in range(4)] if is_piso else [0, 0, 0, 0]
            headers = ["Cycle", "Sin", "Q3", "Q2", "Q1", "Q0", "Q[3:0]", "Sout"]
            rows = []
            # Record 8 clock cycles (16 half-cycles for CLK waveform)
            wf_labels = ["CLK", "Sin", "Q3", "Q2", "Q1", "Q0", "Sout"]
            wf_data = [[] for _ in wf_labels]

            for cyc in range(8):
                sin_bit = 0 if is_piso else (self.sr_in_bits[cyc] & 1)
                sout_before = q[3] if is_right else q[0]
                if cyc == 0 and is_piso:
                    # Cycle 0: Parallel Load
                    rows.append(["0(Load)", "-", str(q[0]), str(q[1]), str(q[2]), str(q[3]), f"{q[0]}{q[1]}{q[2]}{q[3]}", str(sout_before)])
                    for half in (0, 1):
                        wf_data[0].append(half)
                        wf_data[1].append(0)
                        wf_data[2].append(q[0])
                        wf_data[3].append(q[1])
                        wf_data[4].append(q[2])
                        wf_data[5].append(q[3])
                        wf_data[6].append(sout_before)
                    continue

                # Rising edge transition
                if is_right:
                    q_next = [sin_bit, q[0], q[1], q[2]]
                    sout_after = q_next[3]
                else:
                    q_next = [q[1], q[2], q[3], sin_bit]
                    sout_after = q_next[0]

                # Half-cycle 0 (CLK=0, pre-edge) & Half-cycle 1 (CLK=1, post-edge)
                wf_data[0].extend([0, 1])
                wf_data[1].extend([sin_bit, sin_bit])
                wf_data[2].extend([q[0], q_next[0]])
                wf_data[3].extend([q[1], q_next[1]])
                wf_data[4].extend([q[2], q_next[2]])
                wf_data[5].extend([q[3], q_next[3]])
                wf_data[6].extend([sout_before, sout_after])

                q = q_next
                rows.append([str(cyc), str(sin_bit), str(q[0]), str(q[1]), str(q[2]), str(q[3]), f"{q[0]}{q[1]}{q[2]}{q[3]}", str(sout_after)])

            gate_count = 32 if is_piso else 20
            tpd_sr = t_cq + (tpd_and + tpd_or if is_piso else 0.0) + t_setup
            fmax_mhz = 1000.0 / tpd_sr
            dir_expr = "Q[3:0] <= {Sin, Q[3:1]}" if is_right else "Q[3:0] <= {Q[2:0], Sin}"
            timing_note = "OK" if f_clk <= fmax_mhz else "⚠ Timing Violation"

            return {
                "status": "ok",
                "expression": f"{mode} | {dir_expr}",
                "active_output": f"최종 Q[3:0]={q[0]}{q[1]}{q[2]}{q[3]}, Sout={q[3] if is_right else q[0]} ({timing_note})",
                "gate_count": gate_count,
                "tpd_max_ns": tpd_sr,
                "fmax_mhz": fmax_mhz,
                "sr_q": q,
                "sr_sout": q[3] if is_right else q[0],
                "table_headers": headers,
                "table_rows": rows,
                "wf_labels": wf_labels,
                "wf_data": wf_data,
            }

        # ------------------------------------------------------------------
        # 4. Finite State Machine (FSM — 1011 Sequence Detector, Moore vs Mealy)
        # ------------------------------------------------------------------
        if ctype == "fsm1011":
            fsm_type = str(self.params.get("fsm_type", "Mealy (상태+입력)"))
            is_mealy = fsm_type.startswith("Mealy")
            is_overlap = str(self.params.get("fsm_overlap", "중첩 허용 (Overlap)")).startswith("중첩")
            f_clk = max(0.1, float(self.params.get("f_clk_mhz", 50.0)))
            seq = [b & 1 for b in self.fsm_in_bits[:10]]

            def step_mealy(st, x):
                if st == 0:
                    return (1, 0) if x == 1 else (0, 0)
                if st == 1:
                    return (1, 0) if x == 1 else (2, 0)
                if st == 2:
                    return (3, 0) if x == 1 else (0, 0)
                # st == 3 ("101")
                if x == 1:
                    return (1 if is_overlap else 0, 1)
                return (2, 0)

            def step_moore(st, x):
                if st == 0:
                    return 1 if x == 1 else 0
                if st == 1:
                    return 1 if x == 1 else 2
                if st == 2:
                    return 3 if x == 1 else 0
                if st == 3:
                    return 4 if x == 1 else 2
                # st == 4 ("1011", Z=1)
                if is_overlap:
                    return 1 if x == 1 else 2
                return 1 if x == 1 else 0

            st_mealy = 0
            st_moore = 0
            headers = ["Cycle", "입력 X", "현재 상태", "다음 상태", "Mealy Z", "Moore Z", "검출"]
            rows = []
            mealy_hits = 0
            moore_hits = 0

            wf_labels = ["CLK", "입력 X", "Z_Moore", "Z_Mealy"] if is_mealy else ["CLK", "입력 X", "Z_Mealy", "Z_Moore"]
            wf_data = [[] for _ in wf_labels]
            hit_cycles = []

            for cyc, x in enumerate(seq):
                nxt_m, z_m = step_mealy(st_mealy, x)
                nxt_o = step_moore(st_moore, x)
                z_o_cur = 1 if st_moore == 4 else 0
                z_o_nxt = 1 if nxt_o == 4 else 0

                if z_m == 1:
                    mealy_hits += 1
                if z_o_nxt == 1:
                    moore_hits += 1

                cur_st_lbl = f"S{st_mealy}" if is_mealy else f"S{st_moore}"
                nxt_st_lbl = f"S{nxt_m}" if is_mealy else f"S{nxt_o}"
                active_hit = (z_m == 1) if is_mealy else (z_o_nxt == 1)
                if active_hit:
                    hit_cycles.append(cyc)

                rows.append([
                    str(cyc), str(x), cur_st_lbl, nxt_st_lbl,
                    str(z_m), str(z_o_nxt), "★ 검출!" if active_hit else "-"
                ])

                # Half-cycle 0 (CLK=0) & Half-cycle 1 (CLK=1 rising edge)
                wf_data[0].extend([0, 1])
                wf_data[1].extend([x, x])
                if is_mealy:
                    wf_data[2].extend([z_o_cur, z_o_nxt])
                    wf_data[3].extend([z_m, z_m])
                else:
                    wf_data[2].extend([z_m, z_m])
                    wf_data[3].extend([z_o_cur, z_o_nxt])

                st_mealy = nxt_m
                st_moore = nxt_o

            gate_count = 14 if is_mealy else 19
            tpd_fsm = t_cq + t_comb + (tpd_and if is_mealy else 0.0) + t_setup
            fmax_mhz = 1000.0 / tpd_fsm
            seq_str = "".join(str(b) for b in seq)
            n_hits = mealy_hits if is_mealy else moore_hits
            timing_note = "OK" if f_clk <= fmax_mhz else "⚠ Timing Violation"

            return {
                "status": "ok",
                "expression": f"Target='1011' | {'Mealy (4상태, 즉시 출력)' if is_mealy else 'Moore (5상태, 1클록 지연 출력)'} | {'중첩' if is_overlap else '비중첩'}",
                "active_output": f"입력 '{seq_str}' → 총 {n_hits}회 검출 (Mealy:{mealy_hits}, Moore:{moore_hits}) [{timing_note}]",
                "gate_count": gate_count,
                "tpd_max_ns": tpd_fsm,
                "fmax_mhz": fmax_mhz,
                "fsm_is_mealy": is_mealy,
                "fsm_is_overlap": is_overlap,
                "fsm_last_state": st_mealy if is_mealy else st_moore,
                "fsm_hits": n_hits,
                "fsm_hit_cycles": hit_cycles,
                "table_headers": headers,
                "table_rows": rows,
                "wf_labels": wf_labels,
                "wf_data": wf_data,
            }

        # ------------------------------------------------------------------
        # 5. 4-bit Ring / Johnson Counter
        # ------------------------------------------------------------------
        mode = str(self.params.get("rj_mode", "Johnson (8상태)"))
        is_johnson = mode.startswith("Johnson")
        f_clk = max(0.1, float(self.params.get("f_clk_mhz", 50.0)))
        init_val = int(self.params.get("rj_init", 0 if is_johnson else 8)) & 0xF
        if not is_johnson and init_val == 0:
            init_val = 8
            self.params["rj_init"] = 8

        q = [(init_val >> (3 - i)) & 1 for i in range(4)]
        headers = ["Cycle", "Q3", "Q2", "Q1", "Q0", "상태(2진)", "디코드/특징"]
        rows = []
        wf_labels = ["CLK", "Q3", "Q2", "Q1", "Q0"]
        wf_data = [[] for _ in wf_labels]
        seen_states = set()

        for cyc in range(9):
            state_str = f"{q[0]}{q[1]}{q[2]}{q[3]}"
            seen_states.add(state_str)
            if is_johnson:
                desc = f"State {cyc % 8} (2N=8)"
            else:
                hot_idx = [3 - i for i in range(4) if q[i] == 1]
                desc = f"One-Hot Q{hot_idx[0]}" if len(hot_idx) == 1 else f"Custom ({sum(q)}b)"
            rows.append([str(cyc), str(q[0]), str(q[1]), str(q[2]), str(q[3]), state_str, desc])

            fb = (1 - q[3]) if is_johnson else q[3]
            q_next = [fb, q[0], q[1], q[2]]

            if cyc < 8:
                wf_data[0].extend([0, 1])
                wf_data[1].extend([q[0], q_next[0]])
                wf_data[2].extend([q[1], q_next[1]])
                wf_data[3].extend([q[2], q_next[2]])
                wf_data[4].extend([q[3], q_next[3]])
                q = q_next

        gate_count = 21 if is_johnson else 20
        tpd_rj = t_cq + (tpd_not if is_johnson else 0.0) + t_setup
        fmax_mhz = 1000.0 / tpd_rj
        timing_note = "OK" if f_clk <= fmax_mhz else "⚠ Timing Violation"

        return {
            "status": "ok",
            "expression": "D3 = Q0', Q[2:0] <= Q[3:1] (Twisted Ring, 2N=8)" if is_johnson else "D3 = Q0, Q[2:0] <= Q[3:1] (One-Hot Ring, N=4)",
            "active_output": f"고유 상태 수: {len(seen_states)}개 | 최종 Q[3:0]={q[0]}{q[1]}{q[2]}{q[3]} ({timing_note})",
            "gate_count": gate_count,
            "tpd_max_ns": tpd_rj,
            "fmax_mhz": fmax_mhz,
            "rj_is_johnson": is_johnson,
            "rj_q": q,
            "table_headers": headers,
            "table_rows": rows,
            "wf_labels": wf_labels,
            "wf_data": wf_data,
        }

    def run_simulation(self):
        cat = self.cat_var.get()
        title = self.ckt_var.get()
        ctype = CIRCUIT_REGISTRY[cat][title]

        mux_n = int(self.params.get("mux_n", 4))
        num_vars = int(self.params.get("num_vars", 4))
        total_cells = 1 << num_vars
        payload = {
            "domain": "digital",
            "circuit_type": ctype,
            "cells": self.kmap_cells[:total_cells],
            "d_bits": self.mux_d_bits[:mux_n],
        }
        payload.update(self.params)

        if ctype in ("cla4", "alu4", "shiftreg", "fsm1011", "ring_johnson"):
            res = self._solve_extended_digital(ctype)
        else:
            try:
                res = self.bridge.run(payload)
            except Exception as exc:
                messagebox.showerror("디지털 시뮬레이션 오류", str(exc))
                return

        if ctype == "mux4":
            sel_cur = int(self.params.get("sel", 0)) & (mux_n - 1)
            res = self._ensure_mux_tree_fallback(res, mux_n, sel_cur, self.mux_d_bits[:mux_n])
        elif ctype == "kmap":
            res = self._ensure_kmap_5var_fallback(res, num_vars, self.kmap_cells[:total_cells])

        self.last_result = res

        spec = {"domain": "digital", "circuit_type": ctype, "title": title}
        spec.update(self.params)
        spec["d_bits"] = res.get("d_bits", self.mux_d_bits[:mux_n])
        spec["mux_n"] = res.get("mux_n", mux_n)
        spec["sel"] = res.get("sel", self.params.get("sel", 0))
        spec["sop_terms"] = res.get("sop_terms", [])
        spec["cout_val"] = res.get("cout_val", 0)
        spec["prod_val"] = res.get("prod_val", 0)
        spec["y_val"] = res.get("y_val", 0)
        spec["f_val"] = res.get("f_val", 0)
        for k_ext in ("sum_val", "cla_c", "cla_p", "cla_g", "cla_s",
                      "alu_y", "alu_flags", "sr_q", "sr_sout",
                      "fsm_is_mealy", "fsm_is_overlap", "fsm_last_state", "fsm_hits",
                      "rj_is_johnson", "rj_q"):
            if k_ext in res:
                spec[k_ext] = res[k_ext]
        self.schematic.render(spec)

        if ctype == "mux4":
            self._refresh_mux_bit_styles()

        self.metric_lbl.config(
            text=f"논리식: {res['expression']}   |   출력: {res['active_output']}"
        )

        gate_cnt = res.get("gate_count", 0)
        extra_mux = ""
        if ctype == "mux4":
            extra_mux = f"2:1 MUX {res.get('mux2_count', 3)}개 (Depth {res.get('tree_depth', 2)})   |   "
        self.timing_sub_lbl.config(
            text=(
                f"{extra_mux}총 게이트 수 (Area): {gate_cnt} gates   |   "
                f"임계 경로 지연 tpd: {res['tpd_max_ns']:.2f} ns   |   "
                f"최대 동작 주파수 fmax: {res['fmax_mhz']:.1f} MHz"
            )
        )

        self.tree.delete(*self.tree.get_children())
        headers = res.get("table_headers", [])
        self.tree["columns"] = headers
        for h in headers:
            col_w = self._get_col_width(h, len(headers))
            self.tree.heading(h, text=h)
            self.tree.column(h, width=col_w, minwidth=30, stretch=True, anchor="center")
        for r in res.get("table_rows", []):
            self.tree.insert("", tk.END, values=r)

        self.ax_wf.clear()
        labels = res.get("wf_labels", [])
        wf_data = res.get("wf_data", [])
        n_ch = len(labels)
        for idx in range(n_ch):
            sig = wf_data[idx]
            offset = (n_ch - 1 - idx) * 1.5
            x_vals = list(range(len(sig) + 1))
            y_vals = [v * 0.8 + offset for v in sig] + [sig[-1] * 0.8 + offset]
            color = "#DC2626" if idx == n_ch - 1 else ("#0284C7" if labels[idx] == "CLK" else "#0F4C81")
            self.ax_wf.step(x_vals, y_vals, where="post", color=color, lw=1.8)

        self.ax_wf.set_yticks([(n_ch - 1 - i) * 1.5 + 0.4 for i in range(n_ch)])
        self.ax_wf.set_yticklabels(labels, fontsize=8, fontweight="bold")
        if ctype == "mux4" and wf_data and len(wf_data[0]) == mux_n + 1:
            sel_now = int(res.get("sel", 0))
            step_names = [f"현재\n(D{sel_now})"] + [f"D{i}" for i in range(mux_n)]
            self.ax_wf.set_xticks([i + 0.5 for i in range(mux_n + 1)])
            self.ax_wf.set_xticklabels(step_names, fontsize=7 if mux_n >= 16 else 8)
            self.ax_wf.axvspan(0, 1, color="#FEE2E2", alpha=0.55)
            self.ax_wf.set_xlabel("선택 채널 S 스윕 (첫 칸 = 현재 선택 채널, 이후 D0 ~ D" + str(mux_n - 1) + " 순차 검증)", fontsize=8)
        elif "wf_xlabels" in res and wf_data and len(wf_data[0]) == len(res["wf_xlabels"]):
            x_lbls = res["wf_xlabels"]
            self.ax_wf.set_xticks([i + 0.5 for i in range(len(x_lbls))])
            self.ax_wf.set_xticklabels(x_lbls, fontsize=7.5)
            self.ax_wf.axvspan(0, 1, color="#FEE2E2", alpha=0.55)
            self.ax_wf.set_xlabel("입력/연산 검증 스윕 (첫 칸 = 현재 설정값)", fontsize=8)
        elif ctype == "fsm1011" and wf_data:
            n_cyc = len(wf_data[0]) // 2
            self.ax_wf.set_xticks([i * 2 + 1 for i in range(n_cyc)])
            self.ax_wf.set_xticklabels([f"C{i}" for i in range(n_cyc)], fontsize=8)
            for hc in res.get("fsm_hit_cycles", []):
                self.ax_wf.axvspan(hc * 2, hc * 2 + 2, color="#FEE2E2", alpha=0.55)
            self.ax_wf.set_xlabel("Clock Cycle (빨간 음영 = '1011' 시퀀스 검출 시점)", fontsize=8)
        elif ctype in ("ff", "counter4", "shiftreg", "ring_johnson") and wf_data:
            n_cyc = len(wf_data[0]) // 2
            self.ax_wf.set_xticks([i * 2 + 1 for i in range(n_cyc)])
            self.ax_wf.set_xticklabels([f"C{i}" for i in range(n_cyc)], fontsize=8)
            self.ax_wf.set_xlabel("Clock Cycle (Rising Edge 기준 상태 천이)", fontsize=8)
        else:
            self.ax_wf.set_xlabel("Time Step / Clock Half-Cycle", fontsize=8)
            self.ax_wf.tick_params(axis="x", labelsize=8)
        self.ax_wf.grid(True, axis="x", ls=":", alpha=0.6)
        self.ax_wf.set_ylim(-0.35, (n_ch - 1) * 1.5 + 1.15)
        self._apply_wf_layout()
        self.mpl_canvas.draw_idle()

    def export_results(self):
        if not self.last_result:
            return
        os.makedirs(self.results_dir, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        png_path = os.path.join(self.results_dir, f"digital_result_{ts}.png")
        csv_path = os.path.join(self.results_dir, f"digital_result_{ts}.csv")

        self.fig.savefig(png_path, dpi=180, bbox_inches="tight", pad_inches=0.15)
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(self.last_result.get("table_headers", []))
            for r in self.last_result.get("table_rows", []):
                writer.writerow(r)
        messagebox.showinfo("결과 저장 완료", f"저장 경로:\n{png_path}\n{csv_path}")