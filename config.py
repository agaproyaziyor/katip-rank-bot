# ============================================================
# Katip Online Sıralama Takip Botu - Yapılandırma
# ============================================================
import os

# --- Telegram Ayarları (Mevcut bot token ve chat ID ile aynı) ---
TELEGRAM_BOT_TOKEN = os.environ.get(
    "TELEGRAM_BOT_TOKEN",
    "9269573886:AAHNQH2SCZ4CFa0wp9T5op79aq4O9UC6GEQ",
)
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "8925437490")

# --- Takip Ayarları ---
KATIP_BASE_URL = "https://katiponline.com"
KATIP_LEADERBOARD_PAGE = f"{KATIP_BASE_URL}/siralamalar"
KATIP_API_URL = f"{KATIP_BASE_URL}/api/siralamagetir"

# Takip edilecek ana kullanıcı (1. sıradaki sen)
HEDEF_KULLANICI_AD = os.environ.get("HEDEF_KULLANICI_AD", "agapro")
HEDEF_KULLANICI_ID = os.environ.get("HEDEF_KULLANICI_ID", "73059")

# Takip edilecek sıra (varsayılan 2. sıra: Kenan Akdemir veya o an 2. kimse)
TAKIP_SIRA = int(os.environ.get("TAKIP_SIRA", "2"))

# İkinci öncelikli spesifik rakip ID'si (2. sıradan düşse bile günlük/haftalık raporda görebilmek için)
RAKIP_KULLANICI_ID = os.environ.get("RAKIP_KULLANICI_ID", "18282")
RAKIP_KULLANICI_AD = os.environ.get("RAKIP_KULLANICI_AD", "Kenan Akdemir")

# Kontrol aralığı (saniye) - rastgele aralık ile sunucuyu yormaz
KONTROL_MIN_SANIYE = int(os.environ.get("KONTROL_MIN_SANIYE", "60"))
KONTROL_MAX_SANIYE = int(os.environ.get("KONTROL_MAX_SANIYE", "120"))

# Puan artış bildirimi için minimum eşik (1 = en ufak 1 puanlık artışta bile haber ver)
MIN_ARTIS_ESIGI = int(os.environ.get("MIN_ARTIS_ESIGI", "1"))

# Saat dilimi (Türkiye saati - Render sunucusu UTC olduğu için şart!)
TIMEZONE = "Europe/Istanbul"

# Veritabanı
DB_PATH = os.environ.get("DB_PATH", "katip_takip.db")

# Loglama
LOG_SEVIYE = os.environ.get("LOG_SEVIYE", "INFO")
