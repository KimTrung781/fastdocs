# Building the WiWiPhotography installer for Mac

The result is one file, `WiWiPhotography-<version>-arm64.dmg`. A person opens it, drags WiWiPhotography onto Applications,
approves it once in System Settings, and it works offline: it carries its own Python, OCR packages and models.

## Which Macs

**Apple Silicon only (M1 or newer), macOS 14 (Sonoma) or newer.** This is not a choice of mine but of the OCR
software: PaddlePaddle 3 and current PyTorch are not published for Intel Macs (PyTorch's last Intel build is
2.2.2, too old for PaddleOCR 3), and PyTorch's Apple Silicon build needs macOS 14. Supporting Intel Macs would
mean replacing the OCR engine (for example with ONNX Runtime), which is a separate project.

## What you need to build it

A Mac with an Apple chip, macOS 14+, Node.js 22+, the Xcode command line tools (`xcode-select --install`), about
7 GB of free space and an internet connection (roughly 2 GB is downloaded the first time).
**No Mac?** Use the cloud build: `.github/workflows/build-mac.yml` builds it on GitHub's own Apple Silicon computers
(Actions > *Build macOS installer* > *Run workflow*). It is free for public repositories. On a private one macOS
minutes count ten times, so a 60 minute build uses about 600 of the 2,000 free minutes a month (about three builds),
and the roughly 1 GB installer is more than the 500 MB of free artifact storage (a few cents a month beyond it).
If a build fails, the run also saves a `build-log` download. The `.dmg` cannot be built on Windows or Linux.

## Build it

```
python3 build/build_mac.py
```

It works in `~/fdbuild` (set `FASTDOCS_WORK` to change it), saves everything it prints in `~/fdbuild/build.log`, and
ends with the path of the `.dmg` in `~/fdbuild/out`. The stages are the same as for Windows, except that the portable
Python comes from python-build-standalone and the last stage makes a `.dmg`. Finished stages are remembered:
`python3 build/build_mac.py --from stage` redoes only the last two.

## Signing: what to expect

Without an Apple Developer account (US$99 a year) the app is signed "ad hoc" by `build/mac-adhoc-sign.js`. That
makes it run, but macOS shows "cannot verify the developer" the first time, and the person has to click *Open
Anyway* in System Settings > Privacy & Security (the Mac install guide explains it; on macOS 15 and newer the old
right-click > Open shortcut no longer works). To remove that step you need a *Developer ID Application*
certificate and notarization; electron-builder supports both through the `CSC_LINK`, `CSC_KEY_PASSWORD`,
`APPLE_ID`, `APPLE_APP_SPECIFIC_PASSWORD` and `APPLE_TEAM_ID` settings. I have not set that up.

The cloud build also runs `build/smoke_test_mac.sh` after building. It opens the `.dmg` on that Mac and checks the
signature, reads a test image with the bundled OCR with the network blocked, starts the app, lets it read a picture,
export a quotation and make a backup. Its PASS/FAIL lines appear in the step *Try the finished app on this Mac*. The same script works on your
own Mac: `build/smoke_test_mac.sh path/to/the.dmg`. Step-by-step instructions for the cloud build are in
`docs/GITHUB-CLOUD-BUILD.md`.

## Before you give it to anyone

I could not run any of this on a Mac, so test it first on a different Mac (or a fresh user account), with Wi-Fi off:

1. Open the `.dmg`, drag WiWiPhotography to Applications, open it, and approve it in Privacy & Security.
2. Add a Word file, a PDF and a photo of a Vietnamese document to a project; they should all be read.
3. Make a template and create a document from it; use *Open original*.
4. Quit with Cmd+Q: no `python3` process should be left (Activity Monitor).
5. Open it again: the project is still there. Drag the app to the Trash: the project folder
   `~/Library/Application Support/WiWiPhotography` remains.

## Differences from Windows that the app handles

- A signed Mac app must never be written into, so Python is told not to save `.pyc` files there and the OCR models are
  copied once into `~/Library/Application Support/WiWiPhotography/paddlex` on first start (a few seconds).
- Quitting asks the backend to stop, and forces it after 3 seconds if it is busy reading a document.
- The program lives in `/Applications/WiWiPhotography.app`; data in `~/Library/Application Support/WiWiPhotography`; the log in
  `~/Library/Logs/WiWiPhotography/backend.log`.
