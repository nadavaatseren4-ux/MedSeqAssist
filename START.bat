@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3.11 -m venv .venv
if errorlevel 1 goto fail
.venv\Scripts\python.exe -c "import importlib.metadata as m; [m.version(x) for x in ['fastapi','uvicorn','torch','opencv-python','nibabel','segmentation-models-pytorch','reportlab','pydicom','torchxrayvision','TotalSegmentator']]" >nul 2>nul
if errorlevel 1 (
  echo Required packages are missing. Installing them now...
  .venv\Scripts\python.exe -m pip install -r requirements.txt
  if errorlevel 1 goto fail
)
if not exist models\unet_ct_mc_guided.pt echo Warning: CT model weights are missing.
if not exist models\unet_mri_mc_guided.pt echo Warning: MRI model weights are missing.
if not exist models\unet_us_mc_guided.pt echo Warning: ultrasound model weights are missing.
if not exist models\unet_xray_mc_guided.pt echo Warning: X-ray model weights are missing.
echo Open http://127.0.0.1:8000 in your browser. Press Ctrl+C to stop.
.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
if errorlevel 1 goto fail
exit /b 0
:fail
echo Startup failed. Check Python 3.11, installed packages, and the error above.
pause
