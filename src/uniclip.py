import ipaddress
import platform

from PyQt5.QtCore import QObject, QProcess, QTimer, pyqtSignal

from credential_store import CredentialStoreError, copyserver_credentials
from utils import get_absolute_file_data_path


class UniclipConfigurationError(RuntimeError):
    pass


class Uniclip(QObject):
    server_started = pyqtSignal(str)
    client_connected = pyqtSignal(str)
    client_authenticated = pyqtSignal(str)
    failure = pyqtSignal(str, str)
    stopped = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.SeparateChannels)
        self.process.started.connect(self._on_started)
        self.process.readyReadStandardOutput.connect(self._read_stdout)
        self.process.readyReadStandardError.connect(self._read_stderr)
        self.process.errorOccurred.connect(self._on_process_error)
        self.process.finished.connect(self._on_finished)
        self.role = None
        self._pending_password = None
        self._stdout_buffer = ""
        self._stderr_buffer = ""
        self._last_error = ""
        self._stopping = False
        self._reported_error = False

    def get_uniclip_executable_full_path(self):
        arch = platform.machine().lower()
        system = platform.system().lower()
        if system == "darwin" and arch == "arm64":
            executable = "uniclip-secure-macos-arm64"
        elif system == "darwin" and arch in ("x86_64", "amd64"):
            executable = "uniclip-secure-macos-x86_64"
        elif system == "windows" and arch in ("x86_64", "amd64"):
            executable = "uniclip-secure-windows-x86_64.exe"
        elif system == "linux" and arch in ("x86_64", "amd64"):
            executable = "uniclip-secure-linux-x86_64"
        elif system == "linux" and arch in ("arm64", "aarch64"):
            executable = "uniclip-secure-linux-arm64"
        else:
            raise UniclipConfigurationError(
                f"Secure CopyServer is unavailable for {system}/{arch}"
            )
        return get_absolute_file_data_path("uniclip", executable)

    @staticmethod
    def validate_server_config(listen_ip, port, allowed_cidrs):
        address = ipaddress.ip_address(listen_ip)
        if address.version != 4:
            raise UniclipConfigurationError("CopyServer supports IPv4 only")
        port = int(port)
        if not 1 <= port <= 65535:
            raise UniclipConfigurationError(
                "CopyServer port must be between 1 and 65535"
            )
        cidrs = []
        for value in allowed_cidrs.split(","):
            value = value.strip()
            if not value:
                continue
            network = ipaddress.ip_network(value, strict=False)
            if network.version != 4:
                raise UniclipConfigurationError(
                    "CopyServer supports IPv4 CIDRs only"
                )
            cidrs.append(str(network))
        if not cidrs:
            raise UniclipConfigurationError(
                "At least one allowed CopyServer CIDR is required"
            )
        return str(address), port, ",".join(cidrs)

    @staticmethod
    def validate_endpoint(endpoint):
        try:
            host, port_text = endpoint.rsplit(":", 1)
            address = ipaddress.ip_address(host)
            port = int(port_text)
        except ValueError as error:
            raise UniclipConfigurationError(
                "Server address must use the format IPv4:port"
            ) from error
        if address.version != 4 or not 1 <= port <= 65535:
            raise UniclipConfigurationError(
                "Server address must contain a valid IPv4 address and port"
            )
        return f"{address}:{port}"

    def start_server(self, listen_ip, port, allowed_cidrs):
        listen_ip, port, allowed_cidrs = self.validate_server_config(
            listen_ip, port, allowed_cidrs
        )
        self._start(
            "server",
            [
                "--listen",
                listen_ip,
                "--port",
                str(port),
                "--allow",
                allowed_cidrs,
            ],
        )

    def start_client(self, endpoint):
        endpoint = self.validate_endpoint(endpoint)
        self._start("client", ["--connect", endpoint])

    def _start(self, role, arguments):
        if self.process.state() != QProcess.NotRunning:
            raise UniclipConfigurationError(
                "Stop the active CopyServer connection before starting another"
            )
        try:
            password = copyserver_credentials.get_password()
        except CredentialStoreError as error:
            raise UniclipConfigurationError(str(error)) from error
        if not password:
            raise UniclipConfigurationError(
                "No CopyServer password is stored. Open Settings, generate a "
                "strong password, save it, and use the same password on both "
                "computers."
            )

        self.role = role
        self._pending_password = password
        self._stdout_buffer = ""
        self._stderr_buffer = ""
        self._last_error = ""
        self._stopping = False
        self._reported_error = False
        self.process.setProgram(self.get_uniclip_executable_full_path())
        self.process.setArguments(arguments)
        self.process.start()

    def stop(self):
        if self.process.state() == QProcess.NotRunning:
            return
        self._stopping = True
        self.process.terminate()
        QTimer.singleShot(1500, self._kill_if_running)

    def stop_server(self):
        self.stop()

    def stop_client(self):
        self.stop()

    def _kill_if_running(self):
        if self.process.state() != QProcess.NotRunning:
            self.process.kill()

    def _on_started(self):
        password = self._pending_password
        self._pending_password = None
        if not password:
            self._report_failure("CopyServer password was unavailable at startup")
            self.stop()
            return
        self.process.write((password + "\n").encode("utf-8"))

    def _read_stdout(self):
        data = bytes(self.process.readAllStandardOutput()).decode(
            "utf-8", errors="replace"
        )
        self._stdout_buffer += data
        lines = self._stdout_buffer.split("\n")
        self._stdout_buffer = lines.pop()
        for line in lines:
            self._handle_stdout_line(line.strip())

    def _handle_stdout_line(self, line):
        if not line:
            return
        print(f"CopyServer: {line}")
        if line.startswith("READY ") and self.role == "server":
            self.server_started.emit(line[6:].strip())
        elif line.startswith("CONNECTED ") and self.role == "client":
            self.client_connected.emit(line[10:].strip())
        elif line.startswith("AUTHENTICATED ") and self.role == "server":
            self.client_authenticated.emit(line[14:].strip())

    def _read_stderr(self):
        data = bytes(self.process.readAllStandardError()).decode(
            "utf-8", errors="replace"
        )
        self._stderr_buffer += data
        lines = self._stderr_buffer.split("\n")
        self._stderr_buffer = lines.pop()
        for line in lines:
            line = line.strip()
            if line:
                self._last_error = line
                print(f"CopyServer error: {line}")

    def _on_process_error(self, _error):
        if not self._stopping:
            self._report_failure(self.process.errorString())

    def _on_finished(self, exit_code, _exit_status):
        role = self.role or "copyserver"
        was_stopping = self._stopping
        if self._stdout_buffer.strip():
            self._handle_stdout_line(self._stdout_buffer.strip())
        if self._stderr_buffer.strip():
            self._last_error = self._stderr_buffer.strip()
        self.role = None
        self._pending_password = None
        self._stdout_buffer = ""
        self._stderr_buffer = ""
        self._stopping = False
        if not was_stopping and exit_code != 0:
            self._report_failure(
                self._last_error or f"CopyServer exited with code {exit_code}",
                role=role,
            )
        self.stopped.emit(role)

    def _report_failure(self, message, role=None):
        if self._reported_error:
            return
        self._reported_error = True
        self.failure.emit(role or self.role or "copyserver", message)
