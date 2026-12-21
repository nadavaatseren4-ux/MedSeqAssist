# Cloud ML deployment

The Render Docker build uses the four original Git LFS checkpoint hashes in
`export_onnx.py`. No training or quantization is performed. It exports the
existing U-Net/ResNet34 network in FP32 as three stages (early encoder, late
encoder, decoder) and compares their output with native PyTorch for each model.
The build refuses to publish a U-Net stage set if numerical parity fails.
The optional, original ChestX-Det PSPNet anatomy guide is also partitioned and
checked against the original network; a failed guide export is explicitly
reported and requires a real supplied mask (instead of a fabricated mask).

The runtime uses ONNX Runtime CPU in a single fresh process per study; the
main FastAPI service does not import PyTorch. The free Render service can
still time out or run out of memory, especially on large images. Images are
limited to 16 million input pixels and the online viewer is resized to at
most 1024 pixels on the longest side. DICOM pixel decoding depends on the
transfer syntax; compressed syntaxes may need an additional decoder.

- MRI, US: use the existing trained models and existing anatomy preprocessing.
- X-ray: use the original PSPNet guide if the build validated it. Otherwise
  attach a genuine single-channel PNG anatomy label mask (0 background,
  1 right lung, 2 left lung, 3 heart).
- CT: use a correctly aligned 3D NIfTI CT plus its actual TotalSegmentator
  multi-label mask (volume dimensions and affine must match). The free
  cloud machine does not run full automatic TotalSegmentator CT anatomy
  inference; that original path remains available locally using the normal
  PyTorch requirements.

Only authorized de-identified research data. ML scores are not medical
diagnoses or clinically calibrated probabilities. Exact prediction parity
on the export test does not establish clinical accuracy. No charges or
paid instance are required by this change.
