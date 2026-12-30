/* Granite.exe: starts the bundled Python on the granite package, without a console window.
 * Arguments pass through, so `Granite.exe --port 8000` works. */
#include <windows.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE self, HINSTANCE prev, PWSTR args, int show) {
    (void) self; (void) prev; (void) show;
    static wchar_t dir[32768], cmd[65536];
    DWORD n = GetModuleFileNameW(NULL, dir, 32768);
    if (n == 0 || n >= 32768) return 1;
    wchar_t* slash = wcsrchr(dir, L'\\');
    if (!slash) return 1;
    *slash = 0;
    if (_snwprintf_s(cmd, 65536, _TRUNCATE, L"\"%s\\runtime\\pythonw.exe\" -m granite %s", dir, args) < 0) return 1;
    STARTUPINFOW si = { sizeof si };
    PROCESS_INFORMATION pi;
    if (!CreateProcessW(NULL, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) {
        MessageBoxW(NULL, L"Granite could not start. Run the installer again to repair it.", L"Granite", MB_ICONERROR);
        return 1;
    }
    /* a program that ends at once failed: say so instead of doing nothing */
    if (WaitForSingleObject(pi.hProcess, 4000) == WAIT_OBJECT_0) {
        DWORD code = 0;
        GetExitCodeProcess(pi.hProcess, &code);
        if (code != 0) MessageBoxW(NULL, L"Granite stopped while starting. Port 7717 may be in use by another program.", L"Granite", MB_ICONERROR);
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}
