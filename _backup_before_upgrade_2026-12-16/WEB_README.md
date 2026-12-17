# MedSegAssist

Local FastAPI application for research image segmentation. Run `START.bat` on Windows, then open http://127.0.0.1:8000. See `LOCAL_GUIDE.txt` for account setup.

Analysis and Reports have separate screens. Each report is stored with its own study and can be downloaded as a PDF. The report includes a segmentation preview, findings, editable clinician notes, and a research-use notice. The GenAI chat and its Ollama dependency have been removed; reports use the existing model findings and a deterministic summary.

CT accepts NIfTI and analyzes a selected slice. X-ray, MRI and ultrasound accept PNG, JPG, BMP, TIFF, WebP, or single-frame DICOM files. Color images are converted to grayscale. The models remain specialized to their trained modality and anatomy; the application cannot promise useful AI analysis for arbitrary images or translate to every language. No clinical validation is claimed. Use de-identified research images only.
