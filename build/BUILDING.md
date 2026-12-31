# Building the WiWiPhotography installer

The result is **one file**, `WiWiPhotography-Setup-<version>.exe`. A person double-clicks it on any Windows 10/11
(64-bit) PC and WiWiPhotography installs and opens. No Python, Node, internet connection or administrator
password is needed on that PC: the installer carries its own Python, OCR packages and OCR models.

## What you need on the PC that builds it

- Windows 10/11, 64-bit (the build bundles Windows programs, so it cannot be built on Mac or Linux)
- Node.js 22 or newer, and any Python 3.9 or newer (Python only runs the build script)
- The Microsoft Visual C++ Redistributable 2015-2022 x64 (almost every PC has it; the build tells you if not)
- About 7 GB of free disk space on the build drive at the peak (my estimate, not a measurement; see
  "Not enough disk space?" below) and an internet connection (roughly 2 GB is downloaded the first time)
- The project can be anywhere, but the build works in **C:\fdbuild** (set `FASTDOCS_WORK` to change it).
  The folder must have a short name: Paddle's own folders are so deeply nested that a long path
  (for example inside OneDrive) goes over Windows' 260-character limit.

## Build it

Double-click **build\build-installer.bat**, or run `python build\build_windows.py`.
The first build takes 30 to 60 minutes, mostly downloading. It prints what it is doing and stops with a
plain message if something is wrong. The installer appears in **C:\fdbuild\out**.

| Stage | What it does |
|---|---|
| frontend | builds the web pages |
| python | downloads Python 3.11 (embeddable) and sets it up |
| packages | installs the backend, PaddleOCR, VietOCR and torch into it, in the versions listed in `build\constraints.txt` (what was installed is saved to `build\requirements-bundle.lock.txt`) |
| runtime | copies Microsoft's C++ runtime next to Python so the app works on PCs without it |
| trim | removes files that are never used (C++ headers and the like) |
| compile | pre-compiles Python files so the first scan starts faster |
| models | downloads the OCR models, reads a test image, then reads it again **with the network blocked**; the build fails if anything still needs the internet |
| stage | gathers the app's files into one short folder |
| installer | packs everything into the .exe |

Every stage remembers when it is done, so a second build is much quicker (about 10 to 15 minutes, mostly
packing). Run a single stage with `python build\build_windows.py --stage installer`.

## Before you give it to anyone: test it on a clean PC

The best place is **Windows Sandbox** (Windows 10/11 Pro: Turn Windows features on or off > Windows Sandbox),
a throw-away Windows that starts fresh every time. Otherwise use a spare PC.

1. Copy the installer in and double-click it. There should be **no password prompt**.
2. It should install in a few minutes and open WiWiPhotography. A desktop shortcut and a Start menu entry should exist.
3. **Turn the network off** (in Sandbox: disable networking in its configuration), then in WiWiPhotography:
   create a project, add a Word file, a PDF and a photo of a Vietnamese document. Wait for them to read.
4. Make a template from the Word file and create a document from it.
5. Close WiWiPhotography, open it again from the shortcut: your project should still be there.
6. Uninstall it (Settings > Apps). The project folder `%APPDATA%\WiWiPhotography` should remain.
7. Install it again: the project should reappear.

## New versions

Run `npm version 0.4.0 --no-git-tag-version` in the project folder (with the new number; it changes `package.json`),
then `python build\make_install_guide.py` (updates the file name in the install guide), and build again. People close
the app and install the new file over the old one: their projects stay. The number is shown at the bottom left of the app.

## Not enough disk space?

The peak is about 6 to 7 GB on the build drive (Python and packages 1.5, models 0.3, electron-builder's
temporary unpacked copy of the app 2, the installer being assembled up to 1.5, download caches 0.5), plus
about 1 GB for `node_modules` in the project folder. When the build ends only the installer (about 1 GB)
is kept; the Python folder (about 2 GB) stays so that the next build is quick. Options, easiest first:

1. **Let someone else build it once.** The installer is the same for everyone. Build it on any PC with
   room (a friend's, a lab or office computer), then copy just the `.exe` (about 1 GB) to the PCs that need it.
   Only the build needs space; the people who install it need about 5 GB.
2. **Build in the cloud.** `.github\workflows\build-windows.yml` builds the installer on GitHub's own
   computers (free for public repositories; a private one uses part of the free monthly minutes). Put the
   project on GitHub, open Actions > *Build Windows installer* > *Run workflow*, and download the result
   after about an hour. Nothing is built on your PC. After building, it also installs the app on that computer
   and tries it (`build\smoke_test_windows.py`), also from a folder with a Vietnamese name, as for a person whose
   user name is "Phương": look for PASS/FAIL lines in the step *Try the installer on this Windows computer*.
3. **Use another drive.** Set `FASTDOCS_WORK` to a SHORT folder on a drive with room, for example
   `set FASTDOCS_WORK=E:\fdb`, then run the build in the same window. An external SSD is fine; a slow USB
   stick or hard disk will take much longer.
4. **Trim what is kept.** `python build\build_windows.py --no-compile` saves about 0.3 GB, and
   `python build\build_windows.py --clean-cache` deletes download caches (about 1 GB) once you are done.
   The build already deletes pip's cache copy and electron-builder's temporary files.

If you think there is enough room even though the check refuses, add `--ignore-disk-check`.

## If the build stops

Everything the build prints is also saved in **C:\fdbuild\build.log** (even if the window closes), and it
always ends with a line saying which stage it stopped in. When asking for help, send the last 40 lines of
that file.

To carry on without redoing finished work: `build\build-installer.bat --from stage` (open a Command Prompt
in the project folder first) runs the last two stages only. `--from models` starts at the OCR models, and
`--no-compile` skips the optional pre-compile step.

- **"Cannot create symbolic link ... privilege not held"** (from electron-builder, in the installer stage):
  electron-builder cannot unpack one of its helper tools (`winCodeSign`) because Windows only lets programs
  create symbolic links with Developer Mode on. The build now unpacks that tool itself, ignoring the two
  macOS-only links, and prints `signing helper ready`. If you still see the error, turn on Windows
  *Developer Mode* (Settings > System > For developers) or run the build from a Command Prompt opened with
  *Run as administrator*, then run it again with `--from stage`.
- **"The build folder ... is too long"**: use a short folder, e.g. `set FASTDOCS_WORK=C:\fdbuild`.
- **A download fails**: run it again; finished stages are skipped.
- **The offline self-test fails**: something still wants the internet or a model is missing. The message
  names the file or address; send it to me.

## Things to know

- **SmartScreen.** The installer is not signed, so Windows shows "Windows protected your PC" until the
  person clicks *More info > Run anyway* (the install guide explains this). A paid code-signing certificate
  removes the warning; consider one if the installer goes to many people. Antivirus programs are also more
  suspicious of unsigned files.
- **Size.** Expect an installer of very roughly 0.6 to 1 GB and about 2 to 3 GB on disk (estimates from
  package sizes; measure your first build and update `docs\INSTALL-GUIDE.docx` if they differ a lot).
  Installing takes a few minutes because there are tens of thousands of small files.
- **Old processors.** PaddleOCR needs a processor with AVX (nearly every PC made since 2013). On one
  without it, Word files and PDFs with text still work, but the first time a scan or photo is read the OCR
  engine crashes and WiWiPhotography stops with a message that explains why. (Running the OCR in its own process
  would let the rest of the app carry on; that is a possible later improvement.)
- **Where things live** on the installed PC: the program in `%LOCALAPPDATA%\Programs\fastdocs`, the
  person's data in `%APPDATA%\WiWiPhotography`, the log in `%APPDATA%\WiWiPhotography\logs\backend.log`.
