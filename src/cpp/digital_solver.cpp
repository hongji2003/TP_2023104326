#include "digital_solver.h"
#include <vector>
#include <string>
#include <algorithm>
#include <set>
#include <map>
#include <functional>
#include <cmath>

namespace digital {

// -----------------------------------------------------------------------------
// Quine-McCluskey Boolean Minimizer for 2~4 Variables
// -----------------------------------------------------------------------------
struct Implicant {
    int bits;
    int mask; // 1 = don't care '-'
    std::set<int> minterms;
    bool combined = false;

    bool operator<(const Implicant& o) const {
        if (bits != o.bits) return bits < o.bits;
        return mask < o.mask;
    }
    bool operator==(const Implicant& o) const {
        return bits == o.bits && mask == o.mask;
    }
};

int popcount(int x) {
    int c = 0;
    while (x) { c += (x & 1); x >>= 1; }
    return c;
}

std::string implicant_to_expr(const Implicant& imp, int num_vars) {
    const char vars[5] = {'A', 'B', 'C', 'D', 'E'};
    std::string term;
    for (int i = 0; i < num_vars; ++i) {
        int bit_pos = num_vars - 1 - i;
        if ((imp.mask >> bit_pos) & 1) continue;
        int val = (imp.bits >> bit_pos) & 1;
        term.push_back(vars[i]);
        if (val == 0) term.push_back('\'');
    }
    return term.empty() ? "1" : term;
}

std::vector<Implicant> minimize_kmap(int num_vars, const std::vector<int>& cells) {
    int total = 1 << num_vars;
    std::vector<int> ones;
    std::vector<Implicant> current;

    for (int m = 0; m < total; ++m) {
        int val = (m < static_cast<int>(cells.size())) ? cells[m] : 0;
        if (val == 1 || val == 2) {
            Implicant imp;
            imp.bits = m;
            imp.mask = 0;
            if (val == 1) {
                ones.push_back(m);
                imp.minterms.insert(m);
            }
            current.push_back(imp);
        }
    }

    if (ones.empty()) return {}; // Constant 0

    std::vector<Implicant> primes;
    while (!current.empty()) {
        std::vector<Implicant> next_round;
        for (size_t i = 0; i < current.size(); ++i) {
            for (size_t j = i + 1; j < current.size(); ++j) {
                if (current[i].mask == current[j].mask) {
                    int diff = current[i].bits ^ current[j].bits;
                    if (popcount(diff) == 1) {
                        current[i].combined = true;
                        current[j].combined = true;
                        Implicant merged;
                        merged.bits = current[i].bits & ~diff;
                        merged.mask = current[i].mask | diff;
                        merged.minterms = current[i].minterms;
                        merged.minterms.insert(current[j].minterms.begin(), current[j].minterms.end());
                        if (std::find(next_round.begin(), next_round.end(), merged) == next_round.end()) {
                            next_round.push_back(merged);
                        }
                    }
                }
            }
        }
        for (const auto& imp : current) {
            if (!imp.combined && std::find(primes.begin(), primes.end(), imp) == primes.end()) {
                primes.push_back(imp);
            }
        }
        current = next_round;
    }

    std::set<int> uncovered(ones.begin(), ones.end());
    std::vector<Implicant> selected;

    for (int m : ones) {
        int cover_count = 0;
        int last_idx = -1;
        for (size_t i = 0; i < primes.size(); ++i) {
            if (primes[i].minterms.count(m)) {
                ++cover_count;
                last_idx = static_cast<int>(i);
            }
        }
        if (cover_count == 1 && last_idx >= 0) {
            if (std::find(selected.begin(), selected.end(), primes[last_idx]) == selected.end()) {
                selected.push_back(primes[last_idx]);
                for (int covered_m : primes[last_idx].minterms) {
                    uncovered.erase(covered_m);
                }
            }
        }
    }

    while (!uncovered.empty()) {
        int best_idx = -1;
        int best_gain = 0;
        for (size_t i = 0; i < primes.size(); ++i) {
            int gain = 0;
            for (int m : primes[i].minterms) {
                if (uncovered.count(m)) ++gain;
            }
            if (gain > best_gain) {
                best_gain = gain;
                best_idx = static_cast<int>(i);
            }
        }
        if (best_idx < 0) break;
        selected.push_back(primes[best_idx]);
        for (int m : primes[best_idx].minterms) {
            uncovered.erase(m);
        }
    }

    return selected;
}

// -----------------------------------------------------------------------------
// Circuit Handlers (Extensible Registry Pattern)
// -----------------------------------------------------------------------------
mjson::Value solve_rca4(const mjson::Value& req) {
    int A = req.get_int("A", 5) & 0xF;
    int B = req.get_int("B", 3) & 0xF;
    int Cin = req.get_int("Cin", 0) & 0x1;

    double tpd_xor = std::max(0.1, req.get_num("tpd_xor", 2.5));
    double tpd_and = std::max(0.1, req.get_num("tpd_and", 1.5));
    double tpd_or  = std::max(0.1, req.get_num("tpd_or", 1.5));

    int sum = (A + B + Cin) & 0xF;
    int cout_bit = ((A + B + Cin) >> 4) & 0x1;

    double tpd_max = tpd_xor + 4.0 * (tpd_and + tpd_or);
    double fmax_mhz = 1000.0 / tpd_max;

    mjson::Value headers = mjson::Value::make_array();
    headers.push("A[3:0]"); headers.push("B[3:0]"); headers.push("Cin");
    headers.push("Sum[3:0]"); headers.push("Cout"); headers.push("10진수 결과");

    auto to_bin4 = [](int v) {
        std::string s;
        for (int i = 3; i >= 0; --i) s.push_back(((v >> i) & 1) ? '1' : '0');
        return s;
    };

    mjson::Value rows = mjson::Value::make_array();
    for (int i = 0; i < 16; ++i) {
        int a_i = (i == 0) ? A : i;
        int b_i = (i == 0) ? B : ((i * 3 + 1) & 0xF);
        int c_i = (i == 0) ? Cin : (i & 1);
        int tot = a_i + b_i + c_i;
        mjson::Value r = mjson::Value::make_array();
        r.push(to_bin4(a_i));
        r.push(to_bin4(b_i));
        r.push(std::to_string(c_i));
        r.push(to_bin4(tot & 0xF));
        r.push(std::to_string((tot >> 4) & 1));
        r.push(std::to_string(a_i) + "+" + std::to_string(b_i) + "+" + std::to_string(c_i) + "=" + std::to_string(tot));
        rows.push(r);
    }

    mjson::Value wf_labels = mjson::Value::make_array();
    wf_labels.push("A0"); wf_labels.push("B0"); wf_labels.push("Cin");
    wf_labels.push("S0"); wf_labels.push("Cout");

    mjson::Value wf_data = mjson::Value::make_array();
    for (int ch = 0; ch < 5; ++ch) wf_data.push(mjson::Value::make_array());

    for (int step = 0; step < 8; ++step) {
        int sa = (step == 0) ? A : ((A + step) & 0xF);
        int sb = (step == 0) ? B : ((B ^ step) & 0xF);
        int sc = (step == 0) ? Cin : (step & 1);
        int tot = sa + sb + sc;
        wf_data.arr_val[0].push(sa & 1);
        wf_data.arr_val[1].push(sb & 1);
        wf_data.arr_val[2].push(sc);
        wf_data.arr_val[3].push(tot & 1);
        wf_data.arr_val[4].push((tot >> 4) & 1);
    }

    mjson::Value out = mjson::Value::make_object();
    out.set("status", "ok");
    out.set("circuit_type", "rca4");
    out.set("expression", "S_i = A_i ^ B_i ^ C_i,  C_{i+1} = A_i B_i + C_i(A_i ^ B_i)");
    out.set("gate_count", 20);
    out.set("tpd_max_ns", tpd_max);
    out.set("fmax_mhz", fmax_mhz);
    out.set("active_output", "Sum=" + to_bin4(sum) + " (" + std::to_string(sum) + "), Cout=" + std::to_string(cout_bit));
    out.set("sum_val", sum);
    out.set("cout_val", cout_bit);
    out.set("table_headers", headers);
    out.set("table_rows", rows);
    out.set("wf_labels", wf_labels);
    out.set("wf_data", wf_data);
    return out;
}

mjson::Value solve_mul2(const mjson::Value& req) {
    int A = req.get_int("A", 3) & 0x3;
    int B = req.get_int("B", 2) & 0x3;
    double tpd_and = std::max(0.1, req.get_num("tpd_and", 1.5));
    double tpd_xor = std::max(0.1, req.get_num("tpd_xor", 2.5));

    int P = A * B;
    double tpd_max = tpd_and + 2.0 * tpd_xor;
    double fmax_mhz = 1000.0 / tpd_max;

    auto to_bin = [](int v, int bits) {
        std::string s;
        for (int i = bits - 1; i >= 0; --i) s.push_back(((v >> i) & 1) ? '1' : '0');
        return s;
    };

    mjson::Value headers = mjson::Value::make_array();
    headers.push("A[1:0]"); headers.push("B[1:0]"); headers.push("P[3:0]"); headers.push("10진수 곱");

    mjson::Value rows = mjson::Value::make_array();
    for (int a = 0; a < 4; ++a) {
        for (int b = 0; b < 4; ++b) {
            mjson::Value r = mjson::Value::make_array();
            r.push(to_bin(a, 2));
            r.push(to_bin(b, 2));
            r.push(to_bin(a * b, 4));
            r.push(std::to_string(a) + " x " + std::to_string(b) + " = " + std::to_string(a * b));
            rows.push(r);
        }
    }

    mjson::Value wf_labels = mjson::Value::make_array();
    wf_labels.push("A1"); wf_labels.push("A0"); wf_labels.push("B1"); wf_labels.push("B0"); wf_labels.push("P_LSB");
    mjson::Value wf_data = mjson::Value::make_array();
    for (int ch = 0; ch < 5; ++ch) wf_data.push(mjson::Value::make_array());
    for (int step = 0; step < 8; ++step) {
        int sa = (step == 0) ? A : (step & 3);
        int sb = (step == 0) ? B : ((step >> 1) & 3);
        int sp = sa * sb;
        wf_data.arr_val[0].push((sa >> 1) & 1);
        wf_data.arr_val[1].push(sa & 1);
        wf_data.arr_val[2].push((sb >> 1) & 1);
        wf_data.arr_val[3].push(sb & 1);
        wf_data.arr_val[4].push(sp & 1);
    }

    mjson::Value out = mjson::Value::make_object();
    out.set("status", "ok");
    out.set("circuit_type", "mul2");
    out.set("expression", "P0=A0B0, P1=A1B0^A0B1, P2=A1B1^(A1A0B1B0), P3=A1A0B1B0");
    out.set("gate_count", 8);
    out.set("tpd_max_ns", tpd_max);
    out.set("fmax_mhz", fmax_mhz);
    out.set("active_output", "P=" + to_bin(P, 4) + " (" + std::to_string(P) + ")");
    out.set("prod_val", P);
    out.set("table_headers", headers);
    out.set("table_rows", rows);
    out.set("wf_labels", wf_labels);
    out.set("wf_data", wf_data);
    return out;
}

// Hierarchical N:1 Multiplexer synthesized as a Binary Tree of (N - 1) 2:1 MUX blocks
// Supports mux_n = 2 (1 MUX), 4 (3 MUX), 8 (7 MUX), 16 (15 MUX)
mjson::Value solve_mux_tree(const mjson::Value& req) {
    int mux_n = req.get_int("mux_n", 4);
    if (mux_n != 2 && mux_n != 4 && mux_n != 8 && mux_n != 16) mux_n = 4;

    int depth = 0;
    for (int t = mux_n; t > 1; t >>= 1) ++depth;
    int mux2_count = mux_n - 1;

    // Collect N data inputs (supports d_bits array or legacy D0..D3 fields)
    std::vector<int> D(mux_n, 0);
    if (req.has("d_bits") && req.get("d_bits").type == mjson::Value::Type::Array) {
        const auto& arr = req.get("d_bits").arr_val;
        for (int i = 0; i < mux_n && i < static_cast<int>(arr.size()); ++i) {
            D[i] = static_cast<int>(arr[i].num_val) & 1;
        }
    } else {
        int def4[4] = {1, 0, 1, 1};
        for (int i = 0; i < mux_n; ++i) {
            std::string k = "D" + std::to_string(i);
            int fallback = def4[i % 4];
            D[i] = req.get_int(k, fallback) & 1;
        }
    }

    int sel = 0;
    if (req.has("sel")) {
        sel = req.get_int("sel", 0) & (mux_n - 1);
    } else {
        int S1 = req.get_int("S1", 1) & 1;
        int S0 = req.get_int("S0", 0) & 1;
        sel = ((S1 << 1) | S0) & (mux_n - 1);
    }

    double tpd_not = std::max(0.1, req.get_num("tpd_not", 1.0));
    double tpd_and = std::max(0.1, req.get_num("tpd_and", 1.5));
    double tpd_or  = std::max(0.1, req.get_num("tpd_or", 1.5));

    int Y = D[sel];

    // Hierarchical 2:1 MUX tree timing & area:
    // Each 2:1 MUX = 2 AND + 1 OR (shared select inverter per tree level -> depth NOT gates)
    // Critical path: 1 NOT (select decode) + depth * (AND + OR)
    int gate_count = 3 * mux2_count + depth;
    double tpd_max = tpd_not + static_cast<double>(depth) * (tpd_and + tpd_or);
    double fmax_mhz = 1000.0 / tpd_max;

    // Build Truth Table (all N channels)
    mjson::Value headers = mjson::Value::make_array();
    for (int b = depth - 1; b >= 0; --b) headers.push("S" + std::to_string(b));
    headers.push("선택 채널");
    headers.push("출력 Y");

    mjson::Value rows = mjson::Value::make_array();
    for (int s = 0; s < mux_n; ++s) {
        mjson::Value r = mjson::Value::make_array();
        for (int b = depth - 1; b >= 0; --b) {
            r.push(std::to_string((s >> b) & 1));
        }
        r.push("D" + std::to_string(s));
        r.push(std::to_string(D[s]));
        rows.push(r);
    }

    // Build Timing Waveform (select bits + Y across 8 steps)
    mjson::Value wf_labels = mjson::Value::make_array();
    for (int b = depth - 1; b >= 0; --b) wf_labels.push("S" + std::to_string(b));
    wf_labels.push("Y");

    mjson::Value wf_data = mjson::Value::make_array();
    for (int ch = 0; ch <= depth; ++ch) wf_data.push(mjson::Value::make_array());

    // Step 0: currently selected channel, Steps 1..mux_n: sweep D0 .. D{N-1}
    int n_steps = mux_n + 1;
    for (int step = 0; step < n_steps; ++step) {
        int ss = (step == 0) ? sel : (step - 1);
        for (int b = depth - 1; b >= 0; --b) {
            wf_data.arr_val[depth - 1 - b].push((ss >> b) & 1);
        }
        wf_data.arr_val[depth].push(D[ss]);
    }

    std::string expr;
    if (mux_n == 2) {
        expr = "Y = S0'D0 + S0D1  (2:1 MUX x1, depth=1)";
    } else if (mux_n == 4) {
        expr = "Y = S1'(S0'D0+S0D1) + S1(S0'D2+S0D3)  (2:1 MUX x3, depth=2)";
    } else {
        expr = std::to_string(mux_n) + ":1 MUX Tree = " + std::to_string(mux2_count) +
               " x (2:1 MUX), depth=" + std::to_string(depth) + ", Y = D[S]";
    }

    mjson::Value d_out = mjson::Value::make_array();
    for (int v : D) d_out.push(v);

    mjson::Value out = mjson::Value::make_object();
    out.set("status", "ok");
    out.set("circuit_type", "mux4");
    out.set("mux_n", mux_n);
    out.set("mux2_count", mux2_count);
    out.set("tree_depth", depth);
    out.set("sel", sel);
    out.set("d_bits", d_out);
    out.set("expression", expr);
    out.set("gate_count", gate_count);
    out.set("tpd_max_ns", tpd_max);
    out.set("fmax_mhz", fmax_mhz);
    out.set("active_output", "Y=" + std::to_string(Y) + " (D" + std::to_string(sel) + ", 2:1 MUX " + std::to_string(mux2_count) + "개)");
    out.set("y_val", Y);
    out.set("table_headers", headers);
    out.set("table_rows", rows);
    out.set("wf_labels", wf_labels);
    out.set("wf_data", wf_data);
    return out;
}

mjson::Value solve_kmap(const mjson::Value& req) {
    int num_vars = std::max(2, std::min(5, req.get_int("num_vars", 3)));
    int total = 1 << num_vars;
    std::vector<int> cells(total, 0);
    if (req.has("cells") && req.get("cells").type == mjson::Value::Type::Array) {
        const auto& arr = req.get("cells").arr_val;
        for (int i = 0; i < total && i < static_cast<int>(arr.size()); ++i) {
            cells[i] = static_cast<int>(arr[i].num_val);
        }
    }

    int A = req.get_int("A", 1) & 1;
    int B = req.get_int("B", 0) & 1;
    int C = req.get_int("C", 1) & 1;
    int D = req.get_int("D", 0) & 1;
    int E = req.get_int("E", 1) & 1;

    double tpd_not = std::max(0.1, req.get_num("tpd_not", 1.0));
    double tpd_and = std::max(0.1, req.get_num("tpd_and", 1.5));
    double tpd_or  = std::max(0.1, req.get_num("tpd_or", 1.5));

    auto implicants = minimize_kmap(num_vars, cells);

    std::string sop;
    mjson::Value sop_terms = mjson::Value::make_array();
    if (implicants.empty()) {
        sop = "0";
    } else {
        for (size_t i = 0; i < implicants.size(); ++i) {
            std::string t = implicant_to_expr(implicants[i], num_vars);
            if (i > 0) sop += " + ";
            sop += t;
            sop_terms.push(t);
        }
    }

    int active_idx = 0;
    if (num_vars == 2) active_idx = (A << 1) | B;
    else if (num_vars == 3) active_idx = (A << 2) | (B << 1) | C;
    else if (num_vars == 4) active_idx = (A << 3) | (B << 2) | (C << 1) | D;
    else active_idx = (A << 4) | (B << 3) | (C << 2) | (D << 1) | E;

    auto eval_sop = [&](int m) -> int {
        for (const auto& imp : implicants) {
            if (((m ^ imp.bits) & ~imp.mask) == 0) return 1;
        }
        return 0;
    };
    int active_f = eval_sop(active_idx);

    int gate_count = (sop == "0" || sop == "1") ? 0 : (static_cast<int>(implicants.size()) + (implicants.size() > 1 ? 1 : 0) + num_vars);
    double tpd_max = (sop == "0" || sop == "1") ? 0.5 : (tpd_not + tpd_and + (implicants.size() > 1 ? tpd_or : 0.0));
    double fmax_mhz = 1000.0 / tpd_max;

    const char var_names[5] = {'A', 'B', 'C', 'D', 'E'};
    mjson::Value headers = mjson::Value::make_array();
    headers.push("Minterm");
    for (int v = 0; v < num_vars; ++v) headers.push(std::string(1, var_names[v]));
    headers.push("F(출력)");

    mjson::Value rows = mjson::Value::make_array();
    for (int m = 0; m < total; ++m) {
        mjson::Value r = mjson::Value::make_array();
        r.push("m" + std::to_string(m));
        for (int v = 0; v < num_vars; ++v) {
            r.push(std::to_string((m >> (num_vars - 1 - v)) & 1));
        }
        r.push(cells[m] == 2 ? "X" : std::to_string(cells[m]));
        rows.push(r);
    }

    mjson::Value wf_labels = mjson::Value::make_array();
    for (int v = 0; v < num_vars; ++v) wf_labels.push(std::string(1, var_names[v]));
    wf_labels.push("F");

    mjson::Value wf_data = mjson::Value::make_array();
    for (int ch = 0; ch <= num_vars; ++ch) wf_data.push(mjson::Value::make_array());
    for (int step = 0; step < 8; ++step) {
        int m = (step == 0) ? active_idx : (step % total);
        for (int v = 0; v < num_vars; ++v) {
            wf_data.arr_val[v].push((m >> (num_vars - 1 - v)) & 1);
        }
        wf_data.arr_val[num_vars].push(eval_sop(m));
    }

    mjson::Value out = mjson::Value::make_object();
    out.set("status", "ok");
    out.set("circuit_type", "kmap");
    out.set("expression", "F = " + sop);
    out.set("sop_terms", sop_terms);
    out.set("gate_count", gate_count);
    out.set("tpd_max_ns", tpd_max);
    out.set("fmax_mhz", fmax_mhz);
    out.set("active_output", "F(m" + std::to_string(active_idx) + ") = " + std::to_string(active_f));
    out.set("f_val", active_f);
    out.set("table_headers", headers);
    out.set("table_rows", rows);
    out.set("wf_labels", wf_labels);
    out.set("wf_data", wf_data);
    return out;
}

mjson::Value solve_ff(const mjson::Value& req) {
    std::string ff_type = req.get_str("ff_type", "D");
    double f_clk_mhz = std::max(0.1, req.get_num("f_clk_mhz", 50.0));
    int q_init = req.get_int("q_init", 0) & 1;
    int in1 = req.get_int("in1", 1) & 1;
    int in2 = req.get_int("in2", 0) & 1;
    double t_cq = std::max(0.1, req.get_num("t_cq", 2.0));
    double t_setup = std::max(0.1, req.get_num("t_setup", 1.5));

    double tpd_max = t_cq + t_setup;
    double fmax_mhz = 1000.0 / tpd_max;

    mjson::Value headers = mjson::Value::make_array();
    headers.push("Cycle"); headers.push("Q(t)");
    if (ff_type == "JK") { headers.push("J"); headers.push("K"); }
    else { headers.push(ff_type); }
    headers.push("Q(t+1)"); headers.push("Q'(t+1)");

    mjson::Value rows = mjson::Value::make_array();
    mjson::Value wf_labels = mjson::Value::make_array();
    wf_labels.push("CLK");
    if (ff_type == "JK") { wf_labels.push("J"); wf_labels.push("K"); }
    else { wf_labels.push(ff_type); }
    wf_labels.push("Q"); wf_labels.push("Q'");

    mjson::Value wf_data = mjson::Value::make_array();
    for (size_t ch = 0; ch < wf_labels.arr_val.size(); ++ch) wf_data.push(mjson::Value::make_array());

    int q = q_init;
    for (int cyc = 0; cyc < 8; ++cyc) {
        int cur_in1 = (cyc % 2 == 0) ? in1 : (in1 ^ 1);
        int cur_in2 = (cyc % 3 == 0) ? in2 : (in2 ^ 1);
        int q_next = q;
        if (ff_type == "D") {
            q_next = cur_in1;
        } else if (ff_type == "T") {
            q_next = cur_in1 ? (q ^ 1) : q;
        } else {
            if (cur_in1 == 0 && cur_in2 == 0) q_next = q;
            else if (cur_in1 == 0 && cur_in2 == 1) q_next = 0;
            else if (cur_in1 == 1 && cur_in2 == 0) q_next = 1;
            else q_next = q ^ 1;
        }

        mjson::Value r = mjson::Value::make_array();
        r.push("T" + std::to_string(cyc));
        r.push(std::to_string(q));
        r.push(std::to_string(cur_in1));
        if (ff_type == "JK") r.push(std::to_string(cur_in2));
        r.push(std::to_string(q_next));
        r.push(std::to_string(q_next ^ 1));
        rows.push(r);

        for (int half = 0; half < 2; ++half) {
            int clk_val = (half == 0) ? 0 : 1; // Rising edge (0 -> 1)
            int q_out = (half == 0) ? q : q_next;
            int idx = 0;
            wf_data.arr_val[idx++].push(clk_val);
            wf_data.arr_val[idx++].push(cur_in1);
            if (ff_type == "JK") wf_data.arr_val[idx++].push(cur_in2);
            wf_data.arr_val[idx++].push(q_out);
            wf_data.arr_val[idx++].push(q_out ^ 1);
        }
        q = q_next;
    }

    std::string eq = (ff_type == "D") ? "Q(t+1) = D" :
                     (ff_type == "T") ? "Q(t+1) = T ^ Q(t)" : "Q(t+1) = JQ'(t) + K'Q(t)";

    mjson::Value out = mjson::Value::make_object();
    out.set("status", "ok");
    out.set("circuit_type", "ff");
    out.set("expression", eq);
    int ff_gates = (ff_type == "JK") ? 4 : ((ff_type == "T") ? 6 : 5);
    out.set("gate_count", ff_gates);
    out.set("tpd_max_ns", tpd_max);
    out.set("fmax_mhz", fmax_mhz);
    out.set("active_output", "최종 Q(T7)=" + std::to_string(q) + " @ " + std::to_string(static_cast<int>(f_clk_mhz)) + "MHz");
    out.set("table_headers", headers);
    out.set("table_rows", rows);
    out.set("wf_labels", wf_labels);
    out.set("wf_data", wf_data);
    return out;
}

mjson::Value solve_counter4(const mjson::Value& req) {
    double f_clk_mhz = std::max(0.1, req.get_num("f_clk_mhz", 50.0));
    int q_init = req.get_int("q_init", 0) & 0xF;
    std::string dir = req.get_str("direction", "UP");
    double t_cq = std::max(0.1, req.get_num("t_cq", 2.0));
    double t_comb = std::max(0.1, req.get_num("t_comb", 3.5));

    double tpd_max = t_cq + t_comb;
    double fmax_mhz = 1000.0 / tpd_max;

    auto to_bin4 = [](int v) {
        std::string s;
        for (int i = 3; i >= 0; --i) s.push_back(((v >> i) & 1) ? '1' : '0');
        return s;
    };

    mjson::Value headers = mjson::Value::make_array();
    headers.push("Cycle"); headers.push("방향"); headers.push("Q[3:0]"); headers.push("10진수"); headers.push("RCO");

    mjson::Value rows = mjson::Value::make_array();
    mjson::Value wf_labels = mjson::Value::make_array();
    wf_labels.push("CLK"); wf_labels.push("Q0"); wf_labels.push("Q1"); wf_labels.push("Q2"); wf_labels.push("Q3"); wf_labels.push("RCO");

    mjson::Value wf_data = mjson::Value::make_array();
    for (int ch = 0; ch < 6; ++ch) wf_data.push(mjson::Value::make_array());

    int cnt = q_init;
    for (int cyc = 0; cyc < 8; ++cyc) {
        int rco = (dir == "UP") ? (cnt == 15 ? 1 : 0) : (cnt == 0 ? 1 : 0);
        int cnt_next = (dir == "UP") ? ((cnt + 1) & 0xF) : ((cnt - 1 + 16) & 0xF);
        int rco_next = (dir == "UP") ? (cnt_next == 15 ? 1 : 0) : (cnt_next == 0 ? 1 : 0);

        mjson::Value r = mjson::Value::make_array();
        r.push("T" + std::to_string(cyc));
        r.push(dir);
        r.push(to_bin4(cnt));
        r.push(std::to_string(cnt));
        r.push(std::to_string(rco));
        rows.push(r);

        for (int half = 0; half < 2; ++half) {
            int c_disp = (half == 0) ? cnt : cnt_next;
            int r_disp = (half == 0) ? rco : rco_next;
            wf_data.arr_val[0].push(half == 0 ? 0 : 1); // Rising edge (0 -> 1)
            wf_data.arr_val[1].push(c_disp & 1);
            wf_data.arr_val[2].push((c_disp >> 1) & 1);
            wf_data.arr_val[3].push((c_disp >> 2) & 1);
            wf_data.arr_val[4].push((c_disp >> 3) & 1);
            wf_data.arr_val[5].push(r_disp);
        }

        cnt = cnt_next;
    }

    mjson::Value out = mjson::Value::make_object();
    out.set("status", "ok");
    out.set("circuit_type", "counter4");
    out.set("expression", (dir == "UP") ? "Q(t+1) = (Q(t) + 1) mod 16" : "Q(t+1) = (Q(t) - 1) mod 16");
    out.set("gate_count", 23);
    out.set("tpd_max_ns", tpd_max);
    out.set("fmax_mhz", fmax_mhz);
    out.set("active_output", dir + " 카운터 (초기값=" + std::to_string(q_init) + ", 동작=" + std::to_string(static_cast<int>(f_clk_mhz)) + "MHz)");
    out.set("table_headers", headers);
    out.set("table_rows", rows);
    out.set("wf_labels", wf_labels);
    out.set("wf_data", wf_data);
    return out;
}

// -----------------------------------------------------------------------------
// Extensible Dispatcher Registry
// -----------------------------------------------------------------------------
mjson::Value solve(const mjson::Value& req) {
    static const std::map<std::string, std::function<mjson::Value(const mjson::Value&)>> registry = {
        {"rca4", solve_rca4},
        {"mul2", solve_mul2},
        {"mux4", solve_mux_tree},
        {"mux_tree", solve_mux_tree},
        {"kmap", solve_kmap},
        {"ff", solve_ff},
        {"counter4", solve_counter4}
    };

    std::string ctype = req.get_str("circuit_type", "rca4");
    auto it = registry.find(ctype);
    if (it != registry.end()) {
        return it->second(req);
    }

    mjson::Value fallback = mjson::Value::make_object();
    fallback.set("status", "ok");
    fallback.set("circuit_type", ctype);
    fallback.set("expression", "확장 슬롯 모듈 (" + ctype + ")");
    fallback.set("gate_count", 0);
    fallback.set("tpd_max_ns", 1.0);
    fallback.set("fmax_mhz", 1000.0);
    fallback.set("active_output", "확장 모듈 준비 완료");
    fallback.set("table_headers", mjson::Value::make_array());
    fallback.set("table_rows", mjson::Value::make_array());
    fallback.set("wf_labels", mjson::Value::make_array());
    fallback.set("wf_data", mjson::Value::make_array());
    return fallback;
}

} // namespace digital
