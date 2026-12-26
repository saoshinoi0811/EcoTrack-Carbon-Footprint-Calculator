# Publish EcoTrack with GitHub + Railway Free

EcoTrack is MIT-licensed. The deployed service uses one shared server-side
SQLite database for all users; it does not use browser localStorage as a
substitute for shared data.

GitHub Pages alone cannot run this FastAPI/SQLite application. Use GitHub for the
source code and Railway for the Python service.

## 1. Create and push a new GitHub repository

Create an **empty** GitHub repository (no README, license, or `.gitignore` is
needed), then run these commands in Windows Command Prompt after replacing the
repository URL with your own:

```bat
cd D:\Me\ecotrack
git init
git add .
git commit -m "EcoTrack dark theme and public deployment"
git branch -M main
git remote add origin https://github.com/<your-username>/ecotrack.git
git push -u origin main
```

The included `.gitignore` prevents `ecotrack.db`, sessions, caches, environment
files, and ZIP archives from being committed. Use a fresh database for the
public deployment; do not upload your existing local database.

## 2. Deploy from GitHub to Railway

1. Sign in to Railway and create a new project.
2. Choose **Deploy from GitHub repo** and select the repository.
3. The included `Dockerfile` installs `requirements.txt` and starts Uvicorn on
   `0.0.0.0` using Railway's `PORT` variable.
4. In the service's **Settings → Volumes** section, add a volume and set its
   mount path to **`/data`**. The Free plan includes a 0.5 GB volume.
5. The Dockerfile sets `ECOTRACK_DB_PATH=/data/ecotrack.db`, so SQLite is stored
   on that persistent volume. You can also confirm this variable under
   **Variables**.
6. Under **Settings → Networking**, choose **Generate Domain**.
7. Open `https://<your-service>.up.railway.app/ecotrack.html`.

## Free-plan limitations

Railway's Free plan costs $0/month, includes $5 of resource usage per month, and
does not require a credit card. Free container services sleep when idle and may
stop when the monthly usage allowance is exhausted; persistent volume files are
kept. See the [Railway Free plan documentation](https://docs.railway.com/pricing/free-plan)
and [volume documentation](https://docs.railway.com/reference/volumes).

For an always-on service or a custom domain on a container service, a paid plan
may be required.
