"""
Katip Online Bot Watchdog (Bekçi)
Render üzerindeki ana botun ayakta ve aktif (son_kontrol güncel) olup olmadığını denetler.
Çökmüş veya donmuşsa doğrudan Telegram'dan acil uyarı + güncel #1/#2 puan farkını gönderir.

Kullanım:
  python watchdog.py              # Tek seferlik kontrol (GitHub Actions / Görev Zamanlayıcı için)
  python watchdog.py --dry-run    # Telegram atmadan sonucu ekrana basar
  python watchdog.py --loop       # Bilgisayarda arka planda sürekli çalışır
"""

import argparse
import logging
import os
import sys
import time
from datetime import datetime
from typing import Optional

import requests

from config import HEDEF_KULLANICI_AD, HEDEF_KULLANICI_ID, TAKIP_SIRA
from katip_api import KatipClient, puan_formatla
from telegram_bot import _esc, telegram_mesaj_gonder
from tracker import kullanici_bul
from veritabani import simdi_tr

RENDER_BOT_URL = os.environ.get("RENDER_BOT_URL", "https://kpss-bot-3ipa.onrender.com/")
MAX_STALE_SECONDS = int(os.environ.get("MAX_STALE_SECONDS", "600"))
WATCHDOG_INTERVAL = int(os.environ.get("WATCHDOG_INTERVAL", "180"))
REQUEST_TIMEOUT = int(os.environ.get("WATCHDOG_TIMEOUT", "35"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] watchdog: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("watchdog")


def sunucuyu_denetle(url: str = RENDER_BOT_URL, max_stale: int = MAX_STALE_SECONDS) -> tuple[bool, str, Optional[dict]]:
    """
    Ana botun `/` endpoint'ini kontrol eder.
    Dönüş: (saglikli_mi, aciklama, json_veri)
    """
    son_hata = "Bilinmeyen hata"
    for deneme in range(2):
        try:
            resp = requests.get(url, timeout=REQUEST_TIMEOUT)
            if resp.status_code != 200:
                son_hata = f"HTTP {resp.status_code}"
                if deneme == 0:
                    time.sleep(5)
                    continue
                return False, son_hata, None

            veri = resp.json()
            son_kontrol_str = veri.get("son_kontrol")
            if not son_kontrol_str:
                return False, "son_kontrol alanı boş (takip döngüsü başlamamış)", veri

            son_kontrol = datetime.fromisoformat(son_kontrol_str)
            simdi = simdi_tr()
            if son_kontrol.tzinfo is None:
                son_kontrol = son_kontrol.replace(tzinfo=simdi.tzinfo)

            gecen_sn = (simdi - son_kontrol).total_seconds()
            if gecen_sn > max_stale:
                dk = int(gecen_sn // 60)
                return False, f"Takip döngüsü donmuş (son kontrol {dk} dk önce)", veri

            return True, f"Aktif (son kontrol {int(gecen_sn)} sn önce)", veri
        except requests.RequestException as e:
            son_hata = f"Bağlantı/Zaman aşımı: {e}"
            if deneme == 0:
                time.sleep(5)
                continue
        except (ValueError, TypeError) as e:
            son_hata = f"Geçersiz yanıt/tarih formatı: {e}"
            break

    return False, son_hata, None


def acil_durum_mesaji_olustur(sebep: str) -> str:
    """Bot düştüğünde KatipOnline'dan canlı puanları çekip uyarı metni hazırlar."""
    mesaj = (
        f"🆘 <b>TAKİP BOTU PATLADI / YANIT VERMİYOR!</b>\n"
        f"{'─' * 28}\n"
        f"⚠️ <b>Sebep:</b> {_esc(sebep)}\n"
        f"🌐 <b>Hedef:</b> <code>{_esc(RENDER_BOT_URL)}</code>\n"
    )

    try:
        liste = KatipClient(timeout=15).siralamalari_getir(adet=5)
        hedef = kullanici_bul(liste, user_id=HEDEF_KULLANICI_ID, kullanici_adi=HEDEF_KULLANICI_AD)
        ikinci = kullanici_bul(liste, sira=TAKIP_SIRA)
        if hedef and ikinci:
            fark = hedef["puan"] - ikinci["puan"]
            mesaj += (
                f"\n📊 <b>Şu Anki Canlı Durum:</b>\n"
                f"👑 #1 {_esc(hedef['kullanici_adi'])}: <b>{hedef['puan_str']}</b>\n"
                f"🥈 #2 {_esc(ikinci['kullanici_adi'])}: <b>{ikinci['puan_str']}</b>\n"
                f"📏 Fark: <b>{puan_formatla(abs(fark))} puan "
                f"{'öndesin' if fark >= 0 else 'GERİDESİN!'}</b>\n"
            )
    except Exception as e:
        logger.warning(f"Yedek sıralama çekilemedi: {e}")

    mesaj += "\n🔧 Render & UptimeRobot kontrolü gerekiyor."
    return mesaj


def tek_kontrol(dry_run: bool = False) -> bool:
    """Tek bir denetim çalıştırır; sağlıklıysa True döner."""
    ok, aciklama, veri = sunucuyu_denetle()
    if ok:
        logger.info(f"OK — {aciklama}")
        return True

    logger.error(f"SORUN TESPİT EDİLDİ — {aciklama}")
    mesaj = acil_durum_mesaji_olustur(aciklama)
    if dry_run:
        print("=== DRY RUN (TELEGRAM GÖNDERİLMEDİ) ===")
        print(mesaj)
    else:
        telegram_mesaj_gonder(mesaj)
    return False


def dongu_calistir(dry_run: bool = False):
    """Bilgisayarda sürekli izleme modu (düşünce 1 kez, düzelince 1 kez bildirir)."""
    onceki_durum: Optional[bool] = None
    logger.info(f"Watchdog sürekli modda başlatıldı ({WATCHDOG_INTERVAL} sn aralık).")

    while True:
        try:
            ok, aciklama, _ = sunucuyu_denetle()
            if ok:
                logger.info(f"OK — {aciklama}")
                if onceki_durum is False:
                    kurtarma = (
                        f"✅ <b>TAKİP BOTU TEKRAR AKTİF!</b>\n"
                        f"ℹ️ {_esc(aciklama)}"
                    )
                    if dry_run:
                        print(kurtarma)
                    else:
                        telegram_mesaj_gonder(kurtarma)
                onceki_durum = True
            else:
                logger.error(f"SORUN — {aciklama}")
                if onceki_durum is not False:
                    mesaj = acil_durum_mesaji_olustur(aciklama)
                    if dry_run:
                        print(mesaj)
                    else:
                        telegram_mesaj_gonder(mesaj)
                onceki_durum = False
        except Exception as e:
            logger.error(f"Beklenmeyen watchdog hatası: {e}", exc_info=True)

        time.sleep(WATCHDOG_INTERVAL)


def main():
    parser = argparse.ArgumentParser(description="Katip Online Bot Watchdog")
    parser.add_argument("--dry-run", action="store_true", help="Telegram göndermeden test et")
    parser.add_argument("--loop", action="store_true", help="Sürekli arka planda kontrol et")
    args = parser.parse_args()

    if args.loop:
        dongu_calistir(dry_run=args.dry_run)
    else:
        saglikli = tek_kontrol(dry_run=args.dry_run)
        if not saglikli and not args.dry_run:
            sys.exit(1)


if __name__ == "__main__":
    main()
