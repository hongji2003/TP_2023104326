#include "digital_solver.h"
#include <vector>
#include <string>
#include <algorithm>
#include <set>
#include <map>
#include <functional>
#include <cmath>
#include <sstream>
#include <iomanip>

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
// Extended Digital Circuits (5 Additional Modules: CLA, ALU, ShiftReg, FSM, Ring/Johnson)
// -----------------------------------------------------------------------------
mjson::Value solve_cla4(const mjson::Value& req) {
    int A = req.get_int("A", 5) & 0xF;
    int B = req.get_int("B", 3) & 0xF;
    int Cin = req.get_int("Cin", 0) & 0x1;

    double tpd_xor = std::max(0.1, req.get_num("tpd_xor", 2.5));
    double tpd_and = std::max(0.1, req.get_num("tpd_and", 1.5));
    double tpd_or  = std::max(0.1, req.get_num("tpd_or", 1.5));

    auto eval_cla = [](int av, int bv, int c0, int p[4], int g[4], int c[5], int s[4]) -> int {
        for (int i = 0; i < 4; ++i) {
            int ai = (av >> i) & 1;
            int bi = (bv >> i) & 1;
            p[i] = ai ^ bi;
            g[i] = ai & bi;
        }
        c[0] = c0;
        c[1] = g[0] | (p[0] & c0);
        c[2] = g[1] | (p[1] & g[0]) | (p[1] & p[0] & c0);
        c[3] = g[2] | (p[2] & g[1]) | (p[2] & p[1] & g[0]) | (p[2] & p[1] & p[0] & c0);
        c[4] = g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1]) | (p[3] & p[2] & p[1] & g[0]) |
               (p[3] & p[2] & p[1] & p[0] & c0);
        int s_val = 0;
        for (int i = 0; i < 4; ++i) {
            s[i] = p[i] ^ c[i];
            s_val |= (s[i] << i);
        }
        return s_val;
    };

    auto to_bin4 = [](int v) {
        std::string str;
        for (int i = 3; i >= 0; --i) str.push_back(((v >> i) & 1) ? '1' : '0');
        return str;
    };

    int p[4], g[4], c[5], s[4];
    int s_val = eval_cla(A, B, Cin, p, g, c, s);
    int cout_bit = c[4];
    int total_val = A + B + Cin;

    int gate_count = 26;
    double tpd_cla = std::max(tpd_xor, tpd_and) + (tpd_and + tpd_or) + tpd_xor;
    double tpd_rca = tpd_xor + 4.0 * (tpd_and + tpd_or);
    double speedup = tpd_rca / std::max(0.1, tpd_cla);

    std::ostringstream expr_ss;
    expr_ss << std::fixed << std::setprecision(2)
            << "Ci+1 = Gi + Pi·Ci (병렬 2단 예측)  |  RCA 대비 " << speedup << "배 빠름";

    mjson::Value headers = mjson::Value::make_array();
    headers.push("Bit"); headers.push("Ai"); headers.push("Bi");
    headers.push("Pi(⊕)"); headers.push("Gi(·)"); headers.push("Ci(예측)");
    headers.push("Si"); headers.push("C_out");

    mjson::Value rows = mjson::Value::make_array();
    for (int i = 0; i < 4; ++i) {
        mjson::Value r = mjson::Value::make_array();
        r.push("Bit " + std::to_string(i));
        r.push(std::to_string((A >> i) & 1));
        r.push(std::to_string((B >> i) & 1));
        r.push(std::to_string(p[i]));
        r.push(std::to_string(g[i]));
        r.push(std::to_string(c[i]));
        r.push(std::to_string(s[i]));
        r.push(std::to_string(c[i + 1]));
        rows.push(r);
    }
    {
        mjson::Value r = mjson::Value::make_array();
        r.push("합계"); r.push(to_bin4(A)); r.push(to_bin4(B));
        r.push("-"); r.push("-"); r.push("Cin=" + std::to_string(Cin));
        r.push(to_bin4(s_val) + "(" + std::to_string(s_val) + ")");
        r.push("Cout=" + std::to_string(cout_bit));
        rows.push(r);
    }

    const int test_vecs[8][3] = {
        {A, B, Cin}, {A, B, Cin ^ 1}, {0xF, 0x0, 1}, {0x7, 0x1, 0},
        {0xA, 0x5, 1}, {0x9, 0x6, 0}, {0xC, 0x4, 0}, {0xF, 0xF, 1}
    };
    const char* xlbls[8] = {"현재", "Cin반전", "F+0+1", "7+1", "A+5+1", "9+6", "C+4", "F+F+1"};

    mjson::Value wf_labels = mjson::Value::make_array();
    wf_labels.push("Cin"); wf_labels.push("C1"); wf_labels.push("C2");
    wf_labels.push("C3"); wf_labels.push("S0"); wf_labels.push("Cout");

    mjson::Value wf_data = mjson::Value::make_array();
    for (int ch = 0; ch < 6; ++ch) wf_data.push(mjson::Value::make_array());
    mjson::Value wf_xlabels = mjson::Value::make_array();

    for (int k = 0; k < 8; ++k) {
        int tp[4], tg[4], tc[5], ts[4];
        eval_cla(test_vecs[k][0], test_vecs[k][1], test_vecs[k][2], tp, tg, tc, ts);
        wf_data.arr_val[0].push(test_vecs[k][2]);
        wf_data.arr_val[1].push(tc[1]);
        wf_data.arr_val[2].push(tc[2]);
        wf_data.arr_val[3].push(tc[3]);
        wf_data.arr_val[4].push(ts[0]);
        wf_data.arr_val[5].push(tc[4]);
        wf_xlabels.push(std::string(xlbls[k]));
    }

    mjson::Value cla_p = mjson::Value::make_array();
    mjson::Value cla_g = mjson::Value::make_array();
    mjson::Value cla_c = mjson::Value::make_array();
    mjson::Value cla_s = mjson::Value::make_array();
    for (int i = 0; i < 4; ++i) { cla_p.push(p[i]); cla_g.push(g[i]); cla_s.push(s[i]); }
    for (int i = 0; i < 5; ++i) cla_c.push(c[i]);

    mjson::Value out = mjson::Value::make_object();
    out.set("status", "ok");
    out.set("circuit_type", "cla4");
    out.set("expression", expr_ss.str());
    out.set("active_output", std::to_string(A) + " + " + std::to_string(B) + " + " +
            std::to_string(Cin) + " = " + std::to_string(total_val) +
            " (S=" + to_bin4(s_val) + ", Cout=" + std::to_string(cout_bit) + ")");
    out.set("gate_count", gate_count);
    out.set("tpd_max_ns", tpd_cla);
    out.set("fmax_mhz", 1000.0 / tpd_cla);
    out.set("cout_val", cout_bit);
    out.set("sum_val", s_val);
    out.set("cla_c", cla_c);
    out.set("cla_p", cla_p);
    out.set("cla_g", cla_g);
    out.set("cla_s", cla_s);
    out.set("table_headers", headers);
    out.set("table_rows", rows);
    out.set("wf_labels", wf_labels);
    out.set("wf_data", wf_data);
    out.set("wf_xlabels", wf_xlabels);
    return out;
}

mjson::Value solve_alu4(const mjson::Value& req) {
    int A = req.get_int("A", 5) & 0xF;
    int B = req.get_int("B", 3) & 0xF;
    std::string op_str = req.get_str("alu_op", "ADD (000)");

    double tpd_not = std::max(0.1, req.get_num("tpd_not", 1.0));
    double tpd_and = std::max(0.1, req.get_num("tpd_and", 1.5));
    double tpd_or  = std::max(0.1, req.get_num("tpd_or", 1.5));
    double tpd_xor = std::max(0.1, req.get_num("tpd_xor", 2.5));

    const std::vector<std::string> ops = {
        "ADD (000)", "SUB (001)", "AND (010)", "OR  (011)", "XOR (100)", "SLT (101)"
    };
    if (std::find(ops.begin(), ops.end(), op_str) == ops.end()) {
        op_str = "ADD (000)";
    }

    struct AluRes {
        int y, z, n, c, v;
        std::string expr;
        int op_bits[3];
    };

    auto eval_alu = [](int av, int bv, const std::string& op_name) -> AluRes {
        AluRes r{0, 0, 0, 0, 0, "", {0, 0, 0}};
        int a_s = (av >= 8) ? (av - 16) : av;
        int b_s = (bv >= 8) ? (bv - 16) : bv;
        if (op_name.rfind("ADD", 0) == 0) {
            int full = av + bv;
            r.y = full & 0xF;
            r.c = (full >> 4) & 1;
            r.v = ((~(av ^ bv) & (av ^ r.y)) >> 3) & 1;
            r.expr = "Y = A + B";
            r.op_bits[0] = 0; r.op_bits[1] = 0; r.op_bits[2] = 0;
        } else if (op_name.rfind("SUB", 0) == 0) {
            int b_inv = (~bv) & 0xF;
            int full = av + b_inv + 1;
            r.y = full & 0xF;
            r.c = (full >> 4) & 1;
            r.v = (((av ^ bv) & (av ^ r.y)) >> 3) & 1;
            r.expr = "Y = A - B = A + B' + 1";
            r.op_bits[0] = 0; r.op_bits[1] = 0; r.op_bits[2] = 1;
        } else if (op_name.rfind("AND", 0) == 0) {
            r.y = av & bv;
            r.expr = "Y = A & B";
            r.op_bits[0] = 0; r.op_bits[1] = 1; r.op_bits[2] = 0;
        } else if (op_name.rfind("OR", 0) == 0) {
            r.y = av | bv;
            r.expr = "Y = A | B";
            r.op_bits[0] = 0; r.op_bits[1] = 1; r.op_bits[2] = 1;
        } else if (op_name.rfind("XOR", 0) == 0) {
            r.y = av ^ bv;
            r.expr = "Y = A ⊕ B";
            r.op_bits[0] = 1; r.op_bits[1] = 0; r.op_bits[2] = 0;
        } else {
            r.y = (a_s < b_s) ? 1 : 0;
            r.expr = "Y = (A_signed < B_signed) ? 1 : 0";
            r.op_bits[0] = 1; r.op_bits[1] = 0; r.op_bits[2] = 1;
        }
        r.z = (r.y == 0) ? 1 : 0;
        r.n = (r.y >> 3) & 1;
        return r;
    };

    auto to_bin4 = [](int v) {
        std::string str;
        for (int i = 3; i >= 0; --i) str.push_back(((v >> i) & 1) ? '1' : '0');
        return str;
    };

    auto short_op = [](const std::string& s) {
        size_t sp = s.find(' ');
        return (sp == std::string::npos) ? s : s.substr(0, sp);
    };

    AluRes cur = eval_alu(A, B, op_str);
    int gate_count = 66;
    double tpd_alu = tpd_not + 3.0 * (tpd_and + tpd_or) + 2.0 * tpd_xor;

    mjson::Value headers = mjson::Value::make_array();
    headers.push("Opcode"); headers.push("연산"); headers.push("결과 Y(2진)");
    headers.push("10진수"); headers.push("Z"); headers.push("C"); headers.push("V");

    mjson::Value rows = mjson::Value::make_array();
    for (const auto& op_opt : ops) {
        AluRes ar = eval_alu(A, B, op_opt);
        size_t lp = op_opt.find('(');
        size_t rp = op_opt.find(')');
        std::string code_str = (lp != std::string::npos && rp != std::string::npos)
            ? op_opt.substr(lp + 1, rp - lp - 1) : "000";
        std::string mark = (op_opt == op_str) ? "▶ " : "";
        mjson::Value r = mjson::Value::make_array();
        r.push(mark + code_str);
        r.push(short_op(op_opt));
        r.push(to_bin4(ar.y));
        r.push(std::to_string(ar.y));
        r.push(std::to_string(ar.z));
        r.push(std::to_string(ar.c));
        r.push(std::to_string(ar.v));
        rows.push(r);
    }

    std::vector<std::string> sweep_ops;
    sweep_ops.push_back(op_str);
    for (const auto& op_opt : ops) sweep_ops.push_back(op_opt);

    mjson::Value wf_labels = mjson::Value::make_array();
    wf_labels.push("Op2"); wf_labels.push("Op1"); wf_labels.push("Op0");
    wf_labels.push("Y3"); wf_labels.push("Y2"); wf_labels.push("Y1");
    wf_labels.push("Y0"); wf_labels.push("Z(Zero)");

    mjson::Value wf_data = mjson::Value::make_array();
    for (int ch = 0; ch < 8; ++ch) wf_data.push(mjson::Value::make_array());
    for (const auto& op_i : sweep_ops) {
        AluRes ar = eval_alu(A, B, op_i);
        wf_data.arr_val[0].push(ar.op_bits[0]);
        wf_data.arr_val[1].push(ar.op_bits[1]);
        wf_data.arr_val[2].push(ar.op_bits[2]);
        wf_data.arr_val[3].push((ar.y >> 3) & 1);
        wf_data.arr_val[4].push((ar.y >> 2) & 1);
        wf_data.arr_val[5].push((ar.y >> 1) & 1);
        wf_data.arr_val[6].push(ar.y & 1);
        wf_data.arr_val[7].push(ar.z);
    }

    mjson::Value wf_xlabels = mjson::Value::make_array();
    wf_xlabels.push("현재\n(" + short_op(op_str) + ")");
    wf_xlabels.push("ADD"); wf_xlabels.push("SUB"); wf_xlabels.push("AND");
    wf_xlabels.push("OR"); wf_xlabels.push("XOR"); wf_xlabels.push("SLT");

    mjson::Value flags = mjson::Value::make_object();
    flags.set("Z", cur.z); flags.set("N", cur.n); flags.set("C", cur.c); flags.set("V", cur.v);

    mjson::Value out = mjson::Value::make_object();
    out.set("status", "ok");
    out.set("circuit_type", "alu4");
    out.set("expression", op_str + ": " + cur.expr);
    out.set("active_output", "Y=" + to_bin4(cur.y) + " (" + std::to_string(cur.y) +
            ")  [Z=" + std::to_string(cur.z) + ", N=" + std::to_string(cur.n) +
            ", C=" + std::to_string(cur.c) + ", V=" + std::to_string(cur.v) + "]");
    out.set("gate_count", gate_count);
    out.set("tpd_max_ns", tpd_alu);
    out.set("fmax_mhz", 1000.0 / tpd_alu);
    out.set("alu_y", cur.y);
    out.set("alu_flags", flags);
    out.set("table_headers", headers);
    out.set("table_rows", rows);
    out.set("wf_labels", wf_labels);
    out.set("wf_data", wf_data);
    out.set("wf_xlabels", wf_xlabels);
    return out;
}

mjson::Value solve_shiftreg(const mjson::Value& req) {
    std::string mode = req.get_str("sr_mode", "SIPO (직렬→병렬)");
    std::string sdir = req.get_str("sr_dir", "RIGHT (우측 →)");
    bool is_right = (sdir.rfind("RIGHT", 0) == 0);
    bool is_piso  = (mode.rfind("PISO", 0) == 0);
    int pload = req.get_int("sr_pload", 13) & 0xF;
    double f_clk = std::max(0.1, req.get_num("f_clk_mhz", 50.0));

    double t_cq    = std::max(0.1, req.get_num("t_cq", 2.0));
    double t_setup = std::max(0.1, req.get_num("t_setup", 1.5));
    double tpd_and = std::max(0.1, req.get_num("tpd_and", 1.5));
    double tpd_or  = std::max(0.1, req.get_num("tpd_or", 1.5));

    int sr_in[8] = {1, 0, 1, 1, 0, 1, 0, 0};
    if (req.has("sr_in_bits") && req.get("sr_in_bits").type == mjson::Value::Type::Array) {
        const auto& arr = req.get("sr_in_bits").arr_val;
        for (int i = 0; i < 8 && i < static_cast<int>(arr.size()); ++i) {
            sr_in[i] = static_cast<int>(arr[i].num_val) & 1;
        }
    }

    int q[4] = {0, 0, 0, 0};
    if (is_piso) {
        for (int i = 0; i < 4; ++i) q[i] = (pload >> (3 - i)) & 1;
    }

    mjson::Value headers = mjson::Value::make_array();
    headers.push("Cycle"); headers.push("Sin"); headers.push("Q3");
    headers.push("Q2"); headers.push("Q1"); headers.push("Q0");
    headers.push("Q[3:0]"); headers.push("Sout");

    mjson::Value rows = mjson::Value::make_array();
    mjson::Value wf_labels = mjson::Value::make_array();
    wf_labels.push("CLK"); wf_labels.push("Sin"); wf_labels.push("Q3");
    wf_labels.push("Q2"); wf_labels.push("Q1"); wf_labels.push("Q0"); wf_labels.push("Sout");

    mjson::Value wf_data = mjson::Value::make_array();
    for (int ch = 0; ch < 7; ++ch) wf_data.push(mjson::Value::make_array());

    for (int cyc = 0; cyc < 8; ++cyc) {
        int sin_bit = is_piso ? 0 : (sr_in[cyc] & 1);
        int sout_before = is_right ? q[3] : q[0];
        if (cyc == 0 && is_piso) {
            mjson::Value r = mjson::Value::make_array();
            r.push("0(Load)"); r.push("-");
            for (int i = 0; i < 4; ++i) r.push(std::to_string(q[i]));
            r.push(std::to_string(q[0]) + std::to_string(q[1]) + std::to_string(q[2]) + std::to_string(q[3]));
            r.push(std::to_string(sout_before));
            rows.push(r);
            for (int half = 0; half < 2; ++half) {
                wf_data.arr_val[0].push(half);
                wf_data.arr_val[1].push(0);
                wf_data.arr_val[2].push(q[0]);
                wf_data.arr_val[3].push(q[1]);
                wf_data.arr_val[4].push(q[2]);
                wf_data.arr_val[5].push(q[3]);
                wf_data.arr_val[6].push(sout_before);
            }
            continue;
        }

        int q_next[4];
        int sout_after;
        if (is_right) {
            q_next[0] = sin_bit; q_next[1] = q[0]; q_next[2] = q[1]; q_next[3] = q[2];
            sout_after = q_next[3];
        } else {
            q_next[0] = q[1]; q_next[1] = q[2]; q_next[2] = q[3]; q_next[3] = sin_bit;
            sout_after = q_next[0];
        }

        wf_data.arr_val[0].push(0); wf_data.arr_val[0].push(1);
        wf_data.arr_val[1].push(sin_bit); wf_data.arr_val[1].push(sin_bit);
        wf_data.arr_val[2].push(q[0]); wf_data.arr_val[2].push(q_next[0]);
        wf_data.arr_val[3].push(q[1]); wf_data.arr_val[3].push(q_next[1]);
        wf_data.arr_val[4].push(q[2]); wf_data.arr_val[4].push(q_next[2]);
        wf_data.arr_val[5].push(q[3]); wf_data.arr_val[5].push(q_next[3]);
        wf_data.arr_val[6].push(sout_before); wf_data.arr_val[6].push(sout_after);

        for (int i = 0; i < 4; ++i) q[i] = q_next[i];
        mjson::Value r = mjson::Value::make_array();
        r.push(std::to_string(cyc));
        r.push(std::to_string(sin_bit));
        for (int i = 0; i < 4; ++i) r.push(std::to_string(q[i]));
        r.push(std::to_string(q[0]) + std::to_string(q[1]) + std::to_string(q[2]) + std::to_string(q[3]));
        r.push(std::to_string(sout_after));
        rows.push(r);
    }

    int gate_count = is_piso ? 32 : 20;
    double tpd_sr = t_cq + (is_piso ? (tpd_and + tpd_or) : 0.0) + t_setup;
    double fmax_mhz = 1000.0 / tpd_sr;
    std::string dir_expr = is_right ? "Q[3:0] <= {Sin, Q[3:1]}" : "Q[3:0] <= {Q[2:0], Sin}";
    std::string timing_note = (f_clk <= fmax_mhz) ? "OK" : "⚠ Timing Violation";
    int sout_final = is_right ? q[3] : q[0];

    mjson::Value sr_q = mjson::Value::make_array();
    for (int i = 0; i < 4; ++i) sr_q.push(q[i]);

    mjson::Value out = mjson::Value::make_object();
    out.set("status", "ok");
    out.set("circuit_type", "shiftreg");
    out.set("expression", mode + " | " + dir_expr);
    out.set("active_output", "최종 Q[3:0]=" + std::to_string(q[0]) + std::to_string(q[1]) +
            std::to_string(q[2]) + std::to_string(q[3]) + ", Sout=" + std::to_string(sout_final) +
            " (" + timing_note + ")");
    out.set("gate_count", gate_count);
    out.set("tpd_max_ns", tpd_sr);
    out.set("fmax_mhz", fmax_mhz);
    out.set("sr_q", sr_q);
    out.set("sr_sout", sout_final);
    out.set("table_headers", headers);
    out.set("table_rows", rows);
    out.set("wf_labels", wf_labels);
    out.set("wf_data", wf_data);
    return out;
}

mjson::Value solve_fsm1011(const mjson::Value& req) {
    std::string fsm_type = req.get_str("fsm_type", "Mealy (상태+입력)");
    bool is_mealy = (fsm_type.rfind("Mealy", 0) == 0);
    std::string ov_str = req.get_str("fsm_overlap", "중첩 허용 (Overlap)");
    bool is_overlap = (ov_str.find("Non-Overlap") == std::string::npos && ov_str.find("비중첩") == std::string::npos);
    double f_clk = std::max(0.1, req.get_num("f_clk_mhz", 50.0));

    double t_cq    = std::max(0.1, req.get_num("t_cq", 2.0));
    double t_setup = std::max(0.1, req.get_num("t_setup", 1.5));
    double t_comb  = std::max(0.1, req.get_num("t_comb", 3.5));
    double tpd_and = std::max(0.1, req.get_num("tpd_and", 1.5));

    int seq[10] = {1, 0, 1, 1, 0, 1, 1, 0, 1, 1};
    if (req.has("fsm_in_bits") && req.get("fsm_in_bits").type == mjson::Value::Type::Array) {
        const auto& arr = req.get("fsm_in_bits").arr_val;
        for (int i = 0; i < 10 && i < static_cast<int>(arr.size()); ++i) {
            seq[i] = static_cast<int>(arr[i].num_val) & 1;
        }
    }

    auto step_mealy = [&](int st, int x, int& nxt, int& z) {
        z = 0;
        if (st == 0) nxt = (x == 1) ? 1 : 0;
        else if (st == 1) nxt = (x == 1) ? 1 : 2;
        else if (st == 2) nxt = (x == 1) ? 3 : 0;
        else { // st == 3 ("101")
            if (x == 1) { nxt = is_overlap ? 1 : 0; z = 1; }
            else nxt = 2;
        }
    };

    auto step_moore = [&](int st, int x) -> int {
        if (st == 0) return (x == 1) ? 1 : 0;
        if (st == 1) return (x == 1) ? 1 : 2;
        if (st == 2) return (x == 1) ? 3 : 0;
        if (st == 3) return (x == 1) ? 4 : 2;
        // st == 4 ("1011", Z=1)
        if (is_overlap) return (x == 1) ? 1 : 2;
        return (x == 1) ? 1 : 0;
    };

    int st_mealy = 0, st_moore = 0;
    int mealy_hits = 0, moore_hits = 0;

    mjson::Value headers = mjson::Value::make_array();
    headers.push("Cycle"); headers.push("입력 X"); headers.push("현재 상태");
    headers.push("다음 상태"); headers.push("Mealy Z"); headers.push("Moore Z"); headers.push("검출");

    mjson::Value rows = mjson::Value::make_array();
    mjson::Value wf_labels = mjson::Value::make_array();
    wf_labels.push("CLK"); wf_labels.push("입력 X");
    if (is_mealy) { wf_labels.push("Z_Moore"); wf_labels.push("Z_Mealy"); }
    else          { wf_labels.push("Z_Mealy"); wf_labels.push("Z_Moore"); }

    mjson::Value wf_data = mjson::Value::make_array();
    for (int ch = 0; ch < 4; ++ch) wf_data.push(mjson::Value::make_array());
    mjson::Value hit_cycles = mjson::Value::make_array();

    std::string seq_str;
    for (int cyc = 0; cyc < 10; ++cyc) {
        int x = seq[cyc] & 1;
        seq_str.push_back(x ? '1' : '0');
        int nxt_m = 0, z_m = 0;
        step_mealy(st_mealy, x, nxt_m, z_m);
        int nxt_o = step_moore(st_moore, x);
        int z_o_cur = (st_moore == 4) ? 1 : 0;
        int z_o_nxt = (nxt_o == 4) ? 1 : 0;

        if (z_m == 1) ++mealy_hits;
        if (z_o_nxt == 1) ++moore_hits;

        std::string cur_lbl = "S" + std::to_string(is_mealy ? st_mealy : st_moore);
        std::string nxt_lbl = "S" + std::to_string(is_mealy ? nxt_m : nxt_o);
        bool active_hit = is_mealy ? (z_m == 1) : (z_o_nxt == 1);
        if (active_hit) hit_cycles.push(cyc);

        mjson::Value r = mjson::Value::make_array();
        r.push(std::to_string(cyc)); r.push(std::to_string(x));
        r.push(cur_lbl); r.push(nxt_lbl);
        r.push(std::to_string(z_m)); r.push(std::to_string(z_o_nxt));
        r.push(active_hit ? "★ 검출!" : "-");
        rows.push(r);

        wf_data.arr_val[0].push(0); wf_data.arr_val[0].push(1);
        wf_data.arr_val[1].push(x); wf_data.arr_val[1].push(x);
        if (is_mealy) {
            wf_data.arr_val[2].push(z_o_cur); wf_data.arr_val[2].push(z_o_nxt);
            wf_data.arr_val[3].push(z_m); wf_data.arr_val[3].push(z_m);
        } else {
            wf_data.arr_val[2].push(z_m); wf_data.arr_val[2].push(z_m);
            wf_data.arr_val[3].push(z_o_cur); wf_data.arr_val[3].push(z_o_nxt);
        }

        st_mealy = nxt_m;
        st_moore = nxt_o;
    }

    int gate_count = is_mealy ? 14 : 19;
    double tpd_fsm = t_cq + t_comb + (is_mealy ? tpd_and : 0.0) + t_setup;
    double fmax_mhz = 1000.0 / tpd_fsm;
    int n_hits = is_mealy ? mealy_hits : moore_hits;
    std::string timing_note = (f_clk <= fmax_mhz) ? "OK" : "⚠ Timing Violation";

    mjson::Value out = mjson::Value::make_object();
    out.set("status", "ok");
    out.set("circuit_type", "fsm1011");
    out.set("expression", std::string("Target='1011' | ") +
            (is_mealy ? "Mealy (4상태, 즉시 출력)" : "Moore (5상태, 1클록 지연 출력)") +
            " | " + (is_overlap ? "중첩" : "비중첩"));
    out.set("active_output", "입력 '" + seq_str + "' → 총 " + std::to_string(n_hits) +
            "회 검출 (Mealy:" + std::to_string(mealy_hits) + ", Moore:" + std::to_string(moore_hits) +
            ") [" + timing_note + "]");
    out.set("gate_count", gate_count);
    out.set("tpd_max_ns", tpd_fsm);
    out.set("fmax_mhz", fmax_mhz);
    out.set("fsm_is_mealy", is_mealy);
    out.set("fsm_is_overlap", is_overlap);
    out.set("fsm_last_state", is_mealy ? st_mealy : st_moore);
    out.set("fsm_hits", n_hits);
    out.set("fsm_hit_cycles", hit_cycles);
    out.set("table_headers", headers);
    out.set("table_rows", rows);
    out.set("wf_labels", wf_labels);
    out.set("wf_data", wf_data);
    return out;
}

mjson::Value solve_ring_johnson(const mjson::Value& req) {
    std::string mode = req.get_str("rj_mode", "Johnson (8상태)");
    bool is_johnson = (mode.rfind("Johnson", 0) == 0);
    double f_clk = std::max(0.1, req.get_num("f_clk_mhz", 50.0));
    int init_val = req.get_int("rj_init", is_johnson ? 0 : 8) & 0xF;
    if (!is_johnson && init_val == 0) init_val = 8;

    double t_cq    = std::max(0.1, req.get_num("t_cq", 2.0));
    double t_setup = std::max(0.1, req.get_num("t_setup", 1.5));
    double tpd_not = std::max(0.1, req.get_num("tpd_not", 1.0));

    int q[4];
    for (int i = 0; i < 4; ++i) q[i] = (init_val >> (3 - i)) & 1;

    mjson::Value headers = mjson::Value::make_array();
    headers.push("Cycle"); headers.push("Q3"); headers.push("Q2");
    headers.push("Q1"); headers.push("Q0"); headers.push("상태(2진)"); headers.push("디코드/특징");

    mjson::Value rows = mjson::Value::make_array();
    mjson::Value wf_labels = mjson::Value::make_array();
    wf_labels.push("CLK"); wf_labels.push("Q3"); wf_labels.push("Q2");
    wf_labels.push("Q1"); wf_labels.push("Q0");

    mjson::Value wf_data = mjson::Value::make_array();
    for (int ch = 0; ch < 5; ++ch) wf_data.push(mjson::Value::make_array());

    std::set<std::string> seen_states;
    for (int cyc = 0; cyc < 9; ++cyc) {
        std::string state_str = std::to_string(q[0]) + std::to_string(q[1]) +
                                std::to_string(q[2]) + std::to_string(q[3]);
        seen_states.insert(state_str);
        std::string desc;
        if (is_johnson) {
            desc = "State " + std::to_string(cyc % 8) + " (2N=8)";
        } else {
            int ones_cnt = 0, last_hot = -1;
            for (int i = 0; i < 4; ++i) {
                if (q[i] == 1) { ++ones_cnt; last_hot = 3 - i; }
            }
            desc = (ones_cnt == 1) ? ("One-Hot Q" + std::to_string(last_hot))
                                   : ("Custom (" + std::to_string(ones_cnt) + "b)");
        }
        mjson::Value r = mjson::Value::make_array();
        r.push(std::to_string(cyc));
        for (int i = 0; i < 4; ++i) r.push(std::to_string(q[i]));
        r.push(state_str); r.push(desc);
        rows.push(r);

        int fb = is_johnson ? (1 - q[3]) : q[3];
        int q_next[4] = {fb, q[0], q[1], q[2]};
        if (cyc < 8) {
            wf_data.arr_val[0].push(0); wf_data.arr_val[0].push(1);
            wf_data.arr_val[1].push(q[0]); wf_data.arr_val[1].push(q_next[0]);
            wf_data.arr_val[2].push(q[1]); wf_data.arr_val[2].push(q_next[1]);
            wf_data.arr_val[3].push(q[2]); wf_data.arr_val[3].push(q_next[2]);
            wf_data.arr_val[4].push(q[3]); wf_data.arr_val[4].push(q_next[3]);
            for (int i = 0; i < 4; ++i) q[i] = q_next[i];
        }
    }

    int gate_count = is_johnson ? 21 : 20;
    double tpd_rj = t_cq + (is_johnson ? tpd_not : 0.0) + t_setup;
    double fmax_mhz = 1000.0 / tpd_rj;
    std::string timing_note = (f_clk <= fmax_mhz) ? "OK" : "⚠ Timing Violation";

    mjson::Value rj_q = mjson::Value::make_array();
    for (int i = 0; i < 4; ++i) rj_q.push(q[i]);

    mjson::Value out = mjson::Value::make_object();
    out.set("status", "ok");
    out.set("circuit_type", "ring_johnson");
    out.set("expression", is_johnson
            ? "D3 = Q0', Q[2:0] <= Q[3:1] (Twisted Ring, 2N=8)"
            : "D3 = Q0, Q[2:0] <= Q[3:1] (One-Hot Ring, N=4)");
    out.set("active_output", "고유 상태 수: " + std::to_string(seen_states.size()) +
            "개 | 최종 Q[3:0]=" + std::to_string(q[0]) + std::to_string(q[1]) +
            std::to_string(q[2]) + std::to_string(q[3]) + " (" + timing_note + ")");
    out.set("gate_count", gate_count);
    out.set("tpd_max_ns", tpd_rj);
    out.set("fmax_mhz", fmax_mhz);
    out.set("rj_is_johnson", is_johnson);
    out.set("rj_q", rj_q);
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
        {"counter4", solve_counter4},
        {"cla4", solve_cla4},
        {"alu4", solve_alu4},
        {"shiftreg", solve_shiftreg},
        {"fsm1011", solve_fsm1011},
        {"ring_johnson", solve_ring_johnson}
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
