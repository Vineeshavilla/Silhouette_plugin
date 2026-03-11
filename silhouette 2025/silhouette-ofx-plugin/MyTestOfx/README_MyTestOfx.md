## MyTest OFX Image Effect Plug-in

Minimal, production-correct OpenFX ImageEffect plug-in for Boris FX Silhouette.

### Files

- `MyTest.cpp` – pass-through Filter effect (Source → Output), RGBA 32-bit float.
- `MyTest.vcxproj` / `MyTest.vcxproj.filters` – Visual Studio C++ project (x64 DLL with `.ofx` extension).

### Build (Visual Studio 2019+)

1. Open `MyTest.vcxproj` in Visual Studio.
2. Make sure the platform is **x64** and configuration is **Release** (for production) or **Debug** (for testing).
3. Edit the OpenFX SDK include path:
   - Right-click project → **Properties** → **C/C++ → General → Additional Include Directories**.
   - Replace `C:\SDKs\openfx\include` with your actual OpenFX SDK `include` folder.
4. Confirm language/defines (already set in the project):
   - C++ standard: **/std:c++17**.
   - Preprocessor: `WIN32; _WINDOWS; NDEBUG; _CRT_SECURE_NO_WARNINGS` (Release).
   - Runtime library: **MultiThreadedDLL** (Release).
5. Build the project:
   - The output will be `MyTest.ofx` under `$(SolutionDir)\Release\`.

### Install bundle (Windows, 64-bit)

1. Create the bundle folder:

   `C:\Program Files\Common Files\OFX\Plugins\MyTest.ofx.bundle\Contents\Win64\`

2. Copy the built file:

   - From: `…\Release\MyTest.ofx`
   - To:   `C:\Program Files\Common Files\OFX\Plugins\MyTest.ofx.bundle\Contents\Win64\MyTest.ofx`

3. No additional libraries or files are required.

### Verify in Boris FX Silhouette

1. Restart Silhouette so it rescans OFX plug-ins.
2. In a project with a clip, add an OFX node/effect.
3. Under **Filter** group, you should see a plug-in labeled **“MyTest”**.
4. Apply `MyTest` between a Source and Viewer:
   - The output should be **identical** to the input (pure pass-through, RGBA float).

