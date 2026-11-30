#include "backends/player_backends.h"
#include "media_foundation_probe.h"

#include <windows.h>
#include <cstdint>
#include <iostream>
#include <string>

int main(int argc, char* argv[]) {
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    if (argc == 2 && std::string(argv[1]) == "--diagnose") {
        std::cout << streambridge::FormatMediaFoundationReportJson(
            streambridge::ProbeMediaFoundationAndDisplays()) << "\n";
        return 0;
    }
    if (argc != 3) {
        std::cerr << "Usage: StreamBridge.Playground.exe <loopback URL> <Kodi HWND>\n";
        return 2;
    }
    try {
        const auto hwnd = static_cast<std::uintptr_t>(std::stoull(argv[2]));
        std::string error;
        if (!streambridge::RunRenderProbeWindow(argv[1], &error, hwnd)) {
            std::cerr << error << "\n";
            return 1;
        }
    } catch (const std::exception& exc) {
        std::cerr << exc.what() << "\n";
        return 2;
    }
    return 0;
}
