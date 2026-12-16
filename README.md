# Photo site

A photo gallery that runs on GitHub Pages. Add photos to the `photos/` folder and GitHub resizes them, sorts them into tabs by folder and publishes the site on your own domain.

- Opens on a full-screen photo: it zooms gently into view, your title rises in letter by letter, and both drift as you scroll
- Each folder in `photos/` becomes a tab (the site starts with **cars** and **memes**); folders inside those become albums. Photos rise into place as you scroll
- Click any photo and it grows out of the grid into a full-screen viewer: arrow keys or swipe to move, Esc or pull down to close
- Smooth, weighted scrolling with a mouse or trackpad
- All motion turns off for visitors whose device is set to reduce motion
- Every tab and every photo has its own link you can share (`yoursite.com/#cars`, `yoursite.com/#cars/miata`)
- Location (GPS) data is removed from the published copies; camera and lens details are kept for the viewer
- Light and dark mode follow the visitor's device

## One-time setup

1. **Create a repository** on github.com (**+** menu → **New repository**), for example `photos`. Make it public; a private repository needs a paid GitHub plan to use Pages.
2. **Put these files in it** in one of these ways:
   - **GitHub website:** on the new repository click **uploading an existing file** (or **Add file → Upload files**), drag in everything from this folder, and click **Commit changes**. On a Mac, Finder hides the `.github` folder, which holds the publishing script. Press **Cmd + Shift + .** in Finder to show it, and drag it in with everything else. Afterwards, check that the repository shows a `.github` folder; if it doesn't, see [below](#if-the-github-folder-is-missing).
   - **GitHub Desktop:** *File → Add Local Repository*, choose this folder, click **create a repository** when it offers to, then **Publish repository**.
   - **git:**
     ```sh
     git init -b main
     git add .
     git commit -m "Photo site"
     git remote add origin https://github.com/YOUR-NAME/photos.git
     git push -u origin main
     ```
3. **Turn on Pages:** in the repository go to *Settings → Pages* and set **Source** to **GitHub Actions**.
4. **Run it once:** go to the *Actions* tab, choose **Publish site**, then **Run workflow**. (If a run already failed because Pages wasn't on yet, that's expected.) After about a minute the site is live at `https://YOUR-NAME.github.io/photos/`.

### If the `.github` folder is missing

In the repository click **Add file → Create new file**. Type `.github/workflows/deploy.yml` as the file name, open the same file from this folder in a text editor, paste its contents in, and commit.

### Using your domain

1. In *Settings → Pages → Custom domain*, enter your domain (for example `yourname.com` or `photos.yourname.com`) and save.
2. At your domain registrar, add these DNS records:

   **Root domain** (`yourname.com`): four `A` records pointing to
   `185.199.108.153`, `185.199.109.153`, `185.199.110.153`, `185.199.111.153`
   (optionally also `AAAA` records to `2606:50c0:8000::153`, `2606:50c0:8001::153`, `2606:50c0:8002::153`, `2606:50c0:8003::153`),
   plus a `CNAME` record for `www` pointing to `YOUR-NAME.github.io`.

   **Subdomain** (`photos.yourname.com`): one `CNAME` record for `photos` pointing to `YOUR-NAME.github.io`.

3. DNS can take from a few minutes to a few hours to update. When the Pages settings show the domain is working, tick **Enforce HTTPS**.

## Adding photos

There are two places photos can come from, and the site shows both together:

- **A Google Drive folder (recommended).** Drop photos into its subfolders from your phone or computer; within 30 minutes the site picks them up. Any size works, and the originals never go into GitHub. Needs the one-time setup in [Photos from Google Drive](#photos-from-google-drive).
- **The `photos/` folder in this repository.** Open a folder such as `photos/cars` on github.com, upload, and commit; the site updates in about two minutes. See [`photos/README.md`](photos/README.md). Limited to 25 MB per file, and the repository gets slow past 1–2 GB.

To remove a photo, delete it from wherever it is.

Each folder directly inside `photos/` is a tab, listed A–Z; a folder inside it (`photos/cars/Track Day/`) is an album within that tab. Photos not in any folder go under a tab called **Other**. Within a tab, photos are sorted by the date the camera saved in them (or a date in the file name, like `PXL_20240512_...`).

## Photos from Google Drive

GitHub reads your Drive folder through a Google **service account**: a robot Google account that you share the folder with. Your folder stays private; nothing is shared with "anyone with the link". Setting it up takes about ten minutes, once.

**1. Make the robot account (Google Cloud, free).**
1. Go to [console.cloud.google.com](https://console.cloud.google.com) and sign in with any Google account.
2. Click the project picker at the top, then **New project**. Name it (for example `patels-garage-site`) and click **Create**. Make sure it's selected at the top afterwards.
3. In the search bar, type **Google Drive API**, open it, and click **Enable**.
4. Open the menu (☰) → **IAM & Admin** → **Service accounts** → **+ Create service account**. Name it `website`, click **Create and continue**, skip the optional steps, and click **Done**.
5. Click the new account, open the **Keys** tab → **Add key** → **Create new key** → **JSON** → **Create**. A `.json` file downloads; keep it private.
6. Copy the account's email address. It looks like `website@patels-garage-site.iam.gserviceaccount.com`.

**2. Share your Drive folder with it.**
1. In Google Drive, make a folder for the website, with a subfolder for each tab (for example `cars` and `memes`).
2. Right-click the website folder → **Share**, paste the robot's email, leave it as **Viewer**, untick **Notify people**, and click **Share**.
3. Click **Share** → **Copy link** to copy the folder's link.

**3. Connect GitHub (as the repository owner).**
1. In this repository, go to **Settings → Secrets and variables → Actions → New repository secret**.
2. Name: `GDRIVE_SERVICE_ACCOUNT`. Secret: open the downloaded `.json` file in TextEdit or Notepad, copy everything, and paste it. Click **Add secret**.
3. Edit `site.json` and paste the folder link into `"googleDrive"`, for example `"googleDrive": "https://drive.google.com/drive/folders/1AbC..."`.

From then on, GitHub checks the folder every 30 minutes and publishes new, changed or deleted photos. To publish straight away, open the **Actions** tab → **Publish site** → **Run workflow**.

Folders work exactly like the `photos/` folder: each folder inside the shared folder is a tab, folders inside those are albums, and photos loose in the shared folder go under **Other**. Only new or changed photos are downloaded, so a large folder stays quick. If a photo can't be read, the run's log on the Actions tab says which one.

## Settings

Edit `site.json` (you can do it on github.com with the pencil icon):

```json
{
  "title": "Photos",
  "tagline": "A line under the title, or leave empty",
  "footer": "© 2026 Your Name (leave empty for an automatic one)",
  "order": "newest",
  "showCameraInfo": true,
  "googleDrive": "",
  "hero": "auto",
  "heroFocus": "center",
  "smoothScroll": true
}
```

- `order`: `"newest"` or `"oldest"` first.
- `showCameraInfo`: show camera, lens and exposure under each photo in the viewer.
- `googleDrive`: link to your Google Drive photo folder (see [Photos from Google Drive](#photos-from-google-drive)); leave empty to use only the `photos/` folder.
- `hero`: the full-screen photo at the top. `"auto"` uses the newest wide photo from your first tab (Cars); put a file name (like `"miata-sunset.jpg"`) to choose one, a path to an image kept outside the photo folders (like `"hero/patels-garage.jpg"`) so it only appears at the top, or `"none"` for a plain title instead.
- `heroFocus`: on phones the hero photo is cropped to a tall shape; this sets which part stays in view. `"center"`, `"left"`, `"right"`, or a position like `"70% 50%"` (70% across, halfway down).
- `smoothScroll`: weighted, smooth mouse-wheel scrolling. Set to `false` for the browser's normal scrolling. Phones always use their own scrolling.

## Size limits

- Photos in Google Drive can be any size: only the resized copies reach GitHub.
- For photos uploaded to this repository: the GitHub website accepts files up to **25 MB**; GitHub Desktop and git accept up to 100 MB.
- GitHub works best when the repository stays under about **1–2 GB**. Full-resolution camera files fill that quickly (40 photos at 25 MB is 1 GB), so export photos at around 3000–4000 px on the long edge first. The site never shows anything bigger than 2048 px, so visitors won't see a difference. On a Mac you can shrink a folder of JPEGs with the built-in `sips` tool:
  ```sh
  mkdir -p ~/Desktop/web && sips -Z 3500 ~/Desktop/export/*.jpg --out ~/Desktop/web
  ```
- The published site holds only the resized copies, about 0.3–0.5 MB per photo. GitHub Pages allows about 1 GB per site, so roughly 2,000–3,000 photos.

## Preview on your computer (optional)

```sh
python3 -m pip install -r requirements.txt
python3 build.py --no-drive
open dist/index.html
```

## How it works

- `photos/`: photos stored in the repository (optional if you use Google Drive)
- `hero/`: the opening photo
- `build.py`: makes the resized copies and works out tabs and albums
- `gdrive.py`: reads the Google Drive folder
- `site/`: the page template, styles, animations and viewer script (`site/vendor/` holds Lenis, the smooth-scrolling library, MIT licence)
- `.github/workflows/deploy.yml`: runs `build.py` on every push and every 30 minutes, and publishes `dist/` to GitHub Pages. Resized images are cached between runs, so only new photos are processed, and a check with no changes stops early.
