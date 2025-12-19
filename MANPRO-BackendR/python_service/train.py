import os
import json
import numpy as np
import tensorflow as tf
from tensorflow.keras.preprocessing.image import ImageDataGenerator
from tensorflow.keras.applications import MobileNetV2
from tensorflow.keras.layers import Dense, GlobalAveragePooling2D, Dropout
from tensorflow.keras.models import Model
from tensorflow.keras.optimizers import Adam
import kagglehub
import socket

# Configuration
IMG_SIZE = (224, 224)
BATCH_SIZE = 32
EPOCHS = 10
LEARNING_RATE = 0.0001
MODEL_SAVE_PATH = "plant_disease_model.h5"
INDICES_SAVE_PATH = "class_indices.json"

def download_dataset():
    print("Downloading PlantVillage dataset via KaggleHub...")
    try:
        # Increase socket timeout to prevent read timeouts on slow connections
        socket.setdefaulttimeout(600)  # 10 minutes
        
        # Download latest version
        path = kagglehub.dataset_download("mohitsingh1804/plantvillage")
        print("Dataset downloaded to:", path)
        return path
    except Exception as e:
        print(f"\n[ERROR] Automatic download failed: {e}")
        print("---------------------------------------------------")
        print("OPTION 1: Try running this script again.")
        print("OPTION 2: Download manually from https://www.kaggle.com/datasets/mohitsingh1804/plantvillage")
        print("          Extract it to a folder named 'dataset' in this directory.")
        print("---------------------------------------------------")
        raise e

def build_model(num_classes):
    print("Building MobileNetV2 model...")
    base_model = MobileNetV2(weights='imagenet', include_top=False, input_shape=IMG_SIZE + (3,))
    
    # Freeze base model
    base_model.trainable = False
    
    x = base_model.output
    x = GlobalAveragePooling2D()(x)
    x = Dense(128, activation='relu')(x)
    x = Dropout(0.2)(x)
    predictions = Dense(num_classes, activation='softmax')(x)
    
    model = Model(inputs=base_model.input, outputs=predictions)
    
    model.compile(optimizer=Adam(learning_rate=LEARNING_RATE),
                  loss='categorical_crossentropy',
                  metrics=['accuracy'])
    return model

def train():
    # 1. Download Data
    try:
        dataset_path = download_dataset()
    except Exception:
        # Fallback: Check if user manually placed it in 'dataset' folder
        if os.path.exists("dataset"):
            print("[INFO] Found 'dataset' folder. Using local manual copy.")
            dataset_path = os.path.abspath("dataset")
        else:
            print("[FATAL] Could not download dataset and no local 'dataset' folder found.")
            return

    # The dataset structure from kagglehub usually needs inspection. 
    # Assuming the path points to a folder containing 'PlantVillage' folder which has the classes.
    # We might need to adjust the path based on the actual download structure.
    # Common structure: path/PlantVillage/val/...
    
    # Let's try to find the directory with class folders
    # We look for a folder that contains "PlantVillage" or just use the root if it has many folders
    data_dir = dataset_path
    
    # Walk to find the folder containing class folders (e.g. Potato___Early_blight)
    # Heuristic: Find a folder that has more than 5 subfolders, assuming those are classes
    found_data_dir = False
    for root, dirs, files in os.walk(dataset_path):
        if len(dirs) > 5:
            # Check if these look like class names (contain "___")
            if any("___" in d for d in dirs):
                data_dir = root
                found_data_dir = True
                break
    
    if not found_data_dir:
        # Fallback logic: check for 'PlantVillage' folder specifically
        possible_path = os.path.join(dataset_path, "PlantVillage")
        if os.path.exists(possible_path):
            data_dir = possible_path

    print(f"Using data directory: {data_dir}")

    # 2. Data Generators
    train_datagen = ImageDataGenerator(
        rescale=1./255,
        rotation_range=20,
        width_shift_range=0.2,
        height_shift_range=0.2,
        shear_range=0.2,
        zoom_range=0.2,
        horizontal_flip=True,
        validation_split=0.2
    )

    print("Preparing data generators...")
    try:
        train_generator = train_datagen.flow_from_directory(
            data_dir,
            target_size=IMG_SIZE,
            batch_size=BATCH_SIZE,
            class_mode='categorical',
            subset='training'
        )

        validation_generator = train_datagen.flow_from_directory(
            data_dir,
            target_size=IMG_SIZE,
            batch_size=BATCH_SIZE,
            class_mode='categorical',
            subset='validation'
        )
    except FileNotFoundError:
        print(f"Error: Could not find images in {data_dir}. Please check the downloaded dataset structure.")
        return

    num_classes = train_generator.num_classes
    class_indices = train_generator.class_indices
    # Invert map to get ID -> Label
    idx_to_label = {v: k for k, v in class_indices.items()}
    
    print(f"Found {num_classes} classes.")

    # 3. Build & Train
    model = build_model(num_classes)
    
    print("Starting training...")
    history = model.fit(
        train_generator,
        steps_per_epoch=train_generator.samples // BATCH_SIZE,
        validation_data=validation_generator,
        validation_steps=validation_generator.samples // BATCH_SIZE,
        epochs=EPOCHS
    )

    # 4. Save Model & Indices
    print(f"Saving model to {MODEL_SAVE_PATH}...")
    model.save(MODEL_SAVE_PATH)
    
    print(f"Saving class indices to {INDICES_SAVE_PATH}...")
    with open(INDICES_SAVE_PATH, 'w') as f:
        json.dump(idx_to_label, f)
        
    print("Training complete!")

if __name__ == "__main__":
    train()
