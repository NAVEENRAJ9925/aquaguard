# Model Architecture

## 1. Sensor ML Model

The sensor model is selected from tabular classifiers trained on numerical readings. The training script compares Random Forest, Gradient Boosting, Decision Tree, and Logistic Regression with cross-validated hyperparameter grids, then saves the best pipeline.

### Inputs

- pH
- Turbidity in NTU
- Temperature in Celsius
- Surface pressure in hPa
- Bottom pressure in hPa
- Pressure difference in hPa
- Turbidity change
- Temperature change

### Output Classes

- `safe`
- `moderate`
- `hazardous`

### Real-Time Use

The ESP32 or server sends one latest reading as JSON. The model returns a class and probability score.

## 2. Image CNN Model

The image model is MobileNetV2 transfer learning.

### Inputs

- Underwater image from ESP32-CAM
- Manual uploaded image from dashboard

### Output Classes

- `clean_water`
- `moderate_risk`
- `hazardous_condition`
- `biological_threat`

## 3. Hybrid Decision Model

The two models are combined only after prediction.

```text
Sensor Reading -> Best selected tabular model -> Sensor Result
Image          -> MobileNetV2                 -> Image Result

Sensor Result + Image Result -> Hybrid Logic -> Final Result
```

This design is called late fusion. It is the best choice here because sensor readings are tabular data and images are visual data.

## Important Accuracy Note

The saved sensor model is trained on generated starter data so the project can run now. It is not a final scientific accuracy result. Final accuracy should be reported only after retraining with real ESP32 sensor data and real/manual image labels.
