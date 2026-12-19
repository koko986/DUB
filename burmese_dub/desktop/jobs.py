import os
import subprocess
import threading
import signal

from PySide6.QtCore import QThread, Signal


class WindowsTree:
    """Own only this task's process tree; closing the job cannot affect other apps."""
    def __init__(self, process):
        import ctypes
        from ctypes import wintypes
        class Basic(ctypes.Structure):
            _fields_ = [('process_time', ctypes.c_int64), ('job_time', ctypes.c_int64),
                        ('flags', wintypes.DWORD), ('minimum', ctypes.c_size_t), ('maximum', ctypes.c_size_t),
                        ('active', wintypes.DWORD), ('affinity', ctypes.c_size_t),
                        ('priority', wintypes.DWORD), ('scheduling', wintypes.DWORD)]
        class IO(ctypes.Structure):
            _fields_ = [(name, ctypes.c_uint64) for name in ('reads', 'writes', 'other', 'read_bytes', 'write_bytes', 'other_bytes')]
        class Extended(ctypes.Structure):
            _fields_ = [('basic', Basic), ('io', IO), ('process_memory', ctypes.c_size_t),
                        ('job_memory', ctypes.c_size_t), ('peak_process', ctypes.c_size_t), ('peak_job', ctypes.c_size_t)]
        api = ctypes.WinDLL('kernel32', use_last_error=True)
        api.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]; api.CreateJobObjectW.restype = wintypes.HANDLE
        api.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        api.SetInformationJobObject.restype = wintypes.BOOL
        api.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]; api.AssignProcessToJobObject.restype = wintypes.BOOL
        api.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]; api.TerminateJobObject.restype = wintypes.BOOL
        api.CloseHandle.argtypes = [wintypes.HANDLE]; api.CloseHandle.restype = wintypes.BOOL
        handle = api.CreateJobObjectW(None, None)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = Extended(); limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if (not api.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits))
                or not api.AssignProcessToJobObject(handle, int(process._handle))):
            error = ctypes.get_last_error(); api.CloseHandle(handle); raise ctypes.WinError(error)
        self.api, self.handle, self.lock = api, handle, threading.Lock()

    def terminate(self):
        with self.lock:
            if self.handle:
                self.api.TerminateJobObject(self.handle, 1)

    def close(self):
        with self.lock:
            if self.handle:
                self.api.CloseHandle(self.handle)
                self.handle = None


def resume_windows_process(process):
    # Popen closes the primary thread handle. Resume the suspended process by its
    # retained process handle only after assignment to the private Windows job.
    import ctypes
    from ctypes import wintypes
    api = ctypes.WinDLL('ntdll')
    api.NtResumeProcess.argtypes = [wintypes.HANDLE]
    api.NtResumeProcess.restype = wintypes.LONG
    status = api.NtResumeProcess(int(process._handle))
    if status < 0:
        process.kill()
        raise OSError(f'Windows could not start the task (NTSTATUS {status & 0xffffffff:08x}).')


class Job(QThread):
    line = Signal(str)
    completed = Signal(int, bool)

    def __init__(self, command, cwd, input_text=None, parent=None):
        super().__init__(parent)
        self.command, self.cwd, self.input_text = command, cwd, input_text
        self.process = None
        self.tree = None
        self.cancelled = threading.Event()

    def run(self):
        code = -1
        try:
            if self.cancelled.is_set():
                return
            env = os.environ.copy()
            env.update(PYTHONUNBUFFERED='1', PYTHONIOENCODING='utf-8')
            self.process = subprocess.Popen(
                [str(a) for a in self.command], cwd=str(self.cwd), env=env,
                stdin=subprocess.PIPE if self.input_text is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                encoding='utf-8', errors='replace', bufsize=1,
                creationflags=(subprocess.CREATE_NO_WINDOW | 0x4) if os.name == 'nt' else 0,  # CREATE_SUSPENDED
                start_new_session=os.name != 'nt')
            if os.name == 'nt':
                try:
                    self.tree = WindowsTree(self.process)
                except OSError as e:
                    self.line.emit(f'Process-tree protection unavailable; using Windows task termination: {e}')
                resume_windows_process(self.process)
            if self.cancelled.is_set():
                self._kill()
            elif self.input_text is not None:
                self.process.stdin.write(self.input_text)
                self.process.stdin.close()
            for line in self.process.stdout:
                self.line.emit(line.rstrip())
            code = self.process.wait()
        except Exception as e:
            self.line.emit(f'ERROR: {e}')
        finally:
            if self.tree:
                self.tree.close()
            if self.process:
                for stream in (self.process.stdout, self.process.stdin):
                    if stream and not stream.closed:
                        stream.close()
            self.completed.emit(code, self.cancelled.is_set())

    def _kill(self):
        if self.process and self.process.poll() is None:
            if self.tree:
                self.tree.terminate()
            elif os.name == 'nt':
                result = subprocess.run(['taskkill', '/PID', str(self.process.pid), '/T', '/F'],
                                        capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
                if result.returncode:
                    self.process.kill()
            else:
                os.killpg(self.process.pid, signal.SIGTERM)

    def cancel(self):
        self.cancelled.set()
        # Killing only this app's child tree keeps orphaned FFmpeg/Demucs jobs out.
        threading.Thread(target=self._kill, daemon=True).start()
