import atexit
import json
import os
import queue
import shutil
import subprocess
import sys
import threading


class CppEngineBridge:
    """C++ MNA & Logic 엔진 브리지 (자동 빌드 + 타임아웃 보호 상주 파이프 --serve 지원)"""

    def __init__(self):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        self.cpp_dir = os.path.abspath(os.path.join(base_dir, "..", "cpp"))
        exe_name = "circuit_engine.exe" if os.name == "nt" else "circuit_engine"
        self.exe_path = os.path.join(self.cpp_dir, exe_name)
        self._proc = None
        self._out_queue = None
        self._reader_thread = None
        self._serve_supported = True
        self._build_warning = None
        self._ensure_built()
        atexit.register(self.close)

    def _needs_rebuild(self) -> bool:
        if not os.path.exists(self.exe_path):
            return True
        exe_mtime = os.path.getmtime(self.exe_path)
        for fname in ("main.cpp", "analog_solver.cpp", "analog_solver.h",
                      "digital_solver.cpp", "digital_solver.h", "mini_json.h"):
            fpath = os.path.join(self.cpp_dir, fname)
            if os.path.exists(fpath) and os.path.getmtime(fpath) > exe_mtime:
                return True
        return False

    def _try_compile_windows_fallback(self) -> bool:
        """build.bat 실패 시 시스템 내 g++ 또는 Visual Studio cl.exe(vswhere)를 자동 탐색하여 빌드"""
        # 1. Search g++ in PATH or common MinGW/MSYS2 locations
        gpp_candidates = [shutil.which("g++")] + [
            r"C:\msys64\ucrt64\bin\g++.exe",
            r"C:\msys64\mingw64\bin\g++.exe",
            r"C:\MinGW\bin\g++.exe",
            r"C:\TDM-GCC-64\bin\g++.exe",
        ]
        for gpp in gpp_candidates:
            if gpp and os.path.exists(gpp):
                res = subprocess.run(
                    [gpp, "-O2", "-std=c++17", "main.cpp", "analog_solver.cpp", "digital_solver.cpp", "-o", self.exe_path],
                    cwd=self.cpp_dir, capture_output=True, text=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
                )
                if res.returncode == 0 and not self._needs_rebuild():
                    return True

        # 2. Search Visual Studio via vswhere.exe
        vswhere = os.path.join(
            os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
            "Microsoft Visual Studio", "Installer", "vswhere.exe"
        )
        if os.path.exists(vswhere):
            r_vs = subprocess.run(
                [vswhere, "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"],
                capture_output=True, text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            )
            vs_path = r_vs.stdout.strip()
            if vs_path:
                vcvars = os.path.join(vs_path, "VC", "Auxiliary", "Build", "vcvars64.bat")
                if os.path.exists(vcvars):
                    cmd_str = (
                        f'call "{vcvars}" >nul && '
                        f'cl /nologo /O2 /EHsc /std:c++17 /utf-8 main.cpp analog_solver.cpp digital_solver.cpp /Fe:"{self.exe_path}"'
                    )
                    res = subprocess.run(
                        ["cmd", "/c", cmd_str],
                        cwd=self.cpp_dir, capture_output=True, text=True,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
                    )
                    if res.returncode == 0 and not self._needs_rebuild():
                        return True
        return False

    def _ensure_built(self):
        if not self._needs_rebuild():
            return
        self.close()
        if os.name == "nt":
            bat_path = os.path.join(self.cpp_dir, "build.bat")
            res = subprocess.run(
                ["cmd", "/c", bat_path],
                cwd=self.cpp_dir, capture_output=True, text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            )
            if self._needs_rebuild():
                self._try_compile_windows_fallback()

            if not os.path.exists(self.exe_path):
                raise RuntimeError(
                    f"C++ 엔진 빌드 실패:\n{res.stdout}\n{res.stderr}\n"
                    "Visual Studio 개발자 명령 프롬프트에서 src/cpp/build.bat을 실행해 주세요."
                )
            if self._needs_rebuild():
                # Stale exe exists, disable --serve so old binary never deadlocks waiting for EOF
                self._serve_supported = False
                self._build_warning = "C++ 컴파일러를 찾지 못해 기존 circuit_engine.exe로 실행합니다."
        else:
            cmd = ["g++", "-O2", "-std=c++17", "main.cpp", "analog_solver.cpp", "digital_solver.cpp", "-o", self.exe_path]
            res = subprocess.run(cmd, cwd=self.cpp_dir, capture_output=True, text=True)
            if res.returncode != 0:
                raise RuntimeError(f"C++ 엔진 컴파일 오류:\n{res.stderr}")

    def _stdout_reader(self, pipe, out_q):
        try:
            for line in iter(pipe.readline, ""):
                out_q.put(line)
        except Exception:
            pass
        finally:
            out_q.put(None)

    def _ensure_server(self):
        if self._proc is not None and self._proc.poll() is None:
            return
        kwargs = {
            "stdin": subprocess.PIPE,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "text": True,
            "encoding": "utf-8",
            "cwd": self.cpp_dir,
            "bufsize": 1,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        self._proc = subprocess.Popen([self.exe_path, "--serve"], **kwargs)
        self._out_queue = queue.Queue()
        self._reader_thread = threading.Thread(
            target=self._stdout_reader, args=(self._proc.stdout, self._out_queue), daemon=True
        )
        self._reader_thread.start()

    def close(self):
        if self._proc is not None:
            try:
                if self._proc.poll() is None and self._proc.stdin:
                    self._proc.stdin.write("__QUIT__\n")
                    self._proc.stdin.flush()
                    self._proc.wait(timeout=0.3)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None
            self._out_queue = None

    def _run_oneshot(self, raw_in: str) -> dict:
        kwargs = {
            "input": raw_in,
            "capture_output": True,
            "text": True,
            "encoding": "utf-8",
            "cwd": self.cpp_dir,
            "timeout": 5.0,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        proc = subprocess.run([self.exe_path], **kwargs)
        if proc.returncode != 0:
            raise RuntimeError(f"C++ 시뮬레이션 실행 오류: {proc.stderr or proc.stdout}")
        res = json.loads(proc.stdout)
        if res.get("status") == "error":
            raise RuntimeError(res.get("message", "C++ 엔진 오류"))
        return res

    def run(self, payload: dict) -> dict:
        self._ensure_built()
        raw_in = json.dumps(payload, ensure_ascii=False)

        if not self._serve_supported:
            return self._run_oneshot(raw_in)

        try:
            self._ensure_server()
            self._proc.stdin.write(raw_in + "\n")
            self._proc.stdin.flush()
            # 1.5초 타임아웃으로 구버전 exe 데드락(응답 없음) 원천 차단
            line = self._out_queue.get(timeout=1.5)
            if not line:
                raise EOFError("C++ 서버 파이프 종료")
            res = json.loads(line)
            if res.get("status") == "error":
                raise RuntimeError(res.get("message", "C++ 엔진 오류"))
            return res
        except Exception:
            self.close()
            self._serve_supported = False
            return self._run_oneshot(raw_in)
