import os
from dotenv import load_dotenv

# override=True: Windows'ta kullanıcı düzeyinde kalmış ESKİ bir ortam değişkeni (ör. iptal
# edilmiş OPENROUTER_API_KEY) .env'deki geçerli anahtarı gölgeliyordu ("User not found" 401).
# Artık .env her zaman doğru kaynak.
load_dotenv(override=True)

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
# Ana sohbet modeli. `deepseek-chat` = tam kapasite (thinking destekli); `deepseek-flash`
# yalnız hız gereken yardımcı çağrılarda tercih edilir. Fiyatları aynı olduğu için
# varsayılan artık chat (v0.11.1).
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
# Yardımcı çağrılar (learn/summarize/status) için hızlı/ucuz model. Chat ile aynı fiyat
# olsa da arka plan işlerinde gecikmeyi ve gereksiz tam kapasiteyi önler.
DEEPSEEK_FAST_MODEL = os.getenv("DEEPSEEK_FAST_MODEL", "deepseek-flash")

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_VISION_MODEL = os.getenv("OPENROUTER_VISION_MODEL", "qwen/qwen3-vl-235b-a22b-instruct")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = "gemini-3.8-flash"
GEMINI_VISION_MODEL = os.getenv("GEMINI_VISION_MODEL", "gemini-3.5-flash-lite")

CARTESIA_API_KEY = os.getenv("CARTESIA_API_KEY")
CARTESIA_VOICE_ID = os.getenv("CARTESIA_VOICE_ID")
CARTESIA_MODEL = os.getenv("CARTESIA_MODEL", "sonic-latest")

ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "cgSgspJ2msm6clMCkdW9")
ELEVENLABS_MODEL = os.getenv("ELEVENLABS_MODEL", "eleven_flash_v2_5")

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_WHISPER_MODEL = os.getenv("GROQ_WHISPER_MODEL", "whisper-large-v3")

# --- Seslendirme sağlayıcısı (Fish Audio birincil; Cartesia yedek) ---
TTS_PROVIDER = os.getenv("TTS_PROVIDER", "fish")          # fish | cartesia | auto
FISH_API_KEY = os.getenv("FISH_API_KEY")
FISH_BASE_URL = os.getenv("FISH_BASE_URL", "https://api.fish.audio")
# drama-3 = dramatik/çok konuşmacılı model ($50/M UTF-8 bayt); s2.1-pro ($15/M) ve
# s2.1-pro-free ($0, fair-use) alternatifler. Tanınmayan değer Fish'te sessizce s2.1-pro'ya düşer.
FISH_MODEL = os.getenv("FISH_MODEL", "drama-3")
FISH_LATENCY = os.getenv("FISH_LATENCY", "balanced")      # balanced | normal
# S2/drama-3 [bracket] duygu etiketleri TTS'e geçsin mi? (0/false → hepsi seslendirmeden önce silinir)
FISH_EMOTION_TAGS = os.getenv("FISH_EMOTION_TAGS", "1").strip().lower() not in ("0", "false", "no", "off")
FISH_VOICE_ID = os.getenv("FISH_VOICE_ID", "")            # klon sonrası data/preferences.json'a da yazılır