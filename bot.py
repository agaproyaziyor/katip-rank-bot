"""
Katip Online Sıralama Takip Botu - Ana Modül
Flask web sunucusu (UptimeRobot için) + Arka plan takipçisi + Telegram komutları.
"""

import logging
import os
import random
import sys
import threading
import time
from datetime import datetime

from flask import Flask, jsonify

from config import (
    DB_PATH,
    HEDEF_KULLANICI_AD,
    HEDEF_KULLANICI_ID,
    KONTROL_MAX_SANIYE,
    KONTROL_MIN_SANIYE,
    LOG_SEVIYE,
    TAKIP_SIRA,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
)
from katip_api import KatipClient, puan_formatla
from telegram_bot import telegram_guncellemeleri_al, telegram_mesaj_gonder
from tracker import anlik_durum_raporu_hazirla, kontrol_ve_raporla, kullanici_bul
from veritabani import (
    ayar_getir,
    ayar_kaydet,
    simdi_tr,
    son_durum_getir,
    veritabani_olustur,
)

app = Flask(__name__)

bot_baslangic = simdi_tr()
son_kontrol_zamani = None
son_liste_cache = []
_baslat_lock = threading.Lock()
_baslatildi = False


def loglama_ayarla():
    seviye = getattr(logging, LOG_SEVIYE.upper(), logging.INFO)
    logging.basicConfig(
        level=seviye,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[logging.StreamHandler(sys.stdout)],
    )


logger = logging.getLogger("Katip-Rank-Bot")


@app.route("/")
def anasayfa():
    uptime = str(simdi_tr() - bot_baslangic).split(".")[0]
    hedef = son_durum_getir("hedef", db_path=DB_PATH)
    ikinci = son_durum_getir("ikinci_sira", db_path=DB_PATH)
    fark = None
    if hedef and ikinci:
        fark = puan_formatla(hedef["puan"] - ikinci["puan"])

    return jsonify(
        {
            "durum": "aktif",
            "bot": "Katip Online Sıralama Takip Botu",
            "uptime": uptime,
            "son_kontrol": son_kontrol_zamani.isoformat() if son_kontrol_zamani else None,
            "birinci": hedef["kullanici_adi"] if hedef else None,
            "birinci_puan": puan_formatla(hedef["puan"]) if hedef else None,
            "ikinci": ikinci["kullanici_adi"] if ikinci else None,
            "ikinci_puan": puan_formatla(ikinci["puan"]) if ikinci else None,
            "fark": fark,
        }
    )


@app.route("/health")
def health():
    return "OK", 200


@app.route("/durum")
def durum():
    return jsonify({"son_kontrol": str(son_kontrol_zamani), "ilk_5": son_liste_cache[:5]})


def baslangic_mesaji_gonder_ilk_kez(liste: list[dict]):
    """Veritabanı yeni kurulmuşsa açılış özetini bir kez gönder."""
    if ayar_getir("baslangic_mesaji_atildi", db_path=DB_PATH) == "1":
        return

    hedef = kullanici_bul(liste, user_id=HEDEF_KULLANICI_ID, kullanici_adi=HEDEF_KULLANICI_AD)
    ikinci = kullanici_bul(liste, sira=TAKIP_SIRA)

    if hedef and ikinci:
        fark = puan_formatla(hedef["puan"] - ikinci["puan"])
        mesaj = (
            f"🚀 <b>Katip Online Takip Botu Başlatıldı!</b>\n\n"
            f"👑 #1 {hedef['kullanici_adi']}: <b>{hedef['puan_str']} puan</b>\n"
            f"🥈 #2 {ikinci['kullanici_adi']}: <b>{ikinci['puan_str']} puan</b>\n"
            f"📏 Fark: <b>{fark} puan öndesin</b>\n\n"
            f"⏰ Her 1-2 dakikada kontrol ediliyor.\n"
            f"📊 Günlük rapor: her gece 00:00 (TR)\n"
            f"🗓 Haftalık rapor: Pazardan Pazara 00:00 (TR)\n"
            f"💬 Anlık bakmak için: <code>/durum</code>"
        )
        if telegram_mesaj_gonder(mesaj):
            ayar_kaydet("baslangic_mesaji_atildi", "1", db_path=DB_PATH)


def takip_dongusu():
    """Rastgele 60-120 sn aralıklarla Katip Online sıralamasını kontrol eder."""
    global son_kontrol_zamani, son_liste_cache

    client = KatipClient()

    while True:
        try:
            liste = client.siralamalari_getir(adet=10)
            if liste:
                son_liste_cache = liste
                son_kontrol_zamani = simdi_tr()
                baslangic_mesaji_gonder_ilk_kez(liste)
                kontrol_ve_raporla(liste, simdi=son_kontrol_zamani, db_path=DB_PATH)
            else:
                logger.warning("Sıralama listesi alınamadı, bir sonraki denemede tekrar denenecek.")
        except Exception as e:
            logger.error(f"Takip döngüsü hatası: {e}", exc_info=True)

        bekleme = random.randint(KONTROL_MIN_SANIYE, KONTROL_MAX_SANIYE)
        time.sleep(bekleme)


def komut_dongusu():
    """Telegram'dan gelen /durum ve /yardim komutlarını dinler."""
    client = KatipClient()
    offset_str = ayar_getir("telegram_offset", db_path=DB_PATH)
    offset = int(offset_str) if offset_str and offset_str.isdigit() else None

    while True:
        try:
            guncellemeler = telegram_guncellemeleri_al(offset=offset)
            for upd in guncellemeler:
                upd_id = upd.get("update_id")
                if upd_id is not None:
                    offset = upd_id + 1
                    ayar_kaydet("telegram_offset", str(offset), db_path=DB_PATH)

                msg = upd.get("message") or {}
                chat_id = str((msg.get("chat") or {}).get("id", ""))
                text = (msg.get("text") or "").strip().lower()

                if chat_id != str(TELEGRAM_CHAT_ID) or not text:
                    continue

                if text.startswith("/durum") or text.startswith("/siralama"):
                    liste = client.siralamalari_getir(adet=10) or son_liste_cache
                    if liste:
                        ozet = anlik_durum_raporu_hazirla(liste, simdi=simdi_tr(), db_path=DB_PATH)
                        telegram_mesaj_gonder(ozet, chat_id=chat_id)
                    else:
                        telegram_mesaj_gonder("⚠️ Şu an siteden veri çekilemedi, birazdan tekrar dene.", chat_id=chat_id)

                elif text.startswith("/yardim") or text.startswith("/start"):
                    yardim = (
                        "🤖 <b>Katip Online Takip Botu Komutları</b>\n\n"
                        "• <code>/durum</code> — İlk 5 sıralamayı, bugünkü ve haftalık puanları gösterir\n"
                        "• <code>/yardim</code> — Bu yardım mesajını gösterir\n\n"
                        "Otomatik bildirimler:\n"
                        "• 2. sıradaki rakip puan kastığında anında bildirim\n"
                        "• Her gün 00:00'da günlük özet\n"
                        "• Her Pazar 00:00'da haftalık özet"
                    )
                    telegram_mesaj_gonder(yardim, chat_id=chat_id)
        except Exception as e:
            logger.debug(f"Komut döngüsü uyarısı: {e}")

        time.sleep(5)


def arka_plani_baslat():
    """Hem `python bot.py` hem de gunicorn altında thread'leri bir kez başlat."""
    global _baslatildi
    with _baslat_lock:
        if _baslatildi:
            return
        loglama_ayarla()
        veritabani_olustur(DB_PATH)
        logger.info("Katip Online Sıralama Takip Botu başlatılıyor...")

        threading.Thread(target=takip_dongusu, daemon=True, name="TakipThread").start()
        threading.Thread(target=komut_dongusu, daemon=True, name="KomutThread").start()
        _baslatildi = True


if __name__ == "__main__":
    arka_plani_baslat()
    port = int(os.environ.get("PORT", 5000))
    logger.info(f"Web sunucusu port {port}'da başlatılıyor...")
    app.run(host="0.0.0.0", port=port)
else:
    arka_plani_baslat()
