# EE370 아날로그·디지털 통합 회로 설계 자동화 및 정밀 시뮬레이터

**CIRCUIT SYNTHESIS EDA STUDIO**는 외부 수학 라이브러리 없이 C++17 표준 라이브러리만으로 구현한 고속 수치·논리 해석 엔진(`circuit_engine`)과 Python(Tkinter + Matplotlib) 기반의 대화형 GUI를 결합한 **아날로그·디지털 통합 회로 설계 자동화(EDA) 시뮬레이터**입니다.

- **학번 / 이름**: 2023104326 홍지윤 (경희대학교 전자공학과)
- **GitHub 저장소 URL**: https://github.com/hongji2003/TP_2023104326
- **연계 강의**: 소프트웨어랩(EE370) — 1강(삼각함수·파일 I/O), 3강(수치적분·SNR 측정), 4-1강(행렬·연립방정식), 4-2강(최소자승법 LSM), 5강(확률 처리·정규분포), 7강(머신러닝 경사하강법), 12강(Git·GitHub 형상 관리)

---

## 1. 시스템 아키텍처

- **Backend (`src/cpp/`)**: C++17 표준 라이브러리 기반 경량 고성능 엔진 (`main.cpp`, `analog_solver.h/.cpp`, `digital_solver.h/.cpp`, `mini_json.h`, `build.bat`)
  - `--serve` 상주(Persistent) 프로세스 JSON 파이프 통신을 지원하여, 사용자가 슬라이더를 드래그하는 즉시 오버헤드 없이 실시간 재해석 수행
- **Frontend (`src/python/`)**: Python Tkinter + High-DPI Matplotlib 3단계 위자드 GUI (`app.py`, `analog_view.py`, `digital_view.py`, `cpp_bridge.py`, `schematic_canvas.py`)
  - 아날로그·IEEE 표준 디지털 게이트 회로도 렌더링, 4대 핵심 KPI(이득·극점·면적·전력) 카드, 8종 그래프 뷰, 클리핑 경고 진단 배너 및 180 DPI PNG / CSV 내보내기 지원

---

## 2. 주요 기능

### A. 아날로그 회로 자동 합성 및 정밀 해석 (`analog_solver.cpp`)
1. **회로 토폴로지 조합 (증폭단 5종 × 필터단 9종)**
   - **증폭단 (Stage 1)**: OP-AMP(비반전/반전), 차동(Differential), 계측(Instrumentation, 3-OpAmp), 가산(Summing), 감산(Subtractor)
   - **필터단 (Stage 2)**: 1차 수동 RC, 2차 Sallen-Key, 2차 MFB (각각 LPF / HPF / BPF 지원)
2. **3모드 E24 표준 소자 자동 합성**
   - 목표 이득($|A_v|$), 차단주파수($f_c$ 또는 $f_L, f_H$), 가변 공급 전압($\pm 1 \sim 50\text{ V}$), 최대 전력($P_{\max}$), 최대 면적($A_{\max}$) 입력 시 E24 표준 저항·커패시터 자동 역산
   - **최적화 모드**: `Performance` (극점 오차 최소화) / `Area` (레이아웃 면적 최소화) / `Power` (소비 전력 최소화)
3. **복소 MNA 행렬 해석 · RK4 과도 응답 · PPA 모델**
   - 비이상 OP-AMP($GBW = 2\text{ MHz}$, $R_{in} = 2\text{ M}\Omega$, $R_{out} = 75\ \Omega$)와 단간 로딩 효과를 반영한 복소 어드미턴스 행렬 $Y(j\omega)V = I$ 부분 피벗 가우스 소거 풀이 (10 Hz ~ 1 MHz, 220 로그 포인트)
   - 상태공간 4차 Runge-Kutta(RK4) 적분으로 실제 감쇠비($\zeta$), 오버슈트, $10f_c$ 고주파 노이즈 필터링 및 레일 클리핑 실시간 감지
   - 에너지 보존 법칙 기반 소비 전력 4분해(정적 바이어스, AMP 저항, Filter 저항, Class-AB 출력단 손실) 및 IC 레이아웃 면적 산출
4. **EE370 교과 연계 심화 분석 탭**
   - **몬테카를로(MC) 공차 분석 (5강)**: `std::mt19937` $\pm 3\sigma$ 가우시안 공차($\pm 1\%, \pm 5\%, \pm 10\%$, $N = 10 \sim 10{,}000$) 기반 $f_c$·$|A_v|$ 분포 및 종합 수율(Yield) 계산
   - **수치적분 SNR & LSM 역추정 (3·4-2강)**: 이진 스텝 분할($dt = T \cdot 2^{-k}$) Euler vs RK4 SNR·`std::chrono` 연산시간 벤치마크 및 최소자승법(LSM) 지수 감쇠 피팅
   - **경사하강법(GD) 소자 최적화 (7강)**: 로그 공간($\ln R, \ln C$) 수치 편미분 100 Epoch 최적화 및 인접 E24 표준 소자 쌍 원클릭 회로 반영

### B. 디지털 논리 회로 시뮬레이터 11종 (`digital_solver.cpp`)
- **조합 논리 (6종)**: 4-bit Ripple Carry Adder (`RCA`), 4-bit Carry Lookahead Adder (`CLA`), 4-bit 6종 연산 `ALU`, 2-bit 곱셈기, 계층형 $N:1$ MUX 트리(2/4/8/16:1), 2~5변수 Karnaugh Map (Quine-McCluskey 기반 최소 SOP 도출)
- **순차 논리 (5종)**: D / JK / T Flip-Flop, 4-bit 동기식 Up/Down 카운터, 4-bit 시프트 레지스터(SISO/SIPO/PISO), 1011 시퀀스 검출기 FSM (Mealy vs Moore 비교), 링/존슨 카운터
- 전 회로에 대해 IEEE 표준 게이트 회로도, 진리표/상태 천이표, 멀티 채널 타이밍 파형, 총 게이트 수, 임계 경로 지연($t_{pd}$) 및 최대 동작 주파수($f_{\max}$) 실시간 연동

---

## 3. 개발 환경 및 의존성

- **OS**: Windows 11 (64-bit)
- **C++ 컴파일러**: Visual Studio 2022 (`cl.exe`, C++17) 또는 MinGW `g++` (외부 라이브러리 없음, 표준 라이브러리만 사용)
- **Python**: Python 3.12 (표준 `tkinter` 포함)
- **Python 외부 패키지**: `matplotlib`

```bat
pip install matplotlib
```

---

## 4. 빌드 및 실행 방법

### 1) C++ 연산 엔진 빌드
Windows 시작 메뉴에서 **Developer Command Prompt for VS 2022**를 실행한 뒤 아래 명령어를 순서대로 입력합니다.

```bat
cd /d "프로젝트경로\src\cpp"
build.bat
```
- 빌드가 완료되면 `src\cpp\circuit_engine.exe`가 생성됩니다.

### 2) Python GUI 실행
```bat
cd /d "프로젝트경로\src\python"
py app.py
```

### 3) 샘플 입력 데이터 및 결과 저장
- `data/` 폴더에는 아날로그 BPF(`sample_analog_bpf.json`)와 디지털 K-Map(`sample_digital_kmap.json`)의 JSON 요청 포맷 샘플이 포함되어 있어 엔진 단독 테스트 및 입력 구조 참고에 활용할 수 있습니다.
- GUI 우측 상단의 **`결과 저장 (PNG + CSV)`** 버튼을 누르면 `results/` 폴더에 180 DPI 고해상도 그래프(`.png`)와 정량 데이터(`.csv`)가 자동 저장됩니다.

---

## 5. 주요 실험 및 정량 검증 결과

### 아날로그 3모드 E24 자동 합성 비교
기준 조건: 비반전 OP-AMP + 2차 Sallen-Key LPF ($|A_v| = 3.0$, $f_c = 1{,}000\text{ Hz}$, $\pm 15\text{ V}$, 스펙 상한 $25{,}000\ \mu\text{m}^2$, $3{,}000\ \mu\text{W}$)

| 최적화 모드 | Pole 오차 | 레이아웃 면적 | 소비 전력 | 비고 |
| :--- | :---: | :---: | :---: | :--- |
| **Performance** | **0.04%** | $10{,}647\ \mu\text{m}^2$ | $599.2\ \mu\text{W}$ | 전 항목 PASS (정밀도 최우선) |
| **Area 최우선** | 3.67% | **$9{,}690\ \mu\text{m}^2$** | $1.34\text{ mW}$ | 전 항목 PASS (면적 최소화) |
| **Power 최우선** | 2.41% | $35{,}835\ \mu\text{m}^2$ | **$115.0\ \mu\text{W}$** | 전력 **80.8% 절감** (고저항 선택으로 면적 상한 초과 — PPA 트레이드오프) |

### 교과 연계 심화 분석 및 디지털 검증 요약

| 검증 항목 | 측정 조건 | 실측 검증 결과 |
| :--- | :--- | :--- |
| **몬테카를로 수율 (5강)** | $\pm 5\%$ 공차, $N = 1{,}000$회 | $f_c$ $\mu = 1001.4\text{ Hz}$ ($\sigma = 16.9\text{ Hz}$), $|A_v|$ 평균 $3.003$ ($\sigma = 0.047$), **종합 수율 99.6%** |
| **경사하강법 최적화 (7강)** | 100 Epoch, $\alpha = 0.03$ | Cost $0.57 \to \mathbf{6.14 \times 10^{-7}}$, $|A_v|$ $4.83 \to 3.00$, $f_c$ $552 \to 1000\text{ Hz}$ 수렴 |
| **수치적분 SNR (3강)** | $dt = T \cdot 2^{-k}$, 250회 반복 | **RK4 최대 196.1 dB** vs Euler 최대 52.2 dB |
| **LSM 역추정 (4-2강)** | $N = 40$, 3.5% 잡음 파형 | **$R^2 = 0.9967$**, 추정 $f_c = 1001.2\text{ Hz}$ (**오차 0.08%**) |
| **디지털 구조 비교** | 4-bit RCA vs CLA / 1011 FSM | CLA 지연 $14.50 \to 8.00\text{ ns}$ (**1.81× 고속화**, $125.0\text{ MHz}$), Mealy(4상태) vs Moore(5상태) 1클록 차이 확인 |

---

## 6. AI 활용 내역

- **사용 도구**: Google Gemini
- **활용 용도**:
  - Python Tkinter High-DPI 3단계 위자드 UI 레이아웃 및 Matplotlib 캔버스 배치 초안 작성
  - 아날로그·IEEE 표준 디지털 게이트 회로도(`schematic_canvas.py`) 좌표 계산 및 C++–Python 상주 파이프(`--serve`) 통신 디버깅 보조
  - 발표 자료 구성 및 문서 초안 정리
- **검증 방법**:
  - 아날로그 이론 차단주파수($f_c$), 극점($\omega_0, Q$), 비이상 OP-AMP MNA 해, Class-AB 에너지 보존 전력 4분해 식을 직접 손계산으로 검산
  - RK4 수치적분 오차를 10배 세분화 기준해와 대조하고, 디지털 11종(특히 K-Map Don't Care 및 1011 FSM 중첩 검출)은 전수 진리표 및 타이밍 파형 대조로 100% 일치 확인

---

## 7. 참고 출처

- 경희대학교 전자공학과 소프트웨어랩(EE370) 강의자료 (1강, 3강, 4-1강, 4-2강, 5강, 7강, 12강)
- A. S. Sedra & K. C. Smith, *Microelectronic Circuits*, 8th ed., Oxford University Press (OP-AMP, Sallen-Key/MFB 능동 필터)
- M. M. Mano & M. D. Ciletti, *Digital Design*, 6th ed., Pearson (CLA, ALU, Quine-McCluskey, Mealy/Moore FSM)
- IEC 60063 Standard Preferred Number Series for Resistors and Capacitors (E24 Series)