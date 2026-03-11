# Step-by-Step: Install MyTest OFX Plugin in Silhouette 2025

Follow these steps in order. Do not skip steps.

---

## Step 1 — Install C++ Build Tools (one-time, if needed)

1. Open: **https://visualstudio.microsoft.com/downloads/**
2. Scroll to **"Tools for Visual Studio"**.
3. Download **"Build Tools for Visual Studio 2022"** (or use full Visual Studio 2022 if you have it).
4. Run the installer.
5. Check **☑ Desktop development with C++**.
6. Click **Install** and wait until it finishes (about 5–10 minutes).

**Skip this step** if you already have Visual Studio 2019/2022 with C++ or Build Tools installed.

---

## Step 2 — Open the plugin folder

1. In File Explorer, go to:
   ```
   C:\Users\VineeshaVilla\Desktop\silhouette 2025\silhouette-ofx-plugin\MyTestOfx
   ```
2. You should see: `MyTest.cpp`, `setup.bat`, `build.bat`, `install.bat`, and other files.

---

## Step 3 — Run setup (download OpenFX SDK, one-time)

1. **Double-click `setup.bat`**.
2. A black command window will open. Wait until it finishes.
3. You should see: **"Setup complete!"** and **"Next step: run build.bat"**.
4. If it says **"OpenFX SDK headers already present"**, that’s fine — go to Step 4.

**Requires internet.** If it fails, check your connection and run `setup.bat` again.

---

## Step 4 — Build the plugin

1. **Double-click `build.bat`**.
2. Wait for the build to finish.
3. You should see: **"Build successful!"** and **"Output: ...\Release\MyTest.ofx"**.
4. If you see **"MSBuild not found"**, go back to Step 1 and install the C++ Build Tools.

---

## Step 5 — Install the plugin (requires Administrator)

1. **Double-click `install.bat`**.
2. When Windows asks **"Do you want to allow this app to make changes?"** → click **Yes**.
3. A new command window will open (as Administrator). Wait until it finishes.
4. You should see: **"Installation successful!"** and the path where the plugin was installed.
5. If Silhouette was open, the script will have closed it. That’s normal.

**If copy fails:** Close Silhouette completely, then run `install.bat` again.

---

## Step 6 — Use the plugin in Silhouette 2025

1. **Open Boris FX Silhouette 2025**.
2. **Open or create a project** and **load a clip** (e.g. an image or video).
3. In the **Nodes** panel at the top, click the **OFX** tab.
4. Find **"MyTest OFX Plugin"** in the list.
5. **Drag** "MyTest OFX Plugin" onto the node graph.
6. **Connect** it between your **Source** and **Output** (or Viewer) nodes.
7. **Click the MyTest node** to select it.
8. The **Controls** panel (left or right) will show all parameters: API URL, file path, frame range, model options, buttons, status, etc.

---

## Quick reference

| Step | What to do |
|------|------------|
| 1 | Install Visual Studio Build Tools with C++ (one-time) |
| 2 | Open folder: `...\MyTestOfx` |
| 3 | Double-click **setup.bat** (one-time) |
| 4 | Double-click **build.bat** |
| 5 | Double-click **install.bat** (click Yes for Admin) |
| 6 | Open Silhouette 2025 → OFX tab → drag "MyTest OFX Plugin" onto the graph |

---

## After you change the code

1. Double-click **build.bat** (recompile).
2. Double-click **install.bat** (reinstall).
3. Restart Silhouette so it loads the new plugin.

---

## Where the plugin is installed

```
C:\Program Files\Common Files\OFX\Plugins\MyTest.ofx.bundle\Contents\Win64\MyTest.ofx
```

Silhouette scans this folder automatically at startup; you don’t need to “import” anything inside the app.
