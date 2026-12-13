import math
import tkinter as tk


def format_eng(val: float, unit: str) -> str:
    if val >= 1e6:
        return f"{val/1e6:.2f} M{unit}"
    if val >= 1e3:
        return f"{val/1e3:.2f} k{unit}"
    if val >= 1.0:
        return f"{val:.2f} {unit}"
    if val >= 1e-3:
        return f"{val*1e3:.2f} m{unit}"
    if val >= 1e-6:
        return f"{val*1e6:.2f} u{unit}"
    if val >= 1e-9:
        return f"{val*1e9:.2f} n{unit}"
    return f"{val*1e12:.2f} p{unit}"


class SchematicCanvas(tk.Frame):
    """좌표 기반 동적 회로도 렌더링 및 [회로 수정] 인라인 입력 오버레이 캔버스"""

    def __init__(self, master, on_commit_callback, **kwargs):
        super().__init__(master, bg="#FFFFFF", highlightbackground="#CBD5E1", highlightthickness=1, **kwargs)
        self.on_commit = on_commit_callback
        self.edit_mode = False
        self.edit_widgets = {}
        self.last_spec = None

        self.canvas = tk.Canvas(self, bg="#FFFFFF", height=232, highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        self.canvas.bind("<Configure>", lambda e: self.redraw())

    def set_edit_mode(self, enabled: bool):
        self.edit_mode = enabled
        self.redraw()

    def render(self, spec: dict):
        self.last_spec = spec
        self.redraw()

    def clear_entries(self):
        for w in self.edit_widgets.values():
            w.destroy()
        self.edit_widgets.clear()

    def collect_edited_values(self) -> dict:
        out = {}
        for key, widget in self.edit_widgets.items():
            if isinstance(widget, tk.Entry):
                out[key] = widget.get().strip()
            elif isinstance(widget, tk.StringVar):
                out[key] = widget.get().strip()
        return out

    def redraw(self):
        self.clear_entries()
        self.canvas.delete("all")
        if not self.last_spec:
            return

        w = max(760, self.canvas.winfo_width())
        h = max(224, self.canvas.winfo_height())

        domain = self.last_spec.get("domain", "analog")
        if domain == "analog":
            self._draw_analog(w, h, self.last_spec)
        else:
            self._draw_digital(w, h, self.last_spec)

    # --------------------------------------------------------------------------
    # Primitive Drawing Helpers
    # --------------------------------------------------------------------------
    def _draw_node(self, x, y, color="#1E293B"):
        self.canvas.create_oval(x - 3, y - 3, x + 3, y + 3, fill=color, outline=color)

    def _draw_resistor_h(self, x1, y, x2, label, edit_key=None, raw_val=None, zig_half=20, tag_dy=-18):
        mx = (x1 + x2) / 2
        zh = min(zig_half, max(10, (x2 - x1) * 0.34))
        self.canvas.create_line(x1, y, mx - zh, y, fill="#1E293B", width=2)
        step = (2 * zh) / 6.0
        pts = [
            mx - zh, y,
            mx - zh + step * 0.5, y - 6,
            mx - zh + step * 1.5, y + 6,
            mx - zh + step * 2.5, y - 6,
            mx - zh + step * 3.5, y + 6,
            mx - zh + step * 4.5, y - 6,
            mx - zh + step * 5.5, y + 6,
            mx + zh, y,
        ]
        self.canvas.create_line(*pts, fill="#0F4C81", width=2)
        self.canvas.create_line(mx + zh, y, x2, y, fill="#1E293B", width=2)
        if label:
            self._place_tag(mx, y + tag_dy, label, edit_key, raw_val)

    def _draw_resistor_v(self, x, y1, y2, label, edit_key=None, raw_val=None, tag_dx=14):
        my = (y1 + y2) / 2
        zh = min(16, max(10, (y2 - y1) * 0.32))
        self.canvas.create_line(x, y1, x, my - zh, fill="#1E293B", width=2)
        step = (2 * zh) / 6.0
        pts = [
            x, my - zh,
            x - 6, my - zh + step * 0.5,
            x + 6, my - zh + step * 1.5,
            x - 6, my - zh + step * 2.5,
            x + 6, my - zh + step * 3.5,
            x - 6, my - zh + step * 4.5,
            x + 6, my - zh + step * 5.5,
            x, my + zh,
        ]
        self.canvas.create_line(*pts, fill="#0F4C81", width=2)
        self.canvas.create_line(x, my + zh, x, y2, fill="#1E293B", width=2)
        if label:
            if tag_dx < 0:
                self._place_tag(x - 12, my, label, edit_key, raw_val, anchor="e")
            else:
                self._place_tag(x + 12, my, label, edit_key, raw_val, anchor="w")

    def _draw_cap_h(self, x1, y, x2, label, edit_key=None, raw_val=None, tag_dy=-19):
        mx = (x1 + x2) / 2
        self.canvas.create_line(x1, y, mx - 4, y, fill="#1E293B", width=2)
        self.canvas.create_line(mx - 4, y - 11, mx - 4, y + 11, fill="#0284C7", width=2.4)
        self.canvas.create_line(mx + 4, y - 11, mx + 4, y + 11, fill="#0284C7", width=2.4)
        self.canvas.create_line(mx + 4, y, x2, y, fill="#1E293B", width=2)
        if label:
            self._place_tag(mx, y + tag_dy, label, edit_key, raw_val)

    def _draw_cap_v(self, x, y1, y2, label, edit_key=None, raw_val=None, tag_dx=18):
        my = (y1 + y2) / 2
        self.canvas.create_line(x, y1, x, my - 4, fill="#1E293B", width=2)
        self.canvas.create_line(x - 11, my - 4, x + 11, my - 4, fill="#0284C7", width=2.4)
        self.canvas.create_line(x - 11, my + 4, x + 11, my + 4, fill="#0284C7", width=2.4)
        self.canvas.create_line(x, my + 4, x, y2, fill="#1E293B", width=2)
        if label:
            if tag_dx < 0:
                self._place_tag(x - 17, my, label, edit_key, raw_val, anchor="e")
            else:
                self._place_tag(x + 17, my, label, edit_key, raw_val, anchor="w")

    def _draw_gnd(self, x, y):
        self.canvas.create_line(x - 10, y, x + 10, y, fill="#475569", width=2)
        self.canvas.create_line(x - 6, y + 4, x + 6, y + 4, fill="#475569", width=2)
        self.canvas.create_line(x - 3, y + 8, x + 3, y + 8, fill="#475569", width=2)

    def _draw_opamp(self, cx, cy, inv_top=True, hw=34, hh=28):
        pts = [cx - hw, cy - hh, cx - hw, cy + hh, cx + hw, cy]
        self.canvas.create_polygon(*pts, fill="#EFF6FF", outline="#0F4C81", width=2.0)
        top_sym = "-" if inv_top else "+"
        bot_sym = "+" if inv_top else "-"
        in_dy = round(hh * 0.48)
        sym_dx = round(hw * 0.68)
        f_sz = 9 if hw < 26 else 10
        self.canvas.create_text(cx - sym_dx, cy - in_dy, text=top_sym, font=("Consolas", f_sz, "bold"), fill="#0F4C81")
        self.canvas.create_text(cx - sym_dx, cy + in_dy, text=bot_sym, font=("Consolas", f_sz, "bold"), fill="#0F4C81")

    def _place_tag(self, x, y, text, edit_key=None, raw_val=None, anchor="center"):
        if self.edit_mode and edit_key is not None:
            ent = tk.Entry(
                self.canvas, width=9, font=("Consolas", 8, "bold"),
                justify="center", bg="#FEF9C3", fg="#0F172A",
                relief="solid", bd=1
            )
            ent.insert(0, str(raw_val))
            ent.bind("<Return>", lambda e: self.on_commit())
            self.canvas.create_window(x, y, window=ent, anchor=anchor)
            self.edit_widgets[edit_key] = ent
        else:
            self.canvas.create_text(x, y, text=text, font=("Malgun Gothic", 8, "bold"), fill="#1E293B", anchor=anchor)

    # --------------------------------------------------------------------------
    # Analog Schematic (Left: AMP Stage, Right: Filter Stage - Fully Connected)
    # --------------------------------------------------------------------------
    def _draw_analog(self, w, h, spec):
        mid_x = w * 0.48
        # Stage Cards
        self.canvas.create_rectangle(10, 8, mid_x - 8, h - 8, outline="#CBD5E1", fill="#FAFCFF")
        self.canvas.create_rectangle(mid_x + 8, 8, w - 10, h - 8, outline="#CBD5E1", fill="#FAFCFF")
        self.canvas.create_text(22, 21, anchor="w", text=f"STAGE 1: {spec['amp_label']}", font=("Malgun Gothic", 9, "bold"), fill="#0F4C81")
        self.canvas.create_text(mid_x + 20, 21, anchor="w", text=f"STAGE 2: {spec['filter_label']}", font=("Malgun Gothic", 9, "bold"), fill="#0F4C81")

        amp_type = spec["amp_type"]
        op_mode = spec["opamp_mode"]
        R1, Rf, Rg = spec["R1"], spec["Rf"], spec["Rg"]
        r1_txt = f"R1={format_eng(R1, 'Ω')}"
        rf_txt = f"Rf={format_eng(Rf, 'Ω')}"
        rg_txt = f"Rg={format_eng(Rg, 'Ω')}"

        ax = mid_x * 0.56
        ay = h * 0.57
        stage1_out_x = mid_x - 8

        if amp_type == "OPAMP" and op_mode == "Inverting":
            self.canvas.create_text(28, ay - 13, text="V1", font=("Malgun Gothic", 9, "bold"), fill="#0369A1")
            node_x = ax - 52
            self._draw_resistor_h(44, ay - 13, node_x, r1_txt, "R1", R1)
            self.canvas.create_line(node_x, ay - 13, ax - 34, ay - 13, fill="#1E293B", width=2)
            self._draw_node(node_x, ay - 13)
            self.canvas.create_line(node_x, ay - 13, node_x, ay - 56, fill="#1E293B", width=2)
            out_tap_x = ax + 46
            self._draw_resistor_h(node_x, ay - 56, out_tap_x, rf_txt, "Rf", Rf)
            self.canvas.create_line(out_tap_x, ay - 56, out_tap_x, ay, fill="#1E293B", width=2)
            self._draw_node(out_tap_x, ay)
            self.canvas.create_line(ax - 34, ay + 13, ax - 48, ay + 13, ax - 48, ay + 36, fill="#1E293B", width=2)
            self._draw_gnd(ax - 48, ay + 36)
            self._draw_opamp(ax, ay, inv_top=True)
            self.canvas.create_line(ax + 34, ay, stage1_out_x, ay, fill="#1E293B", width=2)

        elif amp_type == "OPAMP" and op_mode == "Non-Inverting":
            self.canvas.create_text(28, ay - 13, text="V1", font=("Malgun Gothic", 9, "bold"), fill="#0369A1")
            self.canvas.create_line(44, ay - 13, ax - 34, ay - 13, fill="#1E293B", width=2)
            self._draw_opamp(ax, ay, inv_top=False)
            # '-' terminal wire exits cleanly LEFT of op-amp before dropping to fb_y
            node_x = ax - 52
            gnd_x = max(26, node_x - 102)
            out_tap_x = ax + 68
            fb_y = ay + 44
            gnd_y = fb_y + 22
            self.canvas.create_line(ax - 34, ay + 13, node_x, ay + 13, node_x, fb_y, fill="#1E293B", width=2)
            self._draw_node(node_x, fb_y)
            # R1 goes left (label BELOW R1 so it never touches the vertical '-' wire), then vertical drop to GND
            self._draw_resistor_h(gnd_x, fb_y, node_x, r1_txt, "R1", R1, zig_half=14, tag_dy=17)
            self.canvas.create_line(gnd_x, fb_y, gnd_x, gnd_y, fill="#1E293B", width=2)
            self._draw_gnd(gnd_x, gnd_y)
            # Rf goes right from node_x to out_tap_x (label BELOW Rf aligned cleanly) and up to output
            self._draw_resistor_h(node_x, fb_y, out_tap_x, rf_txt, "Rf", Rf, zig_half=15, tag_dy=17)
            self.canvas.create_line(out_tap_x, fb_y, out_tap_x, ay, fill="#1E293B", width=2)
            self._draw_node(out_tap_x, ay)
            self.canvas.create_line(ax + 34, ay, stage1_out_x, ay, fill="#1E293B", width=2)

        elif amp_type in ("Differential", "Subtractor"):
            self.canvas.create_text(30, ay - 13, text="V1(-)", font=("Malgun Gothic", 8, "bold"), fill="#0369A1")
            self.canvas.create_text(30, ay + 13, text="V2(+)", font=("Malgun Gothic", 8, "bold"), fill="#059669")
            node_x = ax - 46
            out_tap_x = ax + 46
            self._draw_resistor_h(50, ay - 13, node_x, r1_txt, "R1", R1)
            self.canvas.create_line(node_x, ay - 13, ax - 34, ay - 13, fill="#1E293B", width=2)
            self._draw_node(node_x, ay - 13)
            self._draw_resistor_h(50, ay + 13, node_x, "", None, None)
            self.canvas.create_line(node_x, ay + 13, ax - 34, ay + 13, fill="#1E293B", width=2)
            self._draw_node(node_x, ay + 13)
            self._draw_resistor_v(node_x, ay + 13, ay + 64, "Rf", None, None)
            self._draw_gnd(node_x, ay + 64)
            self.canvas.create_line(node_x, ay - 13, node_x, ay - 56, fill="#1E293B", width=2)
            self._draw_resistor_h(node_x, ay - 56, out_tap_x, rf_txt, "Rf", Rf)
            self.canvas.create_line(out_tap_x, ay - 56, out_tap_x, ay, fill="#1E293B", width=2)
            self._draw_node(out_tap_x, ay)
            self._draw_opamp(ax, ay, inv_top=True)
            self.canvas.create_line(ax + 34, ay, stage1_out_x, ay, fill="#1E293B", width=2)

        elif amp_type == "Summing":
            self.canvas.create_text(28, ay - 28, text="V1", font=("Malgun Gothic", 8, "bold"), fill="#0369A1")
            self.canvas.create_text(28, ay + 2, text="V2", font=("Malgun Gothic", 8, "bold"), fill="#059669")
            node_x = ax - 52
            out_tap_x = ax + 46
            self._draw_resistor_h(44, ay - 28, node_x, r1_txt, "R1", R1)
            self._draw_resistor_h(44, ay + 2, node_x, "", None, None)
            self.canvas.create_line(node_x, ay - 28, node_x, ay + 2, fill="#1E293B", width=2)
            self._draw_node(node_x, ay - 13)
            self.canvas.create_line(node_x, ay - 13, ax - 34, ay - 13, fill="#1E293B", width=2)
            self.canvas.create_line(node_x, ay - 13, node_x, ay - 56, fill="#1E293B", width=2)
            self._draw_resistor_h(node_x, ay - 56, out_tap_x, rf_txt, "Rf", Rf)
            self.canvas.create_line(out_tap_x, ay - 56, out_tap_x, ay, fill="#1E293B", width=2)
            self._draw_node(out_tap_x, ay)
            self.canvas.create_line(ax - 34, ay + 13, ax - 46, ay + 13, ax - 46, ay + 36, fill="#1E293B", width=2)
            self._draw_gnd(ax - 46, ay + 36)
            self._draw_opamp(ax, ay, inv_top=True)
            self.canvas.create_line(ax + 34, ay, stage1_out_x, ay, fill="#1E293B", width=2)

        else:  # Instrumentation
            hw_s, hh_s = 21, 17
            in_dy = round(hh_s * 0.48)
            op_buf_x = 112
            op1_y = ay - 52
            op2_y = ay + 52
            rg_x = 72
            tap_buf_x = op_buf_x + hw_s + 8

            self.canvas.create_text(25, op1_y - in_dy, text="V1", font=("Malgun Gothic", 8, "bold"), fill="#0369A1")
            self.canvas.create_line(37, op1_y - in_dy, op_buf_x - hw_s, op1_y - in_dy, fill="#1E293B", width=1.8)
            self._draw_opamp(op_buf_x, op1_y, inv_top=False, hw=hw_s, hh=hh_s)

            self.canvas.create_text(25, op2_y + in_dy, text="V2", font=("Malgun Gothic", 8, "bold"), fill="#059669")
            self.canvas.create_line(37, op2_y + in_dy, op_buf_x - hw_s, op2_y + in_dy, fill="#1E293B", width=1.8)
            self._draw_opamp(op_buf_x, op2_y, inv_top=True, hw=hw_s, hh=hh_s)

            n1_y = op1_y + in_dy
            n2_y = op2_y - in_dy
            self.canvas.create_line(op_buf_x - hw_s, n1_y, rg_x, n1_y, fill="#1E293B", width=1.8)
            self.canvas.create_line(op_buf_x - hw_s, n2_y, rg_x, n2_y, fill="#1E293B", width=1.8)
            self._draw_node(rg_x, n1_y)
            self._draw_node(rg_x, n2_y)
            self._draw_resistor_v(rg_x, n1_y + 6, n2_y - 6, rg_txt, "Rg", Rg, tag_dx=46)
            self.canvas.create_line(rg_x, n1_y, rg_x, n1_y + 6, fill="#1E293B", width=1.8)
            self.canvas.create_line(rg_x, n2_y - 6, rg_x, n2_y, fill="#1E293B", width=1.8)

            self.canvas.create_line(op_buf_x + hw_s, op1_y, tap_buf_x, op1_y, fill="#1E293B", width=1.8)
            self._draw_node(tap_buf_x, op1_y)
            self.canvas.create_line(tap_buf_x, op1_y, tap_buf_x, op1_y + 24, fill="#1E293B", width=1.6)
            self._draw_resistor_h(rg_x, op1_y + 24, tap_buf_x, "", zig_half=14)
            self.canvas.create_line(rg_x, op1_y + 24, rg_x, n1_y, fill="#1E293B", width=1.6)

            self.canvas.create_line(op_buf_x + hw_s, op2_y, tap_buf_x, op2_y, fill="#1E293B", width=1.8)
            self._draw_node(tap_buf_x, op2_y)
            self.canvas.create_line(tap_buf_x, op2_y, tap_buf_x, op2_y - 24, fill="#1E293B", width=1.6)
            self._draw_resistor_h(rg_x, op2_y - 24, tap_buf_x, "", zig_half=14)
            self.canvas.create_line(rg_x, op2_y - 24, rg_x, n2_y, fill="#1E293B", width=1.6)

            ax2 = mid_x * 0.74
            knee_x = tap_buf_x + 14
            node_top = ax2 - 38
            node_bot = ax2 - 38
            out_tap_x = ax2 + 36

            self.canvas.create_line(tap_buf_x, op1_y, knee_x, op1_y, knee_x, ay - 11, fill="#1E293B", width=1.8)
            self._draw_resistor_h(knee_x, ay - 11, node_top, r1_txt, "R1", R1, zig_half=16, tag_dy=-17)
            self.canvas.create_line(node_top, ay - 11, ax2 - 26, ay - 11, fill="#1E293B", width=1.8)
            self._draw_node(node_top, ay - 11)

            self.canvas.create_line(tap_buf_x, op2_y, knee_x, op2_y, knee_x, ay + 11, fill="#1E293B", width=1.8)
            self._draw_resistor_h(knee_x, ay + 11, node_bot, "", zig_half=16)
            self.canvas.create_line(node_bot, ay + 11, ax2 - 26, ay + 11, fill="#1E293B", width=1.8)
            self._draw_node(node_bot, ay + 11)

            self._draw_resistor_v(node_bot, ay + 11, ay + 56, "Rf", None, None, tag_dx=22)
            self._draw_gnd(node_bot, ay + 56)

            self.canvas.create_line(node_top, ay - 11, node_top, ay - 52, fill="#1E293B", width=1.8)
            self._draw_resistor_h(node_top, ay - 52, out_tap_x, rf_txt, "Rf", Rf, zig_half=16, tag_dy=-16)
            self.canvas.create_line(out_tap_x, ay - 52, out_tap_x, ay, fill="#1E293B", width=1.8)
            self._draw_node(out_tap_x, ay)

            self._draw_opamp(ax2, ay, inv_top=True, hw=26, hh=22)
            self.canvas.create_line(ax2 + 26, ay, stage1_out_x, ay, fill="#1E293B", width=2)

        # --- INTER-STAGE BRIDGE ---
        ftype = spec["filter_type"]
        fx_start = mid_x + 22
        fx_end = w - 58

        if ftype in ("LPF_SK", "LPF_MFB", "HPF_SK", "HPF_MFB"):
            bridge_x = mid_x + 8
            self.canvas.create_line(stage1_out_x, ay, bridge_x, ay, bridge_x, ay - 13, fx_start, ay - 13, fill="#0F4C81", width=2.2)
        elif ftype in ("BPF_SK", "BPF_MFB"):
            bridge_x = mid_x + 8
            self.canvas.create_line(stage1_out_x, ay, bridge_x, ay, bridge_x, ay - 10, fx_start, ay - 10, fill="#0F4C81", width=2.2)
        else:
            self.canvas.create_line(stage1_out_x, ay, fx_start, ay, fill="#0F4C81", width=2.2)

        # --- RIGHT: FILTER BLOCK ---
        Rf1, Cf1, Rf2, Cf2 = spec["Rf1"], spec["Cf1"], spec["Rf2"], spec["Cf2"]
        rf1_s = f"Rf1={format_eng(Rf1, 'Ω')}"
        cf1_s = f"Cf1={format_eng(Cf1, 'F')}"
        rf2_s = f"Rf2={format_eng(Rf2, 'Ω')}"
        cf2_s = f"Cf2={format_eng(Cf2, 'F')}"

        if ftype == "LPF_1ST":
            mx = (fx_start + fx_end) / 2
            self._draw_resistor_h(fx_start, ay, mx, rf1_s, "Rf1", Rf1)
            self._draw_node(mx, ay)
            self._draw_cap_v(mx, ay, ay + 58, cf1_s, "Cf1", Cf1)
            self._draw_gnd(mx, ay + 58)
            self.canvas.create_line(mx, ay, fx_end, ay, fill="#1E293B", width=2)

        elif ftype == "HPF_1ST":
            mx = (fx_start + fx_end) / 2
            self._draw_cap_h(fx_start, ay, mx, cf1_s, "Cf1", Cf1)
            self._draw_node(mx, ay)
            self._draw_resistor_v(mx, ay, ay + 58, rf1_s, "Rf1", Rf1)
            self._draw_gnd(mx, ay + 58)
            self.canvas.create_line(mx, ay, fx_end, ay, fill="#1E293B", width=2)

        elif ftype == "BPF_1ST":
            p1 = fx_start + (fx_end - fx_start) * 0.35
            p2 = fx_start + (fx_end - fx_start) * 0.72
            self._draw_cap_h(fx_start, ay, p1, cf1_s, "Cf1", Cf1)
            self._draw_node(p1, ay)
            self._draw_resistor_v(p1, ay, ay + 58, rf1_s, "Rf1", Rf1)
            self._draw_gnd(p1, ay + 58)
            self._draw_resistor_h(p1, ay, p2, rf2_s, "Rf2", Rf2)
            self._draw_node(p2, ay)
            self._draw_cap_v(p2, ay, ay + 58, cf2_s, "Cf2", Cf2)
            self._draw_gnd(p2, ay + 58)
            self.canvas.create_line(p2, ay, fx_end, ay, fill="#1E293B", width=2)

        elif ftype == "LPF_SK":
            p1 = fx_start + (fx_end - fx_start) * 0.30
            p2 = fx_start + (fx_end - fx_start) * 0.54
            opx = fx_start + (fx_end - fx_start) * 0.81
            out_tap = opx + 42
            self._draw_resistor_h(fx_start, ay - 13, p1, rf1_s, "Rf1", Rf1)
            self._draw_node(p1, ay - 13)
            self._draw_resistor_h(p1, ay - 13, p2, rf2_s, "Rf2", Rf2)
            self._draw_node(p2, ay - 13)
            self.canvas.create_line(p2, ay - 13, opx - 34, ay - 13, fill="#1E293B", width=2)
            self._draw_cap_v(p2, ay - 13, ay + 48, cf2_s, "Cf2", Cf2, tag_dx=-46)
            self._draw_gnd(p2, ay + 48)
            self.canvas.create_line(p1, ay - 13, p1, ay - 56, fill="#1E293B", width=2)
            self._draw_cap_h(p1, ay - 56, out_tap, cf1_s, "Cf1", Cf1)
            self.canvas.create_line(out_tap, ay - 56, out_tap, ay, fill="#1E293B", width=2)
            self._draw_node(out_tap, ay)
            self._draw_opamp(opx, ay, inv_top=False)
            self.canvas.create_line(opx - 34, ay + 13, opx - 44, ay + 13, opx - 44, ay + 38, out_tap, ay + 38, out_tap, ay, fill="#1E293B", width=1.8)
            self.canvas.create_line(opx + 34, ay, fx_end, ay, fill="#1E293B", width=2)

        elif ftype == "LPF_MFB":
            # True MFB LPF: Rf1(Vin->p1), Cf1(p1->GND), R3=Rf1(p1->Vout top), Rf2(p1->p2), Cf2(p2->Vout mid), V+->GND
            p1 = fx_start + (fx_end - fx_start) * 0.28
            p2 = fx_start + (fx_end - fx_start) * 0.56
            opx = fx_start + (fx_end - fx_start) * 0.80
            out_tap = opx + 42
            self._draw_resistor_h(fx_start, ay - 13, p1, rf1_s, "Rf1", Rf1, zig_half=16)
            self._draw_node(p1, ay - 13)
            # Cf1 shunt to GND at p1
            self._draw_cap_v(p1, ay - 13, ay + 50, cf1_s, "Cf1", Cf1, tag_dx=-16)
            self._draw_gnd(p1, ay + 50)
            # Rf2 from p1 to inverting input p2
            self._draw_resistor_h(p1, ay - 13, p2, rf2_s, "Rf2", Rf2, zig_half=16, tag_dy=17)
            self._draw_node(p2, ay - 13)
            self.canvas.create_line(p2, ay - 13, opx - 34, ay - 13, fill="#1E293B", width=2)
            # Inner feedback Cf2 (p2 -> out_tap)
            self.canvas.create_line(p2, ay - 13, p2, ay - 44, fill="#1E293B", width=1.8)
            self._draw_cap_h(p2, ay - 44, out_tap, cf2_s, "Cf2", Cf2, tag_dy=-15)
            self._draw_node(out_tap, ay - 44)
            # Outer feedback R3=Rf1 (p1 -> out_tap)
            self.canvas.create_line(p1, ay - 13, p1, ay - 72, fill="#1E293B", width=1.8)
            self._draw_resistor_h(p1, ay - 72, out_tap, f"R3={format_eng(Rf1, 'Ω')}", None, None, zig_half=16, tag_dy=-13)
            self.canvas.create_line(out_tap, ay - 72, out_tap, ay, fill="#1E293B", width=1.8)
            self._draw_node(out_tap, ay)
            self._draw_opamp(opx, ay, inv_top=True)
            self.canvas.create_line(opx - 34, ay + 13, opx - 46, ay + 13, opx - 46, ay + 40, fill="#1E293B", width=2)
            self._draw_gnd(opx - 46, ay + 40)
            self.canvas.create_line(opx + 34, ay, fx_end, ay, fill="#1E293B", width=2)

        elif ftype == "HPF_SK":
            p1 = fx_start + (fx_end - fx_start) * 0.30
            p2 = fx_start + (fx_end - fx_start) * 0.54
            opx = fx_start + (fx_end - fx_start) * 0.81
            out_tap = opx + 42
            self._draw_cap_h(fx_start, ay - 13, p1, cf1_s, "Cf1", Cf1)
            self._draw_node(p1, ay - 13)
            self._draw_cap_h(p1, ay - 13, p2, cf2_s, "Cf2", Cf2)
            self._draw_node(p2, ay - 13)
            self.canvas.create_line(p2, ay - 13, opx - 34, ay - 13, fill="#1E293B", width=2)
            self._draw_resistor_v(p2, ay - 13, ay + 48, rf2_s, "Rf2", Rf2, tag_dx=-46)
            self._draw_gnd(p2, ay + 48)
            self.canvas.create_line(p1, ay - 13, p1, ay - 56, fill="#1E293B", width=2)
            self._draw_resistor_h(p1, ay - 56, out_tap, rf1_s, "Rf1", Rf1)
            self.canvas.create_line(out_tap, ay - 56, out_tap, ay, fill="#1E293B", width=2)
            self._draw_node(out_tap, ay)
            self._draw_opamp(opx, ay, inv_top=False)
            self.canvas.create_line(opx - 34, ay + 13, opx - 44, ay + 13, opx - 44, ay + 38, out_tap, ay + 38, out_tap, ay, fill="#1E293B", width=1.8)
            self.canvas.create_line(opx + 34, ay, fx_end, ay, fill="#1E293B", width=2)

        elif ftype == "HPF_MFB":
            # True MFB HPF: Cf1(Vin->p1), Rf1(p1->GND), C3=Cf1(p1->Vout top), Cf2(p1->p2), Rf2(p2->Vout mid), V+->GND
            p1 = fx_start + (fx_end - fx_start) * 0.28
            p2 = fx_start + (fx_end - fx_start) * 0.56
            opx = fx_start + (fx_end - fx_start) * 0.80
            out_tap = opx + 42
            self._draw_cap_h(fx_start, ay - 13, p1, cf1_s, "Cf1", Cf1)
            self._draw_node(p1, ay - 13)
            # Rf1 shunt to GND at p1
            self._draw_resistor_v(p1, ay - 13, ay + 50, rf1_s, "Rf1", Rf1, tag_dx=-16)
            self._draw_gnd(p1, ay + 50)
            # Cf2 from p1 to inverting input p2
            self._draw_cap_h(p1, ay - 13, p2, cf2_s, "Cf2", Cf2, tag_dy=18)
            self._draw_node(p2, ay - 13)
            self.canvas.create_line(p2, ay - 13, opx - 34, ay - 13, fill="#1E293B", width=2)
            # Inner feedback Rf2 (p2 -> out_tap)
            self.canvas.create_line(p2, ay - 13, p2, ay - 44, fill="#1E293B", width=1.8)
            self._draw_resistor_h(p2, ay - 44, out_tap, rf2_s, "Rf2", Rf2, zig_half=15, tag_dy=-14)
            self._draw_node(out_tap, ay - 44)
            # Outer feedback C3=Cf1 (p1 -> out_tap)
            self.canvas.create_line(p1, ay - 13, p1, ay - 72, fill="#1E293B", width=1.8)
            self._draw_cap_h(p1, ay - 72, out_tap, f"C3={format_eng(Cf1, 'F')}", None, None, tag_dy=-14)
            self.canvas.create_line(out_tap, ay - 72, out_tap, ay, fill="#1E293B", width=1.8)
            self._draw_node(out_tap, ay)
            self._draw_opamp(opx, ay, inv_top=True)
            self.canvas.create_line(opx - 34, ay + 13, opx - 46, ay + 13, opx - 46, ay + 40, fill="#1E293B", width=2)
            self._draw_gnd(opx - 46, ay + 40)
            self.canvas.create_line(opx + 34, ay, fx_end, ay, fill="#1E293B", width=2)

        else:  # BPF_SK / BPF_MFB
            span = fx_end - fx_start
            is_mfb = (ftype == "BPF_MFB")
            hw_f, hh_f = 21, 18
            in_dy = round(hh_f * 0.48)
            y_sig = ay - 10

            p1 = fx_start + span * 0.14
            p2 = fx_start + span * 0.27
            op1x = fx_start + span * 0.37
            tap1 = op1x + hw_f + 7

            self._draw_cap_h(fx_start, y_sig, p1, cf1_s, "Cf1", Cf1, tag_dy=-18)
            self._draw_node(p1, y_sig)
            self._draw_cap_h(p1, y_sig, p2, "", tag_dy=-14)
            self._draw_node(p2, y_sig)
            self.canvas.create_line(p2, y_sig, op1x - hw_f, y_sig, fill="#1E293B", width=1.8)

            self._draw_resistor_v(p2, y_sig, ay + 56, rf1_s, "Rf1", Rf1, tag_dx=-44)
            self._draw_gnd(p2, ay + 56)

            self.canvas.create_line(p1, y_sig, p1, ay - 52, fill="#1E293B", width=1.8)
            self._draw_resistor_h(p1, ay - 52, tap1, f"HPF ({spec['fc1']:.0f}Hz)", zig_half=15, tag_dy=-14)
            self.canvas.create_line(tap1, ay - 52, tap1, ay, fill="#1E293B", width=1.8)
            self._draw_node(tap1, ay)

            self._draw_opamp(op1x, ay, inv_top=is_mfb, hw=hw_f, hh=hh_f)
            if is_mfb:
                self.canvas.create_line(op1x - hw_f, ay + in_dy, op1x - hw_f - 6, ay + in_dy, op1x - hw_f - 6, ay + 30, fill="#1E293B", width=1.6)
                self._draw_gnd(op1x - hw_f - 6, ay + 30)
            else:
                self.canvas.create_line(op1x - hw_f, ay + in_dy, op1x - hw_f - 6, ay + in_dy, op1x - hw_f - 6, ay + 26, tap1, ay + 26, tap1, ay, fill="#1E293B", width=1.6)

            x_mid = fx_start + span * 0.51
            self.canvas.create_line(op1x + hw_f, ay, x_mid - 6, ay, x_mid - 6, y_sig, x_mid, y_sig, fill="#0F4C81", width=2.0)

            q1 = fx_start + span * 0.65
            q2 = fx_start + span * 0.78
            op2x = fx_start + span * 0.88
            tap2 = op2x + hw_f + 7

            self._draw_resistor_h(x_mid, y_sig, q1, rf2_s, "Rf2", Rf2, zig_half=15, tag_dy=-18)
            self._draw_node(q1, y_sig)
            self._draw_resistor_h(q1, y_sig, q2, "", zig_half=14, tag_dy=-14)
            self._draw_node(q2, y_sig)
            self.canvas.create_line(q2, y_sig, op2x - hw_f, y_sig, fill="#1E293B", width=1.8)

            self._draw_cap_v(q2, y_sig, ay + 56, cf2_s, "Cf2", Cf2, tag_dx=-44)
            self._draw_gnd(q2, ay + 56)

            self.canvas.create_line(q1, y_sig, q1, ay - 52, fill="#1E293B", width=1.8)
            self._draw_cap_h(q1, ay - 52, tap2, f"LPF ({spec['fc2']:.0f}Hz)", tag_dy=-14)
            self.canvas.create_line(tap2, ay - 52, tap2, ay, fill="#1E293B", width=1.8)
            self._draw_node(tap2, ay)

            self._draw_opamp(op2x, ay, inv_top=is_mfb, hw=hw_f, hh=hh_f)
            if is_mfb:
                self.canvas.create_line(op2x - hw_f, ay + in_dy, op2x - hw_f - 6, ay + in_dy, op2x - hw_f - 6, ay + 30, fill="#1E293B", width=1.6)
                self._draw_gnd(op2x - hw_f - 6, ay + 30)
            else:
                self.canvas.create_line(op2x - hw_f, ay + in_dy, op2x - hw_f - 6, ay + in_dy, op2x - hw_f - 6, ay + 26, tap2, ay + 26, tap2, ay, fill="#1E293B", width=1.6)

            self.canvas.create_line(op2x + hw_f, ay, fx_end, ay, fill="#1E293B", width=2)

        self.canvas.create_text(fx_end + 22, ay, text="Vout", font=("Malgun Gothic", 9, "bold"), fill="#DC2626")

    # --------------------------------------------------------------------------
    # Digital Schematic Primitives (True IEEE/ANSI Logic Gate Symbols)
    # --------------------------------------------------------------------------
    def _draw_gate_box(self, cx, cy, title, sub="", box_w=88, box_h=48, fill="#EFF6FF", outline="#0F4C81"):
        hw = box_w / 2
        hh = box_h / 2
        self.canvas.create_rectangle(cx - hw, cy - hh, cx + hw, cy + hh, fill=fill, outline=outline, width=2)
        if sub:
            self.canvas.create_text(cx, cy - hh * 0.32, text=title, font=("Malgun Gothic", 8, "bold"), fill=outline)
            self.canvas.create_text(cx, cy + hh * 0.34, text=sub, font=("Consolas", 8, "bold"), fill="#1E293B")
        else:
            self.canvas.create_text(cx, cy, text=title, font=("Malgun Gothic", 9, "bold"), fill=outline)

    def _draw_ff_sym(self, cx, cy, title, sub="", bw=66, bh=58, in_lbl="D", active=False):
        """표준 IEEE 플립플롭 심볼 (CLK 상승 에지 삼각형 + Q/Q' 핀 라벨)"""
        hw, hh = bw / 2.0, bh / 2.0
        fill_c = "#FEF2F2" if active else "#EFF6FF"
        out_c = "#DC2626" if active else "#0F4C81"
        self.canvas.create_rectangle(cx - hw, cy - hh, cx + hw, cy + hh, fill=fill_c, outline=out_c, width=2.0)

        # Clock edge triangle (>) at lower-left
        clk_y = cy + hh * 0.50
        self.canvas.create_polygon(
            cx - hw, clk_y - 4.5,
            cx - hw + 8, clk_y,
            cx - hw, clk_y + 4.5,
            fill="#FFFFFF", outline="#0284C7", width=1.4
        )
        # Pin labels inside FF box
        in_y = cy - hh * 0.42
        self.canvas.create_text(cx - hw + 8, in_y, text=in_lbl, font=("Consolas", 7, "bold"), fill="#334155")
        self.canvas.create_text(cx + hw - 8, in_y, text="Q", font=("Consolas", 7, "bold"), fill="#DC2626")
        self.canvas.create_text(cx + hw - 9, clk_y, text="Q'", font=("Consolas", 7, "bold"), fill="#475569")

        # Title & live state
        self.canvas.create_text(cx, cy - 6, text=title, font=("Malgun Gothic", 8, "bold"), fill=out_c)
        if sub:
            self.canvas.create_text(cx, cy + 11, text=sub, font=("Consolas", 8, "bold"), fill="#0F172A")
        return {
            "xL": cx - hw, "xR": cx + hw,
            "in_y": in_y, "clk_y": clk_y,
            "q_y": in_y, "qn_y": clk_y,
        }

    def _draw_and_gate(self, cx, cy, gw=32, gh=22, inverted=False, label="", fill="#EFF6FF", outline="#0F4C81"):
        """IEEE D-형 AND / NAND 게이트 심볼. (x_in, x_out) 반환"""
        xL = cx - gw / 2.0
        xR = cx + gw / 2.0
        hh = gh / 2.0
        arc_x = xL + gw * 0.48
        rx = xR - arc_x
        pts = [xL, cy - hh, arc_x, cy - hh]
        for k in range(1, 10):
            ang = -math.pi / 2.0 + math.pi * k / 10.0
            pts.extend([arc_x + rx * math.cos(ang), cy + hh * math.sin(ang)])
        pts.extend([arc_x, cy + hh, xL, cy + hh])
        self.canvas.create_polygon(*pts, fill=fill, outline=outline, width=1.8)
        out_x = xR
        if inverted:
            r = 3.2
            self.canvas.create_oval(xR, cy - r, xR + 2 * r, cy + r, fill="#FFFFFF", outline=outline, width=1.6)
            out_x = xR + 2 * r
        if label:
            f_sz = 6 if gw < 28 else 7
            self.canvas.create_text(cx - 2, cy, text=label, font=("Consolas", f_sz, "bold"), fill=outline)
        return xL, out_x

    def _draw_or_gate(self, cx, cy, gw=34, gh=22, xor=False, inverted=False, label="", fill="#EFF6FF", outline="#0F4C81"):
        """IEEE 곡선형 OR / XOR / NOR 게이트 심볼. (x_in, x_out) 반환"""
        xL = cx - gw / 2.0
        xR = cx + gw / 2.0
        hh = gh / 2.0
        curve_d = gw * 0.22

        # Top curve: (xL, cy-hh) -> (xR, cy)
        pts = []
        for k in range(7):
            t = k / 6.0
            # Quadratic Bezier P0=(xL, cy-hh), P1=(xL+gw*0.62, cy-hh), P2=(xR, cy)
            px = (1 - t) ** 2 * xL + 2 * (1 - t) * t * (xL + gw * 0.62) + t ** 2 * xR
            py = (1 - t) ** 2 * (cy - hh) + 2 * (1 - t) * t * (cy - hh) + t ** 2 * cy
            pts.extend([px, py])
        # Bottom curve: (xR, cy) -> (xL, cy+hh)
        for k in range(1, 7):
            t = k / 6.0
            px = (1 - t) ** 2 * xR + 2 * (1 - t) * t * (xL + gw * 0.62) + t ** 2 * xL
            py = (1 - t) ** 2 * cy + 2 * (1 - t) * t * (cy + hh) + t ** 2 * (cy + hh)
            pts.extend([px, py])
        # Left concave arc: (xL, cy+hh) -> (xL, cy-hh)
        for k in range(1, 6):
            t = k / 6.0
            px = (1 - t) ** 2 * xL + 2 * (1 - t) * t * (xL + curve_d * 1.45) + t ** 2 * xL
            py = (1 - t) ** 2 * (cy + hh) + 2 * (1 - t) * t * cy + t ** 2 * (cy - hh)
            pts.extend([px, py])

        self.canvas.create_polygon(*pts, fill=fill, outline=outline, width=1.8)

        in_x = xL + curve_d * 0.45
        if xor:
            # Extra parallel concave arc to the left
            shift = 4.5
            x_arc = []
            for k in range(7):
                t = k / 6.0
                px = (1 - t) ** 2 * (xL - shift) + 2 * (1 - t) * t * (xL - shift + curve_d * 1.45) + t ** 2 * (xL - shift)
                py = (1 - t) ** 2 * (cy - hh) + 2 * (1 - t) * t * cy + t ** 2 * (cy + hh)
                x_arc.extend([px, py])
            self.canvas.create_line(*x_arc, fill=outline, width=1.8)
            in_x = xL - shift + curve_d * 0.45

        out_x = xR
        if inverted:
            r = 3.2
            self.canvas.create_oval(xR, cy - r, xR + 2 * r, cy + r, fill="#FFFFFF", outline=outline, width=1.6)
            out_x = xR + 2 * r

        if label:
            f_sz = 6 if gw < 30 else 7
            self.canvas.create_text(cx + 1, cy, text=label, font=("Consolas", f_sz, "bold"), fill=outline)
        return in_x, out_x

    def _draw_not_gate(self, cx, cy, gw=20, gh=16, fill="#EFF6FF", outline="#0F4C81"):
        """IEEE 삼각형 + 반전 버블 NOT 게이트. (x_in, x_out) 반환"""
        xL = cx - gw / 2.0
        xTip = cx + gw / 2.0 - 4.0
        hh = gh / 2.0
        self.canvas.create_polygon(
            xL, cy - hh,
            xL, cy + hh,
            xTip, cy,
            fill=fill, outline=outline, width=1.8
        )
        r = 3.0
        self.canvas.create_oval(xTip, cy - r, xTip + 2 * r, cy + r, fill="#FFFFFF", outline=outline, width=1.6)
        return xL, xTip + 2 * r

    def _draw_digital(self, w, h, spec):
        ctype = spec.get("circuit_type", "rca4")
        self.canvas.create_rectangle(10, 8, w - 10, h - 8, outline="#CBD5E1", fill="#FAFCFF")
        self.canvas.create_text(22, 21, anchor="w", text=f"DIGITAL LOGIC SCHEMATIC: {spec.get('title', '')}", font=("Malgun Gothic", 9, "bold"), fill="#0F4C81")

        cy = h * 0.55

        # ------------------------------------------------------------------
        # 1. 4-bit Ripple Carry Adder (Gate-Level: 4 x Full Adder = 20 Gates)
        # ------------------------------------------------------------------
        if ctype == "rca4":
            A = int(spec.get("A", 5)) & 0xF
            B = int(spec.get("B", 3)) & 0xF
            Cin = int(spec.get("Cin", 0)) & 1

            c_bits = [Cin]
            s_bits = []
            for i in range(4):
                ai = (A >> i) & 1
                bi = (B >> i) & 1
                ci = c_bits[i]
                pi = ai ^ bi
                s_bits.append(pi ^ ci)
                c_bits.append((ai & bi) | (pi & ci))

            x_left = 72
            x_right = w - 68
            stage_w = (x_right - x_left) / 4.0
            y_top = 48
            y_bot = h - 34

            # Cin entry on left
            cin_y = y_top + 66
            self._place_tag(38, cin_y, f"Cin={Cin}", "Cin", Cin)
            self.canvas.create_text(38, y_top + 14, text=f"A={A:04b}", font=("Consolas", 7, "bold"), fill="#0F4C81")
            self.canvas.create_text(38, y_top + 28, text=f"B={B:04b}", font=("Consolas", 7, "bold"), fill="#0369A1")

            prev_cout_xy = (64, cin_y)

            for i in range(4):
                ai = (A >> i) & 1
                bi = (B >> i) & 1
                ci = c_bits[i]
                si = s_bits[i]
                co = c_bits[i + 1]

                sx0 = x_left + i * stage_w + 6
                sx1 = x_left + (i + 1) * stage_w - 6
                sw = sx1 - sx0

                # Dashed FA[i] sub-module frame
                self.canvas.create_rectangle(
                    sx0, y_top, sx1, y_bot,
                    fill="#FFFFFF", outline="#CBD5E1", width=1.1, dash=(3, 2)
                )
                self.canvas.create_text(
                    sx0 + 6, y_top + 9, anchor="w",
                    text=f"FA[{i}] (A{i}={ai}, B{i}={bi})",
                    font=("Consolas", 7, "bold"), fill="#0F4C81"
                )

                # Compact gate coordinates inside FA[i]
                gw_g = max(20, min(28, sw * 0.16))
                gh_g = 17
                x_g1 = sx0 + sw * 0.25
                x_g2 = sx0 + sw * 0.56
                x_g3 = sx0 + sw * 0.82

                y_xor1 = y_top + 32
                y_xor2 = y_top + 46
                y_and1 = y_top + 84
                y_and2 = y_top + 112
                y_or1  = y_top + 98

                # Draw actual IEEE gates: 2 XOR + 2 AND + 1 OR
                x1_in, x1_out = self._draw_or_gate(x_g1, y_xor1, gw=gw_g, gh=gh_g, xor=True)
                x2_in, x2_out = self._draw_or_gate(x_g2, y_xor2, gw=gw_g, gh=gh_g, xor=True)
                a1_in, a1_out = self._draw_and_gate(x_g1, y_and1, gw=gw_g - 2, gh=gh_g - 2)
                a2_in, a2_out = self._draw_and_gate(x_g2, y_and2, gw=gw_g - 2, gh=gh_g - 2)
                o1_in, o1_out = self._draw_or_gate(x_g3, y_or1, gw=gw_g, gh=gh_g, xor=False)

                # Ai, Bi vertical drops into XOR1 & AND1
                xa = sx0 + sw * 0.08
                xb = sx0 + sw * 0.14
                self.canvas.create_line(xa, y_top + 16, xa, y_and1 - 4, fill="#1E293B", width=1.1)
                self.canvas.create_line(xa, y_xor1 - 4, x1_in, y_xor1 - 4, fill="#1E293B", width=1.1)
                self.canvas.create_line(xa, y_and1 - 4, a1_in, y_and1 - 4, fill="#1E293B", width=1.1)

                self.canvas.create_line(xb, y_top + 16, xb, y_and1 + 4, fill="#0369A1", width=1.1)
                self.canvas.create_line(xb, y_xor1 + 4, x1_in, y_xor1 + 4, fill="#0369A1", width=1.1)
                self.canvas.create_line(xb, y_and1 + 4, a1_in, y_and1 + 4, fill="#0369A1", width=1.1)

                # Pi = XOR1 output -> XOR2 top input & AND2 top input
                xp_tap = x1_out + (x2_in - x1_out) * 0.45
                self.canvas.create_line(x1_out, y_xor1, xp_tap, y_xor1, xp_tap, y_xor2 - 4, x2_in, y_xor2 - 4, fill="#475569", width=1.2)
                self.canvas.create_line(xp_tap, y_xor2 - 4, xp_tap, y_and2 - 4, a2_in, y_and2 - 4, fill="#475569", width=1.1)
                self._draw_node(xp_tap, y_xor2 - 4, color="#475569")

                # Carry-In wire from previous stage (or Cin) into XOR2 bottom & AND2 bottom
                xc_tap = sx0 + sw * 0.39
                c_col = "#DC2626" if ci == 1 else "#0284C7"
                px_c, py_c = prev_cout_xy
                self.canvas.create_line(px_c, py_c, sx0 - 4, py_c, sx0 - 4, y_and2 + 4, xc_tap, y_and2 + 4, a2_in, y_and2 + 4, fill=c_col, width=1.5)
                self.canvas.create_line(xc_tap, y_and2 + 4, xc_tap, y_xor2 + 4, x2_in, y_xor2 + 4, fill=c_col, width=1.4)
                self._draw_node(xc_tap, y_and2 + 4, color=c_col)

                # AND1 & AND2 -> OR1
                self.canvas.create_line(a1_out, y_and1, o1_in - 6, y_and1, o1_in - 6, y_or1 - 4, o1_in, y_or1 - 4, fill="#475569", width=1.1)
                self.canvas.create_line(a2_out, y_and2, o1_in - 6, y_and2, o1_in - 6, y_or1 + 4, o1_in, y_or1 + 4, fill="#475569", width=1.1)

                # Sum output Si -> down to bottom label
                s_col = "#059669" if si == 1 else "#475569"
                xs_out = sx1 - 12
                self.canvas.create_line(x2_out, y_xor2, xs_out, y_xor2, xs_out, y_bot + 10, fill=s_col, width=1.6, arrow=tk.LAST)
                self.canvas.create_text(xs_out, y_bot + 19, text=f"S{i}={si}", font=("Consolas", 8, "bold"), fill=s_col)

                # Carry ripple out to next stage
                prev_cout_xy = (o1_out, y_or1)
                if i < 3:
                    self.canvas.create_text(
                        sx1 + 6, y_or1 - 10, text=f"C{i+1}={co}",
                        font=("Consolas", 7, "bold"), fill="#DC2626" if co else "#0284C7"
                    )

            # Final Cout
            co_final = c_bits[4]
            self.canvas.create_line(prev_cout_xy[0], prev_cout_xy[1], w - 62, prev_cout_xy[1], fill="#DC2626", width=2.0, arrow=tk.LAST)
            self.canvas.create_text(w - 36, prev_cout_xy[1], text=f"Cout={co_final}", font=("Malgun Gothic", 8, "bold"), fill="#DC2626")

            self._place_tag(w * 0.54, 21, f"tpd_XOR={spec['tpd_xor']}ns", "tpd_xor", spec["tpd_xor"])
            self._place_tag(w * 0.72, 21, f"tpd_AND={spec['tpd_and']}ns", "tpd_and", spec["tpd_and"])
            self._place_tag(w * 0.89, 21, f"tpd_OR={spec['tpd_or']}ns", "tpd_or", spec["tpd_or"])

        # ------------------------------------------------------------------
        # 2. 2-bit Binary Multiplier (Full Gate-Level: 4 AND + 2 Half Adders)
        # ------------------------------------------------------------------
        elif ctype == "mul2":
            A = int(spec.get("A", 2)) & 0x3
            B = int(spec.get("B", 3)) & 0x3
            a0, a1 = A & 1, (A >> 1) & 1
            b0, b1 = B & 1, (B >> 1) & 1
            pp00 = a0 & b0
            pp10 = a1 & b0
            pp01 = a0 & b1
            pp11 = a1 & b1
            p0 = pp00
            p1 = pp10 ^ pp01
            c1 = pp10 & pp01
            p2 = pp11 ^ c1
            p3 = pp11 & c1
            prod = A * B

            # Input bus lines on left
            in_x = 76
            ys_in = [56, 98, 140, 182]
            in_lbls = [f"A0={a0}", f"A1={a1}", f"B0={b0}", f"B1={b1}"]
            for yy, lbl in zip(ys_in, in_lbls):
                self.canvas.create_text(in_x - 16, yy, anchor="e", text=lbl, font=("Consolas", 8, "bold"), fill="#0F4C81")
                self.canvas.create_line(in_x - 10, yy, in_x + 28, yy, fill="#1E293B", width=1.4)

            # Column 1: 4 Partial-Product AND gates
            x_pp = w * 0.27
            y_pp = [54, 96, 138, 180]
            pp_lbls = [f"A0·B0={pp00}", f"A1·B0={pp10}", f"A0·B1={pp01}", f"A1·B1={pp11}"]
            pp_outs = []
            for idx_p, (yy, plbl) in enumerate(zip(y_pp, pp_lbls)):
                xL, xR = self._draw_and_gate(x_pp, yy, gw=34, gh=22, label="AND")
                self.canvas.create_line(in_x + 28, yy - 5, xL, yy - 5, fill="#475569", width=1.2)
                self.canvas.create_line(in_x + 28, yy + 5, xL, yy + 5, fill="#0369A1", width=1.2)
                self.canvas.create_text(x_pp - 24, yy - 15, anchor="e", text=plbl, font=("Consolas", 7, "bold"), fill="#334155")
                pp_outs.append((xR, yy))

            # Connect vertical input bus cleanly
            self.canvas.create_line(in_x + 28, ys_in[0] - 5, in_x + 28, ys_in[3] + 5, fill="#94A3B8", width=1.3, dash=(2, 2))

            # Column 2: Half Adder 1 (XOR1 -> P1, AND4 -> C1)
            x_ha1 = w * 0.52
            self.canvas.create_rectangle(x_ha1 - 38, 78, x_ha1 + 40, 158, fill="#F8FAFC", outline="#93C5FD", width=1.2, dash=(3, 2))
            self.canvas.create_text(x_ha1, 86, text="Half Adder 1", font=("Malgun Gothic", 7, "bold"), fill="#0284C7")
            x1_in, x1_out = self._draw_or_gate(x_ha1, 106, gw=34, gh=20, xor=True, label="XOR")
            a4_in, a4_out = self._draw_and_gate(x_ha1, 140, gw=32, gh=20, label="AND")

            # Wire PP10 & PP01 to HA1 (XOR1 & AND4)
            m1_x = (pp_outs[1][0] + x1_in) * 0.45
            m2_x = (pp_outs[1][0] + x1_in) * 0.65
            self.canvas.create_line(pp_outs[1][0], pp_outs[1][1], m1_x, pp_outs[1][1], m1_x, 101, x1_in, 101, fill="#1E293B", width=1.4)
            self.canvas.create_line(m1_x, 101, m1_x, 135, a4_in, 135, fill="#1E293B", width=1.3)
            self._draw_node(m1_x, 101)

            self.canvas.create_line(pp_outs[2][0], pp_outs[2][1], m2_x, pp_outs[2][1], m2_x, 111, x1_in, 111, fill="#0369A1", width=1.4)
            self.canvas.create_line(m2_x, 138, m2_x, 145, a4_in, 145, fill="#0369A1", width=1.3)
            self._draw_node(m2_x, 138, color="#0369A1")

            # Column 3: Half Adder 2 (XOR2 -> P2, AND5 -> P3)
            x_ha2 = w * 0.74
            self.canvas.create_rectangle(x_ha2 - 38, 120, x_ha2 + 40, 202, fill="#F8FAFC", outline="#93C5FD", width=1.2, dash=(3, 2))
            self.canvas.create_text(x_ha2, 128, text="Half Adder 2", font=("Malgun Gothic", 7, "bold"), fill="#0284C7")
            x2_in, x2_out = self._draw_or_gate(x_ha2, 148, gw=34, gh=20, xor=True, label="XOR")
            a5_in, a5_out = self._draw_and_gate(x_ha2, 184, gw=32, gh=20, label="AND")

            # Wire C1 (from AND4) & PP11 (from AND3) to HA2
            mc_x = (a4_out + x2_in) * 0.45
            self.canvas.create_line(a4_out, 140, mc_x, 140, mc_x, 143, x2_in, 143, fill="#0284C7", width=1.5)
            self.canvas.create_line(mc_x, 143, mc_x, 179, a5_in, 179, fill="#0284C7", width=1.4)
            self._draw_node(mc_x, 143, color="#0284C7")
            self.canvas.create_text((a4_out + mc_x) / 2, 131, text=f"C1={c1}", font=("Consolas", 7, "bold"), fill="#0284C7")

            mp_x = x_ha2 - 46
            self.canvas.create_line(pp_outs[3][0], pp_outs[3][1], mp_x, pp_outs[3][1], mp_x, 153, x2_in, 153, fill="#1E293B", width=1.4)
            self.canvas.create_line(mp_x, 180, mp_x, 189, a5_in, 189, fill="#1E293B", width=1.4)
            self._draw_node(mp_x, 180)

            # Outputs P0, P1, P2, P3
            out_end = w - 104
            for (sx, sy), p_txt, p_v in (
                (pp_outs[0], f"P0 = {p0}", p0),
                ((x1_out, 106), f"P1 = {p1}", p1),
                ((x2_out, 148), f"P2 = {p2}", p2),
                ((a5_out, 184), f"P3 = {p3}", p3),
            ):
                col_p = "#DC2626" if p_v == 1 else "#475569"
                self.canvas.create_line(sx, sy, out_end, sy, fill=col_p, width=1.8, arrow=tk.LAST)
                self.canvas.create_text(out_end + 8, sy, anchor="w", text=p_txt, font=("Consolas", 8, "bold"), fill=col_p)

            self.canvas.create_text(
                w - 54, h - 18,
                text=f"P = {prod:04b} ({prod})",
                font=("Malgun Gothic", 8, "bold"), fill="#DC2626"
            )
            self._place_tag(w * 0.66, 21, f"tpd_AND={spec['tpd_and']}ns", "tpd_and", spec["tpd_and"])
            self._place_tag(w * 0.85, 21, f"tpd_XOR={spec['tpd_xor']}ns", "tpd_xor", spec["tpd_xor"])

        elif ctype in ("mux4", "mux_tree"):
            mux_n = int(spec.get("mux_n", 4))
            if mux_n not in (2, 4, 8, 16):
                mux_n = 4
            depth = 0
            t_n = mux_n
            while t_n > 1:
                depth += 1
                t_n >>= 1
            mux2_count = mux_n - 1
            d_bits = list(spec.get("d_bits", [spec.get(f"D{i}", 0) for i in range(4)]))
            while len(d_bits) < mux_n:
                d_bits.append(0)
            sel = int(spec.get("sel", ((spec.get("S1", 0) << 1) | spec.get("S0", 0)))) & (mux_n - 1)

            # Tree layout coordinates across depth columns
            y_top = 44
            y_bot = h - 38
            x_left = 96 if mux_n <= 8 else 82
            x_right = w - 92
            col_span = max(80, (x_right - x_left) / max(1, depth))

            box_w = 56 if depth <= 2 else (48 if depth == 3 else 40)
            box_h = 34 if mux_n == 2 else (28 if mux_n == 4 else (20 if mux_n == 8 else 14))
            f_box = 8 if mux_n <= 4 else (7 if mux_n == 8 else 6)

            # Determine which node index at each level lies on the active selected path
            active_nodes = {}
            cur_idx = sel
            for lvl in range(depth):
                active_nodes[lvl] = cur_idx >> 1
                cur_idx >>= 1

            # Store output positions of each level: pos[lvl][idx] = (x_out, y_center)
            level_pos = []
            for lvl in range(depth):
                cnt = mux_n >> (lvl + 1)
                cx = x_left + (lvl + 0.5) * col_span
                lvl_coords = []
                step_y = (y_bot - y_top) / max(1, cnt)
                sel_bit = (sel >> lvl) & 1

                # Select line indicator at bottom of each stage column
                self.canvas.create_text(
                    cx, h - 18,
                    text=f"S{lvl}={sel_bit}",
                    font=("Consolas", 8, "bold"),
                    fill="#0284C7",
                )

                for idx in range(cnt):
                    cy_b = y_top + (idx + 0.5) * step_y
                    is_act_box = (active_nodes.get(lvl) == idx)
                    outline_c = "#DC2626" if is_act_box else "#0F4C81"
                    fill_c = "#FEF2F2" if is_act_box else "#EFF6FF"
                    bw_h = box_w / 2.0
                    bh_h = box_h / 2.0

                    # Draw inputs into this 2:1 MUX
                    in_y0 = cy_b - bh_h * 0.45
                    in_y1 = cy_b + bh_h * 0.45

                    if lvl == 0:
                        d0_idx = idx * 2
                        d1_idx = idx * 2 + 1
                        act0 = (sel == d0_idx)
                        act1 = (sel == d1_idx)
                        self.canvas.create_line(
                            x_left - 24, in_y0, cx - bw_h, in_y0,
                            fill="#DC2626" if act0 else "#475569",
                            width=2.0 if act0 else 1.2,
                        )
                        self.canvas.create_line(
                            x_left - 24, in_y1, cx - bw_h, in_y1,
                            fill="#DC2626" if act1 else "#475569",
                            width=2.0 if act1 else 1.2,
                        )
                        if mux_n <= 8:
                            self.canvas.create_text(
                                x_left - 28, in_y0, anchor="e",
                                text=f"D{d0_idx}={d_bits[d0_idx]}",
                                font=("Consolas", 7 if mux_n == 8 else 8, "bold"),
                                fill="#DC2626" if act0 else "#1E293B",
                            )
                            self.canvas.create_text(
                                x_left - 28, in_y1, anchor="e",
                                text=f"D{d1_idx}={d_bits[d1_idx]}",
                                font=("Consolas", 7 if mux_n == 8 else 8, "bold"),
                                fill="#DC2626" if act1 else "#1E293B",
                            )
                        else:
                            # Compact 16-input labels
                            self.canvas.create_text(
                                x_left - 26, cy_b, anchor="e",
                                text=f"D{d0_idx},{d1_idx}:{d_bits[d0_idx]}{d_bits[d1_idx]}",
                                font=("Consolas", 6, "bold"),
                                fill="#DC2626" if (act0 or act1) else "#334155",
                            )
                    else:
                        prev_p0 = level_pos[lvl - 1][idx * 2]
                        prev_p1 = level_pos[lvl - 1][idx * 2 + 1]
                        act_in0 = is_act_box and (sel_bit == 0)
                        act_in1 = is_act_box and (sel_bit == 1)
                        mid_wx = (prev_p0[0] + (cx - bw_h)) * 0.5
                        self.canvas.create_line(
                            prev_p0[0], prev_p0[1], mid_wx, prev_p0[1], mid_wx, in_y0, cx - bw_h, in_y0,
                            fill="#DC2626" if act_in0 else "#64748B",
                            width=2.0 if act_in0 else 1.2,
                        )
                        self.canvas.create_line(
                            prev_p1[0], prev_p1[1], mid_wx, prev_p1[1], mid_wx, in_y1, cx - bw_h, in_y1,
                            fill="#DC2626" if act_in1 else "#64748B",
                            width=2.0 if act_in1 else 1.2,
                        )

                    # Draw 2:1 MUX box
                    self.canvas.create_rectangle(
                        cx - bw_h, cy_b - bh_h, cx + bw_h, cy_b + bh_h,
                        fill=fill_c, outline=outline_c, width=2.0 if is_act_box else 1.4,
                    )
                    lbl_txt = "2:1" if mux_n >= 8 else "2:1 MUX"
                    self.canvas.create_text(
                        cx, cy_b, text=lbl_txt,
                        font=("Consolas", f_box, "bold"), fill=outline_c,
                    )

                    # Vertical select bus tap to bottom of box
                    self.canvas.create_line(
                        cx, cy_b + bh_h, cx, min(h - 26, cy_b + bh_h + 7),
                        fill="#0284C7", width=1.1,
                    )
                    lvl_coords.append((cx + bw_h, cy_b))
                level_pos.append(lvl_coords)

            # Final Output Wire from root MUX
            root_x, root_y = level_pos[-1][0]
            self.canvas.create_line(root_x, root_y, w - 78, root_y, fill="#DC2626", width=2.4, arrow=tk.LAST)
            self.canvas.create_text(
                w - 44, root_y,
                text=f"Y={spec.get('y_val', 0)}",
                font=("Malgun Gothic", 9, "bold"), fill="#DC2626",
            )
            self.canvas.create_text(
                w * 0.48, 21,
                text=f"[{mux_n}:1 Tree = 2:1 MUX x{mux2_count}, Depth={depth}]",
                font=("Malgun Gothic", 8, "bold"), fill="#0284C7",
            )
            self._place_tag(w * 0.72, 21, f"tpd_AND={spec['tpd_and']}ns", "tpd_and", spec["tpd_and"])
            self._place_tag(w * 0.88, 21, f"tpd_OR={spec['tpd_or']}ns", "tpd_or", spec["tpd_or"])

        # ------------------------------------------------------------------
        # 4. K-Map SOP Gate-Level Logic (True Shaped AND / OR Gate Network)
        # ------------------------------------------------------------------
        elif ctype == "kmap":
            nvars = min(5, max(2, int(spec.get("num_vars", 3))))
            var_names = ["A", "B", "C", "D", "E"][:nvars]
            bus_x = w * 0.25
            in_ys = []
            v_step = 24 if nvars >= 5 else 30
            for idx, vn in enumerate(var_names):
                yy = cy - (nvars - 1) * (v_step / 2.0) + idx * v_step
                in_ys.append(yy)
                val_v = spec.get(vn, 0)
                self._place_tag(68, yy, f"{vn}={val_v}", vn, val_v)
                self.canvas.create_line(104, yy, bus_x, yy, fill="#1E293B", width=1.7)
                self._draw_node(bus_x, yy, color="#0F4C81")

            if len(in_ys) >= 2:
                self.canvas.create_line(bus_x, min(in_ys), bus_x, max(in_ys), fill="#0F4C81", width=2.2)

            terms = spec.get("sop_terms", [])
            if not terms:
                self.canvas.create_line(bus_x, cy, w * 0.52 - 42, cy, fill="#1E293B", width=1.8)
                self._draw_gate_box(w * 0.52, cy, "CONST 0", "GND", box_w=84, box_h=44)
                self.canvas.create_line(w * 0.52 + 42, cy, w - 85, cy, fill="#DC2626", width=2, arrow=tk.LAST)
            else:
                show_terms = terms[:4]
                n_t = len(show_terms)
                step_y = 0 if n_t == 1 else (58 if n_t == 2 else (46 if n_t == 3 else 38))
                gh_and = 28 if n_t <= 2 else (24 if n_t == 3 else 20)

                gate_x = w * 0.48
                or_x = w * 0.72
                or_in, or_out = self._draw_or_gate(or_x, cy, gw=54, gh=44, xor=False, label="OR")

                for idx, term in enumerate(show_terms):
                    ty = cy - (n_t - 1) * (step_y / 2.0) + idx * step_y
                    a_in, a_out = self._draw_and_gate(gate_x, ty, gw=52, gh=gh_and, label="AND")
                    # Draw literal leads into AND gate (with small bubble if complemented)
                    self.canvas.create_line(bus_x, ty - 4, a_in, ty - 4, fill="#334155", width=1.4)
                    self.canvas.create_line(bus_x, ty + 4, a_in, ty + 4, fill="#334155", width=1.4)
                    self._draw_node(bus_x, ty, color="#334155")
                    self.canvas.create_text(
                        (bus_x + a_in) / 2, ty - 11, text=term,
                        font=("Consolas", 8, "bold"), fill="#0F4C81"
                    )
                    # Connect AND output into OR gate cleanly
                    or_y_pin = cy - 12 + (24 * idx / max(1, n_t - 1)) if n_t > 1 else cy
                    mid_x = (a_out + or_in) * 0.55
                    self.canvas.create_line(a_out, ty, mid_x, ty, mid_x, or_y_pin, or_in, or_y_pin, fill="#1E293B", width=1.5)

                if len(terms) > 4:
                    self.canvas.create_text(gate_x, h - 18, text=f"+ {len(terms) - 4}개 추가 항", font=("Malgun Gothic", 7, "bold"), fill="#64748B")

                self.canvas.create_line(or_out, cy, w - 82, cy, fill="#DC2626", width=2.2, arrow=tk.LAST)

            self.canvas.create_text(w - 48, cy, text=f"F={spec.get('f_val', 0)}", font=("Malgun Gothic", 9, "bold"), fill="#DC2626")
            self._place_tag(w * 0.68, 21, f"tpd_AND={spec['tpd_and']}ns", "tpd_and", spec["tpd_and"])
            self._place_tag(w * 0.86, 21, f"tpd_OR={spec['tpd_or']}ns", "tpd_or", spec["tpd_or"])

        # ------------------------------------------------------------------
        # 5. Flip-Flop (D / JK / T — Gate-Level 4-NAND Cross-Coupled Latch!)
        # ------------------------------------------------------------------
        elif ctype == "ff":
            ff_type = spec.get("ff_type", "D")
            in1 = int(spec.get("in1", 1)) & 1
            in2 = int(spec.get("in2", 0)) & 1
            q0 = int(spec.get("q_init", 0)) & 1
            f_clk = spec.get("f_clk_mhz", 50.0)

            if ff_type == "D":
                q_next = in1
            elif ff_type == "T":
                q_next = q0 ^ in1
            else:  # JK
                if in1 == 0 and in2 == 0:
                    q_next = q0
                elif in1 == 1 and in2 == 0:
                    q_next = 1
                elif in1 == 0 and in2 == 1:
                    q_next = 0
                else:
                    q_next = 1 - q0

            y_top = cy - 36
            y_bot = cy + 36
            y_clk = cy

            if ff_type == "D":
                # D -> NOT -> NAND1/NAND2 (Clock Gated) -> NAND3/NAND4 (Cross-Coupled SR Latch)
                x_not = w * 0.25
                x_s1 = w * 0.43
                x_s2 = w * 0.67

                self._place_tag(68, y_top - 5, f"D={in1}", "in1", in1)
                self._place_tag(68, y_clk, f"CLK={f_clk}MHz", "f_clk_mhz", f_clk)

                # Gates
                n_in, n_out = self._draw_not_gate(x_not, y_bot + 5, gw=22, gh=18)
                g1_in, g1_out = self._draw_and_gate(x_s1, y_top, gw=38, gh=24, inverted=True, label="NAND")
                g2_in, g2_out = self._draw_and_gate(x_s1, y_bot, gw=38, gh=24, inverted=True, label="NAND")
                g3_in, g3_out = self._draw_and_gate(x_s2, y_top, gw=38, gh=24, inverted=True, label="NAND")
                g4_in, g4_out = self._draw_and_gate(x_s2, y_bot, gw=38, gh=24, inverted=True, label="NAND")

                # D line -> NAND1 top & drop into NOT -> NAND2 bottom
                xd_tap = x_not - 34
                self.canvas.create_line(98, y_top - 5, g1_in, y_top - 5, fill="#1E293B", width=1.8)
                self.canvas.create_line(xd_tap, y_top - 5, xd_tap, y_bot + 5, n_in, y_bot + 5, fill="#1E293B", width=1.6)
                self._draw_node(xd_tap, y_top - 5)
                self.canvas.create_line(n_out, y_bot + 5, g2_in, y_bot + 5, fill="#475569", width=1.6)
                self.canvas.create_text((n_out + g2_in) / 2, y_bot + 16, text=f"D'={1 - in1}", font=("Consolas", 7, "bold"), fill="#475569")

                # CLK edge bus -> NAND1 bottom & NAND2 top
                xclk = x_s1 - 44
                self.canvas.create_line(124, y_clk, xclk, y_clk, fill="#0284C7", width=1.8)
                self.canvas.create_line(xclk, y_top + 5, xclk, y_bot - 5, fill="#0284C7", width=1.8)
                self._draw_node(xclk, y_clk, color="#0284C7")
                self.canvas.create_line(xclk, y_top + 5, g1_in, y_top + 5, fill="#0284C7", width=1.6)
                self.canvas.create_line(xclk, y_bot - 5, g2_in, y_bot - 5, fill="#0284C7", width=1.6)
                self.canvas.create_text(xclk - 22, y_clk - 10, text="↑Edge", font=("Consolas", 7, "bold"), fill="#0284C7")

                # Stage 1 -> Stage 2 (S', R')
                self.canvas.create_line(g1_out, y_top, g3_in, y_top - 5, fill="#1E293B", width=1.7)
                self.canvas.create_line(g2_out, y_bot, g4_in, y_bot + 5, fill="#1E293B", width=1.7)
                self.canvas.create_text((g1_out + g3_in) / 2, y_top - 12, text="S'", font=("Consolas", 7, "bold"), fill="#64748B")
                self.canvas.create_text((g2_out + g4_in) / 2, y_bot + 13, text="R'", font=("Consolas", 7, "bold"), fill="#64748B")

                # Cross-coupled SR-NAND feedback
                qx_tap = g3_out + 24
                qnx_tap = g4_out + 38
                fb_x1 = g3_in - 26
                fb_x2 = g3_in - 16
                self.canvas.create_line(g3_out, y_top, w - 82, y_top, fill="#DC2626", width=2.0, arrow=tk.LAST)
                self.canvas.create_line(g4_out, y_bot, w - 82, y_bot, fill="#475569", width=2.0, arrow=tk.LAST)
                self._draw_node(qx_tap, y_top, color="#DC2626")
                self._draw_node(qnx_tap, y_bot, color="#475569")

                # Q -> NAND4 top input
                self.canvas.create_line(qx_tap, y_top, qx_tap, cy - 8, fb_x1, cy + 8, fb_x1, y_bot - 5, g4_in, y_bot - 5, fill="#DC2626", width=1.4)
                # Q' -> NAND3 bottom input
                self.canvas.create_line(qnx_tap, y_bot, qnx_tap, cy + 8, fb_x2, cy - 8, fb_x2, y_top + 5, g3_in, y_top + 5, fill="#475569", width=1.4)

                self.canvas.create_text(w - 48, y_top, text=f"Q={q_next}", font=("Malgun Gothic", 9, "bold"), fill="#DC2626")
                self.canvas.create_text(w - 48, y_bot, text=f"Q'={1 - q_next}", font=("Malgun Gothic", 9, "bold"), fill="#475569")
                self.canvas.create_text(
                    w * 0.50, h - 18,
                    text=f"[Gate-Level D Flip-Flop: NOT + 4-NAND Cross-Coupled Latch]   Q0={q0} → Q(t+1)={q_next}",
                    font=("Malgun Gothic", 8, "bold"), fill="#0F4C81"
                )

            elif ff_type == "JK":
                # 4-NAND JK Flip-Flop with outer Q/Q' feedback loops
                x_s1 = w * 0.37
                x_s2 = w * 0.66

                self._place_tag(68, y_top, f"J={in1}", "in1", in1)
                self._place_tag(68, y_clk, f"CLK={f_clk}MHz", "f_clk_mhz", f_clk)
                self._place_tag(68, y_bot, f"K={in2}", "in2", in2)

                g1_in, g1_out = self._draw_and_gate(x_s1, y_top, gw=40, gh=26, inverted=True, label="NAND")
                g2_in, g2_out = self._draw_and_gate(x_s1, y_bot, gw=40, gh=26, inverted=True, label="NAND")
                g3_in, g3_out = self._draw_and_gate(x_s2, y_top, gw=40, gh=24, inverted=True, label="NAND")
                g4_in, g4_out = self._draw_and_gate(x_s2, y_bot, gw=40, gh=24, inverted=True, label="NAND")

                # J -> NAND1 mid, K -> NAND2 mid
                self.canvas.create_line(98, y_top, g1_in, y_top, fill="#1E293B", width=1.8)
                self.canvas.create_line(98, y_bot, g2_in, y_bot, fill="#1E293B", width=1.8)

                # CLK -> NAND1 bottom & NAND2 top
                xclk = x_s1 - 44
                self.canvas.create_line(124, y_clk, xclk, y_clk, fill="#0284C7", width=1.8)
                self.canvas.create_line(xclk, y_top + 7, xclk, y_bot - 7, fill="#0284C7", width=1.8)
                self._draw_node(xclk, y_clk, color="#0284C7")
                self.canvas.create_line(xclk, y_top + 7, g1_in, y_top + 7, fill="#0284C7", width=1.6)
                self.canvas.create_line(xclk, y_bot - 7, g2_in, y_bot - 7, fill="#0284C7", width=1.6)

                # Stage 1 -> Stage 2
                self.canvas.create_line(g1_out, y_top, g3_in, y_top - 5, fill="#1E293B", width=1.7)
                self.canvas.create_line(g2_out, y_bot, g4_in, y_bot + 5, fill="#1E293B", width=1.7)

                # Outputs + Cross-Coupled Latch Feedback
                qx_tap = g3_out + 24
                qnx_tap = g4_out + 38
                fb_x1 = g3_in - 26
                fb_x2 = g3_in - 16
                self.canvas.create_line(g3_out, y_top, w - 82, y_top, fill="#DC2626", width=2.0, arrow=tk.LAST)
                self.canvas.create_line(g4_out, y_bot, w - 82, y_bot, fill="#475569", width=2.0, arrow=tk.LAST)
                self._draw_node(qx_tap, y_top, color="#DC2626")
                self._draw_node(qnx_tap, y_bot, color="#475569")

                self.canvas.create_line(qx_tap, y_top, qx_tap, cy - 8, fb_x1, cy + 8, fb_x1, y_bot - 5, g4_in, y_bot - 5, fill="#DC2626", width=1.4)
                self.canvas.create_line(qnx_tap, y_bot, qnx_tap, cy + 8, fb_x2, cy - 8, fb_x2, y_top + 5, g3_in, y_top + 5, fill="#475569", width=1.4)

                # Outer JK Feedback Loops: Q' -> NAND1 top (via top rail), Q -> NAND2 bottom (via bottom rail)
                x_fb_L = x_s1 - 62
                self.canvas.create_line(qnx_tap + 18, y_bot, qnx_tap + 18, 44, x_fb_L, 44, x_fb_L, y_top - 7, g1_in, y_top - 7, fill="#059669", width=1.3, dash=(3, 2))
                self._draw_node(qnx_tap + 18, y_bot, color="#059669")
                self.canvas.create_line(qx_tap + 32, y_top, qx_tap + 32, h - 34, x_fb_L, h - 34, x_fb_L, y_bot + 7, g2_in, y_bot + 7, fill="#DC2626", width=1.3, dash=(3, 2))
                self._draw_node(qx_tap + 32, y_top, color="#DC2626")

                self.canvas.create_text(w - 48, y_top, text=f"Q={q_next}", font=("Malgun Gothic", 9, "bold"), fill="#DC2626")
                self.canvas.create_text(w - 48, y_bot, text=f"Q'={1 - q_next}", font=("Malgun Gothic", 9, "bold"), fill="#475569")
                self.canvas.create_text(
                    w * 0.50, h - 18,
                    text=f"[Gate-Level JK Flip-Flop: 4-NAND + Q/Q' Feedback]   J={in1}, K={in2} | Q0={q0} → Q(t+1)={q_next}",
                    font=("Malgun Gothic", 8, "bold"), fill="#0F4C81"
                )

            else:  # T Flip-Flop: XOR (D = T ⊕ Q) + 4-NAND Gated D-Latch
                x_xor = w * 0.23
                x_not = w * 0.36
                x_s1 = w * 0.51
                x_s2 = w * 0.72

                self._place_tag(64, y_top - 2, f"T={in1}", "in1", in1)
                self._place_tag(64, y_clk + 18, f"CLK={f_clk}MHz", "f_clk_mhz", f_clk)

                xo_in, xo_out = self._draw_or_gate(x_xor, y_top - 5, gw=34, gh=22, xor=True, label="XOR")
                n_in, n_out = self._draw_not_gate(x_not, y_bot + 5, gw=20, gh=16)
                g1_in, g1_out = self._draw_and_gate(x_s1, y_top, gw=36, gh=24, inverted=True, label="NAND")
                g2_in, g2_out = self._draw_and_gate(x_s1, y_bot, gw=36, gh=24, inverted=True, label="NAND")
                g3_in, g3_out = self._draw_and_gate(x_s2, y_top, gw=36, gh=24, inverted=True, label="NAND")
                g4_in, g4_out = self._draw_and_gate(x_s2, y_bot, gw=36, gh=24, inverted=True, label="NAND")

                # T -> XOR bottom input
                self.canvas.create_line(92, y_top, xo_in, y_top, fill="#1E293B", width=1.8)
                # XOR output (D = T⊕Q) -> NAND1 top & NOT -> NAND2 bottom
                xd_tap = x_not - 26
                self.canvas.create_line(xo_out, y_top - 5, g1_in, y_top - 5, fill="#1E293B", width=1.7)
                self.canvas.create_line(xd_tap, y_top - 5, xd_tap, y_bot + 5, n_in, y_bot + 5, fill="#1E293B", width=1.5)
                self._draw_node(xd_tap, y_top - 5)
                self.canvas.create_line(n_out, y_bot + 5, g2_in, y_bot + 5, fill="#475569", width=1.5)
                self.canvas.create_text((xo_out + xd_tap) / 2, y_top - 16, text=f"D={in1 ^ q0}", font=("Consolas", 7, "bold"), fill="#0F4C81")

                # CLK -> NAND1 bottom & NAND2 top
                xclk = x_s1 - 36
                self.canvas.create_line(118, y_clk + 18, xclk, y_clk + 18, fill="#0284C7", width=1.7)
                self.canvas.create_line(xclk, y_top + 5, xclk, y_bot - 5, fill="#0284C7", width=1.7)
                self._draw_node(xclk, y_clk + 18, color="#0284C7")
                self.canvas.create_line(xclk, y_top + 5, g1_in, y_top + 5, fill="#0284C7", width=1.5)
                self.canvas.create_line(xclk, y_bot - 5, g2_in, y_bot - 5, fill="#0284C7", width=1.5)

                # Stage 1 -> Stage 2 + Cross-coupled latch
                self.canvas.create_line(g1_out, y_top, g3_in, y_top - 5, fill="#1E293B", width=1.6)
                self.canvas.create_line(g2_out, y_bot, g4_in, y_bot + 5, fill="#1E293B", width=1.6)
                qx_tap = g3_out + 22
                qnx_tap = g4_out + 34
                fb_x1 = g3_in - 24
                fb_x2 = g3_in - 14
                self.canvas.create_line(g3_out, y_top, w - 80, y_top, fill="#DC2626", width=2.0, arrow=tk.LAST)
                self.canvas.create_line(g4_out, y_bot, w - 80, y_bot, fill="#475569", width=2.0, arrow=tk.LAST)
                self._draw_node(qx_tap, y_top, color="#DC2626")
                self._draw_node(qnx_tap, y_bot, color="#475569")
                self.canvas.create_line(qx_tap, y_top, qx_tap, cy - 8, fb_x1, cy + 8, fb_x1, y_bot - 5, g4_in, y_bot - 5, fill="#DC2626", width=1.3)
                self.canvas.create_line(qnx_tap, y_bot, qnx_tap, cy + 8, fb_x2, cy - 8, fb_x2, y_top + 5, g3_in, y_top + 5, fill="#475569", width=1.3)

                # Q feedback across top back to XOR top input
                self.canvas.create_line(qx_tap + 16, y_top, qx_tap + 16, 44, xo_in - 16, 44, xo_in - 16, y_top - 10, xo_in, y_top - 10, fill="#DC2626", width=1.4, dash=(3, 2))
                self._draw_node(qx_tap + 16, y_top, color="#DC2626")

                self.canvas.create_text(w - 46, y_top, text=f"Q={q_next}", font=("Malgun Gothic", 9, "bold"), fill="#DC2626")
                self.canvas.create_text(w - 46, y_bot, text=f"Q'={1 - q_next}", font=("Malgun Gothic", 9, "bold"), fill="#475569")
                self.canvas.create_text(
                    w * 0.50, h - 18,
                    text=f"[Gate-Level T Flip-Flop: XOR (D=T⊕Q) + 4-NAND Latch]   T={in1} | Q0={q0} → Q(t+1)={q_next}",
                    font=("Malgun Gothic", 8, "bold"), fill="#0F4C81"
                )

        # ------------------------------------------------------------------
        # 6. 4-Bit Synchronous Up/Down Counter (4 T-FFs + Carry-Enable AND Chain!)
        # ------------------------------------------------------------------
        elif ctype == "counter4":
            q_init = int(spec.get("q_init", 0)) & 0xF
            direction = str(spec.get("direction", "UP")).upper()
            is_up = (direction != "DOWN")
            f_clk = spec.get("f_clk_mhz", 50.0)
            q_bits = [(q_init >> i) & 1 for i in range(4)]

            # 4 T-FF positions + 3 Carry-Enable AND gates between/after stages
            x_ff = [w * 0.17, w * 0.37, w * 0.57, w * 0.77]
            y_ff = cy + 6
            y_and = cy - 46
            clk_y = h - 24

            # Tie T0 = 1 (Logic HIGH) into FF0
            self.canvas.create_text(44, y_ff - 12, text="T0=1", font=("Consolas", 8, "bold"), fill="#059669")
            # Shared synchronous CLK bus
            self._place_tag(54, clk_y, f"CLK={f_clk}MHz", "f_clk_mhz", f_clk)
            self.canvas.create_line(108, clk_y, x_ff[3] - 44, clk_y, fill="#0284C7", width=1.8)

            # Mode badge at top-right
            chain_txt = "Q 체인 (Up)" if is_up else "Q' 체인 (Down)"
            self.canvas.create_text(
                w - 22, 21, anchor="e",
                text=f"[DIR={direction}: {chain_txt} | Init Q0={q_init:04b} ({q_init})]",
                font=("Malgun Gothic", 8, "bold"), fill="#0284C7"
            )

            ff_pins = []
            for i in range(4):
                pins = self._draw_ff_sym(
                    x_ff[i], y_ff, f"T-FF[{i}]", f"Q{i}={q_bits[i]}",
                    bw=66, bh=56, in_lbl="T", active=(q_bits[i] == 1)
                )
                ff_pins.append(pins)
                # CLK connection to left-bottom triangle of FF[i]
                clk_tap = pins["xL"] - 11
                self.canvas.create_line(clk_tap, clk_y, clk_tap, pins["clk_y"], pins["xL"], pins["clk_y"], fill="#0284C7", width=1.6)
                self._draw_node(clk_tap, clk_y, color="#0284C7")
                # Top output bit label Q0..Q3
                out_col = "#DC2626" if q_bits[i] == 1 else "#475569"
                self.canvas.create_line(pins["xR"], pins["q_y"], pins["xR"] + 12, pins["q_y"], pins["xR"] + 12, 42, fill=out_col, width=1.5, arrow=tk.LAST)
                self.canvas.create_text(pins["xR"] + 12, 34, text=f"Q{i}", font=("Consolas", 8, "bold"), fill=out_col)

            # T0 = 1 -> FF0 T input
            self.canvas.create_line(66, ff_pins[0]["in_y"], ff_pins[0]["xL"], ff_pins[0]["in_y"], fill="#059669", width=1.8, arrow=tk.LAST)

            # Carry-Enable chain:
            # Stage 0 -> FF1: direct Q0 (UP) or Q0' (DOWN)
            tap0_y = ff_pins[0]["q_y"] if is_up else ff_pins[0]["qn_y"]
            en_col = "#0F4C81" if is_up else "#7C3AED"
            t1_mid_x = (ff_pins[0]["xR"] + ff_pins[1]["xL"]) * 0.5
            self.canvas.create_line(ff_pins[0]["xR"], tap0_y, t1_mid_x, tap0_y, t1_mid_x, ff_pins[1]["in_y"], ff_pins[1]["xL"], ff_pins[1]["in_y"], fill=en_col, width=1.7, arrow=tk.LAST)
            self._draw_node(t1_mid_x, y_and - 5 if False else ff_pins[1]["in_y"], color=en_col)

            prev_en_xy = (t1_mid_x, ff_pins[1]["in_y"])

            # Stages 1, 2, 3: Carry-Enable AND gates (AND1 -> FF2, AND2 -> FF3, AND3 -> RCO)
            for idx_a, src_i in enumerate((1, 2, 3)):
                and_cx = (ff_pins[src_i]["xR"] + (ff_pins[src_i + 1]["xL"] if src_i < 3 else w - 58)) * 0.50
                a_in, a_out = self._draw_and_gate(and_cx, y_and, gw=32, gh=20, label="AND")

                # Previous enable chain into AND top input
                px_e, py_e = prev_en_xy
                self.canvas.create_line(px_e, py_e, px_e, y_and - 5, a_in, y_and - 5, fill=en_col, width=1.5)
                # Current stage Q or Q' into AND bottom input
                src_y = ff_pins[src_i]["q_y"] if is_up else ff_pins[src_i]["qn_y"]
                tap_x = ff_pins[src_i]["xR"] + 16
                self.canvas.create_line(ff_pins[src_i]["xR"], src_y, tap_x, src_y, tap_x, y_and + 5, a_in, y_and + 5, fill=en_col, width=1.5)
                self._draw_node(tap_x, src_y, color=en_col)

                if src_i < 3:
                    nxt_p = ff_pins[src_i + 1]
                    drop_x = a_out + 8
                    self.canvas.create_line(a_out, y_and, drop_x, y_and, drop_x, nxt_p["in_y"], nxt_p["xL"], nxt_p["in_y"], fill=en_col, width=1.7, arrow=tk.LAST)
                    self._draw_node(drop_x, y_and, color=en_col)
                    prev_en_xy = (drop_x, y_and)
                else:
                    # Final AND3 -> RCO
                    rco_val = 1 if (q_init == 15 if is_up else q_init == 0) else 0
                    rco_col = "#059669" if rco_val == 1 else "#475569"
                    self.canvas.create_line(a_out, y_and, w - 56, y_and, fill=rco_col, width=2.0, arrow=tk.LAST)
                    self.canvas.create_text(w - 34, y_and, text=f"RCO={rco_val}", font=("Malgun Gothic", 8, "bold"), fill=rco_col)

        # ------------------------------------------------------------------
        # 7. 4-bit Carry Lookahead Adder (CLA — with real XOR gates!)
        # ------------------------------------------------------------------
        elif ctype == "cla4":
            A = int(spec.get("A", 5)) & 0xF
            B = int(spec.get("B", 3)) & 0xF
            Cin = int(spec.get("Cin", 0)) & 1
            cla_p = spec.get("cla_p", [0, 0, 0, 0])
            cla_g = spec.get("cla_g", [0, 0, 0, 0])
            cla_c = spec.get("cla_c", [Cin, 0, 0, 0, 0])
            cla_s = spec.get("cla_s", [0, 0, 0, 0])
            cout = int(spec.get("cout_val", cla_c[4] if len(cla_c) > 4 else 0))

            self._place_tag(62, cy - 34, f"A={A:04b}", "A", A)
            self._place_tag(62, cy, f"B={B:04b}", "B", B)
            self._place_tag(62, cy + 38, f"Cin={Cin}", "Cin", Cin)

            pg_x = w * 0.27
            clu_x = w * 0.54
            sum_x = w * 0.79
            y_top = 56
            y_step = 38

            self.canvas.create_line(106, cy - 34, pg_x - 62, cy - 34, fill="#1E293B", width=1.6)
            self.canvas.create_line(106, cy, pg_x - 62, cy, fill="#1E293B", width=1.6)
            self.canvas.create_line(pg_x - 62, y_top, pg_x - 62, y_top + 3 * y_step, fill="#0F4C81", width=2.0)

            clu_w, clu_h = 148, 134
            self.canvas.create_rectangle(
                clu_x - clu_w / 2, cy - clu_h / 2 + 4, clu_x + clu_w / 2, cy + clu_h / 2 + 4,
                fill="#EFF6FF", outline="#0284C7", width=2.2
            )
            self.canvas.create_text(clu_x, cy - 32, text="Carry Lookahead", font=("Malgun Gothic", 9, "bold"), fill="#0F4C81")
            self.canvas.create_text(clu_x, cy - 14, text="Unit (CLU)", font=("Malgun Gothic", 9, "bold"), fill="#0F4C81")
            self.canvas.create_text(clu_x, cy + 12, text="Ci+1 = Gi + Pi·Ci", font=("Consolas", 8, "bold"), fill="#0284C7")
            self.canvas.create_text(clu_x, cy + 32, text=f"C[4:1]={cla_c[4]}{cla_c[3]}{cla_c[2]}{cla_c[1]}", font=("Consolas", 8, "bold"), fill="#DC2626")

            self.canvas.create_line(102, cy + 38, clu_x - clu_w / 2, cy + 38, fill="#0284C7", width=1.8, arrow=tk.LAST)

            for i in range(4):
                yy = y_top + i * y_step
                self.canvas.create_line(pg_x - 62, yy, pg_x - 44, yy, fill="#1E293B", width=1.4)
                self._draw_gate_box(pg_x, yy, f"PG[{i}]", f"P={cla_p[i]} G={cla_g[i]}", box_w=88, box_h=28)
                self.canvas.create_line(pg_x + 44, yy, clu_x - clu_w / 2, yy, fill="#475569", width=1.4, arrow=tk.LAST)
                x_in, x_out = self._draw_or_gate(sum_x, yy, gw=38, gh=22, xor=True, label="XOR")
                self.canvas.create_line(clu_x + clu_w / 2, yy, x_in, yy, fill="#0284C7", width=1.6, arrow=tk.LAST)
                self.canvas.create_line(x_out, yy, w - 76, yy, fill="#059669", width=1.6, arrow=tk.LAST)
                self.canvas.create_text(w - 50, yy, text=f"S{i}={cla_s[i]}", font=("Consolas", 8, "bold"), fill="#059669")

            self.canvas.create_line(clu_x, cy + clu_h / 2 + 4, clu_x, h - 22, w - 76, h - 22, fill="#DC2626", width=2.0, arrow=tk.LAST)
            self.canvas.create_text(w - 44, h - 22, text=f"Cout={cout}", font=("Malgun Gothic", 8, "bold"), fill="#DC2626")

            self._place_tag(w * 0.56, 21, f"tpd_XOR={spec['tpd_xor']}ns", "tpd_xor", spec["tpd_xor"])
            self._place_tag(w * 0.73, 21, f"tpd_AND={spec['tpd_and']}ns", "tpd_and", spec["tpd_and"])
            self._place_tag(w * 0.89, 21, f"tpd_OR={spec['tpd_or']}ns", "tpd_or", spec["tpd_or"])

        elif ctype == "alu4":
            A = int(spec.get("A", 5)) & 0xF
            B = int(spec.get("B", 3)) & 0xF
            op_str = str(spec.get("alu_op", "ADD (000)"))
            op_short = op_str.split()[0]
            y_val = int(spec.get("alu_y", 0)) & 0xF
            flags = spec.get("alu_flags", {"Z": 0, "N": 0, "C": 0, "V": 0})

            # Left inputs A, B
            self._place_tag(76, cy - 36, f"A={A:04b} ({A})", "A", A)
            self._place_tag(76, cy + 36, f"B={B:04b} ({B})", "B", B)

            # Classic notched V-shape ALU polygon in center
            cx = w * 0.48
            lx = cx - 86
            rx = cx + 82
            pts = [
                lx, cy - 66,
                rx, cy - 38,
                rx, cy + 38,
                lx, cy + 66,
                lx, cy + 16,
                lx + 26, cy,
                lx, cy - 16,
            ]
            self.canvas.create_polygon(*pts, fill="#EFF6FF", outline="#0F4C81", width=2.4)
            self.canvas.create_text(cx + 8, cy - 16, text="4-Bit ALU", font=("Malgun Gothic", 11, "bold"), fill="#0F4C81")
            self.canvas.create_text(cx + 8, cy + 8, text=f"OP: {op_str}", font=("Consolas", 9, "bold"), fill="#DC2626")
            self.canvas.create_text(cx + 8, cy + 28, text="Adder/Sub · Logic · MUX", font=("Malgun Gothic", 7), fill="#475569")

            # Input wires
            self.canvas.create_line(134, cy - 36, lx, cy - 36, fill="#1E293B", width=2.2, arrow=tk.LAST)
            self.canvas.create_line(134, cy + 36, lx, cy + 36, fill="#1E293B", width=2.2, arrow=tk.LAST)

            # Opcode control input from top
            self.canvas.create_line(cx + 6, 38, cx + 6, cy - 52, fill="#0284C7", width=2.0, arrow=tk.LAST)
            self.canvas.create_text(cx + 6, 30, text=f"Opcode = {op_str}", font=("Consolas", 8, "bold"), fill="#0284C7")

            # Result output wire Y[3:0]
            self.canvas.create_line(rx, cy - 12, w - 130, cy - 12, fill="#DC2626", width=2.4, arrow=tk.LAST)
            self.canvas.create_text(w - 72, cy - 12, text=f"Y={y_val:04b} ({y_val})", font=("Consolas", 9, "bold"), fill="#DC2626")

            # Status Flags box
            fx = w - 115
            fy = cy + 30
            self.canvas.create_line(rx, cy + 16, fx - 54, fy, fill="#059669", width=1.8, arrow=tk.LAST)
            self.canvas.create_rectangle(fx - 54, fy - 18, fx + 78, fy + 18, fill="#F0FDF4", outline="#059669", width=1.6)
            self.canvas.create_text(
                fx + 12, fy - 6, text="Status Flags", font=("Malgun Gothic", 7, "bold"), fill="#047857"
            )
            self.canvas.create_text(
                fx + 12, fy + 7,
                text=f"Z={flags.get('Z',0)} N={flags.get('N',0)} C={flags.get('C',0)} V={flags.get('V',0)}",
                font=("Consolas", 8, "bold"), fill="#0F172A"
            )

        # ------------------------------------------------------------------
        # 9. 4-bit Shift Register (IEEE D-FF Symbols with Clock Triangles)
        # ------------------------------------------------------------------
        elif ctype == "shiftreg":
            mode = str(spec.get("sr_mode", "SIPO (직렬→병렬)"))
            is_right = str(spec.get("sr_dir", "RIGHT")).startswith("RIGHT")
            q = spec.get("sr_q", [0, 0, 0, 0])
            sout = spec.get("sr_sout", 0)
            f_clk = spec.get("f_clk_mhz", 50.0)

            start_x = w * 0.24
            step_x = (w * 0.56) / 3.0
            ff_w, ff_h = 74, 56

            sin_x = 56
            if is_right:
                self.canvas.create_text(sin_x, cy - 11, text="Sin" if not mode.startswith("PISO") else "Load", font=("Malgun Gothic", 9, "bold"), fill="#0284C7")
                self.canvas.create_line(sin_x + 26, cy - 11, start_x - ff_w / 2, cy - 11, fill="#1E293B", width=2.0, arrow=tk.LAST)
            else:
                self.canvas.create_text(w - 50, cy - 11, text="Sin", font=("Malgun Gothic", 9, "bold"), fill="#0284C7")
                last_bx = start_x + 3 * step_x
                self.canvas.create_line(w - 74, cy - 11, last_bx + ff_w / 2, cy - 11, fill="#1E293B", width=2.0, arrow=tk.LAST)

            clk_y = cy + 56
            self.canvas.create_text(62, clk_y, text=f"CLK={f_clk:g}MHz", font=("Consolas", 8, "bold"), fill="#0284C7")
            self.canvas.create_line(118, clk_y, start_x + 3 * step_x - ff_w / 2 - 10, clk_y, fill="#0284C7", width=1.8)

            for i in range(4):
                bx = start_x + i * step_x
                bit_name = f"Q{3 - i}"
                pins = self._draw_ff_sym(bx, cy, f"D-FF[{3-i}]", f"{bit_name}={q[i]}", bw=ff_w, bh=ff_h, in_lbl="D", active=(q[i] == 1))
                clk_tap = pins["xL"] - 10
                self.canvas.create_line(clk_tap, clk_y, clk_tap, pins["clk_y"], pins["xL"], pins["clk_y"], fill="#0284C7", width=1.5)
                self._draw_node(clk_tap, clk_y, color="#0284C7")

                p_col = "#059669" if (mode.startswith("SIPO") or mode.startswith("PISO")) else "#94A3B8"
                arr_opt = tk.FIRST if mode.startswith("PISO") else tk.LAST
                self.canvas.create_line(bx, cy - ff_h / 2, bx, cy - ff_h / 2 - 22, fill=p_col, width=1.8, arrow=arr_opt)
                self.canvas.create_text(bx, cy - ff_h / 2 - 32, text=f"{bit_name}={q[i]}", font=("Consolas", 8, "bold"), fill=p_col)

                if i < 3:
                    nx = start_x + (i + 1) * step_x
                    if is_right:
                        self.canvas.create_line(bx + ff_w / 2, pins["q_y"], nx - ff_w / 2, pins["in_y"], fill="#1E293B", width=2.0, arrow=tk.LAST)
                    else:
                        self.canvas.create_line(nx - ff_w / 2, pins["in_y"], bx + ff_w / 2, pins["q_y"], fill="#1E293B", width=2.0, arrow=tk.LAST)

            if is_right:
                last_bx = start_x + 3 * step_x
                self.canvas.create_line(last_bx + ff_w / 2, cy - 11, w - 82, cy - 11, fill="#DC2626", width=2.2, arrow=tk.LAST)
                self.canvas.create_text(w - 46, cy - 11, text=f"Sout={sout}", font=("Malgun Gothic", 9, "bold"), fill="#DC2626")
            else:
                self.canvas.create_line(start_x - ff_w / 2, cy - 11, 98, cy - 11, fill="#DC2626", width=2.2, arrow=tk.LAST)
                self.canvas.create_text(58, cy - 11, text=f"Sout={sout}", font=("Malgun Gothic", 9, "bold"), fill="#DC2626")

            self.canvas.create_text(
                w * 0.72, 21,
                text=f"[{mode} | {'우측 시프트 →' if is_right else '좌측 시프트 ←'}]",
                font=("Malgun Gothic", 8, "bold"), fill="#0284C7"
            )

        elif ctype == "fsm1011":
            is_mealy = bool(spec.get("fsm_is_mealy", True))
            is_overlap = bool(spec.get("fsm_is_overlap", True))
            last_st = int(spec.get("fsm_last_state", 0))
            hits = int(spec.get("fsm_hits", 0))

            states = [("S0", "초기"), ("S1", "1"), ("S2", "10"), ("S3", "101")]
            if not is_mealy:
                states.append(("S4", "1011\nZ=1"))

            n_st = len(states)
            r_c = 24 if n_st == 5 else 27
            x_start = w * 0.14
            x_end = w * 0.84
            step_x = (x_end - x_start) / max(1, n_st - 1)
            sc_y = cy + 6

            edge_lbls = ["1/0", "0/0", "1/0", "1/1"] if is_mealy else ["1", "0", "1", "1"]
            for i, (sname, ssub) in enumerate(states):
                cx_s = x_start + i * step_x
                is_cur = (i == last_st)
                is_det = (not is_mealy and i == 4)
                fill_c = "#FEF2F2" if (is_cur or is_det) else "#EFF6FF"
                out_c = "#DC2626" if (is_cur or is_det) else "#0F4C81"
                self.canvas.create_oval(
                    cx_s - r_c, sc_y - r_c, cx_s + r_c, sc_y + r_c,
                    fill=fill_c, outline=out_c, width=2.4 if (is_cur or is_det) else 1.8
                )
                if is_det:
                    self.canvas.create_oval(
                        cx_s - r_c + 4, sc_y - r_c + 4, cx_s + r_c - 4, sc_y + r_c - 4,
                        outline="#DC2626", width=1.2
                    )
                self.canvas.create_text(cx_s, sc_y - 7, text=sname, font=("Consolas", 9, "bold"), fill=out_c)
                self.canvas.create_text(cx_s, sc_y + 8, text=ssub.replace("\n", " "), font=("Consolas", 7, "bold"), fill="#334155")

                # Forward progression arrow along '1011'
                if i < n_st - 1:
                    nx_s = x_start + (i + 1) * step_x
                    arr_c = "#DC2626" if (not is_mealy and i == 3) else "#0F4C81"
                    self.canvas.create_line(
                        cx_s + r_c + 2, sc_y, nx_s - r_c - 2, sc_y,
                        fill=arr_c, width=2.0, arrow=tk.LAST
                    )
                    self.canvas.create_text(
                        (cx_s + nx_s) / 2, sc_y - 12,
                        text=edge_lbls[i], font=("Consolas", 8, "bold"), fill=arr_c
                    )

            # Detection return arc (Mealy S3 -> S1/S0 on 1/1, Moore S4 -> S1/S2 on overlap)
            src_idx = 3 if is_mealy else 4
            dst_idx = 1 if is_overlap else 0
            sx = x_start + src_idx * step_x
            dx = x_start + dst_idx * step_x
            arc_y = sc_y - r_c - 24
            self.canvas.create_line(
                sx, sc_y - r_c, sx, arc_y, dx, arc_y, dx, sc_y - r_c,
                fill="#DC2626", width=2.0, arrow=tk.LAST
            )
            ret_txt = "X=1 / Z=1 (검출!)" if is_mealy else ("중첩 복귀 (X=1→S1, X=0→S2)" if is_overlap else "비중첩 복귀 (→S0/S1)")
            self.canvas.create_text((sx + dx) / 2, arc_y - 9, text=ret_txt, font=("Malgun Gothic", 8, "bold"), fill="#DC2626")

            # Bottom summary badge
            self.canvas.create_text(
                w * 0.50, h - 20,
                text=f"모델: {'Mealy (4상태, 출력 Z=f(S,X))' if is_mealy else 'Moore (5상태, 출력 Z=f(S))'}  |  최종 상태: S{last_st}  |  누적 검출: {hits}회",
                font=("Malgun Gothic", 8, "bold"), fill="#0F4C81"
            )

        # ------------------------------------------------------------------
        # 11. 4-bit Ring / Johnson Counter (IEEE D-FFs + Real NOT Gate Feedback)
        # ------------------------------------------------------------------
        elif ctype == "ring_johnson":
            is_johnson = bool(spec.get("rj_is_johnson", True))
            q = spec.get("rj_q", [0, 0, 0, 0])
            f_clk = spec.get("f_clk_mhz", 50.0)

            start_x = w * 0.22
            step_x = (w * 0.56) / 3.0
            ff_w, ff_h = 74, 56
            fb_y = 48

            clk_y = cy + 56
            self.canvas.create_text(66, clk_y, text=f"CLK={f_clk:g}MHz", font=("Consolas", 8, "bold"), fill="#0284C7")
            self.canvas.create_line(122, clk_y, start_x + 3 * step_x - ff_w / 2 - 10, clk_y, fill="#0284C7", width=1.8)

            for i in range(4):
                bx = start_x + i * step_x
                pins = self._draw_ff_sym(bx, cy, f"D-FF[{3-i}]", f"Q{3-i}={q[i]}", bw=ff_w, bh=ff_h, in_lbl="D", active=(q[i] == 1))
                clk_tap = pins["xL"] - 10
                self.canvas.create_line(clk_tap, clk_y, clk_tap, pins["clk_y"], pins["xL"], pins["clk_y"], fill="#0284C7", width=1.5)
                self._draw_node(clk_tap, clk_y, color="#0284C7")
                if i < 3:
                    nx = start_x + (i + 1) * step_x
                    self.canvas.create_line(bx + ff_w / 2, pins["q_y"], nx - ff_w / 2, pins["in_y"], fill="#1E293B", width=2.0, arrow=tk.LAST)

            first_left = start_x - ff_w / 2
            last_right = start_x + 3 * step_x + ff_w / 2
            q_y = cy - ff_h * 0.21
            tap_x = last_right + 30
            ret_x = first_left - 34

            self.canvas.create_line(last_right, q_y, tap_x, q_y, fill="#DC2626", width=2.2)
            self._draw_node(tap_x, q_y, color="#DC2626")
            self.canvas.create_line(tap_x, q_y, w - 58, q_y, fill="#DC2626", width=2.0, arrow=tk.LAST)
            self.canvas.create_text(w - 34, q_y, text=f"Q0={q[3]}", font=("Consolas", 8, "bold"), fill="#DC2626")

            fb_col = "#DC2626" if is_johnson else "#059669"
            mid_fb = (tap_x + ret_x) / 2
            if is_johnson:
                # Feedback wire right-to-left through a real flipped NOT gate (triangle pointing left!)
                xR_n = mid_fb + 12
                xTip = mid_fb - 10
                self.canvas.create_line(tap_x, q_y, tap_x, fb_y, xR_n, fb_y, fill=fb_col, width=2.0)
                self.canvas.create_polygon(xR_n, fb_y - 9, xR_n, fb_y + 9, xTip, fb_y, fill="#FEF2F2", outline=fb_col, width=1.8)
                self.canvas.create_oval(xTip - 6, fb_y - 3, xTip, fb_y + 3, fill="#FFFFFF", outline=fb_col, width=1.6)
                self.canvas.create_line(xTip - 6, fb_y, ret_x, fb_y, ret_x, q_y, first_left, q_y, fill=fb_col, width=2.0, arrow=tk.LAST)
                self.canvas.create_text(mid_fb, fb_y - 16, text="Twisted FB (Q0'→D3)", font=("Consolas", 7, "bold"), fill=fb_col)
            else:
                self.canvas.create_line(tap_x, q_y, tap_x, fb_y, ret_x, fb_y, ret_x, q_y, first_left, q_y, fill=fb_col, width=2.0, arrow=tk.LAST)
                self.canvas.create_rectangle(mid_fb - 56, fb_y - 10, mid_fb + 56, fb_y + 10, fill="#F0FDF4", outline="#059669", width=1.4)
                self.canvas.create_text(mid_fb, fb_y, text="Direct FB (Q0→D3)", font=("Consolas", 7, "bold"), fill="#047857")
