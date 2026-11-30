# StreamBridge Playground

Windows-only, manually installed Kodi program add-on for rendering experiments.
No production add-on, database, Netflix account, service, or named-pipe session required.
It lives outside addons/ so the regular repository builder does not publish it.

Install the ZIP from the Native render probe Windows build artifact. It includes a
dedicated StreamBridge.Playground.exe and synthetic SDR and HDR10 media. The helper
shares the existing player backend and WebView2 window procedure, but has no
production launch commands. It uses a separate WebView2 profile.

Run from Program add-ons. Choose Kodi-only, external SDR, external HDR10, or
diagnostics. The external source is shown above Kodi for eight seconds as a
reference, then placed behind Kodi during five 12-second alpha phases.
Stop playback to terminate the test. Logs: addon_data/script.streambridge.playground/
playground.jsonl and native-helper.log.

Use the patched Kodi build with KODI_EXTERNAL_VIDEO_ALPHA=1 for native alpha.
For the exclusive control, start without that environment variable and disable
Use fullscreen window. The existing DirectComposition patch cannot support true
DXGI exclusive fullscreen. The selected mode and Kodi settings are recorded,
not an independent verification of actual DXGI presentation state.

HDR: enable Windows HDR and inspect display indications and WebView2 decode status.
The HDR10 source has PQ bars at 0, 10, 100, 203, 400, 600, 1000 nits.
A successful decode or HDR-enabled desktop alone does not prove native HDR output.

## In-process Direct3D probe

Requires the Kodi in-process probe patch. Launch without KODI_EXTERNAL_VIDEO_ALPHA for all three display modes. The SDR and HDR menu choices draw directly into Kodi's back buffer, not WebView2. The HDR probe requires Windows HDR and a 10-bit PQ swap chain; disable automatic HDR switching for the SDR proxy clip. Logs include actual DXGI fullscreen state, pixel format and HDR/PQ status. No protected video is exercised.
