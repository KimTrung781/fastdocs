# Building the installers in the cloud with GitHub

GitHub can build the Windows installer and the Mac installer on its own computers, so nothing is built on yours.
You upload the project once, press a button, wait about an hour, and download the result.

## 1. Get a GitHub account
Sign up (free) at https://github.com.

## 2. Prepare a clean folder
Unzip the latest `fastdocs.zip` into a **new, empty folder**, for example `E:\fastdocs-cloud`. Do not reuse your old
working folder: this zip has all the latest fixes.

## 3. Create the repository on github.com
Click **+** (top right) > **New repository**. Name it `fastdocs`. Choose **Public** or **Private** (see below).
Leave "Add a README", ".gitignore" and "license" **unticked**. Click **Create repository**.

**Public or private?**
- *Public*: building is free, with no limits that matter here. Anyone can read the source code (75 small files,
  no passwords or personal data; I checked).
- *Private*: nobody else sees the code, but the Mac build counts ten times against your free minutes (about 600 of 2,000
  per month, so roughly three builds), and the ~1 GB installer is more than the 500 MB of free storage (a few cents).
  The Windows build counts double (about 90 of 2,000 minutes).
- You can build while public and switch to private afterwards: Settings > General > Danger Zone > Change visibility.

## 4. Upload the project
Install Git from https://git-scm.com if `git --version` does not work in a Command Prompt. Then:

```
cd /d E:\fastdocs-cloud
git init -b main
git add .
git commit -m "FastDocs"
git remote add origin https://github.com/YOURNAME/fastdocs.git
git push -u origin main
```

(Use the address GitHub shows on your new, empty repository.) The first push opens a browser to sign in. If `git commit`
says it does not know who you are, run `git config --global user.name "Your Name"` and
`git config --global user.email "you@example.com"`, then commit again.
Prefer a window with buttons? **GitHub Desktop** (https://desktop.github.com): File > Add local repository > choose the
folder > create it > **Publish repository**.

## 5. Press the button
On the repository page open the **Actions** tab. If GitHub asks, click "I understand my workflows, go ahead and enable
them". On the left choose **Build macOS installer** (or **Build Windows installer**), then **Run workflow** (on the right)
> **Run workflow**. A new line appears with a spinning yellow dot.

## 6. Wait
Roughly 45 to 90 minutes. You can close the page. A red cross means it failed (GitHub also emails you).

## 7. Get the result
Click the finished run. A green tick means success:
- At the bottom, under **Artifacts**, download **FastDocs-Mac** (or **FastDocs-Setup**). It is a zip with the installer
  inside (about 1 GB). You must be signed in to download.
- Mac build only: open the step **Try the finished app on this Mac**. It opens the `.dmg` on a real Mac and prints lines
  starting with PASS or FAIL (signature, OCR offline, the app starting). `ALL CHECKS PASSED` is what you want.
  It cannot test what a person sees when they download the app and open it (the "Open Anyway" prompt).

## If it fails
Open the red step and copy the last 40 lines, or download the **build-log** artifact. Send it to me.

## Notes
- Artifacts are deleted after 7 days; download the installer before then.
- The build re-downloads about 2 GB each time, so every run takes about the same time.
