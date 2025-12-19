import os
import json
import numpy as np
import tensorflow as tf
import uvicorn
from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from PIL import Image
import io
import base64
from groq import Groq
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Global variables for model and indices
model = None
class_indices = {}

MODEL_PATH = "plant_disease_model.h5"
INDICES_PATH = "class_indices.json"
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

@asynccontextmanager
async def lifespan(app: FastAPI):
    global model, class_indices
    
    # Startup: Load Model and Indices
    try:
        if os.path.exists(MODEL_PATH):
            print(f"Loading model from {MODEL_PATH}...")
            model = tf.keras.models.load_model(MODEL_PATH)
            print("Model loaded successfully.")
        else:
            print(f"WARNING: Model file not found at {MODEL_PATH}. Please run train.py first.")

        if os.path.exists(INDICES_PATH):
            print(f"Loading indices from {INDICES_PATH}...")
            with open(INDICES_PATH, 'r') as f:
                class_indices = json.load(f)
                # Ensure keys are integers
                class_indices = {int(k): v for k, v in class_indices.items()}
            print("Indices loaded successfully.")
        else:
            print(f"WARNING: Indices file not found at {INDICES_PATH}.")
    except Exception as e:
        print(f"Error during startup: {e}")
    
    yield
    
    # Shutdown: Clean up resources if needed
    print("Shutting down...")

app = FastAPI(title="Plant Disease Detection API", lifespan=lifespan)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def ensure_model_loaded():
    global model, class_indices
    if model is None and os.path.exists(MODEL_PATH):
        print(f"Lazy loading model from {MODEL_PATH}...")
        model = tf.keras.models.load_model(MODEL_PATH)
    
    if not class_indices and os.path.exists(INDICES_PATH):
        print(f"Lazy loading indices from {INDICES_PATH}...")
        with open(INDICES_PATH, 'r') as f:
            indices = json.load(f)
            class_indices = {int(k): v for k, v in indices.items()}

def preprocess_image(image_bytes):
    img = Image.open(io.BytesIO(image_bytes))
    if img.mode != "RGB":
        img = img.convert("RGB")
    img = img.resize((224, 224))
    img_array = tf.keras.preprocessing.image.img_to_array(img)
    img_array = np.expand_dims(img_array, axis=0)
    img_array = img_array / 255.0  # Normalize
    return img_array

def analyze_disease_with_groq(disease_name):
    if not GROQ_API_KEY:
        return {
            "error": "GROQ_API_KEY not configured",
            "symptoms": ["API Key missing"],
            "summary": "Cannot fetch details.",
            "treatment": [],
            "environment": [],
            "prevention": []
        }

    client = Groq(api_key=GROQ_API_KEY)
    
    prompt = f"""
    Saya adalah asisten ahli patologi tanaman. Pengguna telah memindai tanaman dan terdeteksi penyakit: "{disease_name}".
    
    Tugas Anda adalah memberikan informasi detail mengenai penyakit ini dalam format JSON Bahasa Indonesia.
    
    Mohon berikan respon HANYA berupa JSON valid dengan struktur berikut:
    {{
        "summary": "Jelaskan secara ringkas apa itu penyakit ini, penyebabnya (jamur/bakteri/virus), dan dampaknya pada tanaman.",
        "symptoms": [
            "Sebutkan gejala visual pada daun",
            "Sebutkan gejala pada batang atau buah",
            "Tanda-tanda awal infeksi"
        ],
        "treatment": [
            "Langkah pengobatan pertama (misal: fungisida spesifik)",
            "Cara penanganan bagian yang terinfeksi",
            "Solusi organik atau kimiawi"
        ],
        "prevention": [
            "Langkah pencegahan agar tidak menyebar",
            "Praktik sanitasi kebun",
            "Pemilihan varietas tahan penyakit"
        ],
        "environment": [
            "Kondisi cuaca yang memicu (misal: lembab, panas)",
            "Suhu ideal perkembangan penyakit",
            "Faktor lingkungan lain (tanah, air)"
        ]
    }}
    """

    try:
        completion = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {"role": "system", "content": "Anda adalah ahli pertanian profesional. Berikan jawaban yang akurat, praktis, dan mudah dipahami petani. Output wajib JSON valid."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3,
            response_format={"type": "json_object"}
        )
        
        content = completion.choices[0].message.content
        return json.loads(content)
    except Exception as e:
        print(f"Groq API Error: {e}")
        return {
            "summary": f"Maaf, detail penyakit tidak dapat dimuat saat ini. (Error: {str(e)})",
            "symptoms": ["Data tidak tersedia"],
            "treatment": ["Konsultasikan dengan ahli pertanian setempat"],
            "prevention": [],
            "environment": []
        }

def analyze_image_with_groq_vision(image_bytes):
    if not GROQ_API_KEY:
        return None

    try:
        # Encode image to base64
        base64_image = base64.b64encode(image_bytes).decode('utf-8')
        
        client = Groq(api_key=GROQ_API_KEY)
        
        prompt = """
        Analisis gambar tanaman ini. Identifikasi nama tanaman dan penyakitnya (jika ada).
        Jika tanaman sehat, katakan sehat.
        
        Berikan output HANYA dalam format JSON valid berikut:
        {
            "plant_name": "Nama Tanaman (Bahasa Indonesia)",
            "disease_name": "Nama Penyakit (Bahasa Indonesia) atau 'Sehat'",
            "confidence": 0.95,
            "details": {
                "summary": "Penjelasan singkat penyakit/kondisi",
                "symptoms": ["Gejala 1", "Gejala 2"],
                "treatment": ["Pengobatan 1", "Pengobatan 2"],
                "prevention": ["Pencegahan 1", "Pencegahan 2"],
                "environment": ["Faktor lingkungan"]
            }
        }
        """

        completion = client.chat.completions.create(
            model="meta-llama/llama-4-scout-17b-16e-instruct",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{base64_image}"
                            }
                        }
                    ]
                }
            ],
            temperature=0.1,
            response_format={"type": "json_object"}
        )
        
        content = completion.choices[0].message.content
        return json.loads(content)
    except Exception as e:
        print(f"Groq Vision Error: {e}")
        return None

@app.post("/analyze")
async def analyze_plant(file: UploadFile = File(...)):
    # 1. Read Image
    try:
        contents = await file.read()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid image file: {str(e)}")

    # 2. Try Groq Vision First (Superior Accuracy for Fruits/Complex cases)
    vision_result = analyze_image_with_groq_vision(contents)
    
    if vision_result:
        return {
            "prediction": vision_result.get("disease_name", "Unknown"),
            "plant": vision_result.get("plant_name", "Unknown"),
            "accuracy": f"{vision_result.get('confidence', 0.90):.2%}",
            "details": vision_result.get("details", {})
        }

    # 3. Fallback to Local Model (if Vision API fails)
    ensure_model_loaded()
    if model is None:
        raise HTTPException(status_code=503, detail="Model not loaded and Vision API failed.")

    processed_image = preprocess_image(contents)
    predictions = model.predict(processed_image)
    predicted_class_idx = np.argmax(predictions[0])
    confidence = float(np.max(predictions[0]))
    
    if confidence < 0.5:
        disease_name = "Unknown"
        plant_name = "Unknown"
    else:
        full_label = class_indices.get(predicted_class_idx, "Unknown")
        parts = full_label.split("___")
        plant_name = parts[0] if len(parts) > 0 else "Unknown"
        disease_name = parts[1].replace("_", " ") if len(parts) > 1 else full_label

    # Get details via text LLM if local model was used
    groq_details = analyze_disease_with_groq(f"{disease_name} on {plant_name}")

    return {
        "prediction": disease_name,
        "plant": plant_name,
        "accuracy": f"{confidence:.2%}",
        "details": groq_details
    }

if __name__ == "__main__":
    # Use 127.0.0.1 to avoid firewall issues on some Windows setups
    uvicorn.run(app, host="127.0.0.1", port=8000)
