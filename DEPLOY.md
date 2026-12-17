# Local and cloud setup

This application is a research prototype. Do not upload identifiable patient data. Install Python 3.11, then run `START.bat` on Windows or start Uvicorn with `python -m uvicorn app:app --host 127.0.0.1 --port 8000`. The first run installs the packages in `requirements.txt`. Set `MEDSEG_DOCTOR_PASSWORD` before the first start to create or reset the full access doctor account; on Windows, use `START_DOCTOR.ps1`.

Completed cases appear independently in the Reports section. Each report has a direct PDF download. CT accepts NIfTI and currently analyzes one selected slice. X-ray, MRI and ultrasound accept PNG, JPG, BMP, TIFF, WebP, or single-frame DICOM. These file formats do not expand the AI models' training scope: the available models are research models for specific modalities and are not clinically validated.

Docker: build `docker build -t medsegassist .` and run with persistent storage for `/data`, plus a doctor password. Use HTTPS and set `MEDSEG_SECURE_COOKIE=1` behind a trusted reverse proxy. Single worker only. No public deployment has been provisioned or verified. Model downloads, hardware requirements, and cloud-host limits depend on the selected host.
