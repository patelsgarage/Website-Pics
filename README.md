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

See [`photos/README.md`](photos/README.md); GitHub also shows those instructions when you open the `photos` folder. In short: open a folder such as `photos/cars`, upload, commit, and the site updates in about two minutes. To remove a photo, delete it from the folder.

Each folder directly inside `photos/` is a tab, listed A–Z; a folder inside it (`photos/cars/Track Day/`) is an album within that tab. Photos not in any folder go under a tab called **Other**. Within a tab, photos are sorted by the date the camera saved in them (or a date in the file name, like `PXL_20240512_...`).

## Settings

Edit `site.json` (you can do it on github.com with the pencil icon):

```json
{
  "title": "Photos",
  "tagline": "A line under the title, or leave empty",
  "footer": "© 2026 Your Name (leave empty for an automatic one)",
  "order": "newest",
  "showCameraInfo": true,
  "hero": "auto",
  "heroFocus": "center",
  "smoothScroll": true
}
```

- `order`: `"newest"` or `"oldest"` first.
- `showCameraInfo`: show camera, lens and exposure under each photo in the viewer.
- `hero`: the full-screen photo at the top. `"auto"` uses the newest wide photo from your first tab (Cars); put a file name (like `"miata-sunset.jpg"`) to choose one, or `"none"` for a plain title instead.
- `heroFocus`: on phones the hero photo is cropped to a tall shape; this sets which part stays in view. `"center"`, `"left"`, `"right"`, or a position like `"70% 50%"` (70% across, halfway down).
- `smoothScroll`: weighted, smooth mouse-wheel scrolling. Set to `false` for the browser's normal scrolling. Phones always use their own scrolling.

## Size limits

- The GitHub website accepts files up to **25 MB**; GitHub Desktop and git accept up to 100 MB.
- GitHub works best when the repository stays under about **1–2 GB**. Full-resolution camera files fill that quickly (40 photos at 25 MB is 1 GB), so export photos at around 3000–4000 px on the long edge first. The site never shows anything bigger than 2048 px, so visitors won't see a difference. On a Mac you can shrink a folder of JPEGs with the built-in `sips` tool:
  ```sh
  mkdir -p ~/Desktop/web && sips -Z 3500 ~/Desktop/export/*.jpg --out ~/Desktop/web
  ```
- The published site holds only the resized copies, about 0.3–0.5 MB per photo.

## Preview on your computer (optional)

```sh
python3 -m pip install -r requirements.txt
python3 build.py
open dist/index.html
```

## How it works

- `photos/`: your original photos
- `build.py`: makes the resized copies and works out tabs and albums
- `site/`: the page template, styles, animations and viewer script (`site/vendor/` holds Lenis, the smooth-scrolling library, MIT licence)
- `.github/workflows/deploy.yml`: runs `build.py` on every push and publishes `dist/` to GitHub Pages. Resized images are cached between runs, so only new photos are processed.
