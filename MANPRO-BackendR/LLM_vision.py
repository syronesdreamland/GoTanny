import os
import sys
import json
import base64
import mimetypes
from glob import iglob
from dotenv import load_dotenv
from groq import Groq

# Ensure UTF-8 stdout
sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')

load_dotenv()

ALLOWED_CLASSES = [
    {"fruit": "guava", "disease": "Alternaria"},
    {"fruit": "mango", "disease": "Rot"},
    {"fruit": "mango", "disease": "Anthracnose"},
    {"fruit": "mango", "disease": "Alternaria"},
    {"fruit": "pomegranate", "disease": "Anthracnose"},
    {"fruit": "pomegranate", "disease": "Alternaria"},
    {"fruit": "pomegranate", "disease": "Rot"},
    {"fruit": "apple", "disease": "Alternaria"},
]

def _infer_mime(path: str) -> str:
    mime, _ = mimetypes.guess_type(path)
    return mime or "image/jpeg"

def _encode_image(image_path):
    with open(image_path, "rb") as image_file:
        return base64.b64encode(image_file.read()).decode('utf-8')

def analyze_fruit_disease(image_path: str) -> dict:
    """
    Klasifikasi penyakit buah menggunakan Groq (Llama 3.2 Vision).
    """
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise ValueError("GROQ_API_KEY tidak ditemukan di environment variables")

    if not os.path.exists(image_path):
        raise FileNotFoundError(f"Image tidak ditemukan: {image_path}")

    print(f"[LOG] Inisialisasi Groq client", file=sys.stderr)
    client = Groq(api_key=api_key)
    
    # Encode image to base64
    base64_image = _encode_image(image_path)
    mime_type = _infer_mime(image_path)
    data_url = f"data:{mime_type};base64,{base64_image}"

    classes_text = "\n".join([f"- {c['fruit']}: {c['disease']}" for c in ALLOWED_CLASSES])

    system_prompt = (
        "Anda adalah pakar patologi tanaman. Klasifikasikan penyakit dari gambar buah "
        "(apel, mangga, jambu biji, delima) menjadi salah satu kelas yang tersedia. "
        "Jawab dalam bahasa Indonesia. Gunakan observasi visual seperti bercak, "
        "warna, pola lesi, tekstur, dan lokasi pada buah untuk alasan Anda."
    )

    user_prompt = f"""
TUGAS:
1) Pilih tepat SATU pasangan (fruit, disease) dari daftar berikut:
{classes_text}

2) Berikan hasil dalam JSON DENGAN FORMAT PASTI berikut (jangan ada teks di luar JSON):
{{
  "fruit": "apple|mango|guava|pomegranate",
  "disease": "Alternaria|Anthracnose|Rot",
  "confidence": 0.0-1.0,
  "reasons": ["alasan singkat berbasis observasi visual"],
  "symptoms": ["gejala khas pada buah"],
  "summary": "ringkasan penyakit pada buah",
  "control": ["pengendalian (cultural/monitoring/pruning)"] ,
  "treatment": ["pengobatan (mis. fungisida sesuai label, bio-control)"] ,
  "extra_info": ["informasi tambahan terkait penyakit pada tanaman"],
  "environment_factors": ["kelembapan, suhu, curah hujan, ventilasi kebun, dll"]
}}

CATATAN:
- Pastikan "fruit" dan "disease" cocok dengan salah satu kelas yang disediakan.
- Jika ragu, tetap pilih kelas TERDEKAT dan turunkan "confidence".
- Hindari diagnosis umum di luar pilihan. Jangan prediksi varietas.
"""

    print(f"[LOG] Mengirim request ke Groq (Llama 3.2 Vision)", file=sys.stderr)
    
    try:
        completion = client.chat.completions.create(
            model="llama-3.2-90b-vision-preview",
            messages=[
                {
                    "role": "system",
                    "content": system_prompt
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": user_prompt
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": data_url
                            }
                        }
                    ]
                }
            ],
            temperature=0.1,
            max_tokens=2048,
            top_p=1,
            stream=False,
            response_format={"type": "json_object"},
        )
        
        print("[LOG] Response diterima", file=sys.stderr)
        content = completion.choices[0].message.content
        return json.loads(content)
        
    except Exception as e:
        print(f"[ERROR] Groq API Error: {e}", file=sys.stderr)
        return {
            "fruit": "unknown",
            "disease": "unknown",
            "confidence": 0.0,
            "reasons": [f"Error: {str(e)}"],
            "symptoms": [],
            "summary": "Gagal memproses gambar.",
            "control": [],
            "treatment": [],
            "extra_info": [],
            "environment_factors": []
        }

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("[ERROR] Usage: python LLM_vision.py <image_path>", file=sys.stderr)
        print(json.dumps({"success": False, "error": "Missing image_path"}))
        sys.exit(1)

    image_path = sys.argv[1]
    try:
        result = analyze_fruit_disease(image_path)
        print(json.dumps({"success": True, "result": result}, ensure_ascii=False))
        sys.exit(0)
    except Exception as e:
        print(f"[ERROR] {str(e)}", file=sys.stderr)
        print(json.dumps({"success": False, "error": str(e)}))
        sys.exit(1)
