# Deployment (research demo only)
1. Create a Hugging Face Docker Space (blank Docker template). Upload root files including Dockerfile, app.py, inference.py, requirements.txt, static/, results/names.json and sample JPGs. Keep the Space README YAML metadata (sdk: docker, app_port: 7860). Do not upload patient data or secrets.
2. In Space Settings add variable MEDSEG_ORIGINS=https://med-seq-assist.vercel.app (replace with actual Vercel origin; comma-separated origins supported). Optional MEDSEG_DATA=/data/studies only if persistent storage is mounted. Otherwise SQLite and uploads are ephemeral.
3. Check https://YOUR-SPACE.hf.space/api/health. This checks API only, not models.
4. Set frontend/config.js MEDSEG_API to the actual Space URL. Push changed files to GitHub.
5. Vercel project Settings: Root Directory=frontend, Framework=Other, no build/install command, output directory=.; redeploy. Use actual Vercel URL in Space CORS setting.
6. Test X-ray, MRI, ultrasound samples and a de-identified CT NIfTI, review, approve/reject, print PDF. CT CPU may be slow or exceed RAM; model downloads need internet. Free Spaces may sleep or lose files on restart. No GenAI service is included in original source.

Public demo has no user authentication or per-user data isolation. Anyone with API access can view or change demo studies. Do not use real patient data or clinical decisions. PDF is browser Print / Save as PDF. Cloud build and real inference have not been tested here.
