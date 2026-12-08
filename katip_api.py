"""
Katip Online API Modülü
https://katiponline.com/api/siralamagetir üzerinden güncel sıralama verilerini çeker.
"""

import logging
import re
import time
from typing import Optional

import requests
from bs4 import BeautifulSoup

from config import KATIP_API_URL, KATIP_LEADERBOARD_PAGE

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": KATIP_LEADERBOARD_PAGE,
}


def puan_formatla(puan: int) -> str:
    """Tam sayı puanı Türk binlik noktalı formata çevir (544495 -> '544.495')."""
    isaret = "-" if puan < 0 else ""
    return f"{isaret}{abs(int(puan)):,}".replace(",", ".")


def puan_ayristir(deger: str) -> Optional[int]:
    """
    HTML veya string puan değerini tam sayıya çevir.
    Örnek: '544.495' -> 544495, '478.505 puan' -> 478505
    """
    if not deger:
        return None
    temiz = BeautifulSoup(str(deger), "html.parser").get_text(strip=True)
    rakamlar = re.sub(r"[^\d]", "", temiz)
    if not rakamlar:
        return None
    return int(rakamlar)


def metin_temizle(deger: str) -> str:
    """HTML içeriğinden saf metni çıkar."""
    if not deger:
        return ""
    return BeautifulSoup(str(deger), "html.parser").get_text(" ", strip=True)


class KatipClient:
    """Session tabanlı Katip Online sıralama istemcisi."""

    def __init__(self, timeout: int = 20):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        self._initialized = False

    def _oturum_baslat(self):
        """İlk çerezleri almak için sıralamalar sayfasını ziyaret et."""
        try:
            self.session.get(
                KATIP_LEADERBOARD_PAGE,
                headers={"Accept": "text/html,application/xhtml+xml"},
                timeout=self.timeout,
            )
            self._initialized = True
        except requests.RequestException as e:
            logger.warning(f"Oturum başlatma uyarısı: {e}")

    def siralamalari_getir(self, adet: int = 10) -> list[dict]:
        """
        İlk `adet` sıradaki kullanıcıları getir.
        Dönen liste öğeleri:
        {
            "sira": int,
            "user_id": str,
            "kullanici_adi": str,
            "puan": int,
            "puan_str": str,
            "rutbe": str,
        }
        """
        if not self._initialized:
            self._oturum_baslat()

        params = {"draw": 1, "start": 0, "length": adet}

        for deneme in range(2):
            try:
                resp = self.session.get(
                    KATIP_API_URL,
                    params=params,
                    timeout=self.timeout,
                )
                if resp.status_code in (401, 403) and deneme == 0:
                    logger.warning(f"HTTP {resp.status_code}, oturum yenileniyor...")
                    self.session.cookies.clear()
                    self._oturum_baslat()
                    time.sleep(2)
                    continue

                resp.raise_for_status()
                veri = resp.json()
                satirlar = veri.get("data") or veri.get("aaData") or []
                return self._satirlari_ayristir(satirlar)
            except (requests.RequestException, ValueError) as e:
                logger.error(f"Katip API hatası (deneme {deneme + 1}): {e}")
                if deneme == 0:
                    self._initialized = False
                    time.sleep(3)

        return []

    def _satirlari_ayristir(self, satirlar: list) -> list[dict]:
        """DataTables satır dizisini yapılandırılmış dict listesine çevir."""
        sonuc = []
        for idx, row in enumerate(satirlar, start=1):
            if not isinstance(row, (list, tuple)) or len(row) < 4:
                continue

            sira_metni = metin_temizle(row[0])
            sira_rakam = re.sub(r"[^\d]", "", sira_metni)
            sira = int(sira_rakam) if sira_rakam else idx

            kullanici_adi = metin_temizle(row[2]) or f"Kullanıcı-{idx}"
            puan = puan_ayristir(row[3])
            if puan is None:
                continue

            rutbe = metin_temizle(row[4]) if len(row) > 4 else ""
            user_id = str(row[6]).strip() if len(row) > 6 and row[6] is not None else ""

            sonuc.append(
                {
                    "sira": sira,
                    "user_id": user_id,
                    "kullanici_adi": kullanici_adi,
                    "puan": puan,
                    "puan_str": puan_formatla(puan),
                    "rutbe": rutbe,
                }
            )
        return sonuc
