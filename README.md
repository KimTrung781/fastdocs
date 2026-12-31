# WiWiPhotography

Desktop app for document projects: scan a project's documents, review the extracted details, and
generate .docx files from templates. Layout and feel follow paperless-ngx, with less on screen.

**Stack:** Electron shell, React + TypeScript UI (Vite), Python FastAPI backend, SQLite, PaddleOCR (later steps).

## Project layout

```
backend/      FastAPI app (app/), OCR spike (tools/ocr_spike.py)
frontend/     React UI: Dashboard, Project overview (+ project window), New project, Templates, Quotations, Export, Backup
electron/     Desktop shell that starts the backend and opens the window
```

## Vietnamese and English

The app starts in Vietnamese. The button at the bottom left (*English* / *Tiếng Việt*) changes the language; the choice
is kept in `settings.json` in the data folder. This README uses the English names. What is made for customers (the
printed quotation) does not change with it; statistics in Excel do.

In the code every text is in English, inside `tr("…")`, and each part has a list with the Vietnamese:

| part | texts | Vietnamese |
| --- | --- | --- |
| interface | `frontend/src/**/*.tsx` | `frontend/src/vi.ts` |
| server | `backend/app/*.py` | `backend/app/vi.py` |
| desktop shell (menus, questions before closing) | `electron/main.js` | `electron/i18n.js` |

To change a Vietnamese text, change it on the right-hand side of its list. After changing an English text in the code, the
same text in the list has to follow: the interface does not compile and `tests/test_language.py` fails until it does.

## First run (Windows, needs Node 22+ and Python 3.10+)

```
python -m venv backend\.venv
backend\.venv\Scripts\activate
pip install -r backend\requirements.txt
npm run setup
npm run dev
```

`npm run dev` starts the API (port 8765), the Vite dev server (5173) and Electron together.
`npm start` builds the UI and runs the app the way a packaged build would (backend serves the UI).

In dev the database lives in `data/`; the installed app will use Electron's user-data folder.

## Step 0: try it on your own documents

Word files (.docx) are read directly, no OCR needed. Scans (images, PDFs) go through OCR: PaddleOCR
finds the text lines and VietOCR reads them (PaddleOCR alone drops Vietnamese tone marks).

```
cd backend
python tools\ocr_spike.py "C:\path\to\contract.docx"       # works right away
```

For scans, install the OCR packages inside your venv, in this order:

```
python -m pip install paddlepaddle==3.2.0 --extra-index-url https://www.paddlepaddle.org.cn/packages/stable/cpu/
python -m pip install -r requirements-ocr.txt
python -m pip install torch torchvision --extra-index-url https://download.pytorch.org/whl/cpu
python -m pip install einops pyyaml requests tqdm gdown
python -m pip install vietocr --no-deps
```

Then:

```
python tools\ocr_spike.py C:\path\to\scan.pdf                  # PaddleOCR + VietOCR, PDFs rendered at 300 dpi
python tools\ocr_spike.py C:\path\to\scan.pdf --engine paddle   # PaddleOCR alone, to compare
python tools\ocr_spike.py C:\path\to\scan.pdf --dpi 400         # sharper, slower
```

The first run downloads VietOCR's model (one time, cached in `data/models/vietocr`). The script prints
each line (with OCR confidence), lists candidate `label: value` params, and saves JSON plus the page
images to `backend/tools/spike_out/`.

## Using the app (steps 1 to 3)

- **New project:** name it and add up to 10 documents (PDF, Word .docx, or photos/scans, also .heic from an iPhone and
  .tif files with several pages). Choose several at once or drop them on the page. Each document is
  read in the background: Word files and PDFs with embedded text (what was typed into a PDF form included) are read
  directly, scans and photos go through OCR (PaddleOCR finds the lines, VietOCR reads them). When run from this
  repository, the first scan downloads the OCR models; the installed app has them inside.
- **Project overview:** projects are listed by service type, or by *Day started*, newest first. Click a project to open
  its window: *Details* (name, status, dates, payments, description), *Documents* (title, type, open original, scan
  again, replace, remove, show extracted text) and *Parameters*.
- **Stages and dates:** a project moves through *Started, 1st payment, 2nd payment, Service done, Ended*.
  *Day started* defaults to today and can be changed. *Day ended* is blank until the
  project is Ended (it then fills in today and can be edited) and is cleared if you move the project back.
  Projects from older versions are upgraded automatically: not started and in progress become Started, done
  becomes Ended, and the start day is the day the project was created.
- **Days** are typed as 31/12/2026 (also 31/12/26 or 31122026), whatever language the computer is set to, or picked
  from a calendar.
- **Search** in the project list looks at the name, service type, invoice number and description, with or without
  Vietnamese accents ("dam cuoi" finds "Đám cưới").
- **Parameters:** every line written like `Label: value` becomes an editable parameter. Values the scanner
  was unsure about are marked *Check*. Edits save when you leave the field. *Scan again* never overwrites
  what you edited, renamed or added yourself. You can also add parameters by hand.

## Templates

A template is a sample document with named fields. Fill the fields to get a new Word file.

- **New template:** choose a Word (.docx), PDF or photo as the sample. Word files keep their exact layout.
  A PDF or photo is read and rebuilt as a plain Word document, so fonts and layout will differ.
- **Fields:** lines like `Label: value` and two-column table rows become fields automatically. To add
  your own, select text in the document and name it. Using the same name again adds one more place to that
  field, and "everywhere this exact text appears" fills every occurrence at once (whole words only: "An" is not
  found inside "Anh"; for a dotted line it is off at first). Rename or delete fields
  in the side panel. The original document is never modified.
- **Create a document:** type values, or pick a project to fill in the fields. Under each filled field it says where the
  value came from. Picking another project takes out what came from the first one. Fields left empty are left
  blank (you are warned first), never filled with the sample's text. The result downloads as a .docx.
- **What a project fills in** (`backend/app/autofill.py`): a field named like one of the project's details gets that
  detail, any other field the parameter with the same name. The details: project name, service type, day started and ended,
  contract value, invoice number, day and amount of both payments, what is still owed, each amount also in words, today's date, and
  from the quotation the project was made from: customer name, contact, customer ID, quote number and date, shooting
  time. Vietnamese and English names both work, and so do the usual variations ("Tổng giá trị hợp đồng (VNĐ)",
  "Tiền đặt cọc", "Invoice no."); a field called just "Bằng chữ" gets the amount before it in words. The *Fields* tab shows
  which fields will be filled in and suggests the names.
  Values are written the way the sample has them: "5.000.000 đ (Năm triệu đồng)" becomes "25.000.000 đ (Hai mươi lăm triệu
  đồng)", "ngày 05 tháng 01 năm 2026" becomes "ngày 02 tháng 12 năm 2026". When the sample has something else there, or
  the name could mean another amount ("Số tiền còn lại"), the field stays empty: a wrong amount in a contract is worse
  than a missing one.
- **How Word files are read** (`backend/app/word.py`): merged cells once, text in links, content controls and tracked
  insertions included. Filled-in text is made ordinary: a link to the old e-mail address or a date that Word keeps
  up to date is removed. Templates made by version 0.1 are brought up to date at the first start
  (`template_upgrade.py`).
- **Limits:** text in text boxes, headers and footers cannot be turned into a field yet.

If you pulled new code: run `pip install -r backend\requirements.txt` again if it changed. Your existing
database upgrades itself on start.

## Installing on other computers

`build\build-installer.bat` (on Windows) makes one file, `WiWiPhotography-Setup-<version>.exe`, that installs
WiWiPhotography on any Windows 10/11 PC with a double-click: no Python, Node or internet needed, no administrator
password, desktop shortcut included, and uninstalling never deletes the person's projects. See
`build\BUILDING.md` for how to build and test it, and give your users `docs\INSTALL-GUIDE.docx`
(English and Vietnamese, two pages each).

### macOS

`python3 build/build_mac.py` (on an Apple Silicon Mac) or the cloud workflow `.github/workflows/build-mac.yml`
makes `WiWiPhotography-<version>-arm64.dmg` for Apple Silicon Macs with macOS 14 or newer (Intel Macs are not supported:
see `build/BUILDING-MAC.md`). Give your Mac users `docs/INSTALL-GUIDE-MAC.docx`.

## Good to know

- **Your data** lives in Electron's user-data folder (`%APPDATA%\WiWiPhotography` on Windows): the database, uploaded
  files, templates and downloaded OCR models. `npm run dev` uses the project's `data/` folder instead, so the
  two do not mix. Keep the project itself outside OneDrive: syncing `node_modules` and a live database is slow
  and can corrupt it.
- **Log file:** `%APPDATA%\WiWiPhotography\logs\backend.log`. If WiWiPhotography cannot start, or its service stops, the
  message shows the end of this log and where to find the rest.
- **One copy at a time** per data folder: starting WiWiPhotography again just brings the open window forward.
- **Private to the app:** the local server only answers requests addressed to this computer and refuses
  data-changing requests that come from any web page other than WiWiPhotography itself, so a website open in your
  browser cannot reach your documents.
- **Open original** hands a read-only copy of the file to your own program (Word, a PDF viewer). To change a document,
  save your version somewhere and use *Replace file*.
- **Saving a file** (quotation, statistics, Word document, backup): a bar at the top shows how far it is, then where the
  file is, with *Open* and *Show in folder*, or that it failed (a full USB drive, a file that is open in Excel). A file
  that was written only half is removed.
- **Nothing is lost silently:** closing the window or opening another page with something unsaved asks first, and so does
  closing while a file is still being saved.
- **The mouse** (`frontend/src/mouse.ts`): someone who double-clicks everything does not delete two items or close the
  window that was just opened, a button that moves while it is pressed still gets its click, and the "back" button that
  some mice have does nothing.
- **Reminder:** the dashboard says so when no backup was saved for 30 days.
- **A damaged database** (a power cut, a failing disk) does not keep the app from starting: it is set aside as
  `fastdocs-damaged-….db`, the newest good copy from `daily-copies` takes its place, and the dashboard says so
  (`backend/app/rescue.py`). A copy is made every ten minutes while something changes; the last seven days are kept.
- **Offline:** the app never goes online. (The browser inside Electron would fetch a spelling dictionary from Google;
  `electron/main.js` does not let it.)
- **If the app is killed** (Task Manager, Force Quit, a crash) its backend stops with it (`backend/app/lifeline.py`).

## Tests

```
pip install -r backend\requirements-dev.txt
cd backend
python -m pytest tests
```

## Roadmap

1. Skeleton: shell, sidebar, dashboard, projects (done)
2. Document upload, project window with documents (done)
3. OCR pipeline and params review/edit screen (done)
4. Templates and .docx generation (done)
5. Packaging into an installer for Windows and Mac (done; built in the cloud, see `docs/GITHUB-CLOUD-BUILD.md`)

## Payments, quotations to projects, and backup
- **Payments:** each project has a contract value and two payments (day and amount). A payment counts as received once
  its day is entered and has come. Choosing the status "1st payment" or "2nd payment" fills that day with today
  (editable).
- **Create project** on a saved quotation starts a project with its name, service type and grand total as contract value.
- **Export** shows money received in the period and what customers still owe as of today.
- **Backup** (`backend/app/backup.py`): one `.zip` with the database and all uploaded files. Restoring checks the file
  first, keeps the replaced data in `before-restore-...` folders inside the data folder (the last two, so they take
  disk space) and can be undone from the same page. A restore that is cut short is rolled back at the next start.
  Backups from an older version can be restored in a newer one; the other way round the app asks to be updated first.
- Questions such as "Delete this?" are drawn by the app (`frontend/src/ask.ts`): `window.confirm` can leave text boxes
  unusable in Electron on Windows.

## Quotations and statistics
- **Quotations** (`backend/app/quotes.py`, `money.py`, `quote_files.py`): unit price x quantity = total, VAT, grand total and
  the amount in words, exported as PDF or as Excel with live formulas. The logo is `backend/app/assets/quote-logo.png`;
  phone, email and website are the `CONTACT` line in `quote_files.py`. The list can be searched by number, customer or
  project.
- **Duplicate** on a saved quotation starts a new one with the same customer, items and notes, the next number, today's
  date and as many days of validity. The first one is saved before, and does not change; the copy is not saved until you
  save or export it.
- **Export** (`backend/app/stats.py`): projects started / ended and 1st / 2nd payments in a month or quarter, as Excel.
- Data from the time the app was called FastDocs is copied over on the first start (`adoptOldData` in `electron/main.js`).
