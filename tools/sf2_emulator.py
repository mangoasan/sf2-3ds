"""Own the emulator process started by an isolated test.

On macOS prefer the app bundle. A direct launch is detached through a shell that
exits at once: the frontend shows a modal warning, waiting for a click, when its
parent is not launchd (getppid() != 1).
Never terminate an existing user emulator or rely on its global profile.
"""
import os
import re
import signal
import subprocess
import sys
import time


class DetachedProcess:
    """The part of Popen used here for a process that is not our child."""

    def __init__(self, command, environment, log):
        started = subprocess.run(["/bin/sh", "-c", '"$@" >&2 & echo $!', "sh", *command], env=environment, check=True,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log, text=True,
                                 start_new_session=True)
        self.pid = int(started.stdout)

    def poll(self):
        try: os.kill(self.pid, 0)
        except ProcessLookupError: return 0
        return None

    def wait(self, timeout=None):
        deadline = None if timeout is None else time.monotonic() + timeout
        while self.poll() is None:
            if deadline is not None and time.monotonic() > deadline: raise subprocess.TimeoutExpired("azahar", timeout)
            time.sleep(.05)
        return 0

    def kill(self):
        try: os.kill(self.pid, signal.SIGKILL)
        except ProcessLookupError: pass


class EmulatorProcess:
    def __init__(self, app_bundle, rom, environment, log_path, direct=False):
        self.pid = None
        executable = app_bundle / "Contents/MacOS/azahar"
        if sys.platform == "darwin":
            pattern = re.escape(str(executable))

            def running():
                result = subprocess.run(["/usr/bin/pgrep", "-f", pattern], capture_output=True, text=True)
                if result.returncode not in (0,1): raise RuntimeError("Cannot inspect emulator process ownership")
                return {int(value) for value in result.stdout.split()}

            if running(): raise RuntimeError("Close the existing Azahar instance before this isolated RPC test")
        if sys.platform == "darwin" and not direct:
            command = ["/usr/bin/open", "-n", "-W", "-a", str(app_bundle),
                "--stdout", str(log_path), "--stderr", str(log_path)]
            for key in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
                command += ["--env", key + "=" + environment[key]]
            self.process = subprocess.Popen(command + ["--args", str(rom)])
            self.launch_mode = "macOS app bundle"
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                candidates = running()
                if len(candidates) == 1:
                    self.pid = candidates.pop()
                    return
                if len(candidates) > 1:
                    self.process.terminate()
                    self.process.wait(timeout=5)
                    raise RuntimeError("Concurrent Azahar starts; cannot attribute process ownership safely")
                if self.process.poll() is not None: break
                time.sleep(.05)
            self.process.terminate()
            self.process.wait(timeout=5)
            raise RuntimeError("App-bundle launcher did not create an identifiable emulator process")
        else:
            self.log = log_path.open("w")
            command = [str(executable), str(rom)]
            if sys.platform == "darwin": self.process = DetachedProcess(command, environment, self.log)
            else: self.process = subprocess.Popen(command, env=environment, stdout=self.log, stderr=self.log)
            self.pid = self.process.pid
            self.launch_mode = "direct executable"

    def poll(self): return self.process.poll()

    def terminate(self):
        if self.process.poll() is None and self.pid:
            try: os.kill(self.pid, signal.SIGTERM)
            except ProcessLookupError: pass

    def kill(self):
        if self.process.poll() is None and self.pid:
            try: os.kill(self.pid, signal.SIGKILL)
            except ProcessLookupError: pass

    def wait(self, timeout):
        result = self.process.wait(timeout=timeout)
        if hasattr(self,"log"): self.log.close()
        return result
