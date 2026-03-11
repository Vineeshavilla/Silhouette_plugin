@echo off
echo Installing dependencies if needed...
pip install opencv-python PySide2
echo.
echo Starting Bounding Box Tool...
python "%~dp0bbox_standalone.py"
pause
