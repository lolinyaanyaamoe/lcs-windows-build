import ctypes
import getpass
import platform
import secrets
import shutil
import subprocess


SERVICE_NAME = "logitech-channel-switcher.copyserver"
ACCOUNT_NAME = getpass.getuser()
MINIMUM_PASSWORD_LENGTH = 16


class CredentialStoreError(RuntimeError):
    pass


def generate_password():
    """Return a URL-safe password backed by 32 bytes of OS randomness."""
    return secrets.token_urlsafe(32)


class CredentialStore:
    def get_password(self):
        system = platform.system().lower()
        if system == "darwin":
            return self._macos_get()
        if system == "windows":
            return self._windows_get()
        if system == "linux":
            return self._linux_get()
        raise CredentialStoreError(
            f"Secure credential storage is unsupported on {platform.system()}"
        )

    def set_password(self, password):
        if len(password) < MINIMUM_PASSWORD_LENGTH:
            raise CredentialStoreError(
                f"CopyServer password must contain at least "
                f"{MINIMUM_PASSWORD_LENGTH} characters"
            )
        system = platform.system().lower()
        if system == "darwin":
            self._macos_set(password)
            return
        if system == "windows":
            self._windows_set(password)
            return
        if system == "linux":
            self._linux_set(password)
            return
        raise CredentialStoreError(
            f"Secure credential storage is unsupported on {platform.system()}"
        )

    def delete_password(self):
        system = platform.system().lower()
        if system == "darwin":
            self._macos_delete()
            return
        if system == "windows":
            self._windows_delete()
            return
        if system == "linux":
            self._linux_delete()
            return
        raise CredentialStoreError(
            f"Secure credential storage is unsupported on {platform.system()}"
        )

    @staticmethod
    def _macos_security():
        try:
            security = ctypes.cdll.LoadLibrary(
                "/System/Library/Frameworks/Security.framework/Security"
            )
            core_foundation = ctypes.cdll.LoadLibrary(
                "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
            )
        except OSError as error:
            raise CredentialStoreError(f"Unable to load macOS Keychain: {error}")

        security.SecKeychainFindGenericPassword.restype = ctypes.c_int32
        security.SecKeychainFindGenericPassword.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_char_p,
            ctypes.c_uint32,
            ctypes.c_char_p,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        security.SecKeychainAddGenericPassword.restype = ctypes.c_int32
        security.SecKeychainAddGenericPassword.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_char_p,
            ctypes.c_uint32,
            ctypes.c_char_p,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        security.SecKeychainItemModifyAttributesAndData.restype = ctypes.c_int32
        security.SecKeychainItemModifyAttributesAndData.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_void_p,
        ]
        security.SecKeychainItemFreeContent.restype = ctypes.c_int32
        security.SecKeychainItemFreeContent.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        security.SecKeychainItemDelete.restype = ctypes.c_int32
        security.SecKeychainItemDelete.argtypes = [ctypes.c_void_p]
        core_foundation.CFRelease.argtypes = [ctypes.c_void_p]
        return security, core_foundation

    def _macos_get(self):
        security, _ = self._macos_security()
        service = SERVICE_NAME.encode("utf-8")
        account = ACCOUNT_NAME.encode("utf-8")
        password_length = ctypes.c_uint32()
        password_data = ctypes.c_void_p()
        status = security.SecKeychainFindGenericPassword(
            None,
            len(service),
            service,
            len(account),
            account,
            ctypes.byref(password_length),
            ctypes.byref(password_data),
            None,
        )
        if status == -25300:  # errSecItemNotFound
            return None
        if status != 0:
            raise CredentialStoreError(
                f"Unable to read CopyServer password from Keychain ({status})"
            )
        try:
            return ctypes.string_at(password_data, password_length.value).decode(
                "utf-8"
            )
        finally:
            security.SecKeychainItemFreeContent(None, password_data)

    def _macos_set(self, password):
        security, core_foundation = self._macos_security()
        service = SERVICE_NAME.encode("utf-8")
        account = ACCOUNT_NAME.encode("utf-8")
        encoded_password = password.encode("utf-8")
        password_buffer = ctypes.create_string_buffer(encoded_password)
        password_pointer = ctypes.cast(password_buffer, ctypes.c_void_p)
        item = ctypes.c_void_p()
        status = security.SecKeychainFindGenericPassword(
            None,
            len(service),
            service,
            len(account),
            account,
            None,
            None,
            ctypes.byref(item),
        )
        if status == -25300:
            status = security.SecKeychainAddGenericPassword(
                None,
                len(service),
                service,
                len(account),
                account,
                len(encoded_password),
                password_pointer,
                None,
            )
        elif status == 0:
            try:
                status = security.SecKeychainItemModifyAttributesAndData(
                    item,
                    None,
                    len(encoded_password),
                    password_pointer,
                )
            finally:
                core_foundation.CFRelease(item)
        if status != 0:
            raise CredentialStoreError(
                f"Unable to store CopyServer password in Keychain ({status})"
            )

    def _macos_delete(self):
        security, core_foundation = self._macos_security()
        service = SERVICE_NAME.encode("utf-8")
        account = ACCOUNT_NAME.encode("utf-8")
        item = ctypes.c_void_p()
        status = security.SecKeychainFindGenericPassword(
            None,
            len(service),
            service,
            len(account),
            account,
            None,
            None,
            ctypes.byref(item),
        )
        if status == -25300:
            return
        if status != 0:
            raise CredentialStoreError(
                f"Unable to find CopyServer password in Keychain ({status})"
            )
        try:
            status = security.SecKeychainItemDelete(item)
        finally:
            core_foundation.CFRelease(item)
        if status != 0:
            raise CredentialStoreError(
                f"Unable to delete CopyServer password from Keychain ({status})"
            )

    @staticmethod
    def _windows_credential_type():
        from ctypes import wintypes

        class Credential(ctypes.Structure):
            _fields_ = [
                ("Flags", wintypes.DWORD),
                ("Type", wintypes.DWORD),
                ("TargetName", wintypes.LPWSTR),
                ("Comment", wintypes.LPWSTR),
                ("LastWritten", wintypes.FILETIME),
                ("CredentialBlobSize", wintypes.DWORD),
                ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                ("Persist", wintypes.DWORD),
                ("AttributeCount", wintypes.DWORD),
                ("Attributes", ctypes.c_void_p),
                ("TargetAlias", wintypes.LPWSTR),
                ("UserName", wintypes.LPWSTR),
            ]

        return Credential

    def _windows_get(self):
        Credential = self._windows_credential_type()
        credential_pointer = ctypes.POINTER(Credential)()
        advapi32 = ctypes.WinDLL("Advapi32.dll", use_last_error=True)
        advapi32.CredReadW.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.POINTER(Credential)),
        ]
        advapi32.CredReadW.restype = ctypes.c_int
        advapi32.CredFree.argtypes = [ctypes.c_void_p]
        if not advapi32.CredReadW(
            SERVICE_NAME, 1, 0, ctypes.byref(credential_pointer)
        ):
            error = ctypes.get_last_error()
            if error == 1168:  # ERROR_NOT_FOUND
                return None
            raise CredentialStoreError(
                f"Unable to read CopyServer password from Credential Manager ({error})"
            )
        try:
            credential = credential_pointer.contents
            data = ctypes.string_at(
                credential.CredentialBlob, credential.CredentialBlobSize
            )
            return data.decode("utf-16-le")
        finally:
            advapi32.CredFree(credential_pointer)

    def _windows_set(self, password):
        Credential = self._windows_credential_type()
        encoded_password = password.encode("utf-16-le")
        blob = (ctypes.c_ubyte * len(encoded_password)).from_buffer_copy(
            encoded_password
        )
        credential = Credential()
        credential.Type = 1  # CRED_TYPE_GENERIC
        credential.TargetName = SERVICE_NAME
        credential.CredentialBlobSize = len(encoded_password)
        credential.CredentialBlob = ctypes.cast(
            blob, ctypes.POINTER(ctypes.c_ubyte)
        )
        credential.Persist = 2  # CRED_PERSIST_LOCAL_MACHINE
        credential.UserName = ACCOUNT_NAME
        advapi32 = ctypes.WinDLL("Advapi32.dll", use_last_error=True)
        advapi32.CredWriteW.argtypes = [
            ctypes.POINTER(Credential),
            ctypes.c_uint32,
        ]
        advapi32.CredWriteW.restype = ctypes.c_int
        if not advapi32.CredWriteW(ctypes.byref(credential), 0):
            error = ctypes.get_last_error()
            raise CredentialStoreError(
                f"Unable to store CopyServer password in Credential Manager ({error})"
            )

    def _windows_delete(self):
        advapi32 = ctypes.WinDLL("Advapi32.dll", use_last_error=True)
        advapi32.CredDeleteW.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
        ]
        advapi32.CredDeleteW.restype = ctypes.c_int
        if not advapi32.CredDeleteW(SERVICE_NAME, 1, 0):
            error = ctypes.get_last_error()
            if error != 1168:  # ERROR_NOT_FOUND
                raise CredentialStoreError(
                    f"Unable to delete CopyServer password ({error})"
                )

    @staticmethod
    def _secret_tool_path():
        path = shutil.which("secret-tool")
        if not path:
            raise CredentialStoreError(
                "Linux secure storage requires secret-tool and Secret Service"
            )
        return path

    def _linux_get(self):
        result = subprocess.run(
            [
                self._secret_tool_path(),
                "lookup",
                "service",
                SERVICE_NAME,
                "account",
                ACCOUNT_NAME,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            return None
        return result.stdout.rstrip("\r\n") or None

    def _linux_set(self, password):
        result = subprocess.run(
            [
                self._secret_tool_path(),
                "store",
                f"--label=Logitech Channel Switcher CopyServer",
                "service",
                SERVICE_NAME,
                "account",
                ACCOUNT_NAME,
            ],
            input=password,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise CredentialStoreError(
                result.stderr.strip() or "Unable to store CopyServer password"
            )

    def _linux_delete(self):
        result = subprocess.run(
            [
                self._secret_tool_path(),
                "clear",
                "service",
                SERVICE_NAME,
                "account",
                ACCOUNT_NAME,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode not in (0, 1):
            raise CredentialStoreError(
                result.stderr.strip() or "Unable to delete CopyServer password"
            )


copyserver_credentials = CredentialStore()
