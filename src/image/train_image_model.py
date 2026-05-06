import argparse
import json
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))
from config import IMAGE_LABELS, IMAGE_METADATA_PATH, IMAGE_MODEL_PATH, MODEL_DIR


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train CNN image classifier using transfer learning.")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--image-size", type=int, default=224)
    parser.add_argument("--batch-size", type=int, default=16)
    return parser.parse_args()


def validate_dataset(data_dir: Path) -> None:
    missing = [label for label in IMAGE_LABELS if not (data_dir / label).exists()]
    if missing:
        raise FileNotFoundError(
            "Image dataset folders missing: "
            + ", ".join(missing)
            + f". Expected folders under {data_dir}."
        )


def main() -> None:
    args = parse_args()
    validate_dataset(args.data_dir)

    import tensorflow as tf

    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    train_ds = tf.keras.utils.image_dataset_from_directory(
        args.data_dir,
        validation_split=0.2,
        subset="training",
        seed=42,
        image_size=(args.image_size, args.image_size),
        batch_size=args.batch_size,
        class_names=IMAGE_LABELS,
    )
    val_ds = tf.keras.utils.image_dataset_from_directory(
        args.data_dir,
        validation_split=0.2,
        subset="validation",
        seed=42,
        image_size=(args.image_size, args.image_size),
        batch_size=args.batch_size,
        class_names=IMAGE_LABELS,
    )

    data_augmentation = tf.keras.Sequential(
        [
            tf.keras.layers.RandomFlip("horizontal"),
            tf.keras.layers.RandomRotation(0.08),
            tf.keras.layers.RandomZoom(0.1),
            tf.keras.layers.RandomContrast(0.15),
        ]
    )

    base_model = tf.keras.applications.MobileNetV2(
        input_shape=(args.image_size, args.image_size, 3),
        include_top=False,
        weights="imagenet",
    )
    base_model.trainable = False

    inputs = tf.keras.Input(shape=(args.image_size, args.image_size, 3))
    x = data_augmentation(inputs)
    x = tf.keras.applications.mobilenet_v2.preprocess_input(x)
    x = base_model(x, training=False)
    x = tf.keras.layers.GlobalAveragePooling2D()(x)
    x = tf.keras.layers.Dropout(0.25)(x)
    outputs = tf.keras.layers.Dense(len(IMAGE_LABELS), activation="softmax")(x)
    model = tf.keras.Model(inputs, outputs)

    model.compile(
        optimizer=tf.keras.optimizers.Adam(learning_rate=0.0005),
        loss="sparse_categorical_crossentropy",
        metrics=["accuracy"],
    )

    callbacks = [
        tf.keras.callbacks.EarlyStopping(
            monitor="val_accuracy", patience=4, restore_best_weights=True
        )
    ]
    history = model.fit(train_ds, validation_data=val_ds, epochs=args.epochs, callbacks=callbacks)

    model.save(IMAGE_MODEL_PATH)
    metadata = {
        "model_type": "MobileNetV2 transfer learning",
        "labels": IMAGE_LABELS,
        "image_size": args.image_size,
        "final_train_accuracy": float(history.history["accuracy"][-1]),
        "final_validation_accuracy": float(history.history["val_accuracy"][-1]),
        "training_note": "Train with real or public underwater images before final evaluation.",
    }
    IMAGE_METADATA_PATH.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    print(f"Saved image model: {IMAGE_MODEL_PATH}")
    print(f"Saved metadata: {IMAGE_METADATA_PATH}")


if __name__ == "__main__":
    main()

