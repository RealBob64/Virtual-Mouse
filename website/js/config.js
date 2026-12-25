// ---- The only file you need to edit to change where the download button points ----
// The app zip is ~160 MB, over Vercel's ~100 MB per-file limit, so it is served from a
// GitHub Release: upload release/VirtualMouse-Windows.zip to a release of the repo with
// exactly that file name. Any other direct-download URL works too.
window.VM_CONFIG = {
  DOWNLOAD_URL: "https://github.com/RealBob64/Virtual-Mouse/releases/latest/download/VirtualMouse-Windows.zip",
  VERSION: "1.0.0",
  SIZE_LABEL: "Windows 10 / 11 · 64-bit",
};
