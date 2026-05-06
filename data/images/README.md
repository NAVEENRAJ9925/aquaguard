# Image Dataset Folder Format

Place images in these four folders before training the CNN:

```text
data/images/
  clean_water/
  moderate_risk/
  hazardous_condition/
  biological_threat/
```

Start with at least 100 images per class if possible. For better accuracy, collect 300+ images per class from your ESP32-CAM and public underwater datasets.

Use transfer learning with:

```powershell
& 'C:\Users\navee\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' src\image\train_image_model.py --data-dir data\images
```

