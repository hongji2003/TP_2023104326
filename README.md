# EE370 회로 설계 자동화 및 정밀 시뮬레이터 (C++ MNA & Logic Engine)

**CIRCUIT SYNTHESIS EDA STUDIO**는 C++17 기반의 고속 수치·논리 해석 엔진(`circuit_engine.exe`)과 Python(Tkinter + Matplotlib) 기반의 대화형 GUI를 결합한 **아날로그·디지털 통합 회로 설계 자동화(EDA) 시뮬레이터**입니다.

---

## 1. 시스템 아키텍처

- **Backend (`src/cpp/`)**: C++17 표준 라이브러리 기반 경량 고성능 엔진 (`main.cpp`, `analog_solver.cpp`, `digital_solver.cpp`, `mini_json.h`)
  - `--serve` 상주(Persistent) 프로세스 파이프 통신 지원으로 슬라이더 드래그 시 실시간 응답성 확보
- **Frontend (`src/python/`)**: Python Tkinter + High-DPI Matplotlib 캔버스 (`app.py`, `analog_view.py`, `digital_view.py`, `schematic_canvas.py`)
  - 실시간 회로도(Schematic) 렌더링, 4대 핵심 KPI 카드, 2단 계층형 그래프 뷰, 동적 경고 진단 배너 및 PNG/CSV 내보내기 지원

---

## 2. 주요 기능

### A. 아날로그 회로 자동 합성 및 정밀 해석 (`analog_solver.cpp`)
1. **다양한 회로 토폴로지 조합 (5종 증폭단 × 9종 필터단)**
   - **증폭단 (Stage 1)**: OPAMP(비반전/반전), 차동(Differential), 계측(Instrumentation, 3-OpAmp), 가산(Summing), 감산(Subtractor)
   - **필터단 (Stage 2)**: 1차 수동 RC, 2차 Sallen-Key, 2차 MFB (각각 LPF / HPF / BPF 지원)
2. **E24 표준 소자 자동 합성 및 PPA 최적화**
   - 목표 이득($|A_v|$), 차단주파수($f_c$ 또는 $f_L, f_H$), 최대 전력($P_{\max}$), 최대 면적($A_{\max}$) 입력 시 E24 표준 저항·커패시터 자동 합성
   - **Main Target 모드**: `Performance` (오차 최소화) / `Area` (레이아웃 면적 최소화) / `Power` (소비 전력 최소화)
3. **비이상 Op-Amp MNA 복소 행렬 해석 및 에너지 보존 전력 분석**
   - 유한 개방루프 이득($A_{OL}(j\omega)$, $GBW = 2\,\text{MHz}$), 입력/출력 임피던스($R_{in} = 2\,\text{M}\Omega$, $R_{out} = 75\,\Omega$)를 반영한 MNA($Y \cdot V = I$) 해석
   - 가변 공급 전압($\pm V_{\text{supply}}$) 설정 및 출력 클리핑 실시간 검출
   - 레이아웃 면적(Op-Amp · 저항 · 커패시터) 및 소비 전력(정적 · 저항 · Class-AB 출력단 손실) 세부 분해
4. **EE370 교과 연계 심화 분석 모듈**
   - **주파수 · 안정성**: Bode Plot(이득/위상) 및 s-Plane Pole-Zero Map
   - **시간 영역 파형**: V1/V2 입출력 파형, 4차 Runge-Kutta(RK4) Step 과도 응답, 고주파 노이즈 필터링
   - **몬테카를로(MC) 공차 분석 (5주차)**: 가우시안 소자 공차($\pm\%$, $N = 10 \sim 10{,}000$) 기반 $f_c$ 및 $|A_v|$ 분포·수율(Yield) 계산
   - **수치적분 SNR & LSM 역추정 (3·4-2주차)**: $dt = 2^{-k}$ 이진 분할에 따른 Euler vs RK4의 SNR–연산시간 벤치마크 및 최소자승법(LSM) 지수 피팅
   - **경사하강법(GD) 소자 최적화 (7주차)**: 로그 공간($\ln R, \ln C$) 경사하강법 기반 비용함수 수렴 및 E24 추천값 원클릭 회로 적용

### B. 디지털 논리 회로 시뮬레이터 (`digital_solver.cpp`)
- **조합 논리**: 4-bit Ripple Carry Adder (`rca4`), 2-bit Multiplier (`mul2`), 계층형 $N:1$ MUX 트리 (`mux_tree`: 2/4/8/16:1, $N-1$개 2:1 MUX 트리 합성)
- **논리 최소화**: 2~5변수 Karnaugh Map (Quine-McCluskey 알고리즘 기반 SOP 자동 최소화)
- **순차 논리**: D / T / JK Flip-Flop (`ff`), 4-bit Up/Down Counter (`counter4`)
- 진리표, 타이밍 다이어그램, 최대 지연 시간($t_{pd,\max}$) 및 최대 동작 주파수($f_{\max}$) 자동 산출

---

## 3. 빌드 및 실행 방법

### 1) C++ 엔진 빌드 (Windows / Visual Studio 2022)
Windows 시작 메뉴에서 **Developer Command Prompt for VS 2022**를 실행한 뒤 아래 명령어를 입력합니다.

```bat
cd /d "프로젝트경로\src\cpp"
build.bat
```
- 성공 시 `[SUCCESS] circuit_engine.exe built successfully!` 메시지와 함께 `src\cpp\circuit_engine.exe`가 생성됩니다.

### 2) Python GUI 실행
```bat
cd /d "프로젝트경로\src\python"
py app.py
```

---

## 4. 결과 저장
- 우측 상단 **`결과 저장 (PNG + CSV)`** 버튼을 클릭하면 `results/` 폴더에 현재 그래프 이미지(`.png`)와 전체 정량 분석 데이터(`.csv`)가 타임스탬프와 함께 자동 저장됩니다.