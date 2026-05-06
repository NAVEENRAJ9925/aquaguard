# Underwater Water Quality AI Models

Model-first starter project for an IoT and Edge AI based underwater water quality monitoring system.

## Model Architecture

The system uses two independent models and combines their predictions in a hybrid decision layer:

1. Sensor ML model
   - Input: pH, turbidity, temperature, surface pressure, bottom pressure
   - Derived features: pressure difference, rolling turbidity change, rolling temperature change
   - Training: compares Random Forest, Gradient Boosting, Decision Tree, and Logistic Regression, then saves the best model
   - Output: `safe`, `moderate`, `hazardous`

2. Image CNN model
   - Input: underwater image from ESP32-CAM or manual upload
   - Output: `clean_water`, `moderate_risk`, `hazardous_condition`, `biological_threat`

3. Hybrid decision model
   - Input: sensor prediction and image prediction
   - Output: final threat level

## Quick Start

Use the bundled Python if available:

```powershell
& 'C:\Users\navee\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m pip install -r requirements.txt
.\run_backend.ps1
```

The backend uses PostgreSQL. Create a database first, then set `DATABASE_URL` before starting:

```powershell
createdb aquaguard
$env:DATABASE_URL="postgresql://postgres:postgres@localhost:5432/aquaguard"
.\run_backend.ps1
```

Open the app:

```text
http://127.0.0.1:8000
```

Demo login:

```text
Email: admin@aquaguard.local
Password: admin123
```

For deployment, set `DATABASE_URL` to the PostgreSQL connection string provided by your host. The app creates tables and seeds the demo admin user on first startup.

## Docker With PostgreSQL

If you do not have PostgreSQL installed locally, run the app and database together:

```powershell
docker compose up --build
```

Then open:

```text
http://127.0.0.1:8000
```

The included `docker-compose.yml` starts PostgreSQL 16 and stores database data in the `postgres_data` Docker volume.

## Model Quick Start

```powershell
& 'C:\Users\navee\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' src\sensor\generate_starter_sensor_data.py
& 'C:\Users\navee\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' src\sensor\train_sensor_model.py
```

For the CNN:

```powershell
& 'C:\Users\navee\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' src\image\train_image_model.py --data-dir data\images
```

Expected image folder format:

```text
data/images/
  clean_water/
  moderate_risk/
  hazardous_condition/
  biological_threat/
```

## Current Strategy Without Real Data

The sensor model is trained using realistic starter data generated from threshold ranges. This is useful for development only. Once real ESP32 data is collected, replace `data/sensor/starter_sensor_data.csv` with your real CSV and retrain.

The image model uses transfer learning. It should be trained after you collect or download images for the four classes.
