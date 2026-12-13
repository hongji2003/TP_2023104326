#define _USE_MATH_DEFINES
#include "analog_solver.h"
#include <cmath>
#include <complex>
#include <vector>
#include <algorithm>
#include <string>
#include <random>
#include <chrono>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

namespace analog {

using Complex = std::complex<double>;

// E24 Standard Decade Values
static const double E24_BASE[24] = {
    1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0,
    2.2, 2.4, 2.7, 3.0, 3.3, 3.6, 3.9, 4.3,
    4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1
};

// Realistic IC Layout Area Density Coefficients:
// High-sheet poly/N-well resistor: 18.0 um^2 / kOhm (= 0.018 um^2 / Ohm)
// MIM capacitor: 1.5 um^2 / pF (= 1.5e12 um^2 / F)
// Active Op-Amp core area: 450.0 um^2 per Op-Amp
static constexpr double K_R_AREA_OHM = 0.018;
static constexpr double K_C_AREA_F   = 1.5e12;
static constexpr double AREA_OPAMP   = 450.0;
static constexpr double V_RAIL       = 15.0; // +/- 15V OP-AMP supply rail

double snap_to_e24(double val) {
    if (val <= 0.0 || std::isnan(val) || std::isinf(val)) return 1000.0;
    double exponent = std::floor(std::log10(val));
    double decade = std::pow(10.0, exponent);

    double best = E24_BASE[0] * decade;
    double min_diff = std::abs(val - best);

    for (int d = -1; d <= 1; ++d) {
        double dec = std::pow(10.0, exponent + d);
        for (int i = 0; i < 24; ++i) {
            double cand = E24_BASE[i] * dec;
            double diff = std::abs(val - cand);
            if (diff < min_diff) {
                min_diff = diff;
                best = cand;
            }
        }
    }
    return best;
}

// Complex Gaussian Elimination with Partial Pivoting for MNA Y*V = I
std::vector<Complex> solve_linear_system(std::vector<std::vector<Complex>> A, std::vector<Complex> b) {
    int n = static_cast<int>(b.size());
    for (int i = 0; i < n; ++i) {
        int max_row = i;
        double max_val = std::abs(A[i][i]);
        for (int k = i + 1; k < n; ++k) {
            if (std::abs(A[k][i]) > max_val) {
                max_val = std::abs(A[k][i]);
                max_row = k;
            }
        }
        std::swap(A[i], A[max_row]);
        std::swap(b[i], b[max_row]);

        if (std::abs(A[i][i]) < 1e-18) A[i][i] = Complex(1e-18, 0.0);

        for (int k = i + 1; k < n; ++k) {
            Complex factor = A[k][i] / A[i][i];
            for (int j = i; j < n; ++j) {
                A[k][j] -= factor * A[i][j];
            }
            b[k] -= factor * b[i];
        }
    }

    std::vector<Complex> x(n, Complex(0.0, 0.0));
    for (int i = n - 1; i >= 0; --i) {
        Complex sum = b[i];
        for (int j = i + 1; j < n; ++j) {
            sum -= A[i][j] * x[j];
        }
        x[i] = sum / A[i][i];
    }
    return x;
}

// Non-ideal OP-AMP finite open-loop gain with single-pole roll-off (GBW = 2 MHz)
Complex opamp_aol(double freq) {
    double a0 = 1.0e5;
    double f_gbw = 2.0e6;
    double f_p = f_gbw / a0; // 20 Hz dominant pole
    return Complex(a0, 0.0) / Complex(1.0, freq / f_p);
}

struct AmpEval {
    Complex H1;      // Transfer from V1 to V_amp_out
    Complex H2;      // Transfer from V2 to V_amp_out
    Complex Zout;    // Closed-loop output impedance of AMP stage
    double gain1_ideal;
    double gain2_ideal;
};

// Solve Stage 1 (AMP) using MNA matrix with finite Rin=2MOhm, Rout=75Ohm, A_OL(jw)
AmpEval eval_amp_mna(
    const std::string& amp_type,
    const std::string& opamp_mode,
    double R1, double Rf, double Rg,
    double freq
) {
    const double Rin = 2.0e6;
    const double Rout = 75.0;
    Complex Aol = opamp_aol(freq);
    double G1 = 1.0 / std::max(1.0, R1);
    double Gf = 1.0 / std::max(1.0, Rf);
    double Gin = 1.0 / Rin;
    double Gout = 1.0 / Rout;

    AmpEval res{};

    if (amp_type == "OPAMP" && opamp_mode == "Inverting") {
        auto solve_case = [&](Complex v1_in, Complex i_test) -> Complex {
            std::vector<std::vector<Complex>> Y = {
                {G1 + Gf + Gin, -Gf},
                {-Gf + Aol * Gout, Gf + Gout}
            };
            std::vector<Complex> I = {G1 * v1_in, i_test};
            return solve_linear_system(Y, I)[1];
        };
        res.H1 = solve_case(Complex(1.0, 0.0), Complex(0.0, 0.0));
        res.H2 = Complex(0.0, 0.0);
        res.Zout = solve_case(Complex(0.0, 0.0), Complex(1.0, 0.0));
        res.gain1_ideal = -Rf / R1;
        res.gain2_ideal = 0.0;
    }
    else if (amp_type == "OPAMP" && opamp_mode == "Non-Inverting") {
        auto solve_case = [&](Complex v1_in, Complex i_test) -> Complex {
            std::vector<std::vector<Complex>> Y = {
                {G1 + Gf + Gin, -Gf},
                {-Gf + Aol * Gout, Gf + Gout}
            };
            std::vector<Complex> I = {Gin * v1_in, Aol * Gout * v1_in + i_test};
            return solve_linear_system(Y, I)[1];
        };
        res.H1 = solve_case(Complex(1.0, 0.0), Complex(0.0, 0.0));
        res.H2 = Complex(0.0, 0.0);
        res.Zout = solve_case(Complex(0.0, 0.0), Complex(1.0, 0.0));
        res.gain1_ideal = 1.0 + (Rf / R1);
        res.gain2_ideal = 0.0;
    }
    else if (amp_type == "Differential" || amp_type == "Subtractor") {
        auto solve_case = [&](Complex v1_in, Complex v2_in, Complex i_test) -> Complex {
            std::vector<std::vector<Complex>> Y = {
                {G1 + Gf + Gin, -Gin, -Gf},
                {-Gin, G1 + Gf + Gin, 0.0},
                {-Gf + Aol * Gout, -Aol * Gout, Gf + Gout}
            };
            std::vector<Complex> I = {G1 * v1_in, G1 * v2_in, i_test};
            return solve_linear_system(Y, I)[2];
        };
        res.H1 = solve_case(Complex(1.0, 0.0), Complex(0.0, 0.0), Complex(0.0, 0.0));
        res.H2 = solve_case(Complex(0.0, 0.0), Complex(1.0, 0.0), Complex(0.0, 0.0));
        res.Zout = solve_case(Complex(0.0, 0.0), Complex(0.0, 0.0), Complex(1.0, 0.0));
        res.gain1_ideal = -Rf / R1;
        res.gain2_ideal = Rf / R1;
    }
    else if (amp_type == "Summing") {
        auto solve_case = [&](Complex v1_in, Complex v2_in, Complex i_test) -> Complex {
            std::vector<std::vector<Complex>> Y = {
                {2.0 * G1 + Gf + Gin, -Gf},
                {-Gf + Aol * Gout, Gf + Gout}
            };
            std::vector<Complex> I = {G1 * (v1_in + v2_in), i_test};
            return solve_linear_system(Y, I)[1];
        };
        res.H1 = solve_case(Complex(1.0, 0.0), Complex(0.0, 0.0), Complex(0.0, 0.0));
        res.H2 = solve_case(Complex(0.0, 0.0), Complex(1.0, 0.0), Complex(0.0, 0.0));
        res.Zout = solve_case(Complex(0.0, 0.0), Complex(0.0, 0.0), Complex(1.0, 0.0));
        res.gain1_ideal = -Rf / R1;
        res.gain2_ideal = -Rf / R1;
    }
    else { // Instrumentation (3-OpAmp Topology)
        double Gg = 1.0 / std::max(1.0, Rg);
        Complex stageA_factor = Aol / (Aol + (1.0 + 2.0 * R1 / std::max(1.0, Rg)));
        double diff_gain = (1.0 + 2.0 * R1 / std::max(1.0, Rg)) * (Rf / R1);
        auto solve_case = [&](Complex v1_in, Complex v2_in, Complex i_test) -> Complex {
            Complex va1 = v1_in * stageA_factor * (1.0 + 2.0 * R1 * Gg);
            Complex va2 = v2_in * stageA_factor * (1.0 + 2.0 * R1 * Gg);
            std::vector<std::vector<Complex>> Y = {
                {G1 + Gf + Gin, -Gin, -Gf},
                {-Gin, G1 + Gf + Gin, 0.0},
                {-Gf + Aol * Gout, -Aol * Gout, Gf + Gout}
            };
            std::vector<Complex> I = {G1 * va1, G1 * va2, i_test};
            return solve_linear_system(Y, I)[2];
        };
        res.H1 = solve_case(Complex(1.0, 0.0), Complex(0.0, 0.0), Complex(0.0, 0.0));
        res.H2 = solve_case(Complex(0.0, 0.0), Complex(1.0, 0.0), Complex(0.0, 0.0));
        res.Zout = solve_case(Complex(0.0, 0.0), Complex(0.0, 0.0), Complex(1.0, 0.0));
        res.gain1_ideal = -diff_gain;
        res.gain2_ideal = diff_gain;
    }

    return res;
}

struct FilterMnaDetail {
    Complex H;          // Vout / Vin
    Complex I_in;       // Input current drawn from Stage 1 (per 1V Vin)
    Complex I_opamp;    // Filter Op-Amp output current (per 1V Vin)
    double P_res_unit;  // Resistor Joule dissipation in Filter (W per 1 V_rms^2 of Vin)
};

// Solve Stage 2 (Filter) via MNA and also extract exact resistor power & Op-Amp output current
FilterMnaDetail eval_filter_mna_detail(
    const std::string& filter_type,
    double Rf1, double Cf1,
    double Rf2, double Cf2,
    Complex Zout_amp,
    double freq
) {
    double w = 2.0 * M_PI * freq;
    Complex jw(0.0, w);
    Complex Aol = opamp_aol(freq);
    const double Rin = 2.0e6;
    const double Rout = 75.0;
    double Gin = 1.0 / Rin;
    double Gout = 1.0 / Rout;

    Complex Z_in_eff = Zout_amp + Complex(Rf1, 0.0);
    Complex Y_in_eff = Complex(1.0, 0.0) / Z_in_eff;
    Complex Y_c1 = jw * Cf1;
    Complex Y_r1 = Complex(1.0 / std::max(1.0, Rf1), 0.0);
    Complex Y_r2 = Complex(1.0 / std::max(1.0, Rf2), 0.0);
    Complex Y_c2 = jw * Cf2;

    FilterMnaDetail d{};

    if (filter_type == "LPF_1ST") {
        Complex vout = Y_in_eff / (Y_in_eff + Y_c1);
        Complex i_in = (Complex(1.0, 0.0) - vout) * Y_in_eff;
        d.H = vout;
        d.I_in = i_in;
        d.I_opamp = Complex(0.0, 0.0);
        d.P_res_unit = std::norm(i_in) * Rf1;
        return d;
    }
    else if (filter_type == "HPF_1ST") {
        Complex Z_series = (w > 1e-9)
            ? (Zout_amp + Complex(1.0, 0.0) / (jw * std::max(1e-15, Cf1)))
            : Complex(1e15, 0.0);
        Complex Y_series = Complex(1.0, 0.0) / Z_series;
        Complex vout = Y_series / (Y_series + Y_r1);
        d.H = vout;
        d.I_in = (Complex(1.0, 0.0) - vout) * Y_series;
        d.I_opamp = Complex(0.0, 0.0);
        d.P_res_unit = std::norm(vout) / Rf1;
        return d;
    }
    else if (filter_type == "BPF_1ST") {
        Complex Z_s1 = (w > 1e-9)
            ? (Zout_amp + Complex(1.0, 0.0) / (jw * std::max(1e-15, Cf1)))
            : Complex(1e15, 0.0);
        Complex Y_s1 = Complex(1.0, 0.0) / Z_s1;
        std::vector<std::vector<Complex>> Y = {
            {Y_s1 + Y_r1 + Y_r2, -Y_r2},
            {-Y_r2, Y_r2 + Y_c2}
        };
        auto V = solve_linear_system(Y, {Y_s1, Complex(0.0, 0.0)});
        d.H = V[1];
        d.I_in = (Complex(1.0, 0.0) - V[0]) * Y_s1;
        d.I_opamp = Complex(0.0, 0.0);
        d.P_res_unit = std::norm(V[0]) / Rf1 + std::norm(V[0] - V[1]) / Rf2;
        return d;
    }
    else if (filter_type == "LPF_SK") {
        // 2nd-Order Sallen-Key LPF (Unity-Gain Buffer)
        // Node 0: V0 (between Rf1, Rf2; Cf1 to Vout), Node 1: V+ (Cf2 to GND), Node 2: Vout
        std::vector<std::vector<Complex>> Y = {
            {Y_in_eff + Y_r2 + Y_c1, -Y_r2, -Y_c1},
            {-Y_r2, Y_r2 + Y_c2 + Gin, -Gin},
            {0.0, -Aol * Gout, Gout * (1.0 + Aol)}
        };
        auto V = solve_linear_system(Y, {Y_in_eff, 0.0, 0.0});
        Complex i_in = (Complex(1.0, 0.0) - V[0]) * Y_in_eff;
        Complex i_c1 = (V[2] - V[0]) * Y_c1; // current from Vout into Cf1
        d.H = V[2];
        d.I_in = i_in;
        d.I_opamp = i_c1;
        d.P_res_unit = std::norm(i_in) * Rf1 + std::norm(V[0] - V[1]) / Rf2;
        return d;
    }
    else if (filter_type == "HPF_SK") {
        // 2nd-Order Sallen-Key HPF (Unity-Gain Buffer)
        Complex Z_c1_eff = (w > 1e-9)
            ? (Zout_amp + Complex(1.0, 0.0) / (jw * std::max(1e-15, Cf1)))
            : Complex(1e15, 0.0);
        Complex Y_c1_eff = Complex(1.0, 0.0) / Z_c1_eff;
        std::vector<std::vector<Complex>> Y = {
            {Y_c1_eff + Y_c2 + Y_r1, -Y_c2, -Y_r1},
            {-Y_c2, Y_c2 + Y_r2 + Gin, -Gin},
            {0.0, -Aol * Gout, Gout * (1.0 + Aol)}
        };
        auto V = solve_linear_system(Y, {Y_c1_eff, 0.0, 0.0});
        d.H = V[2];
        d.I_in = (Complex(1.0, 0.0) - V[0]) * Y_c1_eff;
        d.I_opamp = (V[2] - V[0]) * Y_r1;
        d.P_res_unit = std::norm(V[2] - V[0]) / Rf1 + std::norm(V[1]) / Rf2;
        return d;
    }
    else if (filter_type == "LPF_MFB") {
        // TRUE 2nd-Order Multiple Feedback (MFB) LPF (Unity inverting gain -1)
        // R1=Rf1 (Vin->V0), C1=Cf1 (V0->GND), R3=Rf1 (V0->Vout), R2=Rf2 (V0->V-), C2=Cf2 (V-->Vout)
        std::vector<std::vector<Complex>> Y = {
            {Y_in_eff + Y_r1 + Y_r2 + Y_c1, -Y_r2, -Y_r1},
            {-Y_r2, Y_r2 + Y_c2 + Gin, -Y_c2},
            {-Y_r1, -Y_c2 + Aol * Gout, Y_r1 + Y_c2 + Gout}
        };
        auto V = solve_linear_system(Y, {Y_in_eff, 0.0, 0.0});
        Complex i_in = (Complex(1.0, 0.0) - V[0]) * Y_in_eff;
        Complex i_r3 = (V[2] - V[0]) * Y_r1;
        Complex i_c2 = (V[2] - V[1]) * Y_c2;
        d.H = V[2];
        d.I_in = i_in;
        d.I_opamp = i_r3 + i_c2;
        d.P_res_unit = std::norm(i_in) * Rf1 + std::norm(V[0] - V[1]) / Rf2 + std::norm(V[2] - V[0]) / Rf1;
        return d;
    }
    else if (filter_type == "HPF_MFB") {
        // TRUE 2nd-Order Multiple Feedback (MFB) HPF (Unity inverting gain -1)
        // C1=Cf1 (Vin->V0), R1=Rf1 (V0->GND), C3=Cf1 (V0->Vout), C2=Cf2 (V0->V-), R2=Rf2 (V-->Vout)
        Complex Z_c1_eff = (w > 1e-9)
            ? (Zout_amp + Complex(1.0, 0.0) / (jw * std::max(1e-15, Cf1)))
            : Complex(1e15, 0.0);
        Complex Y_c1_eff = Complex(1.0, 0.0) / Z_c1_eff;
        std::vector<std::vector<Complex>> Y = {
            {Y_c1_eff + Y_c1 + Y_c2 + Y_r1, -Y_c2, -Y_c1},
            {-Y_c2, Y_c2 + Y_r2 + Gin, -Y_r2},
            {-Y_c1, -Y_r2 + Aol * Gout, Y_c1 + Y_r2 + Gout}
        };
        auto V = solve_linear_system(Y, {Y_c1_eff, 0.0, 0.0});
        Complex i_in = (Complex(1.0, 0.0) - V[0]) * Y_c1_eff;
        Complex i_c3 = (V[2] - V[0]) * Y_c1;
        Complex i_r2 = (V[2] - V[1]) * Y_r2;
        d.H = V[2];
        d.I_in = i_in;
        d.I_opamp = i_c3 + i_r2;
        d.P_res_unit = std::norm(V[0]) / Rf1 + std::norm(V[2] - V[1]) / Rf2;
        return d;
    }
    else if (filter_type == "BPF_SK") {
        // Cascade of 2nd-Order SK HPF (Rf1, Cf1) and 2nd-Order SK LPF (Rf2, Cf2)
        double r_hp1 = Rf1 * 0.70710678;
        double r_hp2 = Rf1 * 1.41421356;
        FilterMnaDetail hp = eval_filter_mna_detail("HPF_SK", r_hp1, Cf1, r_hp2, Cf1, Zout_amp, freq);
        double c_lp1 = Cf2 * 1.41421356;
        double c_lp2 = Cf2 * 0.70710678;
        FilterMnaDetail lp = eval_filter_mna_detail("LPF_SK", Rf2, c_lp1, Rf2, c_lp2, Complex(Rout, 0.0), freq);
        d.H = hp.H * lp.H;
        d.I_in = hp.I_in;
        d.I_opamp = hp.I_opamp + hp.H * lp.I_in + hp.H * lp.I_opamp;
        d.P_res_unit = hp.P_res_unit + std::norm(hp.H) * lp.P_res_unit;
        return d;
    }
    else { // BPF_MFB
        double r_hp1 = Rf1 * 0.47140452;
        double r_hp2 = Rf1 * 2.12132034;
        FilterMnaDetail hp = eval_filter_mna_detail("HPF_MFB", r_hp1, Cf1, r_hp2, Cf1, Zout_amp, freq);
        double c_lp1 = Cf2 * 2.12132034;
        double c_lp2 = Cf2 * 0.47140452;
        FilterMnaDetail lp = eval_filter_mna_detail("LPF_MFB", Rf2, c_lp1, Rf2, c_lp2, Complex(Rout, 0.0), freq);
        d.H = hp.H * lp.H;
        d.I_in = hp.I_in;
        d.I_opamp = hp.I_opamp + hp.H * lp.I_in + hp.H * lp.I_opamp;
        d.P_res_unit = hp.P_res_unit + std::norm(hp.H) * lp.P_res_unit;
        return d;
    }
}

Complex eval_filter_mna(
    const std::string& filter_type,
    double Rf1, double Cf1,
    double Rf2, double Cf2,
    Complex Zout_amp,
    double freq
) {
    return eval_filter_mna_detail(filter_type, Rf1, Cf1, Rf2, Cf2, Zout_amp, freq).H;
}

// Helper: exact average |I_dc + I_pk * sin(wt)| for Class-AB supply current
double avg_abs_dc_ac(double i_dc, double i_pk) {
    double a = std::abs(i_dc);
    double b = std::abs(i_pk);
    if (b < 1e-15) return a;
    if (a >= b) return a;
    double theta = std::asin(a / b);
    return (2.0 / M_PI) * (a * theta + b * std::cos(theta));
}

struct PowerBreakdown {
    double p_static_uw;
    double p_res_amp_uw;
    double p_res_flt_uw;
    double p_opamp_out_uw;
    double p_total_uw;
};

struct AreaBreakdown {
    double area_opamp_um2;
    double area_res_um2;
    double area_cap_um2;
    double area_total_um2;
};

AreaBreakdown compute_area_detail(
    const std::string& amp_type,
    const std::string& filter_type,
    double R1, double Rf, double Rg,
    double Rf1, double Cf1, double Rf2, double Cf2
) {
    int n_opamps_amp = (amp_type == "Instrumentation") ? 3 : 1;
    int n_opamps_flt = (filter_type == "LPF_1ST" || filter_type == "HPF_1ST" || filter_type == "BPF_1ST")
                       ? 0
                       : ((filter_type == "BPF_SK" || filter_type == "BPF_MFB") ? 2 : 1);
    int n_opamps = n_opamps_amp + n_opamps_flt;

    // Exact AMP resistor count per schematic topology
    double r_amp = 0.0;
    if (amp_type == "OPAMP") {
        r_amp = R1 + Rf;
    } else if (amp_type == "Differential" || amp_type == "Subtractor") {
        r_amp = 2.0 * R1 + 2.0 * Rf;
    } else if (amp_type == "Summing") {
        r_amp = 2.0 * R1 + Rf;
    } else { // Instrumentation (3-OpAmp: Rg + 2*R1 buffer feedback + 2*R1 + 2*Rf diff stage)
        r_amp = Rg + 4.0 * R1 + 2.0 * Rf;
    }

    // Exact Filter R/C count per schematic topology
    double r_flt = 0.0, c_flt = 0.0;
    if (filter_type == "LPF_1ST" || filter_type == "HPF_1ST") {
        r_flt = Rf1;
        c_flt = Cf1;
    } else if (filter_type == "LPF_MFB") {
        r_flt = 2.0 * Rf1 + Rf2;
        c_flt = Cf1 + Cf2;
    } else if (filter_type == "HPF_MFB") {
        r_flt = Rf1 + Rf2;
        c_flt = 2.0 * Cf1 + Cf2;
    } else if (filter_type == "BPF_SK") {
        // 2nd-order SK HPF (0.707*Rf1, 1.414*Rf1, 2*Cf1) + 2nd-order SK LPF (2*Rf2, 1.414*Cf2, 0.707*Cf2)
        r_flt = 2.12132034 * Rf1 + 2.0 * Rf2;
        c_flt = 2.0 * Cf1 + 2.12132034 * Cf2;
    } else if (filter_type == "BPF_MFB") {
        r_flt = 2.59272486 * Rf1 + 3.0 * Rf2;
        c_flt = 3.0 * Cf1 + 2.59272486 * Cf2;
    } else { // BPF_1ST, LPF_SK, HPF_SK
        r_flt = Rf1 + Rf2;
        c_flt = Cf1 + Cf2;
    }

    AreaBreakdown ab;
    ab.area_opamp_um2 = n_opamps * AREA_OPAMP;
    ab.area_res_um2   = K_R_AREA_OHM * (r_amp + r_flt);
    ab.area_cap_um2   = K_C_AREA_F * c_flt;
    ab.area_total_um2 = ab.area_opamp_um2 + ab.area_res_um2 + ab.area_cap_um2;
    return ab;
}

double compute_area_um2(
    const std::string& amp_type,
    const std::string& filter_type,
    double R1, double Rf, double Rg,
    double Rf1, double Cf1, double Rf2, double Cf2
) {
    return compute_area_detail(amp_type, filter_type, R1, Rf, Rg, Rf1, Cf1, Rf2, Cf2).area_total_um2;
}

// Rigorous Energy-Conserved Power Calculation based on MNA Node Voltages & Complex Branch Currents
PowerBreakdown compute_power_mna(
    const std::string& amp_type,
    const std::string& opamp_mode,
    const std::string& filter_type,
    double R1, double Rf, double Rg,
    double Rf1, double Cf1, double Rf2, double Cf2,
    double v1_dc, double v1_ac, double v1_freq,
    double v2_dc, double v2_ac, double /*v2_freq*/,
    double iq_ua,
    double v_rail
) {
    int n_opamps_amp = (amp_type == "Instrumentation") ? 3 : 1;
    int n_opamps_flt = (filter_type == "LPF_1ST" || filter_type == "HPF_1ST" || filter_type == "BPF_1ST")
                       ? 0
                       : ((filter_type == "BPF_SK" || filter_type == "BPF_MFB") ? 2 : 1);
    int n_opamps = n_opamps_amp + n_opamps_flt;

    // 1. Op-Amp Quiescent (Static) Power: P_static = N_opamps * (Vdd - Vss) * Iq
    double p_static_w = n_opamps * (2.0 * v_rail) * (iq_ua * 1e-6);

    double v1_rms2 = v1_dc * v1_dc + 0.5 * v1_ac * v1_ac;
    double v2_rms2 = v2_dc * v2_dc + 0.5 * v2_ac * v2_ac;

    AmpEval ae_dc = eval_amp_mna(amp_type, opamp_mode, R1, Rf, Rg, 0.0);
    AmpEval ae_ac = eval_amp_mna(amp_type, opamp_mode, R1, Rf, Rg, v1_freq);

    double vout1_dc = std::real(ae_dc.H1) * v1_dc + std::real(ae_dc.H2) * v2_dc;
    vout1_dc = std::max(-v_rail, std::min(v_rail, vout1_dc));

    double vout1_ac_pk = std::abs(ae_ac.H1) * v1_ac + ((amp_type != "OPAMP") ? std::abs(ae_ac.H2) * v2_ac : 0.0);
    double max_swing = std::max(0.0, v_rail - std::abs(vout1_dc));
    if (vout1_ac_pk > max_swing) vout1_ac_pk = max_swing;
    double vout1_rms2 = vout1_dc * vout1_dc + 0.5 * vout1_ac_pk * vout1_ac_pk;

    // 2. Stage 1 AMP Resistor Joule Power & Exact Op-Amp Feedback Current (DC + AC)
    double p_res_amp_w = 0.0;
    double i_amp_fb_dc = 0.0;
    double i_amp_fb_pk = 0.0;
    double p_amp_deliv_fb_w = 0.0;

    if (amp_type == "OPAMP" && opamp_mode == "Non-Inverting") {
        p_res_amp_w = vout1_rms2 / (R1 + Rf);
        i_amp_fb_dc = vout1_dc / (R1 + Rf);
        i_amp_fb_pk = vout1_ac_pk / (R1 + Rf);
        p_amp_deliv_fb_w = p_res_amp_w;
    }
    else if (amp_type == "OPAMP" && opamp_mode == "Inverting") {
        p_res_amp_w = (v1_rms2 / R1) + (vout1_rms2 / Rf);
        i_amp_fb_dc = vout1_dc / Rf;
        i_amp_fb_pk = vout1_ac_pk / Rf;
        p_amp_deliv_fb_w = vout1_rms2 / Rf; // Op-Amp supplies Rf; V1 source supplies R1
    }
    else if (amp_type == "Differential" || amp_type == "Subtractor") {
        double div_k = Rf / (R1 + Rf);
        double vp_dc = div_k * v2_dc;
        double vp_ac = div_k * v2_ac;
        double p_div = v2_rms2 / (R1 + Rf);
        double dv1_dc = v1_dc - vp_dc;
        double p_r1_inv = (dv1_dc * dv1_dc + 0.5 * (v1_ac * v1_ac + vp_ac * vp_ac)) / R1;
        double dvf_dc = vout1_dc - vp_dc;
        double p_rf_inv = (dvf_dc * dvf_dc + 0.5 * (vout1_ac_pk * vout1_ac_pk + vp_ac * vp_ac)) / Rf;
        p_res_amp_w = p_div + p_r1_inv + p_rf_inv;
        i_amp_fb_dc = dvf_dc / Rf;
        i_amp_fb_pk = (vout1_ac_pk + vp_ac) / Rf;
        p_amp_deliv_fb_w = p_rf_inv;
    }
    else if (amp_type == "Summing") {
        p_res_amp_w = (v1_rms2 / R1) + (v2_rms2 / R1) + (vout1_rms2 / Rf);
        i_amp_fb_dc = vout1_dc / Rf;
        i_amp_fb_pk = vout1_ac_pk / Rf;
        p_amp_deliv_fb_w = vout1_rms2 / Rf;
    }
    else { // Instrumentation (3-OpAmp)
        double dv_in_dc = v1_dc - v2_dc;
        double dv_in_rms2 = dv_in_dc * dv_in_dc + 0.5 * (v1_ac * v1_ac + v2_ac * v2_ac);
        double i_rg_rms2 = dv_in_rms2 / (Rg * Rg);
        double p_stage_a = i_rg_rms2 * (Rg + 2.0 * R1);
        double p_stage_b = (vout1_rms2 / Rf) + (dv_in_rms2 * std::pow(1.0 + 2.0 * R1 / Rg, 2) / (R1 + Rf));
        p_res_amp_w = p_stage_a + p_stage_b;
        i_amp_fb_dc = vout1_dc / Rf + dv_in_dc / Rg;
        i_amp_fb_pk = vout1_ac_pk / Rf + std::sqrt(2.0 * i_rg_rms2);
        p_amp_deliv_fb_w = p_stage_a + (vout1_rms2 / Rf);
    }

    // 3. Stage 2 Filter Resistor Power & Exact Complex Currents from MNA (DC and AC)
    FilterMnaDetail flt_dc = eval_filter_mna_detail(filter_type, Rf1, Cf1, Rf2, Cf2, ae_dc.Zout, 0.0);
    FilterMnaDetail flt_ac = eval_filter_mna_detail(filter_type, Rf1, Cf1, Rf2, Cf2, ae_ac.Zout, v1_freq);

    double p_res_flt_w = (vout1_dc * vout1_dc) * flt_dc.P_res_unit
                       + (0.5 * vout1_ac_pk * vout1_ac_pk) * flt_ac.P_res_unit;

    // 4. Exact Class-AB Output Stage Supply Power minus Delivered Real Load Power
    // Stage 1 Op-Amp drives AMP feedback current + Filter input current (complex phasor sum!)
    double i_amp_out_dc = i_amp_fb_dc + vout1_dc * std::real(flt_dc.I_in);
    Complex i_amp_out_ac_phasor = Complex(i_amp_fb_pk, 0.0) + Complex(vout1_ac_pk, 0.0) * flt_ac.I_in;
    double i_amp_out_pk = std::abs(i_amp_out_ac_phasor);
    double p_sup_amp_out = v_rail * avg_abs_dc_ac(i_amp_out_dc, i_amp_out_pk);

    double p_deliv_amp_flt = (vout1_dc * vout1_dc) * std::real(flt_dc.I_in)
                           + (0.5 * vout1_ac_pk * vout1_ac_pk) * std::real(flt_ac.I_in);
    double p_loss_amp_out = std::max(0.0, p_sup_amp_out - (p_amp_deliv_fb_w + p_deliv_amp_flt));

    // Stage 2 Filter Op-Amp(s) drive reactive C + feedback R currents
    double p_loss_flt_out = 0.0;
    if (n_opamps_flt > 0) {
        double i_flt_out_dc = vout1_dc * std::real(flt_dc.I_opamp);
        double i_flt_out_pk = vout1_ac_pk * std::abs(flt_ac.I_opamp);
        double p_sup_flt_out = v_rail * avg_abs_dc_ac(i_flt_out_dc, i_flt_out_pk);
        double p_deliv_flt_op = (vout1_dc * vout1_dc) * std::real(flt_dc.H * std::conj(flt_dc.I_opamp))
                              + (0.5 * vout1_ac_pk * vout1_ac_pk) * std::real(flt_ac.H * std::conj(flt_ac.I_opamp));
        p_loss_flt_out = std::max(0.0, p_sup_flt_out - p_deliv_flt_op);
    }

    double p_opamp_transistor_loss_w = p_loss_amp_out + p_loss_flt_out;
    double p_total_w = p_static_w + p_res_amp_w + p_res_flt_w + p_opamp_transistor_loss_w;

    PowerBreakdown pb;
    pb.p_static_uw    = p_static_w * 1e6;
    pb.p_res_amp_uw   = p_res_amp_w * 1e6;
    pb.p_res_flt_uw   = p_res_flt_w * 1e6;
    pb.p_opamp_out_uw = p_opamp_transistor_loss_w * 1e6;
    pb.p_total_uw     = p_total_w * 1e6;
    return pb;
}

// Synthesize AMP stage E24 resistors from target gain Av and optimization priority (performance / area / power)
void synthesize_amp_spec(
    const std::string& amp_type,
    const std::string& opamp_mode,
    const std::string& opt_mode,
    double target_gain,
    double& R1_out, double& Rf_out, double& Rg_out
) {
    target_gain = std::max(0.1, std::abs(target_gain));
    double r1_min = (opt_mode == "power") ? 150e3 : ((opt_mode == "performance") ? 10e3 : 2.2e3);
    double r1_max = (opt_mode == "power") ? 470e3 : ((opt_mode == "performance") ? 47e3 : 10e3);

    double best_score = 1e30;
    double best_r1 = 10000.0, best_rf = 20000.0, best_rg = 10000.0;

    std::vector<double> r_grid;
    for (int dec = 3; dec <= 6; ++dec) {
        double scale = std::pow(10.0, dec);
        for (int i = 0; i < 24; ++i) {
            double val = E24_BASE[i] * scale;
            if (val >= r1_min && val <= r1_max) r_grid.push_back(val);
        }
    }
    if (r_grid.empty()) r_grid.push_back(10000.0);

    for (double r1 : r_grid) {
        double rf_ideal = r1 * target_gain;
        double rg_cand = r1;

        if (amp_type == "OPAMP" && opamp_mode == "Non-Inverting") {
            double ratio = std::max(0.05, target_gain - 1.0);
            rf_ideal = r1 * ratio;
        } else if (amp_type == "Instrumentation") {
            double g_stage_b = (target_gain >= 4.0) ? 2.0 : 1.0;
            rf_ideal = r1 * g_stage_b;
            double g_stage_a = std::max(1.1, target_gain / g_stage_b);
            rg_cand = snap_to_e24(2.0 * r1 / std::max(0.05, g_stage_a - 1.0));
            rg_cand = std::max(200.0, std::min(2.0e6, rg_cand));
        }

        double rf = snap_to_e24(std::max(100.0, std::min(10.0e6, rf_ideal)));

        double actual_g = 1.0;
        if (amp_type == "OPAMP" && opamp_mode == "Non-Inverting") {
            actual_g = 1.0 + rf / r1;
        } else if (amp_type == "Instrumentation") {
            actual_g = (1.0 + 2.0 * r1 / rg_cand) * (rf / r1);
        } else {
            actual_g = rf / r1;
        }

        double rel_err = std::abs(actual_g - target_gain) / target_gain;
        double score = 0.0;
        if (opt_mode == "performance") {
            // Pure gain accuracy first; tie-break toward 20 kOhm (low thermal noise & accurate matching)
            double mid_tie = std::abs(std::log10(r1) - std::log10(20000.0));
            score = rel_err * 1000.0 + mid_tie * 0.01;
        } else if (opt_mode == "power") {
            double ppa_term = (1.0 / (r1 + rf)) * 1e5;
            score = rel_err * 80.0 + ppa_term * 0.25;
        } else { // area
            double ppa_term = (r1 + rf) / 1e5;
            score = rel_err * 80.0 + ppa_term * 0.25;
        }

        if (score < best_score) {
            best_score = score;
            best_r1 = r1;
            best_rf = rf;
            best_rg = rg_cand;
        }
    }

    R1_out = best_r1;
    Rf_out = best_rf;
    Rg_out = best_rg;
}

// Synthesize Filter stage E24 R/C components via direct E24 grid optimization for Performance / Area / Power
void synthesize_filter_pole(
    const std::string& filter_type,
    const std::string& opt_mode,
    double sigma, double wd,
    double fc2_bpf,
    double& Rf1, double& Cf1, double& Rf2, double& Cf2
) {
    sigma = std::max(1.0, sigma);
    wd = std::max(0.0, wd);
    double wn = std::sqrt(sigma * sigma + wd * wd);
    double tau = 1.0 / std::max(1.0, wn);
    bool is_bpf = (filter_type == "BPF_1ST" || filter_type == "BPF_SK" || filter_type == "BPF_MFB");

    auto synth_at_r = [&](double r_base, double& oRf1, double& oCf1, double& oRf2, double& oCf2) -> double {
        if (filter_type == "LPF_1ST" || filter_type == "HPF_1ST") {
            oRf1 = r_base;
            oCf1 = snap_to_e24(1.0 / (sigma * r_base));
            oRf2 = oRf1; oCf2 = oCf1;
            double s_act = 1.0 / (oRf1 * oCf1);
            return std::abs(s_act - sigma) / sigma;
        }
        if (filter_type == "LPF_SK") {
            oRf1 = r_base; oRf2 = r_base;
            oCf1 = snap_to_e24(1.0 / (sigma * r_base));
            oCf2 = snap_to_e24(sigma / (wn * wn * r_base));
            double wn_a = 1.0 / std::sqrt(oRf1 * oRf2 * oCf1 * oCf2);
            double sig_a = 0.5 * (1.0 / oRf1 + 1.0 / oRf2) / oCf1;
            double wd_a = (sig_a < wn_a) ? std::sqrt(wn_a * wn_a - sig_a * sig_a) : 0.0;
            return std::hypot(sig_a - sigma, wd_a - wd) / wn;
        }
        if (filter_type == "HPF_SK") {
            double c_base = snap_to_e24(tau / r_base);
            oCf1 = c_base; oCf2 = c_base;
            oRf1 = snap_to_e24(std::max(100.0, sigma / (wn * wn * c_base)));
            oRf2 = snap_to_e24(std::max(100.0, 1.0 / (sigma * c_base)));
            double wn_a = 1.0 / std::sqrt(oRf1 * oRf2 * oCf1 * oCf2);
            double sig_a = 0.5 * (oCf1 + oCf2) / (oRf2 * oCf1 * oCf2);
            double wd_a = (sig_a < wn_a) ? std::sqrt(wn_a * wn_a - sig_a * sig_a) : 0.0;
            return std::hypot(sig_a - sigma, wd_a - wd) / wn;
        }
        if (filter_type == "LPF_MFB") {
            oRf1 = r_base; oRf2 = r_base;
            oCf1 = snap_to_e24(1.5 / (sigma * r_base));
            oCf2 = snap_to_e24((2.0 * sigma) / (3.0 * wn * wn * r_base));
            double wn_a = 1.0 / std::sqrt(oRf1 * oRf2 * oCf1 * oCf2);
            double sig_a = 0.5 * (2.0 / oRf1 + 1.0 / oRf2) / oCf1;
            double wd_a = (sig_a < wn_a) ? std::sqrt(wn_a * wn_a - sig_a * sig_a) : 0.0;
            return std::hypot(sig_a - sigma, wd_a - wd) / wn;
        }
        if (filter_type == "HPF_MFB") {
            double c_base = snap_to_e24(tau / r_base);
            oCf1 = c_base; oCf2 = c_base;
            oRf1 = snap_to_e24(std::max(100.0, (2.0 * sigma) / (3.0 * wn * wn * c_base)));
            oRf2 = snap_to_e24(std::max(100.0, 1.5 / (sigma * c_base)));
            double wn_a = 1.0 / std::sqrt(oRf1 * oRf2 * oCf1 * oCf2);
            double sig_a = 0.5 * (2.0 * oCf1 + oCf2) / (oRf2 * oCf1 * oCf2);
            double wd_a = (sig_a < wn_a) ? std::sqrt(wn_a * wn_a - sig_a * sig_a) : 0.0;
            return std::hypot(sig_a - sigma, wd_a - wd) / wn;
        }
        // BPF stage 1 (HPF @ fL)
        oRf1 = r_base;
        oCf1 = snap_to_e24(1.0 / (wn * r_base));
        oRf2 = r_base; oCf2 = oCf1;
        double wn_a = 1.0 / (oRf1 * oCf1);
        return std::abs(wn_a - wn) / wn;
    };

    double r_lo = (opt_mode == "power") ? 270e3 : ((opt_mode == "area") ? 4.7e3 : 10e3);
    double r_hi = (opt_mode == "power") ? 680e3 : ((opt_mode == "area") ? 470e3 : 330e3);

    double best_score = 1e30;
    double bRf1 = 10000.0, bCf1 = 10e-9, bRf2 = 10000.0, bCf2 = 10e-9;

    for (int dec = 3; dec <= 6; ++dec) {
        double sc = std::pow(10.0, dec);
        for (int i = 0; i < 24; ++i) {
            double rb = E24_BASE[i] * sc;
            if (rb < r_lo || rb > r_hi) continue;
            double cRf1, cCf1, cRf2, cCf2;
            double err = synth_at_r(rb, cRf1, cCf1, cRf2, cCf2);
            double flt_area = K_R_AREA_OHM * (cRf1 + cRf2) + K_C_AREA_F * (cCf1 + cCf2);

            double score = 0.0;
            if (opt_mode == "performance") {
                // Strictly minimize pole error first; among equal-error decade equivalents, pick smallest area
                score = err * 1000.0 + (flt_area / 1e6);
            } else if (opt_mode == "area") {
                // Minimize filter layout area directly while keeping pole error within ~4.5%
                double err_pen = (err > 0.045) ? (err * 50.0) : (err * 0.5);
                score = (flt_area / 3000.0) + err_pen;
            } else { // power
                // Maximize impedance (minimize reactive & resistive currents) while keeping pole error within ~4%
                double err_pen = (err > 0.045) ? (err * 50.0) : (err * 2.0);
                score = (1.0e6 / std::max(1e3, cRf1 + cRf2)) + err_pen;
            }
            if (score < best_score) {
                best_score = score;
                bRf1 = cRf1; bCf1 = cCf1; bRf2 = cRf2; bCf2 = cCf2;
            }
        }
    }

    if (is_bpf) {
        double wn2 = 2.0 * M_PI * std::max(10.0, fc2_bpf);
        double best_s2 = 1e30;
        for (int dec = 3; dec <= 6; ++dec) {
            double sc = std::pow(10.0, dec);
            for (int i = 0; i < 24; ++i) {
                double rb2 = E24_BASE[i] * sc;
                if (rb2 < r_lo || rb2 > r_hi) continue;
                double cb2 = snap_to_e24(1.0 / (wn2 * rb2));
                double e2 = std::abs(1.0 / (rb2 * cb2) - wn2) / wn2;
                double a2 = K_R_AREA_OHM * rb2 + K_C_AREA_F * cb2;
                double s2 = 0.0;
                if (opt_mode == "performance") {
                    s2 = e2 * 1000.0 + (a2 / 1e6);
                } else if (opt_mode == "area") {
                    s2 = (a2 / 3000.0) + ((e2 > 0.045) ? e2 * 50.0 : e2 * 0.5);
                } else {
                    s2 = (1.0e6 / rb2) + ((e2 > 0.045) ? e2 * 50.0 : e2 * 2.0);
                }
                if (s2 < best_s2) {
                    best_s2 = s2;
                    bRf2 = rb2; bCf2 = cb2;
                }
            }
        }
    }

    Rf1 = bRf1; Cf1 = bCf1; Rf2 = bRf2; Cf2 = bCf2;
}

mjson::Value solve(const mjson::Value& req) {
    std::string amp_type    = req.get_str("amp_type", "OPAMP");
    std::string opamp_mode  = req.get_str("opamp_mode", "Non-Inverting");
    std::string filter_type = req.get_str("filter_type", "LPF_SK");
    std::string time_mode   = req.get_str("time_mode", "step");
    std::string opt_mode    = req.get_str("opt_mode", "performance");
    std::string spec_mode   = req.get_str("spec_mode", "fc"); // "fc" or "pole"

    bool manual_override = req.get_bool("manual_override", false);
    bool use_target_spec = req.get_bool("use_target_spec", false);

    double R1 = std::max(1.0, req.get_num("R1", 10000.0));
    double Rf = std::max(1.0, req.get_num("Rf", 20000.0));
    double Rg = std::max(1.0, req.get_num("Rg", 10000.0));

    double target_gain = std::max(0.1, std::abs(req.get_num("target_gain", 3.0)));
    double p_max_uw    = std::max(1.0, req.get_num("p_max_uw", 1000.0));
    double a_max_um2   = std::max(100.0, req.get_num("a_max_um2", 20000.0));
    double iq_ua       = std::max(0.1, req.get_num("iq_ua", 1.0));
    double v_rail      = std::max(1.0, std::min(50.0, req.get_num("v_supply", V_RAIL)));

    double fc1 = std::max(1.0, req.get_num("fc1", 1000.0));
    double fc2 = std::max(fc1 + 10.0, req.get_num("fc2", 5000.0));

    // Target pole coordinates: s = -pole_sigma +/- j * pole_wd
    double pole_sigma = std::max(1.0, req.get_num("pole_sigma", 2.0 * M_PI * fc1 * 0.70710678));
    double pole_wd    = std::max(0.0, req.get_num("pole_wd",    2.0 * M_PI * fc1 * 0.70710678));

    bool is_1st = (filter_type == "LPF_1ST" || filter_type == "HPF_1ST");
    bool is_bpf = (filter_type == "BPF_1ST" || filter_type == "BPF_SK" || filter_type == "BPF_MFB");

    if (spec_mode == "fc") {
        double wn_t = 2.0 * M_PI * fc1;
        if (is_1st || filter_type == "BPF_1ST") {
            pole_sigma = wn_t;
            pole_wd = 0.0;
        } else {
            pole_sigma = wn_t * 0.70710678;
            pole_wd    = wn_t * 0.70710678;
        }
    } else {
        double wn_t = std::sqrt(pole_sigma * pole_sigma + pole_wd * pole_wd);
        fc1 = wn_t / (2.0 * M_PI);
        if (is_1st) {
            pole_wd = 0.0;
            fc1 = pole_sigma / (2.0 * M_PI);
        }
        if (fc2 <= fc1 + 10.0) fc2 = fc1 * 5.0;
    }

    double v1_dc   = req.get_num("v1_dc", 0.0);
    double v1_ac   = req.get_num("v1_ac", 1.0);
    double v1_freq = std::max(1.0, req.get_num("v1_freq", 200.0));
    double v2_dc   = req.get_num("v2_dc", 0.0);
    double v2_ac   = req.get_num("v2_ac", 0.0);
    double v2_freq = std::max(1.0, req.get_num("v2_freq", 200.0));

    // AMP Stage Synthesis when spec-driven mode is active (not manual override)
    if (!manual_override && use_target_spec) {
        synthesize_amp_spec(amp_type, opamp_mode, opt_mode, target_gain, R1, Rf, Rg);
    }

    // Filter Stage Synthesis
    double Rf1 = 0.0, Cf1 = 0.0, Rf2 = 0.0, Cf2 = 0.0;
    if (manual_override) {
        Rf1 = std::max(1.0, req.get_num("Rf1", 10000.0));
        Cf1 = std::max(1e-14, req.get_num("Cf1", 10e-9));
        Rf2 = std::max(1.0, req.get_num("Rf2", 10000.0));
        Cf2 = std::max(1e-14, req.get_num("Cf2", 10e-9));
    } else {
        synthesize_filter_pole(filter_type, opt_mode, pole_sigma, pole_wd, fc2, Rf1, Cf1, Rf2, Cf2);
    }

    // Extract ACTUAL Poles & Natural Frequency & Damping Ratio from E24 Components
    double wn_actual = 0.0, sigma_actual = 0.0, wd_actual = 0.0;
    double zeta_actual = 0.70710678, q_actual = 0.70710678;
    double fc1_actual = 0.0, fc2_actual = 0.0;

    mjson::Value actual_poles_re = mjson::Value::make_array();
    mjson::Value actual_poles_im = mjson::Value::make_array();
    mjson::Value target_poles_re = mjson::Value::make_array();
    mjson::Value target_poles_im = mjson::Value::make_array();

    if (is_1st) {
        sigma_actual = 1.0 / (Rf1 * Cf1);
        wn_actual = sigma_actual;
        wd_actual = 0.0;
        zeta_actual = 1.0;
        q_actual = 0.5;
        fc1_actual = wn_actual / (2.0 * M_PI);
        fc2_actual = fc1_actual;
        actual_poles_re.push(-sigma_actual); actual_poles_im.push(0.0);
        target_poles_re.push(-pole_sigma);   target_poles_im.push(0.0);
    }
    else if (!is_bpf) {
        wn_actual = 1.0 / std::sqrt(Rf1 * Rf2 * Cf1 * Cf2);
        if (filter_type == "LPF_SK") {
            sigma_actual = 0.5 * (1.0 / Rf1 + 1.0 / Rf2) / Cf1;
        } else if (filter_type == "HPF_SK") {
            sigma_actual = 0.5 * (Cf1 + Cf2) / (Rf2 * Cf1 * Cf2);
        } else if (filter_type == "LPF_MFB") {
            sigma_actual = 0.5 * (2.0 / Rf1 + 1.0 / Rf2) / Cf1;
        } else { // HPF_MFB
            sigma_actual = 0.5 * (2.0 * Cf1 + Cf2) / (Rf2 * Cf1 * Cf2);
        }
        zeta_actual = sigma_actual / std::max(1e-9, wn_actual);
        q_actual = 1.0 / std::max(1e-6, 2.0 * zeta_actual);
        fc1_actual = wn_actual / (2.0 * M_PI);
        fc2_actual = fc1_actual;

        if (sigma_actual < wn_actual) {
            wd_actual = std::sqrt(wn_actual * wn_actual - sigma_actual * sigma_actual);
            actual_poles_re.push(-sigma_actual); actual_poles_im.push(wd_actual);
            actual_poles_re.push(-sigma_actual); actual_poles_im.push(-wd_actual);
        } else {
            double disc = std::sqrt(std::max(0.0, sigma_actual * sigma_actual - wn_actual * wn_actual));
            wd_actual = 0.0;
            actual_poles_re.push(-sigma_actual + disc); actual_poles_im.push(0.0);
            actual_poles_re.push(-sigma_actual - disc); actual_poles_im.push(0.0);
        }

        if (pole_wd > 1e-6) {
            target_poles_re.push(-pole_sigma); target_poles_im.push(pole_wd);
            target_poles_re.push(-pole_sigma); target_poles_im.push(-pole_wd);
        } else {
            target_poles_re.push(-pole_sigma); target_poles_im.push(0.0);
            target_poles_re.push(-pole_sigma); target_poles_im.push(0.0);
        }
    }
    else { // BPF
        fc1_actual = 1.0 / (2.0 * M_PI * Rf1 * Cf1);
        fc2_actual = 1.0 / (2.0 * M_PI * Rf2 * Cf2);
        wn_actual = 2.0 * M_PI * fc1_actual;
        double wn2_act = 2.0 * M_PI * fc2_actual;
        if (filter_type == "BPF_1ST") {
            sigma_actual = wn_actual;
            wd_actual = 0.0;
            zeta_actual = 1.0;
            q_actual = 0.5;
            actual_poles_re.push(-wn_actual); actual_poles_im.push(0.0);
            actual_poles_re.push(-wn2_act);   actual_poles_im.push(0.0);
            target_poles_re.push(-2.0 * M_PI * fc1); target_poles_im.push(0.0);
            target_poles_re.push(-2.0 * M_PI * fc2); target_poles_im.push(0.0);
        } else {
            sigma_actual = wn_actual * 0.70710678;
            wd_actual = wn_actual * 0.70710678;
            zeta_actual = 0.70710678;
            q_actual = 0.70710678;
            actual_poles_re.push(-sigma_actual); actual_poles_im.push(wd_actual);
            actual_poles_re.push(-sigma_actual); actual_poles_im.push(-wd_actual);
            actual_poles_re.push(-wn2_act * 0.70710678); actual_poles_im.push(wn2_act * 0.70710678);
            actual_poles_re.push(-wn2_act * 0.70710678); actual_poles_im.push(-wn2_act * 0.70710678);
            target_poles_re.push(-pole_sigma); target_poles_im.push(pole_wd);
            target_poles_re.push(-pole_sigma); target_poles_im.push(-pole_wd);
        }
    }

    // Pole & Cutoff Frequency Error (%)
    double wn_target = std::sqrt(pole_sigma * pole_sigma + pole_wd * pole_wd);
    double pole_dist = std::sqrt(std::pow(sigma_actual - pole_sigma, 2) + std::pow(wd_actual - pole_wd, 2));
    double pole_error_pct = (wn_target > 1e-6) ? (pole_dist / wn_target * 100.0) : 0.0;

    double fc_error_pct = std::abs(fc1_actual - fc1) / std::max(1.0, fc1) * 100.0;
    if (is_bpf) {
        double err2 = std::abs(fc2_actual - fc2) / std::max(1.0, fc2) * 100.0;
        fc_error_pct = 0.5 * (fc_error_pct + err2);
    }

    // Layout Area & Rigorous MNA Power Calculation
    AreaBreakdown ab = compute_area_detail(amp_type, filter_type, R1, Rf, Rg, Rf1, Cf1, Rf2, Cf2);
    double est_area_um2 = ab.area_total_um2;
    PowerBreakdown pb = compute_power_mna(
        amp_type, opamp_mode, filter_type,
        R1, Rf, Rg, Rf1, Cf1, Rf2, Cf2,
        v1_dc, v1_ac, v1_freq, v2_dc, v2_ac, v2_freq, iq_ua, v_rail
    );

    // 1. Frequency Domain Sweep (Bode Plot: 220 log-spaced points from 10 Hz to 1 MHz)
    const int N_FREQ = 220;
    double f_min = 10.0, f_max = 1.0e6;
    mjson::Value arr_freq = mjson::Value::make_array();
    mjson::Value arr_mag = mjson::Value::make_array();
    mjson::Value arr_phase = mjson::Value::make_array();
    mjson::Value arr_ideal_mag = mjson::Value::make_array();

    double prev_phase = 0.0;
    for (int i = 0; i < N_FREQ; ++i) {
        double ratio = static_cast<double>(i) / (N_FREQ - 1);
        double f = f_min * std::pow(f_max / f_min, ratio);

        AmpEval ae = eval_amp_mna(amp_type, opamp_mode, R1, Rf, Rg, f);
        Complex Hf = eval_filter_mna(filter_type, Rf1, Cf1, Rf2, Cf2, ae.Zout, f);

        Complex H_amp_ref = (std::abs(ae.gain1_ideal) > 1e-9) ? ae.H1 : ae.H2;
        Complex H_tot = H_amp_ref * Hf;

        double mag_db = 20.0 * std::log10(std::max(1e-12, std::abs(H_tot)));
        double ph_deg = std::arg(H_tot) * 180.0 / M_PI;
        if (i > 0) {
            while (ph_deg - prev_phase > 180.0) ph_deg -= 360.0;
            while (ph_deg - prev_phase < -180.0) ph_deg += 360.0;
        }
        prev_phase = ph_deg;

        Complex Hf_ideal = eval_filter_mna(filter_type, Rf1, Cf1, Rf2, Cf2, Complex(0.0, 0.0), f);
        double g_ideal = (std::abs(ae.gain1_ideal) > 1e-9) ? std::abs(ae.gain1_ideal) : std::abs(ae.gain2_ideal);
        double ideal_db = 20.0 * std::log10(std::max(1e-12, g_ideal * std::abs(Hf_ideal)));

        arr_freq.push(f);
        arr_mag.push(mag_db);
        arr_phase.push(ph_deg);
        arr_ideal_mag.push(ideal_db);
    }

    // 2. Time-Domain Simulation via 4th-Order Runge-Kutta (RK4) using ACTUAL synthesized zeta & wn!
    AmpEval dc_ae = eval_amp_mna(amp_type, opamp_mode, R1, Rf, Rg, 1.0);
    double g1_eff = dc_ae.gain1_ideal;
    double g2_eff = dc_ae.gain2_ideal;

    double gain_actual = (std::abs(g1_eff) > 1e-9) ? std::abs(g1_eff) : std::abs(g2_eff);
    double gain_error_pct = std::abs(gain_actual - target_gain) / std::max(1e-6, target_gain) * 100.0;

    bool pass_gain  = (gain_error_pct <= 5.0);
    bool pass_pole  = ((is_bpf ? fc_error_pct : pole_error_pct) <= 8.0);
    bool pass_power = (pb.p_total_uw <= p_max_uw);
    bool pass_area  = (est_area_um2 <= a_max_um2);
    bool pass_spec  = pass_gain && pass_pole && pass_power && pass_area;

    double f_noise = 10.0 * std::max(50.0, fc1_actual);
    double f_ref = (time_mode == "step")
                   ? std::max(20.0, sigma_actual / (2.0 * M_PI))
                   : std::min(v1_freq, std::max(20.0, fc1_actual));
    double T_sim = std::max(0.0005, std::min(0.2, 4.0 / std::max(20.0, f_ref)));
    const int N_TIME = 800;
    double dt = T_sim / N_TIME;

    double x1 = 0.0, x2 = 0.0;
    double x1_ref = 0.0, x2_ref = 0.0;

    double w1 = wn_actual;
    double w2 = 2.0 * M_PI * fc2_actual;
    double zeta = std::max(0.05, std::min(5.0, zeta_actual));

    auto amp_input_at = [&](double t, double& vin1, double& vin2) -> double {
        if (time_mode == "step") {
            double step_amp = (std::abs(v1_ac) > 1e-6) ? v1_ac : 1.0;
            double u = (t >= 0.1 * T_sim) ? 1.0 : 0.0;
            vin1 = v1_dc + step_amp * u;
            vin2 = v2_dc;
        } else {
            double sig = v1_dc + v1_ac * std::sin(2.0 * M_PI * v1_freq * t);
            double noise_amp = 0.35 * std::max(0.5, std::abs(v1_ac));
            double noise = noise_amp * std::sin(2.0 * M_PI * f_noise * t);
            vin1 = sig + noise;
            vin2 = v2_dc + v2_ac * std::sin(2.0 * M_PI * v2_freq * t);
        }
        return g1_eff * vin1 + g2_eff * vin2;
    };

    auto derivs = [&](double s1, double s2, double u_in, double& ds1, double& ds2, double& y_out) {
        if (filter_type == "LPF_1ST") {
            ds1 = w1 * (u_in - s1);
            ds2 = 0.0;
            y_out = s1;
        } else if (filter_type == "HPF_1ST") {
            ds1 = w1 * (u_in - s1);
            ds2 = 0.0;
            y_out = u_in - s1;
        } else if (filter_type == "BPF_1ST") {
            ds1 = w1 * (u_in - s1);
            double v_hp = u_in - s1;
            ds2 = w2 * (v_hp - s2);
            y_out = s2;
        } else if (filter_type == "LPF_SK" || filter_type == "LPF_MFB") {
            double sign = (filter_type == "LPF_MFB") ? -1.0 : 1.0;
            ds1 = s2;
            ds2 = -w1 * w1 * s1 - 2.0 * zeta * w1 * s2 + w1 * w1 * u_in;
            y_out = sign * s1;
        } else if (filter_type == "HPF_SK" || filter_type == "HPF_MFB") {
            double sign = (filter_type == "HPF_MFB") ? -1.0 : 1.0;
            ds1 = s2;
            ds2 = -w1 * w1 * s1 - 2.0 * zeta * w1 * s2 + u_in;
            y_out = sign * (u_in - w1 * w1 * s1 - 2.0 * zeta * w1 * s2);
        } else {
            ds1 = w1 * (u_in - s1);
            double v_hp = u_in - s1;
            ds2 = w2 * (v_hp - s2);
            y_out = s2;
        }
    };

    mjson::Value arr_t = mjson::Value::make_array();
    mjson::Value arr_vin = mjson::Value::make_array();
    mjson::Value arr_vout = mjson::Value::make_array();

    bool is_clipped = false;
    double sq_err_sum = 0.0;
    double max_val = -1e9;
    double min_val =  1e9;
    double final_val = 0.0;

    for (int i = 0; i <= N_TIME; ++i) {
        double t = i * dt;
        double vin1 = 0.0, vin2 = 0.0;
        double u0 = amp_input_at(t, vin1, vin2);

        double k1_1, k1_2, y_cur;
        derivs(x1, x2, u0, k1_1, k1_2, y_cur);

        double y_clipped = y_cur;
        if (y_clipped > v_rail) { y_clipped = v_rail; is_clipped = true; }
        if (y_clipped < -v_rail) { y_clipped = -v_rail; is_clipped = true; }

        double y_ref_cur = 0.0;
        derivs(x1_ref, x2_ref, u0, k1_1, k1_2, y_ref_cur);
        double err = y_cur - y_ref_cur;
        sq_err_sum += err * err;

        if (y_clipped > max_val) max_val = y_clipped;
        if (y_clipped < min_val) min_val = y_clipped;
        final_val = y_clipped;

        arr_t.push(t * 1000.0);
        arr_vin.push(vin1);
        arr_vout.push(y_clipped);

        if (i < N_TIME) {
            double dummy_v1, dummy_v2, dummy_y;
            double u_half = amp_input_at(t + 0.5 * dt, dummy_v1, dummy_v2);
            double u_next = amp_input_at(t + dt, dummy_v1, dummy_v2);

            double a1, a2, b1, b2, c1, c2, d1, d2;
            derivs(x1, x2, u0, a1, a2, dummy_y);
            derivs(x1 + 0.5 * dt * a1, x2 + 0.5 * dt * a2, u_half, b1, b2, dummy_y);
            derivs(x1 + 0.5 * dt * b1, x2 + 0.5 * dt * b2, u_half, c1, c2, dummy_y);
            derivs(x1 + dt * c1, x2 + dt * c2, u_next, d1, d2, dummy_y);

            x1 += (dt / 6.0) * (a1 + 2.0 * b1 + 2.0 * c1 + d1);
            x2 += (dt / 6.0) * (a2 + 2.0 * b2 + 2.0 * c2 + d2);

            double sub_dt = dt / 10.0;
            for (int s = 0; s < 10; ++s) {
                double ts = t + s * sub_dt;
                double us0 = amp_input_at(ts, dummy_v1, dummy_v2);
                double ush = amp_input_at(ts + 0.5 * sub_dt, dummy_v1, dummy_v2);
                double us1 = amp_input_at(ts + sub_dt, dummy_v1, dummy_v2);
                derivs(x1_ref, x2_ref, us0, a1, a2, dummy_y);
                derivs(x1_ref + 0.5 * sub_dt * a1, x2_ref + 0.5 * sub_dt * a2, ush, b1, b2, dummy_y);
                derivs(x1_ref + 0.5 * sub_dt * b1, x2_ref + 0.5 * sub_dt * b2, ush, c1, c2, dummy_y);
                derivs(x1_ref + sub_dt * c1, x2_ref + sub_dt * c2, us1, d1, d2, dummy_y);
                x1_ref += (sub_dt / 6.0) * (a1 + 2.0 * b1 + 2.0 * c1 + d1);
                x2_ref += (sub_dt / 6.0) * (a2 + 2.0 * b2 + 2.0 * c2 + d2);
            }
        }
    }

    double rk4_rmse = std::sqrt(sq_err_sum / (N_TIME + 1));
    double overshoot_pct = 0.0;
    if (final_val > 1e-4 && max_val > final_val) {
        overshoot_pct = (max_val - final_val) / final_val * 100.0;
    } else if (final_val < -1e-4 && min_val < final_val) {
        overshoot_pct = (final_val - min_val) / std::abs(final_val) * 100.0;
    }


    // =========================================================================
    // [EE370 5주차 응용] Monte-Carlo Gaussian Tolerance & Yield Analysis
    // Uses std::mt19937 + std::normal_distribution, computes E[X], Var[X] = E[X^2] - E[X]^2
    // =========================================================================
    double mc_tol_pct = std::max(0.1, std::min(30.0, req.get_num("mc_tol_pct", 5.0)));
    int mc_trials = static_cast<int>(std::max(10.0, std::min(10000.0, req.get_num("mc_trials", 1000.0))));
    unsigned int mc_seed = static_cast<unsigned int>(std::max(1.0, req.get_num("mc_seed", 42.0)));

    std::mt19937 mc_gen(mc_seed);
    double sigma_rel = (mc_tol_pct / 100.0) / 3.0; // +/- tol% = +/- 3*sigma
    std::normal_distribution<double> gauss_tol(1.0, sigma_rel);

    auto sample_pos = [&]() -> double {
        return std::max(0.2, gauss_tol(mc_gen));
    };

    mjson::Value arr_mc_fc = mjson::Value::make_array();
    mjson::Value arr_mc_gain = mjson::Value::make_array();

    double sum_fc = 0.0, sum_fc2 = 0.0;
    double sum_g = 0.0, sum_g2 = 0.0;
    int pass_mc_both = 0, pass_mc_gain = 0, pass_mc_fc = 0;

    for (int trial = 0; trial < mc_trials; ++trial) {
        double r1_s  = R1  * sample_pos();
        double rf_s  = Rf  * sample_pos();
        double rg_s  = Rg  * sample_pos();
        double rf1_s = Rf1 * sample_pos();
        double cf1_s = Cf1 * sample_pos();
        double rf2_s = Rf2 * sample_pos();
        double cf2_s = Cf2 * sample_pos();

        double g_s = 1.0;
        if (amp_type == "OPAMP") {
            g_s = (opamp_mode == "Non-Inverting") ? (1.0 + rf_s / r1_s) : (rf_s / r1_s);
        } else if (amp_type == "Instrumentation") {
            g_s = (1.0 + 2.0 * r1_s / rg_s) * (rf_s / r1_s);
        } else {
            g_s = rf_s / r1_s;
        }

        double fc_s = fc1_actual;
        if (filter_type == "LPF_1ST" || filter_type == "HPF_1ST" || is_bpf) {
            fc_s = 1.0 / (2.0 * M_PI * rf1_s * cf1_s);
        } else {
            double wn_s = 1.0 / std::sqrt(rf1_s * rf2_s * cf1_s * cf2_s);
            fc_s = wn_s / (2.0 * M_PI);
        }

        arr_mc_fc.push(fc_s);
        arr_mc_gain.push(g_s);

        sum_fc += fc_s; sum_fc2 += fc_s * fc_s;
        sum_g  += g_s;  sum_g2  += g_s * g_s;

        bool ok_g = (std::abs(g_s - target_gain) / std::max(1e-6, target_gain) <= 0.05);
        bool ok_f = (std::abs(fc_s - fc1) / std::max(1.0, fc1) <= 0.10);
        if (ok_g) pass_mc_gain++;
        if (ok_f) pass_mc_fc++;
        if (ok_g && ok_f) pass_mc_both++;
    }

    double mc_fc_mean = sum_fc / mc_trials;
    double mc_fc_var  = std::max(0.0, sum_fc2 / mc_trials - mc_fc_mean * mc_fc_mean);
    double mc_fc_std  = std::sqrt(mc_fc_var);
    double mc_g_mean  = sum_g / mc_trials;
    double mc_g_var   = std::max(0.0, sum_g2 / mc_trials - mc_g_mean * mc_g_mean);
    double mc_g_std   = std::sqrt(mc_g_var);

    // =========================================================================
    // [EE370 3주차 + 4-2주차 응용]
    // (A) dt = 2^-k Binary-Exact Step Benchmark (k = 2 .. bench_k_max): SNR vs chrono time
    // (B) Least Square Method (LSM) Normal Eq (A^T A)^-1 A^T z with adjustable noise & N
    // =========================================================================
    int bench_k_max = static_cast<int>(std::max(5.0, std::min(11.0, req.get_num("bench_k_max", 8.0))));
    double lsm_noise_pct = std::max(0.5, std::min(25.0, req.get_num("lsm_noise_pct", 3.5)));
    int N_LSM = static_cast<int>(std::max(10.0, std::min(200.0, req.get_num("lsm_samples", 40.0))));

    double tau_true = 1.0 / std::max(1.0, 2.0 * M_PI * fc1_actual);
    double T_bench = 4.0 * tau_true;

    mjson::Value arr_bk = mjson::Value::make_array();
    mjson::Value arr_bdt = mjson::Value::make_array();
    mjson::Value arr_snr_e = mjson::Value::make_array();
    mjson::Value arr_snr_r = mjson::Value::make_array();
    mjson::Value arr_t_e = mjson::Value::make_array();
    mjson::Value arr_t_r = mjson::Value::make_array();

    const int REPS = 250; // repeat for stable chrono measurement (Week 3 slide tip)
    for (int k = 2; k <= bench_k_max; ++k) {
        int n_steps = 1 << k; // N = 2^k => dt = T * 2^-k (minimizes IEEE-754 accumulation error)
        double h = T_bench / static_cast<double>(n_steps);

        // Euler method benchmark
        auto t0 = std::chrono::steady_clock::now();
        double sig_p_e = 0.0, noi_p_e = 0.0;
        for (int rep = 0; rep < REPS; ++rep) {
            double y = 0.0;
            double sp = 0.0, np = 0.0;
            for (int i = 1; i <= n_steps; ++i) {
                y += h * ((1.0 - y) / tau_true);
                if (rep == 0) {
                    double y_ex = 1.0 - std::exp(-(i * h) / tau_true);
                    sp += y_ex * y_ex;
                    double err = y - y_ex;
                    np += err * err;
                }
            }
            if (rep == 0) { sig_p_e = sp; noi_p_e = np; }
        }
        auto t1 = std::chrono::steady_clock::now();
        double us_e = std::chrono::duration<double, std::micro>(t1 - t0).count() / REPS;
        double snr_e = 10.0 * std::log10(std::max(1e-26, sig_p_e) / std::max(1e-26, noi_p_e));

        // RK4 method benchmark
        auto t2 = std::chrono::steady_clock::now();
        double sig_p_r = 0.0, noi_p_r = 0.0;
        for (int rep = 0; rep < REPS; ++rep) {
            double y = 0.0;
            double sp = 0.0, np = 0.0;
            for (int i = 1; i <= n_steps; ++i) {
                double k1 = (1.0 - y) / tau_true;
                double k2 = (1.0 - (y + 0.5 * h * k1)) / tau_true;
                double k3 = (1.0 - (y + 0.5 * h * k2)) / tau_true;
                double k4 = (1.0 - (y + h * k3)) / tau_true;
                y += (h / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4);
                if (rep == 0) {
                    double y_ex = 1.0 - std::exp(-(i * h) / tau_true);
                    sp += y_ex * y_ex;
                    double err = y - y_ex;
                    np += err * err;
                }
            }
            if (rep == 0) { sig_p_r = sp; noi_p_r = np; }
        }
        auto t3 = std::chrono::steady_clock::now();
        double us_r = std::chrono::duration<double, std::micro>(t3 - t2).count() / REPS;
        double snr_r = 10.0 * std::log10(std::max(1e-26, sig_p_r) / std::max(1e-26, noi_p_r));

        arr_bk.push(static_cast<double>(k));
        arr_bdt.push(h * 1000.0);
        arr_snr_e.push(std::min(260.0, snr_e));
        arr_snr_r.push(std::min(260.0, snr_r));
        arr_t_e.push(std::max(0.01, us_e));
        arr_t_r.push(std::max(0.01, us_r));
    }

    // (B) LSM Exponential Curve Fitting: y = b * exp(a * t) => ln(y) = ln(b) + a * t
    // Normal Equations: [sum(t^2), sum(t); sum(t), N] * [a; ln_b] = [sum(t*z); sum(z)]
    std::mt19937 lsm_gen(mc_seed + 101);
    std::normal_distribution<double> meas_noise(0.0, lsm_noise_pct / 100.0);
    double v0_lsm = std::min(12.0, std::max(1.0, gain_actual));

    std::vector<double> lsm_t(N_LSM), lsm_y(N_LSM);
    double s_t = 0.0, s_t2 = 0.0, s_z = 0.0, s_tz = 0.0;
    for (int i = 0; i < N_LSM; ++i) {
        double t_sec = (2.2 * tau_true) * i / static_cast<double>(N_LSM - 1);
        double y_clean = v0_lsm * std::exp(-t_sec / tau_true);
        double y_obs = std::max(0.02 * v0_lsm, y_clean * (1.0 + meas_noise(lsm_gen)));
        lsm_t[i] = t_sec;
        lsm_y[i] = y_obs;
        double z = std::log(y_obs);
        s_t  += t_sec;
        s_t2 += t_sec * t_sec;
        s_z  += z;
        s_tz += t_sec * z;
    }
    double det = s_t2 * N_LSM - s_t * s_t;
    double a_hat = (std::abs(det) > 1e-24) ? ((N_LSM * s_tz - s_t * s_z) / det) : (-1.0 / tau_true);
    double lnb_hat = (std::abs(det) > 1e-24) ? ((s_t2 * s_z - s_t * s_tz) / det) : std::log(v0_lsm);
    double b_hat = std::exp(lnb_hat);
    double tau_est = (a_hat < -1e-12) ? (-1.0 / a_hat) : tau_true;
    double fc_est = 1.0 / (2.0 * M_PI * tau_est);
    double lsm_fc_err_pct = std::abs(fc_est - fc1_actual) / std::max(1.0, fc1_actual) * 100.0;

    double y_mean_lsm = 0.0;
    for (double yv : lsm_y) y_mean_lsm += yv;
    y_mean_lsm /= N_LSM;
    double ss_res = 0.0, ss_tot = 0.0;
    mjson::Value arr_lsm_t = mjson::Value::make_array();
    mjson::Value arr_lsm_ym = mjson::Value::make_array();
    mjson::Value arr_lsm_yf = mjson::Value::make_array();
    for (int i = 0; i < N_LSM; ++i) {
        double yf = b_hat * std::exp(a_hat * lsm_t[i]);
        ss_res += (lsm_y[i] - yf) * (lsm_y[i] - yf);
        ss_tot += (lsm_y[i] - y_mean_lsm) * (lsm_y[i] - y_mean_lsm);
        arr_lsm_t.push(lsm_t[i] * 1000.0);
        arr_lsm_ym.push(lsm_y[i]);
        arr_lsm_yf.push(yf);
    }
    double lsm_r2 = (ss_tot > 1e-15) ? std::max(0.0, 1.0 - ss_res / ss_tot) : 1.0;

    // =========================================================================
    // [EE370 7주차 응용] Gradient Descent (GD) Circuit Component Optimizer
    // Minimizes J(u) = (|Av|-Av_t)^2/Av_t^2 + (fc-fc_t)^2/fc_t^2 + lambda*PPA
    // =========================================================================
    double gd_lr = std::max(0.001, std::min(0.5, req.get_num("gd_lr", 0.03)));
    int gd_epochs = static_cast<int>(std::max(5.0, std::min(500.0, req.get_num("gd_epochs", 100.0))));

    // Optimize in log-space u = [ln(R1), ln(Rf), ln(Rf1), ln(Cf1)] so values stay positive
    double u_r1  = std::log(std::max(1000.0, R1 * 0.72));
    double u_rf  = std::log(std::max(1000.0, Rf * 1.38));
    double u_rf1 = std::log(std::max(1000.0, Rf1 * 1.45));
    double u_cf1 = std::log(std::max(1e-12, Cf1 * 1.25));

    double cf2_ratio = Cf2 / std::max(1e-15, Cf1);
    double rf2_ratio = Rf2 / std::max(1.0, Rf1);

    auto eval_gd = [&](double lr1, double lrf, double lrf1, double lcf1,
                       double& out_g, double& out_fc, double& out_area, double& out_pow) -> double {
        double c_r1  = std::exp(lr1);
        double c_rf  = std::exp(lrf);
        double c_rf1 = std::exp(lrf1);
        double c_cf1 = std::exp(lcf1);

        if (amp_type == "OPAMP") {
            out_g = (opamp_mode == "Non-Inverting") ? (1.0 + c_rf / c_r1) : (c_rf / c_r1);
        } else if (amp_type == "Instrumentation") {
            out_g = (1.0 + 2.0 * c_r1 / std::max(100.0, Rg)) * (c_rf / c_r1);
        } else {
            out_g = c_rf / c_r1;
        }

        double c_rf2 = c_rf1 * rf2_ratio;
        double c_cf2 = c_cf1 * cf2_ratio;

        if (filter_type == "LPF_1ST" || filter_type == "HPF_1ST" || is_bpf) {
            out_fc = 1.0 / (2.0 * M_PI * c_rf1 * c_cf1);
        } else {
            out_fc = 1.0 / (2.0 * M_PI * std::sqrt(c_rf1 * c_rf2 * c_cf1 * c_cf2));
        }

        out_area = compute_area_um2(amp_type, filter_type, c_r1, c_rf, Rg, c_rf1, c_cf1, c_rf2, c_cf2);
        double v_rms2 = 0.5 * std::min(v_rail, out_g * std::max(0.1, v1_ac)) * std::min(v_rail, out_g * std::max(0.1, v1_ac));
        int n_op = ((amp_type == "Instrumentation") ? 3 : 1) +
            ((filter_type == "LPF_1ST" || filter_type == "HPF_1ST" || filter_type == "BPF_1ST") ? 0 :
             ((filter_type == "BPF_SK" || filter_type == "BPF_MFB") ? 2 : 1));
        out_pow = (n_op * 2.0 * v_rail * iq_ua) + (v_rms2 / std::max(200.0, c_r1 + c_rf) + v_rms2 / std::max(200.0, c_rf1 + c_rf2)) * 1e6;

        double eg = (out_g - target_gain) / std::max(0.1, target_gain);
        double ef = (out_fc - fc1) / std::max(1.0, fc1);
        double ppa_pen = (opt_mode == "performance") ? 0.0
            : ((opt_mode == "power")
                ? 0.015 * (out_pow / std::max(100.0, p_max_uw))
                : 0.015 * (out_area / std::max(1000.0, a_max_um2)));
        return eg * eg + ef * ef + ppa_pen;
    };

    mjson::Value arr_gd_ep = mjson::Value::make_array();
    mjson::Value arr_gd_loss = mjson::Value::make_array();
    mjson::Value arr_gd_g = mjson::Value::make_array();
    mjson::Value arr_gd_fc = mjson::Value::make_array();

    double gd_init_g = 0.0, gd_init_fc = 0.0, gd_final_g = 0.0, gd_final_fc = 0.0;
    double gd_opt_area = 0.0, gd_opt_pow = 0.0;
    const double eps_fd = 1e-4;

    for (int ep = 0; ep <= gd_epochs; ++ep) {
        double cg, cfc, ca, cp;
        double loss_now = eval_gd(u_r1, u_rf, u_rf1, u_cf1, cg, cfc, ca, cp);
        if (ep == 0) { gd_init_g = cg; gd_init_fc = cfc; }
        gd_final_g = cg; gd_final_fc = cfc; gd_opt_area = ca; gd_opt_pow = cp;

        arr_gd_ep.push(static_cast<double>(ep));
        arr_gd_loss.push(loss_now);
        arr_gd_g.push(cg);
        arr_gd_fc.push(cfc);

        if (ep == gd_epochs) break;

        double d1, d2, d3, d4;
        double g_r1  = (eval_gd(u_r1 + eps_fd, u_rf, u_rf1, u_cf1, d1, d2, d3, d4) - eval_gd(u_r1 - eps_fd, u_rf, u_rf1, u_cf1, d1, d2, d3, d4)) / (2.0 * eps_fd);
        double g_rf  = (eval_gd(u_r1, u_rf + eps_fd, u_rf1, u_cf1, d1, d2, d3, d4) - eval_gd(u_r1, u_rf - eps_fd, u_rf1, u_cf1, d1, d2, d3, d4)) / (2.0 * eps_fd);
        double g_rf1 = (eval_gd(u_r1, u_rf, u_rf1 + eps_fd, u_cf1, d1, d2, d3, d4) - eval_gd(u_r1, u_rf, u_rf1 - eps_fd, u_cf1, d1, d2, d3, d4)) / (2.0 * eps_fd);
        double g_cf1 = (eval_gd(u_r1, u_rf, u_rf1, u_cf1 + eps_fd, d1, d2, d3, d4) - eval_gd(u_r1, u_rf, u_rf1, u_cf1 - eps_fd, d1, d2, d3, d4)) / (2.0 * eps_fd);

        auto clip_g = [](double g) { return std::max(-4.0, std::min(4.0, g)); };
        u_r1  = std::max(std::log(500.0),  std::min(std::log(2.0e6), u_r1  - gd_lr * clip_g(g_r1)));
        u_rf  = std::max(std::log(500.0),  std::min(std::log(5.0e6), u_rf  - gd_lr * clip_g(g_rf)));
        u_rf1 = std::max(std::log(500.0),  std::min(std::log(2.2e6), u_rf1 - gd_lr * clip_g(g_rf1)));
        u_cf1 = std::max(std::log(1e-11),  std::min(std::log(1e-5),  u_cf1 - gd_lr * clip_g(g_cf1)));
    }

    // Neighborhood E24 pair search around continuous GD optimum to avoid quantization drift
    double cont_r1  = std::exp(u_r1);
    double cont_rf  = std::exp(u_rf);
    double cont_rf1 = std::exp(u_rf1);
    double cont_cf1 = std::exp(u_cf1);
    double ratio_rf_r1 = cont_rf / std::max(1.0, cont_r1);
    double prod_rc_target = cont_rf1 * cont_cf1;

    double gd_opt_R1 = snap_to_e24(cont_r1);
    double gd_opt_Rf = snap_to_e24(gd_opt_R1 * ratio_rf_r1);
    double best_r_err = 1e30;
    for (double mult : {0.82, 0.91, 1.0, 1.1, 1.2}) {
        double cr1 = snap_to_e24(cont_r1 * mult);
        double crf = snap_to_e24(cr1 * ratio_rf_r1);
        double err = std::abs((crf / cr1) - ratio_rf_r1) / std::max(1e-6, ratio_rf_r1);
        if (err < best_r_err) { best_r_err = err; gd_opt_R1 = cr1; gd_opt_Rf = crf; }
    }

    double gd_opt_Rf1 = snap_to_e24(cont_rf1);
    double gd_opt_Cf1 = snap_to_e24(prod_rc_target / std::max(1.0, gd_opt_Rf1));
    double gd_opt_Rf2 = snap_to_e24(gd_opt_Rf1 * rf2_ratio);
    double gd_opt_Cf2 = snap_to_e24(gd_opt_Cf1 * cf2_ratio);
    double best_rc_err = 1e30;
    for (double mult : {0.82, 0.91, 1.0, 1.1, 1.2}) {
        double crf1 = snap_to_e24(cont_rf1 * mult);
        double ccf1 = snap_to_e24(prod_rc_target / std::max(1.0, crf1));
        double crf2 = snap_to_e24(crf1 * rf2_ratio);
        double ccf2 = snap_to_e24(ccf1 * cf2_ratio);
        double fc_c = (filter_type == "LPF_1ST" || filter_type == "HPF_1ST" || is_bpf)
            ? (1.0 / (2.0 * M_PI * crf1 * ccf1))
            : (1.0 / (2.0 * M_PI * std::sqrt(crf1 * crf2 * ccf1 * ccf2)));
        double err = std::abs(fc_c - gd_final_fc) / std::max(1.0, gd_final_fc);
        if (err < best_rc_err) {
            best_rc_err = err;
            gd_opt_Rf1 = crf1; gd_opt_Cf1 = ccf1; gd_opt_Rf2 = crf2; gd_opt_Cf2 = ccf2;
        }
    }

    mjson::Value out = mjson::Value::make_object();
    out.set("status", "ok");
    out.set("v_supply", v_rail);
    out.set("R1", R1);
    out.set("Rf", Rf);
    out.set("Rg", Rg);
    out.set("Rf1", Rf1);
    out.set("Cf1", Cf1);
    out.set("Rf2", Rf2);
    out.set("Cf2", Cf2);
    out.set("gain1_ideal", g1_eff);
    out.set("gain2_ideal", g2_eff);
    out.set("gain_actual", gain_actual);
    out.set("gain_error_pct", gain_error_pct);
    out.set("fc1_target", fc1);
    out.set("fc1_actual", fc1_actual);
    out.set("fc2_actual", fc2_actual);
    out.set("fc_error_pct", fc_error_pct);

    // Pole / s-plane metrics
    out.set("pole_target_sigma", pole_sigma);
    out.set("pole_target_wd", pole_wd);
    out.set("pole_actual_sigma", sigma_actual);
    out.set("pole_actual_wd", wd_actual);
    out.set("pole_error_pct", pole_error_pct);
    out.set("zeta_actual", zeta_actual);
    out.set("q_actual", q_actual);
    out.set("actual_poles_re", actual_poles_re);
    out.set("actual_poles_im", actual_poles_im);
    out.set("target_poles_re", target_poles_re);
    out.set("target_poles_im", target_poles_im);

    // PPA & Spec Pass/Fail metrics
    out.set("est_area_um2", est_area_um2);
    out.set("area_opamp_um2", ab.area_opamp_um2);
    out.set("area_res_um2", ab.area_res_um2);
    out.set("area_cap_um2", ab.area_cap_um2);
    out.set("est_power_uw", pb.p_total_uw);
    out.set("p_static_uw", pb.p_static_uw);
    out.set("p_res_amp_uw", pb.p_res_amp_uw);
    out.set("p_res_flt_uw", pb.p_res_flt_uw);
    out.set("p_opamp_out_uw", pb.p_opamp_out_uw);
    out.set("pass_gain", pass_gain);
    out.set("pass_pole", pass_pole);
    out.set("pass_power", pass_power);
    out.set("pass_area", pass_area);
    out.set("pass_spec", pass_spec);

    out.set("rk4_rmse", rk4_rmse);
    out.set("is_clipped", is_clipped);
    out.set("overshoot_pct", overshoot_pct);
    out.set("f_noise", f_noise);

    out.set("freq", arr_freq);
    out.set("mag_db", arr_mag);
    out.set("phase_deg", arr_phase);
    out.set("ideal_mag_db", arr_ideal_mag);

    out.set("time_ms", arr_t);
    out.set("vin", arr_vin);
    out.set("vout", arr_vout);


    // [EE370 5주차] Monte-Carlo Tolerance & Yield
    out.set("mc_tol_pct", mc_tol_pct);
    out.set("mc_trials", static_cast<double>(mc_trials));
    out.set("mc_fc_mean", mc_fc_mean);
    out.set("mc_fc_var", mc_fc_var);
    out.set("mc_fc_std", mc_fc_std);
    out.set("mc_gain_mean", mc_g_mean);
    out.set("mc_gain_var", mc_g_var);
    out.set("mc_gain_std", mc_g_std);
    out.set("mc_yield_pct", 100.0 * pass_mc_both / mc_trials);
    out.set("mc_yield_gain_pct", 100.0 * pass_mc_gain / mc_trials);
    out.set("mc_yield_fc_pct", 100.0 * pass_mc_fc / mc_trials);
    out.set("mc_fc_samples", arr_mc_fc);
    out.set("mc_gain_samples", arr_mc_gain);

    // [EE370 3주차 + 4-2주차] SNR vs chrono Benchmark & LSM Fit
    out.set("bench_k", arr_bk);
    out.set("bench_dt_ms", arr_bdt);
    out.set("bench_snr_euler_db", arr_snr_e);
    out.set("bench_snr_rk4_db", arr_snr_r);
    out.set("bench_time_euler_us", arr_t_e);
    out.set("bench_time_rk4_us", arr_t_r);
    out.set("lsm_t_ms", arr_lsm_t);
    out.set("lsm_y_meas", arr_lsm_ym);
    out.set("lsm_y_fit", arr_lsm_yf);
    out.set("lsm_tau_true_ms", tau_true * 1000.0);
    out.set("lsm_tau_est_ms", tau_est * 1000.0);
    out.set("lsm_fc_true_hz", fc1_actual);
    out.set("lsm_fc_est_hz", fc_est);
    out.set("lsm_fc_err_pct", lsm_fc_err_pct);
    out.set("lsm_r2", lsm_r2);
    out.set("bench_k_max", static_cast<double>(bench_k_max));
    out.set("lsm_noise_pct", lsm_noise_pct);
    out.set("lsm_samples", static_cast<double>(N_LSM));

    // [EE370 7주차] Gradient Descent Optimization
    out.set("gd_epochs", arr_gd_ep);
    out.set("gd_loss", arr_gd_loss);
    out.set("gd_gain_hist", arr_gd_g);
    out.set("gd_fc_hist", arr_gd_fc);
    out.set("gd_init_gain", gd_init_g);
    out.set("gd_final_gain", gd_final_g);
    out.set("gd_init_fc", gd_init_fc);
    out.set("gd_final_fc", gd_final_fc);
    out.set("gd_opt_R1", gd_opt_R1);
    out.set("gd_opt_Rf", gd_opt_Rf);
    out.set("gd_opt_Rg", Rg);
    out.set("gd_opt_Rf1", gd_opt_Rf1);
    out.set("gd_opt_Cf1", gd_opt_Cf1);
    out.set("gd_opt_Rf2", gd_opt_Rf2);
    out.set("gd_opt_Cf2", gd_opt_Cf2);
    out.set("gd_opt_area_um2", gd_opt_area);
    out.set("gd_opt_power_uw", gd_opt_pow);

    return out;
}

} // namespace analog
