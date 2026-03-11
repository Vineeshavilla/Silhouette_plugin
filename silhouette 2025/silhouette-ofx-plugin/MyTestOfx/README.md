# MyTest OFX Plugin — SAM/AI Tool Panel for Boris FX Silhouette

A production-ready OpenFX 1.4 plugin that adds a full SAM/AI tool panel inside Boris FX Silhouette.  
Works on **any Windows 10/11 machine** — no hardcoded paths, no manual SDK setup.

---

## What This Plugin Does

When applied to a node in Silhouette, the plugin shows a **Controls** parameters panel with:

- API server URL + connectivity check
- Input file path
- Frame range (start / end / auto-update)
- AI model selection (Matanyone, SAM2, SAM3)
- Matanyone processing parameters (Erode, Dilate, Max Size)
- Alpha mask method + Reverse Tracking
- SAM3 text prompt input
- Action buttons: Create Selection, Create Text Prompt, Clear AI Selections
- Output directory + Generate / Cancel Task
- Live status messages panel (read-only)

---

## System Requirements

| Item | Requirement |
|---|---|
| OS | Windows 10 or Windows 11 (64-bit) |
| Host | Boris FX Silhouette (any OFX-compatible version) |
| Build Tools | Visual Studio 2019 or 2022 **with C++ Desktop workload** OR Build Tools only |
| Internet | Required once only, for `setup.bat` to download OFX SDK headers |

---

## Getting the Project

### Option A — Download as ZIP (recommended for most users)

1. Go to the repository page on GitHub
2. Click the green **Code** button → **Download ZIP**
3. Once downloaded, **right-click the ZIP** → **Extract All...**
4. Choose a destination folder, for example:
   ```
   C:\Users\YourName\Desktop\MyTestOfx\
   ```
5. Open the extracted folder — you should see these files:

```
MyTestOfx\
├── MyTest.cpp
├── MyTest.vcxproj
├── MyTest.vcxproj.filters
├── setup.bat          ← run this first
├── build.bat          ← run this second
├── install.bat        ← run this third
└── README.md
```

> **Important:** Do not run the scripts from inside the ZIP file.  
> Always extract first, then run.

---

### Option B — Clone with Git

If you have Git installed, open **Command Prompt** and run:

```
git clone https://github.com/YOUR_USERNAME/YOUR_REPO_NAME.git
cd YOUR_REPO_NAME\MyTestOfx
```

Replace `YOUR_USERNAME/YOUR_REPO_NAME` with the actual GitHub repository path.

---

## Step 1 — Install C++ Build Tools (skip if already installed)

You need Visual Studio **C++ build tools** to compile the plugin.  
If you already have Visual Studio installed with C++ support, skip this step.

Otherwise, download the **free Build Tools**:

> 🔗 https://visualstudio.microsoft.com/downloads/  
> Scroll down to **"Tools for Visual Studio"** → click **"Build Tools for Visual Studio 2022"** → **Download**

When the installer opens:

1. Check ☑ **Desktop development with C++**
2. Click **Install**
3. Wait for it to finish (this may take 5–10 minutes)

---

## Step 2 — Run `setup.bat` (once per machine)

This downloads the OpenFX SDK headers from GitHub automatically and places them inside the project folder.  
You only need to do this **once** on each machine.

1. Open the `MyTestOfx` folder in File Explorer
2. **Double-click `setup.bat`**
3. A black window will open — wait for it to finish

Expected output:
```
[1/3] Downloading OpenFX SDK from GitHub...
[OK]  Download complete.
[2/3] Extracting SDK headers...
[OK]  Extraction complete.
[3/3] Installing headers to project folder...
Setup complete!
```

If it says `[OK] OpenFX SDK headers already present` — setup was already done, continue to Step 3.

> ⚠ Requires internet access. If download fails, check your connection and try again.

---

## Step 3 — Run `build.bat`

This compiles the plugin into a `.dll` file.

1. **Double-click `build.bat`**
2. Wait for the build to complete

Expected output:
```
[1/2] Locating MSBuild...
[OK]  Found MSBuild: C:\Program Files (x86)\Microsoft Visual Studio\...
[2/2] Building Release x64...
Build successful!
Output: ...\Release\MyTest.dll
```

If you see `[ERROR] MSBuild not found` — go back to Step 1 and install the Build Tools.

---

## Step 4 — Run `install.bat`

This installs the compiled plugin into Silhouette's OFX plugins folder.

1. **Double-click `install.bat`**
2. Windows will ask: **"Do you want to allow this app to make changes?"** → click **Yes**
3. A new window opens as Administrator — wait for it to finish

Expected output:
```
[1/3] Creating OFX bundle folder... [OK]
[2/3] Closing Silhouette (if running)... [OK]
[3/3] Installing plugin... 1 file(s) copied.
Installation successful!
```

> `install.bat` automatically requests Admin rights — you do **not** need to right-click it manually.

---

## Step 5 — Use the Plugin in Silhouette

1. Open **Boris FX Silhouette**
2. Create or open a project with a **clip loaded**
3. In the **Nodes** panel at the top, click the **OFX** tab
4. You will see **"MyTest OFX Plugin"** listed
5. **Drag it** onto the node graph and connect it between your Source and Output nodes
6. **Click the node** to select it
7. The **Controls** panel appears on the left/right showing all parameter groups

---

## Updating After Code Changes

If `MyTest.cpp` is edited:

1. Double-click `build.bat` — recompiles
2. Double-click `install.bat` — reinstalls (auto-closes Silhouette first)
3. Reopen Silhouette

---

## Installed Location (for reference)

The plugin is installed to this standard OFX path that Silhouette scans automatically:

```
C:\Program Files\Common Files\OFX\Plugins\
└── MyTest.ofx.bundle\
    └── Contents\
        └── Win64\
            └── MyTest.ofx
```

---

## Uninstalling

Open **Admin Command Prompt** (Win + S → type `cmd` → right-click → Run as administrator) and run:

```
rmdir /s /q "C:\Program Files\Common Files\OFX\Plugins\MyTest.ofx.bundle"
```

Restart Silhouette — the plugin will no longer appear.

---

## File Reference

| File | Purpose |
|---|---|
| `MyTest.cpp` | Plugin source code — all UI and HTTP logic |
| `MyTest.vcxproj` | Visual Studio project (portable — uses relative SDK path) |
| `setup.bat` | Downloads OFX SDK headers into `openfx\include\` (run once) |
| `build.bat` | Auto-finds MSBuild and builds Release x64 DLL |
| `install.bat` | Installs to Silhouette with automatic Admin elevation |
| `openfx\include\` | OFX SDK headers (created by `setup.bat`, not in repo) |
| `Release\MyTest.dll` | Compiled output (created by `build.bat`, not in repo) |

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| ZIP extracts with nested folder | GitHub ZIP wraps in a subfolder | Open the inner folder until you see `MyTest.cpp` alongside the `.bat` files |
| `setup.bat` fails to download | No internet or TLS blocked | Check internet connection. Try opening `https://github.com/ofxa/openfx/archive/refs/heads/main.zip` in a browser. |
| `build.bat` — "MSBuild not found" | VS Build Tools not installed | Install Build Tools from the link in Step 1 with C++ workload |
| `build.bat` — compiler errors | SDK headers missing or corrupt | Delete `openfx\include\` folder and re-run `setup.bat` |
| `install.bat` — no UAC prompt | UAC is disabled on this machine | Right-click `install.bat` → Run as administrator manually |
| `install.bat` — "file is locked" | Silhouette is still open | Close Silhouette completely, then re-run `install.bat` |
| Plugin not visible in OFX tab | Silhouette not restarted | Restart Silhouette after installing |
| Parameters panel is empty | Old build from before fixes | Re-run `build.bat` then `install.bat`, then restart Silhouette |
| `Error: Cannot connect` in Status | Backend server not running | Start your backend at `http://localhost:8000` before clicking buttons |

---

## Backend API (same as Silhouette 5.1 api_plugin)

The plugin uses the **Nuke Samurai / api_plugin** API base URL (e.g. `http://localhost:8000`). All endpoints are under **`/api/v1`** (same as `silhouette_api_client.py`).

| Action | Method | Endpoint |
|---|---|---|
| Check Server | GET | `/api/v1/health` |
| Generate | POST | `/api/v1/process_sequence` → then poll `/api/v1/status/{task_id}` → then GET `/api/v1/download_all/{task_id}` (ZIP), extract to Output Directory |
| Cancel Task | DELETE | `/api/v1/tasks/{task_id}` (uses **Last Task ID** from last Generate) |
| Create Selection | *(local)* | Adds a bbox prompt to **Prompts List** using **BBox X1,Y1,X2,Y2** and current frame |
| Create Text Prompt | *(local)* | Adds a text prompt to **Prompts List** |
| Clear AI Selections | *(local)* | Clears **Prompts List** to `{"reverse_tracking":false,"prompts":[]}` |

**Prompts List / Create Selection (match 5.1):** Set **API Plugin Folder** to the path of your `api_plugin` folder (e.g. `C:\...\silhouette 2025\api_plugin`). Then **Create Selection** launches the same bounding-box drawer as 5.1: a Python/OpenCV window opens on the current EXR frame; you draw bbox and P/N points, press **q** when done; the plugin appends the prompt(s) to the Prompts List JSON (with `bbox`, `points_positive`, `points_negative`). **Create Text Prompt** adds a text-only prompt and updates the JSON. If API Plugin Folder is empty, **Create Selection** uses the manual **BBox X1/Y1/X2/Y2** fields.

**Parameter alignment with 5.1:** API Base URL, File Path (Input A), Browse, Frame Range, Model (Matanyone), Erode/Dilate/Max Size, Alpha Mask Method, Reverse Tracking, SAM3 Text Prompt, **API Plugin Folder**, BBox X1/Y1/X2/Y2, Prompts List (JSON), Output Directory, Last Task ID, Status Messages.

All responses and errors appear in **Status Messages**. The backend must be the same API as used by the Silhouette 5.1 `api_plugin` (e.g. Nuke Samurai).
