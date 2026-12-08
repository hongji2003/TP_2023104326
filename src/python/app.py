import ctypes
import os
import sys

# Windows High-DPI 선명화 (tk.Tk() 생성 전 최상단 실행 필수)
if sys.platform == "win32":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

import tkinter as tk
from tkinter import ttk, messagebox

from cpp_bridge import CppEngineBridge
from analog_view import AnalogView, AMP_MAP, FILTER_MAP
from digital_view import DigitalView, CIRCUIT_REGISTRY, MUX_SIZE_OPTIONS


class CircuitSynthesizerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("EE370 회로 설계 자동화 및 정밀 시뮬레이터 (C++ MNA & Logic Engine)")
        self.geometry("1420x860")
        self.minsize(1220, 760)
        self.configure(bg="#F1F5F9")

        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Treeview", font=("Consolas", 9), rowheight=22)
        style.configure("Treeview.Heading", font=("Malgun Gothic", 9, "bold"))

        base_dir = os.path.dirname(os.path.abspath(__file__))
        self.results_dir = os.path.abspath(os.path.join(base_dir, "..", "..", "results"))

        try:
            self.bridge = CppEngineBridge()
        except Exception as exc:
            messagebox.showerror("초기화 오류", str(exc))
            self.destroy()
            return

        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Wizard State: step 1 (domain), step 2 (circuit select), step 3 (result)
        self.current_step = 1
        self.selected_domain = "analog"
        self._anim_job = None

        self._build_header()

        # Thin animated transition bar directly under header
        self.trans_bar = tk.Canvas(self, height=3, bg="#E2E8F0", highlightthickness=0)
        self.trans_bar.pack(fill=tk.X)

        self.stage_container = tk.Frame(self, bg="#F1F5F9")
        self.stage_container.pack(fill=tk.BOTH, expand=True)

        # Pre-build Step 1, Step 2, and Step 3 views so switching is instant & flicker-free
        self.step1_frame = self._build_step1_domain_select(self.stage_container)
        self.step2_analog_frame = self._build_step2_analog_select(self.stage_container)
        self.step2_digital_frame = self._build_step2_digital_select(self.stage_container)

        self.analog_view = AnalogView(
            self.stage_container, self.bridge, self.results_dir,
            on_back_to_select=lambda: self.go_to_step(2)
        )
        self.digital_view = DigitalView(
            self.stage_container, self.bridge, self.results_dir,
            on_back_to_select=lambda: self.go_to_step(2)
        )

        self.go_to_step(1, animate=False)

    def _on_close(self):
        try:
            if hasattr(self, "bridge") and self.bridge is not None:
                self.bridge.close()
        except Exception:
            pass
        self.destroy()

    # --------------------------------------------------------------------------
    # Top Navigation Header & Stepper
    # --------------------------------------------------------------------------
    def _build_header(self):
        header = tk.Frame(self, bg="#0F4C81", height=54)
        header.pack(fill=tk.X)
        header.pack_propagate(False)

        tk.Label(
            header, text="CIRCUIT SYNTHESIS EDA STUDIO",
            font=("Segoe UI", 11, "bold"), bg="#0F4C81", fg="#FFFFFF"
        ).pack(side=tk.LEFT, padx=18)

        # 3-Step Breadcrumb Indicator
        stepper = tk.Frame(header, bg="#0F4C81")
        stepper.pack(side=tk.LEFT, padx=18)

        self.step_badges = {}
        steps = [
            (1, "1단계: 분야 선택"),
            (2, "2단계: 회로 · 성능 사양 선택"),
            (3, "3단계: 결과 화면"),
        ]
        for idx, (s_num, s_txt) in enumerate(steps):
            lbl = tk.Label(
                stepper, text=s_txt, font=("Malgun Gothic", 9, "bold"),
                padx=12, pady=5, cursor="hand2"
            )
            lbl.pack(side=tk.LEFT, padx=3)
            lbl.bind("<Button-1>", lambda e, n=s_num: self._on_stepper_click(n))
            self.step_badges[s_num] = lbl
            if idx < len(steps) - 1:
                tk.Label(
                    stepper, text="→", font=("Malgun Gothic", 10, "bold"),
                    bg="#0F4C81", fg="#93C5FD"
                ).pack(side=tk.LEFT, padx=2)

        # Right Action Buttons
        right_box = tk.Frame(header, bg="#0F4C81")
        right_box.pack(side=tk.RIGHT, padx=14)

        self.btn_export = tk.Button(
            right_box, text="결과 저장 (PNG + CSV)", font=("Malgun Gothic", 9, "bold"),
            bg="#10B981", fg="#FFFFFF", relief="flat", padx=11, pady=5, cursor="hand2",
            command=self.export_current
        )
        self.btn_export.pack(side=tk.RIGHT, padx=(6, 0))

        self.btn_prev = tk.Button(
            right_box, text="← 이전 단계", font=("Malgun Gothic", 9, "bold"),
            bg="#1E6091", fg="#FFFFFF", relief="flat", padx=10, pady=5, cursor="hand2",
            command=self.go_prev_step
        )
        self.btn_prev.pack(side=tk.RIGHT, padx=(6, 0))


    def _on_stepper_click(self, target_step: int):
        if target_step == 1:
            self.go_to_step(1)
        elif target_step == 2:
            self.go_to_step(2)
        elif target_step == 3:
            if self.selected_domain == "analog":
                self._launch_analog_result()
            else:
                self._launch_digital_result()

    def go_prev_step(self):
        if self.current_step == 3:
            self.go_to_step(2)
        elif self.current_step == 2:
            self.go_to_step(1)

    def _play_transition_bar(self, step_idx=0):
        if self._anim_job:
            self.after_cancel(self._anim_job)
            self._anim_job = None
        w = max(400, self.winfo_width())
        self.trans_bar.delete("all")
        ratios = [0.25, 0.55, 0.85, 1.0]
        if step_idx < len(ratios):
            self.trans_bar.create_rectangle(0, 0, w * ratios[step_idx], 3, fill="#38BDF8", outline="")
            self._anim_job = self.after(18, lambda: self._play_transition_bar(step_idx + 1))
        else:
            self.trans_bar.delete("all")

    def go_to_step(self, step: int, animate: bool = True):
        self.current_step = step

        for frame in (
            self.step1_frame,
            self.step2_analog_frame,
            self.step2_digital_frame,
            self.analog_view,
            self.digital_view,
        ):
            frame.pack_forget()

        for s_num, badge in self.step_badges.items():
            if s_num == step:
                badge.config(bg="#FFFFFF", fg="#0F4C81")
            elif s_num < step:
                badge.config(bg="#1E6091", fg="#E0F2FE")
            else:
                badge.config(bg="#0C3B66", fg="#94A3B8")

        if step == 1:
            self.btn_prev.pack_forget()
            self.btn_export.pack_forget()
        elif step == 2:
            self.btn_export.pack_forget()
            self.btn_prev.pack(side=tk.RIGHT, padx=(6, 0))
        else:
            self.btn_export.pack(side=tk.RIGHT, padx=(6, 0))
            self.btn_prev.pack(side=tk.RIGHT, padx=(6, 0))

        if step == 1:
            target = self.step1_frame
        elif step == 2:
            target = self.step2_analog_frame if self.selected_domain == "analog" else self.step2_digital_frame
        else:
            target = self.analog_view if self.selected_domain == "analog" else self.digital_view

        target.pack(fill=tk.BOTH, expand=True)
        self.update_idletasks()

        if animate:
            self._play_transition_bar(0)

    def _bind_hover_card(self, card, normal_bg="#FFFFFF", hover_bg="#EFF6FF", normal_bd="#CBD5E1", hover_bd="#0284C7"):
        def on_enter(_):
            card.config(bg=hover_bg, highlightbackground=hover_bd)
            for child in card.winfo_children():
                if isinstance(child, tk.Label) and child.cget("bg") == normal_bg:
                    child.config(bg=hover_bg)

        def on_leave(_):
            card.config(bg=normal_bg, highlightbackground=normal_bd)
            for child in card.winfo_children():
                if isinstance(child, tk.Label) and child.cget("bg") == hover_bg:
                    child.config(bg=normal_bg)

        card.bind("<Enter>", on_enter)
        card.bind("<Leave>", on_leave)

    # --------------------------------------------------------------------------
    # STEP 1: Domain Selection Screen (아날로그 / 디지털 선택 화면)
    # --------------------------------------------------------------------------
    def _build_step1_domain_select(self, parent):
        root = tk.Frame(parent, bg="#F1F5F9")

        center = tk.Frame(root, bg="#F1F5F9")
        center.place(relx=0.5, rely=0.48, anchor="center")

        tk.Label(
            center, text="설계할 회로 분야를 선택해 주세요",
            font=("Malgun Gothic", 20, "bold"), bg="#F1F5F9", fg="#0F172A"
        ).pack(pady=(0, 8))

        tk.Label(
            center, text="원하는 분야를 클릭하면 목표 성능 사양(Spec) 및 세부 회로를 설정하고 자동 합성할 수 있습니다.",
            font=("Malgun Gothic", 11), bg="#F1F5F9", fg="#475569"
        ).pack(pady=(0, 32))

        cards_row = tk.Frame(center, bg="#F1F5F9")
        cards_row.pack()

        # Card 1: Analog
        c_analog = tk.Frame(
            cards_row, bg="#FFFFFF", width=510, height=330,
            highlightbackground="#CBD5E1", highlightthickness=2, cursor="hand2"
        )
        c_analog.pack(side=tk.LEFT, padx=18)
        c_analog.pack_propagate(False)

        tk.Label(
            c_analog, text="ANALOG CIRCUIT SYNTHESIS", font=("Segoe UI", 9, "bold"),
            bg="#DBEAFE", fg="#0F4C81", padx=10, pady=3
        ).pack(anchor="w", padx=26, pady=(24, 12))

        tk.Label(
            c_analog, text="아날로그 회로 설계", font=("Malgun Gothic", 17, "bold"),
            bg="#FFFFFF", fg="#0F172A"
        ).pack(anchor="w", padx=26)

        tk.Label(
            c_analog,
            text="• 목표 이득(|Av|) · Pole 기반 E24 소자 자동 합성\n"
                 "• R1/Rf/Rg 슬라이더 실시간 튜닝 & MNA 정밀 전력 분해\n"
                 "• Bode · Pole-Zero · 몬테카를로 · SNR/LSM · GD 최적화",
            font=("Malgun Gothic", 10), bg="#FFFFFF", fg="#475569",
            anchor="w", justify="left", wraplength=456
        ).pack(fill=tk.X, padx=26, pady=(14, 12))

        btn_a = tk.Button(
            c_analog, text="아날로그 회로 선택하기  →", font=("Malgun Gothic", 10, "bold"),
            bg="#0F4C81", fg="#FFFFFF", relief="flat", pady=9, cursor="hand2",
            command=lambda: self._select_domain("analog")
        )
        btn_a.pack(fill=tk.X, padx=26, side=tk.BOTTOM, pady=(0, 24))

        self._bind_hover_card(c_analog)
        c_analog.bind("<Button-1>", lambda e: self._select_domain("analog"))

        # Card 2: Digital
        c_digital = tk.Frame(
            cards_row, bg="#FFFFFF", width=510, height=330,
            highlightbackground="#CBD5E1", highlightthickness=2, cursor="hand2"
        )
        c_digital.pack(side=tk.LEFT, padx=18)
        c_digital.pack_propagate(False)

        tk.Label(
            c_digital, text="DIGITAL LOGIC SYNTHESIS", font=("Segoe UI", 9, "bold"),
            bg="#DCFCE7", fg="#166534", padx=10, pady=3
        ).pack(anchor="w", padx=26, pady=(24, 12))

        tk.Label(
            c_digital, text="디지털 회로 설계", font=("Malgun Gothic", 17, "bold"),
            bg="#FFFFFF", fg="#0F172A"
        ).pack(anchor="w", padx=26)

        tk.Label(
            c_digital,
            text="• 조합논리: RCA/CLA, ALU, 곱셈기, N:1 MUX, K-Map\n"
                 "• 순차논리: D/JK/T FF, 카운터, 시프트 레지스터, FSM\n"
                 "• 게이트 레벨 회로도 · 진리표 · 타이밍 파형 & fmax 분석",
            font=("Malgun Gothic", 10), bg="#FFFFFF", fg="#475569",
            anchor="w", justify="left", wraplength=456
        ).pack(fill=tk.X, padx=26, pady=(14, 12))

        btn_d = tk.Button(
            c_digital, text="디지털 회로 선택하기  →", font=("Malgun Gothic", 10, "bold"),
            bg="#0F4C81", fg="#FFFFFF", relief="flat", pady=9, cursor="hand2",
            command=lambda: self._select_domain("digital")
        )
        btn_d.pack(fill=tk.X, padx=26, side=tk.BOTTOM, pady=(0, 24))

        self._bind_hover_card(c_digital)
        c_digital.bind("<Button-1>", lambda e: self._select_domain("digital"))

        return root

    def _select_domain(self, domain: str):
        self.selected_domain = domain
        self.go_to_step(2)

    # --------------------------------------------------------------------------
    # STEP 2A: Analog Circuit Type & Performance Spec Selection Screen
    # --------------------------------------------------------------------------
    def _build_step2_analog_select(self, parent):
        root = tk.Frame(parent, bg="#F1F5F9")

        wrapper = tk.Frame(root, bg="#F1F5F9")
        wrapper.place(relx=0.5, rely=0.48, anchor="center")

        tk.Label(
            wrapper, text="아날로그 회로 종류 및 목표 성능 사양 입력",
            font=("Malgun Gothic", 17, "bold"), bg="#F1F5F9", fg="#0F172A"
        ).pack(anchor="w", pady=(0, 14))

        grid = tk.Frame(wrapper, bg="#F1F5F9")
        grid.pack()

        # Left Card: AMP Stage Selection
        amp_card = tk.Frame(grid, bg="#FFFFFF", width=360, height=468, highlightbackground="#CBD5E1", highlightthickness=1)
        amp_card.pack(side=tk.LEFT, padx=(0, 14))
        amp_card.pack_propagate(False)

        tk.Label(
            amp_card, text="1단 증폭기 (AMP) 종류", font=("Malgun Gothic", 12, "bold"),
            bg="#FFFFFF", fg="#0F4C81"
        ).pack(anchor="w", padx=18, pady=(16, 10))

        self.wiz_amp_var = tk.StringVar(value="OPAMP (일반)")
        self.wiz_opmode_var = tk.StringVar(value="Non-Inverting")
        self.wiz_amp_btns = {}

        for label in AMP_MAP.keys():
            b = tk.Button(
                amp_card, text=f"  {label}", font=("Malgun Gothic", 10, "bold"),
                anchor="w", relief="solid", bd=1, padx=10, pady=7, cursor="hand2",
                command=lambda l=label: self._pick_wiz_amp(l)
            )
            b.pack(fill=tk.X, padx=18, pady=3)
            self.wiz_amp_btns[label] = b

        self.wiz_opmode_box = tk.Frame(amp_card, bg="#F8FAFC", highlightbackground="#E2E8F0", highlightthickness=1)
        self.wiz_opmode_box.pack(fill=tk.X, padx=18, pady=(10, 6))
        tk.Label(
            self.wiz_opmode_box, text="OPAMP 모드:", font=("Malgun Gothic", 9, "bold"),
            bg="#F8FAFC", fg="#334155"
        ).pack(side=tk.LEFT, padx=8, pady=6)
        ttk.Radiobutton(self.wiz_opmode_box, text="비반전", variable=self.wiz_opmode_var, value="Non-Inverting").pack(side=tk.LEFT, padx=6)
        ttk.Radiobutton(self.wiz_opmode_box, text="반전", variable=self.wiz_opmode_var, value="Inverting").pack(side=tk.LEFT, padx=6)

        # Middle Card: Filter Stage Selection
        flt_card = tk.Frame(grid, bg="#FFFFFF", width=385, height=468, highlightbackground="#CBD5E1", highlightthickness=1)
        flt_card.pack(side=tk.LEFT, padx=(0, 14))
        flt_card.pack_propagate(False)

        tk.Label(
            flt_card, text="2단 필터 (Filter) 종류", font=("Malgun Gothic", 12, "bold"),
            bg="#FFFFFF", fg="#0F4C81"
        ).pack(anchor="w", padx=18, pady=(16, 8))

        self.wiz_flt_var = tk.StringVar(value="LPF - 2차 Sallen-Key")
        self.wiz_flt_btns = {}

        for label in FILTER_MAP.keys():
            b = tk.Button(
                flt_card, text=f"  {label}", font=("Malgun Gothic", 9, "bold"),
                anchor="w", relief="solid", bd=1, padx=10, pady=4, cursor="hand2",
                command=lambda l=label: self._pick_wiz_flt(l)
            )
            b.pack(fill=tk.X, padx=18, pady=2)
            self.wiz_flt_btns[label] = b

        # Right Card: Target Performance Spec Input
        spec_card = tk.Frame(grid, bg="#FFFFFF", width=365, height=468, highlightbackground="#CBD5E1", highlightthickness=1)
        spec_card.pack(side=tk.LEFT)
        spec_card.pack_propagate(False)

        tk.Label(
            spec_card, text="3. 목표 Performance 사양", font=("Malgun Gothic", 12, "bold"),
            bg="#FFFFFF", fg="#0F4C81"
        ).pack(anchor="w", padx=18, pady=(16, 8))

        self.wiz_gain = self._wiz_entry(spec_card, "목표 전압 이득 |Av| (V/V)", "3.0")
        self.wiz_pmax = self._wiz_entry(spec_card, "최대 허용 전력 P_max (μW)", "3000")
        self.wiz_amax = self._wiz_entry(spec_card, "최대 허용 면적 A_max (μm²)", "25000")

        # Filter Spec mode: fc vs Pole
        sm_box = tk.Frame(spec_card, bg="#F8FAFC", highlightbackground="#E2E8F0", highlightthickness=1)
        sm_box.pack(fill=tk.X, padx=18, pady=(6, 4))
        tk.Label(sm_box, text="필터 목표:", font=("Malgun Gothic", 8, "bold"), bg="#F8FAFC", fg="#334155").pack(side=tk.LEFT, padx=6, pady=4)
        self.wiz_spec_mode = tk.StringVar(value="fc")
        ttk.Radiobutton(
            sm_box, text="차단주파수 fc", variable=self.wiz_spec_mode, value="fc",
            command=self._toggle_wiz_spec_inputs
        ).pack(side=tk.LEFT, padx=4)
        ttk.Radiobutton(
            sm_box, text="Pole(-σ±jωd)", variable=self.wiz_spec_mode, value="pole",
            command=self._toggle_wiz_spec_inputs
        ).pack(side=tk.LEFT, padx=4)

        self.wiz_spec_dyn = tk.Frame(spec_card, bg="#FFFFFF")
        self.wiz_spec_dyn.pack(fill=tk.X)

        self.wiz_fc_box = tk.Frame(self.wiz_spec_dyn, bg="#FFFFFF")
        self.wiz_fc1 = self._wiz_entry(self.wiz_fc_box, "차단주파수 fc1 (Hz)", "1000")
        self.wiz_fc2 = self._wiz_entry(self.wiz_fc_box, "상한주파수 fc2 (Hz, BPF)", "5000")

        self.wiz_pole_box = tk.Frame(self.wiz_spec_dyn, bg="#FFFFFF")
        self.wiz_sigma = self._wiz_entry(self.wiz_pole_box, "Pole 실수부 σ (rad/s)", "4443")
        self.wiz_wd = self._wiz_entry(self.wiz_pole_box, "Pole 허수부 ωd (rad/s)", "4443")

        # Optimization Priority (Default: Performance 최우선)
        opt_row = tk.Frame(spec_card, bg="#F8FAFC", highlightbackground="#E2E8F0", highlightthickness=1)
        opt_row.pack(fill=tk.X, padx=18, pady=(6, 4))
        tk.Label(opt_row, text="최적화:", font=("Malgun Gothic", 8, "bold"), bg="#F8FAFC", fg="#334155").pack(side=tk.LEFT, padx=(6, 2), pady=4)
        self.wiz_opt_mode = tk.StringVar(value="performance")
        ttk.Radiobutton(opt_row, text="Performance", variable=self.wiz_opt_mode, value="performance").pack(side=tk.LEFT, padx=2)
        ttk.Radiobutton(opt_row, text="Area", variable=self.wiz_opt_mode, value="area").pack(side=tk.LEFT, padx=2)
        ttk.Radiobutton(opt_row, text="Power", variable=self.wiz_opt_mode, value="power").pack(side=tk.LEFT, padx=2)

        self.wiz_v1_ac = self._wiz_entry(spec_card, "입력 진폭 V1 AC (V)", "1.0")
        self.wiz_v1_freq = self._wiz_entry(spec_card, "입력 주파수 (Hz)", "200")

        tk.Label(
            spec_card, text="※ 결과 화면에서 R1/Rf/Rg 슬라이더를 드래그해\n   실시간으로 파형과 Power/Area 변화를 볼 수 있습니다.",
            font=("Malgun Gothic", 8), bg="#FFFFFF", fg="#64748B", anchor="w", justify="left", wraplength=318
        ).pack(fill=tk.X, padx=18, pady=(8, 0))

        # Bottom CTA Bar
        cta = tk.Frame(wrapper, bg="#F1F5F9")
        cta.pack(fill=tk.X, pady=(16, 0))

        tk.Button(
            cta, text="목표 사양 기반 아날로그 회로 자동 합성 및 결과 보기  →",
            font=("Malgun Gothic", 11, "bold"), bg="#0F4C81", fg="#FFFFFF",
            relief="flat", padx=24, pady=11, cursor="hand2",
            command=self._launch_analog_result
        ).pack(side=tk.RIGHT)

        self._pick_wiz_amp("OPAMP (일반)")
        self._pick_wiz_flt("LPF - 2차 Sallen-Key")
        self._toggle_wiz_spec_inputs()
        return root

    def _toggle_wiz_spec_inputs(self):
        if self.wiz_spec_mode.get() == "fc":
            self.wiz_pole_box.pack_forget()
            self.wiz_fc_box.pack(fill=tk.X)
        else:
            self.wiz_fc_box.pack_forget()
            self.wiz_pole_box.pack(fill=tk.X)

    def _wiz_entry(self, parent, label, default):
        row = tk.Frame(parent, bg="#FFFFFF")
        row.pack(fill=tk.X, padx=18, pady=3)
        tk.Label(row, text=label, font=("Malgun Gothic", 8), bg="#FFFFFF", fg="#334155").pack(side=tk.LEFT)
        var = tk.StringVar(value=default)
        ttk.Entry(row, textvariable=var, width=10, justify="right").pack(side=tk.RIGHT)
        return var

    def _pick_wiz_amp(self, label):
        self.wiz_amp_var.set(label)
        for k, b in self.wiz_amp_btns.items():
            if k == label:
                b.config(bg="#0F4C81", fg="#FFFFFF")
            else:
                b.config(bg="#F8FAFC", fg="#1E293B")
        if AMP_MAP[label] == "OPAMP":
            self.wiz_opmode_box.pack(fill=tk.X, padx=18, pady=(10, 6))
        else:
            self.wiz_opmode_box.pack_forget()

    def _pick_wiz_flt(self, label):
        self.wiz_flt_var.set(label)
        for k, b in self.wiz_flt_btns.items():
            if k == label:
                b.config(bg="#0284C7", fg="#FFFFFF")
            else:
                b.config(bg="#F8FAFC", fg="#1E293B")

    def _launch_analog_result(self):
        opt = self.wiz_opt_mode.get()
        self.analog_view.p_max_var.set(self.wiz_pmax.get())
        self.analog_view.a_max_var.set(self.wiz_amax.get())
        self.analog_view.update_opt_buttons(opt)

        cfg = {
            "amp_label": self.wiz_amp_var.get(),
            "opamp_mode": self.wiz_opmode_var.get(),
            "filter_label": self.wiz_flt_var.get(),
            "target_gain": self.wiz_gain.get(),
            "spec_mode": self.wiz_spec_mode.get(),
            "fc1": self.wiz_fc1.get(),
            "fc2": self.wiz_fc2.get(),
            "pole_sigma": self.wiz_sigma.get(),
            "pole_wd": self.wiz_wd.get(),
            "v1_ac": self.wiz_v1_ac.get(),
            "v1_freq": self.wiz_v1_freq.get(),
            "use_target_spec": True,
        }
        self.go_to_step(3)
        self.update()
        self.analog_view.apply_initial_config(cfg)
        self.update_idletasks()
        if hasattr(self.analog_view, "mpl_canvas"):
            self.analog_view.mpl_canvas.draw()

    # --------------------------------------------------------------------------
    # STEP 2B: Digital Circuit Type Selection Screen (with Variable MUX Tree Picker)
    # --------------------------------------------------------------------------
    def _build_step2_digital_select(self, parent):
        root = tk.Frame(parent, bg="#F1F5F9")

        wrapper = tk.Frame(root, bg="#F1F5F9")
        wrapper.place(relx=0.5, rely=0.49, anchor="center")

        tk.Label(
            wrapper, text="디지털 논리 회로 종류 및 규모 선택",
            font=("Malgun Gothic", 17, "bold"), bg="#F1F5F9", fg="#0F172A"
        ).pack(anchor="w", pady=(0, 4))

        tk.Label(
            wrapper, text="조합논리 또는 순차논리에서 원하는 회로를 선택한 뒤 [결과 화면 보기] 버튼을 눌러주세요.",
            font=("Malgun Gothic", 10), bg="#F1F5F9", fg="#475569"
        ).pack(anchor="w", pady=(0, 18))

        grid = tk.Frame(wrapper, bg="#F1F5F9")
        grid.pack()

        self.wiz_dig_cat = tk.StringVar(value="조합논리")
        self.wiz_dig_ckt = tk.StringVar(value="4-bit 리플 캐리 가산기 (RCA)")
        self.wiz_mux_size_var = tk.StringVar(value="4:1 MUX (2:1 x 3개, Depth 2)")
        self.wiz_dig_btns = {}

        # Left Card: Combinational Logic (6종)
        comb_card = tk.Frame(grid, bg="#FFFFFF", width=505, height=468, highlightbackground="#CBD5E1", highlightthickness=1)
        comb_card.pack(side=tk.LEFT, padx=(0, 16))
        comb_card.pack_propagate(False)

        tk.Label(
            comb_card, text="조합논리 회로 (Combinational Logic)", font=("Malgun Gothic", 12, "bold"),
            bg="#FFFFFF", fg="#0F4C81"
        ).pack(anchor="w", padx=20, pady=(16, 4))
        tk.Label(
            comb_card, text="현재 입력값만으로 출력이 즉시 결정되는 가산기 · ALU · MUX 트리 · 논리 간소화",
            font=("Malgun Gothic", 9), bg="#FFFFFF", fg="#64748B", anchor="w", justify="left", wraplength=460
        ).pack(fill=tk.X, padx=20, pady=(0, 8))

        for label in CIRCUIT_REGISTRY["조합논리"].keys():
            b = tk.Button(
                comb_card, text=f"  {label}", font=("Malgun Gothic", 9, "bold"),
                anchor="w", relief="solid", bd=1, padx=12, pady=6, cursor="hand2",
                command=lambda l=label: self._pick_wiz_digital("조합논리", l)
            )
            b.pack(fill=tk.X, padx=20, pady=3)
            self.wiz_dig_btns[("조합논리", label)] = b

        # Inline MUX Tree Size Picker (shown when MUX is selected)
        self.wiz_mux_box = tk.Frame(comb_card, bg="#EFF6FF", highlightbackground="#93C5FD", highlightthickness=1)
        tk.Label(
            self.wiz_mux_box, text="초기 MUX 트리 크기 (2:1 MUX 개수):",
            font=("Malgun Gothic", 8, "bold"), bg="#EFF6FF", fg="#0F4C81"
        ).pack(side=tk.LEFT, padx=(10, 6), pady=7)
        ttk.Combobox(
            self.wiz_mux_box, textvariable=self.wiz_mux_size_var,
            values=list(MUX_SIZE_OPTIONS.keys()), state="readonly", width=26
        ).pack(side=tk.RIGHT, padx=(0, 10), pady=7)

        # Right Card: Sequential Logic (5종)
        seq_card = tk.Frame(grid, bg="#FFFFFF", width=505, height=468, highlightbackground="#CBD5E1", highlightthickness=1)
        seq_card.pack(side=tk.LEFT)
        seq_card.pack_propagate(False)

        tk.Label(
            seq_card, text="순차논리 회로 (Sequential Logic)", font=("Malgun Gothic", 12, "bold"),
            bg="#FFFFFF", fg="#0F4C81"
        ).pack(anchor="w", padx=20, pady=(16, 4))
        tk.Label(
            seq_card, text="클록(CLK) 에지에 따라 상태가 천이하는 플립플롭 · 레지스터 · FSM · 카운터",
            font=("Malgun Gothic", 9), bg="#FFFFFF", fg="#64748B", anchor="w", justify="left", wraplength=460
        ).pack(fill=tk.X, padx=20, pady=(0, 8))

        for label in CIRCUIT_REGISTRY["순차논리"].keys():
            b = tk.Button(
                seq_card, text=f"  {label}", font=("Malgun Gothic", 9, "bold"),
                anchor="w", relief="solid", bd=1, padx=12, pady=6, cursor="hand2",
                command=lambda l=label: self._pick_wiz_digital("순차논리", l)
            )
            b.pack(fill=tk.X, padx=20, pady=3)
            self.wiz_dig_btns[("순차논리", label)] = b


        # Bottom CTA
        cta = tk.Frame(wrapper, bg="#F1F5F9")
        cta.pack(fill=tk.X, pady=(18, 0))

        tk.Button(
            cta, text="선택한 디지털 회로 합성 및 결과 화면 보기  →",
            font=("Malgun Gothic", 11, "bold"), bg="#0F4C81", fg="#FFFFFF",
            relief="flat", padx=24, pady=11, cursor="hand2",
            command=self._launch_digital_result
        ).pack(side=tk.RIGHT)

        self._pick_wiz_digital("조합논리", "4-bit 리플 캐리 가산기 (RCA)")
        return root

    def _pick_wiz_digital(self, cat: str, label: str):
        self.wiz_dig_cat.set(cat)
        self.wiz_dig_ckt.set(label)
        for (c, l), b in self.wiz_dig_btns.items():
            if c == cat and l == label:
                b.config(bg="#0F4C81", fg="#FFFFFF")
            else:
                b.config(bg="#F8FAFC", fg="#1E293B")
        if CIRCUIT_REGISTRY[cat][label] == "mux4":
            self.wiz_mux_box.pack(fill=tk.X, padx=20, pady=(10, 6))
        else:
            self.wiz_mux_box.pack_forget()

    def _launch_digital_result(self):
        cfg = {
            "category": self.wiz_dig_cat.get(),
            "circuit_label": self.wiz_dig_ckt.get(),
            "mux_n": MUX_SIZE_OPTIONS.get(self.wiz_mux_size_var.get(), 4),
        }
        self.go_to_step(3)
        self.update()
        self.digital_view.apply_initial_config(cfg)
        self.update_idletasks()
        if hasattr(self.digital_view, "mpl_canvas"):
            self.digital_view.mpl_canvas.draw()

    # --------------------------------------------------------------------------
    # Export
    # --------------------------------------------------------------------------
    def export_current(self):
        if self.selected_domain == "analog":
            self.analog_view.export_results()
        else:
            self.digital_view.export_results()


if __name__ == "__main__":
    app = CircuitSynthesizerApp()
    app.mainloop()
