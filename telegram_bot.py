"""
Katip Online Sıralama Takip Botu - Telegram Bildirim & Komut Modülü
Mevcut Telegram bot token ve chat ID'yi kullanır.
"""

import html
import logging
import time
from typing import Optional

import requests

from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from katip_api import puan_formatla

logger = logging.getLogger(__name__)

TELEGRAM_API_URL = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"


def _esc(metin: str) -> str:
    return html.escape(str(metin or ""))


def telegram_mesaj_gonder(metin: str, chat_id: Optional[str] = None, parse_mode: str = "HTML") -> bool:
    """Telegram'a mesaj gönder."""
    hedef_chat = str(chat_id or TELEGRAM_CHAT_ID)
    url = f"{TELEGRAM_API_URL}/sendMessage"
    payload = {
        "chat_id": hedef_chat,
        "text": metin,
        "parse_mode": parse_mode,
        "disable_web_page_preview": True,
    }

    for deneme in range(2):
        try:
            resp = requests.post(url, json=payload, timeout=20)
            data = resp.json()
            if data.get("ok"):
                return True
            logger.error(f"Telegram API hatası: {data.get('description')}")
            return False
        except requests.RequestException as e:
            logger.error(f"Telegram bağlantı hatası (deneme {deneme + 1}): {e}")
            time.sleep(2)
    return False


def telegram_guncellemeleri_al(offset: Optional[int] = None) -> list[dict]:
    """Kullanıcıdan gelen komutları (/durum vb.) kısa timeout ile kontrol et."""
    url = f"{TELEGRAM_API_URL}/getUpdates"
    params = {"timeout": 0, "limit": 20}
    if offset is not None:
        params["offset"] = offset
    try:
        resp = requests.get(url, params=params, timeout=10)
        data = resp.json()
        if data.get("ok"):
            return data.get("result", [])
    except requests.RequestException as e:
        logger.debug(f"getUpdates hatası: {e}")
    return []


def rakip_puan_artis_mesaji(
    rakip: dict,
    eski_puan: int,
    artis: int,
    gunluk_toplam: int,
    hedef: Optional[dict],
) -> str:
    """2. sıradaki rakip puan kastığında atılacak bildirim."""
    ad = _esc(rakip["kullanici_adi"])
    yeni_puan_str = puan_formatla(rakip["puan"])
    eski_puan_str = puan_formatla(eski_puan)
    artis_str = puan_formatla(artis)
    gunluk_str = puan_formatla(gunluk_toplam)

    mesaj = (
        f"🚨 <b>RAKİP PUAN KASTI! (#{rakip['sira']})</b>\n"
        f"{'─' * 28}\n"
        f"👤 <b>{_esc(ad)}</b>\n"
        f"📈 Anlık Artış: <b>+{artis_str} puan</b>\n"
        f"🔢 Puan: <code>{eski_puan_str}</code> → <b>{yeni_puan_str}</b>\n"
        f"📅 Bugün Toplam (00:00'dan beri): <b>+{gunluk_str} puan</b>\n"
    )

    if hedef:
        fark = hedef["puan"] - rakip["puan"]
        fark_str = puan_formatla(abs(fark))
        hedef_str = puan_formatla(hedef["puan"])
        mesaj += f"\n👑 Senin Puanın ({_esc(hedef['kullanici_adi'])}): <b>{hedef_str}</b>\n"
        if fark > 0:
            uyari = " ⚠️ FARK AZALIYOR!" if fark < 5000 else ""
            mesaj += f"📏 Aradaki Fark: <b>{fark_str} puan öndesin</b>{uyari}"
        elif fark == 0:
            mesaj += "⚖️ <b>Puanlar EŞİT!</b>"
        else:
            mesaj += f"🔥 <b>{fark_str} puan GERİDESİN!</b>"

    return mesaj


def ikinci_sira_degisti_mesaji(eski_ikinci: dict, yeni_ikinci: dict, hedef: Optional[dict]) -> str:
    """2. sıradaki isim değiştiğinde bildirim."""
    mesaj = (
        f"🔄 <b>2. SIRA DEĞİŞTİ!</b>\n"
        f"{'─' * 28}\n"
        f"📉 Önceki #2: {_esc(eski_ikinci['kullanici_adi'])} ({puan_formatla(eski_ikinci['puan'])})\n"
        f"📈 Yeni #2: <b>{_esc(yeni_ikinci['kullanici_adi'])}</b> (<b>{puan_formatla(yeni_ikinci['puan'])}</b>)\n"
    )
    if hedef:
        fark = hedef["puan"] - yeni_ikinci["puan"]
        mesaj += (
            f"\n👑 Senin Puanın: <b>{puan_formatla(hedef['puan'])}</b>\n"
            f"📏 Yeni #2 ile Fark: <b>{puan_formatla(fark)} puan</b>"
        )
    return mesaj


def birincilik_alarm_mesaji(birinci: dict, hedef: Optional[dict]) -> str:
    """agapro 1. sırayı kaybederse kritik uyarı."""
    mesaj = (
        f"🆘 <b>KRİTİK ALARM! 1. SIRAYI KAYBETTİN!</b>\n"
        f"{'─' * 28}\n"
        f"🥇 Yeni #1: <b>{_esc(birinci['kullanici_adi'])}</b> ({puan_formatla(birinci['puan'])} puan)\n"
    )
    if hedef:
        fark = birinci["puan"] - hedef["puan"]
        mesaj += (
            f"🥈 Senin Sıran (#{hedef['sira']}): <b>{puan_formatla(hedef['puan'])} puan</b>\n"
            f"📏 Fark: <b>{puan_formatla(fark)} puan geridesin</b>"
        )
    return mesaj


def gunluk_rapor_mesaji(
    tarih_str: str,
    ikinci_bilgi: dict,
    spesifik_rakip_bilgi: Optional[dict],
    hedef_bilgi: Optional[dict],
) -> str:
    """00:00 -> 00:00 günlük kapanış raporu."""
    mesaj = (
        f"📊 <b>GÜNLÜK RAPOR ({_esc(tarih_str)} | 00:00 - 00:00)</b>\n"
        f"{'─' * 30}\n\n"
    )

    # 2. sıradaki kişinin günü
    ikinci_ad = _esc(ikinci_bilgi["kullanici_adi"])
    ikinci_kazanc = ikinci_bilgi["kazanc"]
    mesaj += (
        f"🥈 <b>2. Sıra ({ikinci_ad}):</b>\n"
        f"   • Günlük Kazanç: <b>+{puan_formatla(ikinci_kazanc)} puan</b>\n"
        f"   • Gün Sonu Puan: <b>{puan_formatla(ikinci_bilgi['bitis_puan'])}</b>\n\n"
    )

    # Eğer takip edilen spesifik rakip (Kenan) 2. sıradan düştüyse onu da göster
    if spesifik_rakip_bilgi and spesifik_rakip_bilgi.get("user_id") != ikinci_bilgi.get("user_id"):
        mesaj += (
            f"🔎 <b>{_esc(spesifik_rakip_bilgi['kullanici_adi'])}:</b>\n"
            f"   • Günlük Kazanç: <b>+{puan_formatla(spesifik_rakip_bilgi['kazanc'])} puan</b>\n"
            f"   • Gün Sonu Puan: <b>{puan_formatla(spesifik_rakip_bilgi['bitis_puan'])}</b>\n\n"
        )

    # Senin günün (agapro)
    if hedef_bilgi:
        hedef_kazanc = hedef_bilgi["kazanc"]
        fark = hedef_bilgi["bitis_puan"] - ikinci_bilgi["bitis_puan"]
        mesaj += (
            f"👑 <b>Senin Günün ({_esc(hedef_bilgi['kullanici_adi'])}):</b>\n"
            f"   • Günlük Kazanç: <b>+{puan_formatla(hedef_kazanc)} puan</b>\n"
            f"   • Gün Sonu Puan: <b>{puan_formatla(hedef_bilgi['bitis_puan'])}</b>\n\n"
            f"📏 <b>Fark:</b> {puan_formatla(abs(fark))} puan "
            f"{'öndesin ✅' if fark >= 0 else 'geridesin 🔥'}"
        )

    return mesaj


def haftalik_rapor_mesaji(
    baslangic_str: str,
    bitis_str: str,
    ikinci_bilgi: dict,
    spesifik_rakip_bilgi: Optional[dict],
    hedef_bilgi: Optional[dict],
) -> str:
    """Pazardan Pazara haftalık kapanış raporu."""
    mesaj = (
        f"🗓 <b>HAFTALIK RAPOR (Pazardan Pazara)</b>\n"
        f"📆 Dönem: <b>{_esc(baslangic_str)} → {_esc(bitis_str)}</b>\n"
        f"{'─' * 30}\n\n"
    )

    ikinci_ad = _esc(ikinci_bilgi["kullanici_adi"])
    mesaj += (
        f"🥈 <b>2. Sıra ({ikinci_ad}):</b>\n"
        f"   • Haftalık Kazanç: <b>+{puan_formatla(ikinci_bilgi['kazanc'])} puan</b>\n"
        f"   • Hafta Başı → Sonu: <code>{puan_formatla(ikinci_bilgi['baslangic_puan'])}</code> → "
        f"<b>{puan_formatla(ikinci_bilgi['bitis_puan'])}</b>\n\n"
    )

    if spesifik_rakip_bilgi and spesifik_rakip_bilgi.get("user_id") != ikinci_bilgi.get("user_id"):
        mesaj += (
            f"🔎 <b>{_esc(spesifik_rakip_bilgi['kullanici_adi'])}:</b>\n"
            f"   • Haftalık Kazanç: <b>+{puan_formatla(spesifik_rakip_bilgi['kazanc'])} puan</b>\n"
            f"   • Hafta Sonu: <b>{puan_formatla(spesifik_rakip_bilgi['bitis_puan'])}</b>\n\n"
        )

    if hedef_bilgi:
        fark_son = hedef_bilgi["bitis_puan"] - ikinci_bilgi["bitis_puan"]
        fark_bas = hedef_bilgi["baslangic_puan"] - ikinci_bilgi["baslangic_puan"]
        fark_degisim = fark_son - fark_bas

        if fark_degisim > 0:
            trend = f"📈 Farkı <b>+{puan_formatla(fark_degisim)} puan</b> açtın!"
        elif fark_degisim < 0:
            trend = f"📉 Fark <b>{puan_formatla(abs(fark_degisim))} puan</b> kapandı!"
        else:
            trend = "⚖️ Fark değişmedi."

        mesaj += (
            f"👑 <b>Senin Haftan ({_esc(hedef_bilgi['kullanici_adi'])}):</b>\n"
            f"   • Haftalık Kazanç: <b>+{puan_formatla(hedef_bilgi['kazanc'])} puan</b>\n"
            f"   • Hafta Başı → Sonu: <code>{puan_formatla(hedef_bilgi['baslangic_puan'])}</code> → "
            f"<b>{puan_formatla(hedef_bilgi['bitis_puan'])}</b>\n\n"
            f"📏 <b>Mevcut Fark:</b> {puan_formatla(abs(fark_son))} puan "
            f"{'öndesin ✅' if fark_son >= 0 else 'geridesin 🔥'}\n"
            f"{trend}"
        )

    return mesaj


def durum_ozet_mesaji(
    liste: list[dict],
    hedef: Optional[dict],
    ikinci: Optional[dict],
    gunluk_ikinci_kazanc: int,
    gunluk_hedef_kazanc: int,
    haftalik_ikinci_kazanc: int,
    haftalik_hedef_kazanc: int,
) -> str:
    """/durum komutu için anlık sıralama özeti."""
    mesaj = f"🏆 <b>KATİP ONLİNE ANLIK DURUM</b>\n{'─' * 28}\n"
    madalyalar = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣"]
    for idx, k in enumerate(liste[:5]):
        ikon = madalyalar[idx] if idx < len(madalyalar) else f"#{k['sira']}"
        mesaj += f"{ikon} <b>{_esc(k['kullanici_adi'])}</b> — <code>{k['puan_str']}</code>\n"

    if hedef and ikinci:
        fark = hedef["puan"] - ikinci["puan"]
        mesaj += f"\n📏 <b>#1 - #2 Farkı:</b> {puan_formatla(abs(fark))} puan\n"

    if ikinci:
        mesaj += (
            f"\n📅 <b>Bugün (00:00'dan beri):</b>\n"
            f"   • {_esc(ikinci['kullanici_adi'])}: <b>+{puan_formatla(gunluk_ikinci_kazanc)}</b>\n"
            f"   • { _esc(hedef['kullanici_adi']) if hedef else 'Sen' }: <b>+{puan_formatla(gunluk_hedef_kazanc)}</b>\n"
        )
        mesaj += (
            f"\n🗓 <b>Bu Hafta (Pazar'dan beri):</b>\n"
            f"   • {_esc(ikinci['kullanici_adi'])}: <b>+{puan_formatla(haftalik_ikinci_kazanc)}</b>\n"
            f"   • { _esc(hedef['kullanici_adi']) if hedef else 'Sen' }: <b>+{puan_formatla(haftalik_hedef_kazanc)}</b>\n"
        )

    mesaj += "\n💬 Komutlar: <code>/durum</code> • <code>/yardim</code>"
    return mesaj
