"""
Katip Online Sıralama Takip Botu - Takip Çekirdeği
Anlık puan artışı, sıra değişimi, günlük (00:00-00:00) ve haftalık (Pazar-Pazar) rapor mantığı.
"""

import logging
from datetime import datetime
from typing import Callable, Optional

from config import (
    DB_PATH,
    HEDEF_KULLANICI_AD,
    HEDEF_KULLANICI_ID,
    MIN_ARTIS_ESIGI,
    RAKIP_KULLANICI_AD,
    RAKIP_KULLANICI_ID,
    TAKIP_SIRA,
)
from telegram_bot import (
    birincilik_alarm_mesaji,
    durum_ozet_mesaji,
    gunluk_rapor_mesaji,
    haftalik_rapor_mesaji,
    ikinci_sira_degisti_mesaji,
    rakip_puan_artis_mesaji,
    telegram_mesaj_gonder,
)
from veritabani import (
    ayar_getir,
    ayar_kaydet,
    gun_anahtari,
    hafta_anahtari,
    kullanici_periyot_kazanci,
    periyot_bazi_guncelle,
    periyot_bazlarini_getir,
    puan_degisimi_kaydet,
    simdi_tr,
    son_durum_getir,
    son_durum_kaydet,
)

logger = logging.getLogger(__name__)


def kullanici_bul(
    liste: list[dict],
    user_id: Optional[str] = None,
    kullanici_adi: Optional[str] = None,
    sira: Optional[int] = None,
) -> Optional[dict]:
    """Sıralama listesinden kullanıcıyı ID, ad veya sıraya göre bul."""
    if user_id:
        for k in liste:
            if str(k.get("user_id")) == str(user_id):
                return k
    if kullanici_adi:
        hedef_ad = kullanici_adi.strip().lower()
        for k in liste:
            if k.get("kullanici_adi", "").strip().lower() == hedef_ad:
                return k
    if sira is not None:
        for k in liste:
            if k.get("sira") == sira:
                return k
        if 0 < sira <= len(liste):
            return liste[sira - 1]
    return None


def _tarih_tr_formatla(iso_tarih: str) -> str:
    """'2026-12-08' -> '08.12.2026'."""
    try:
        return datetime.strptime(iso_tarih, "%Y-%m-%d").strftime("%d.%m.%Y")
    except ValueError:
        return iso_tarih


def _periyot_ozet_hazirla(
    baz: Optional[dict],
    guncel_kisi: Optional[dict],
    periyot_baslangic: str,
    periyot_bitis: Optional[str],
    db_path: str,
) -> Optional[dict]:
    """Bir rol için dönem başı, sonu ve net kazanç özetini çıkar."""
    if not baz and not guncel_kisi:
        return None

    if baz and guncel_kisi:
        if baz.get("user_id") == guncel_kisi.get("user_id"):
            kazanc = max(0, guncel_kisi["puan"] - baz["baslangic_puan"])
            baslangic_puan = baz["baslangic_puan"]
        else:
            # Dönem içinde bu sıradaki kişi değişmişse geçmiş kayıtlarından toplam kazancını bul
            kazanc = kullanici_periyot_kazanci(
                guncel_kisi["user_id"],
                periyot_baslangic,
                periyot_bitis,
                db_path=db_path,
            )
            baslangic_puan = max(0, guncel_kisi["puan"] - kazanc)
        return {
            "user_id": guncel_kisi["user_id"],
            "kullanici_adi": guncel_kisi["kullanici_adi"],
            "baslangic_puan": baslangic_puan,
            "bitis_puan": guncel_kisi["puan"],
            "kazanc": kazanc,
        }

    if baz:
        return {
            "user_id": baz["user_id"],
            "kullanici_adi": baz["kullanici_adi"],
            "baslangic_puan": baz["baslangic_puan"],
            "bitis_puan": baz["guncel_puan"],
            "kazanc": max(0, baz["guncel_puan"] - baz["baslangic_puan"]),
        }

    return {
        "user_id": guncel_kisi["user_id"],
        "kullanici_adi": guncel_kisi["kullanici_adi"],
        "baslangic_puan": guncel_kisi["puan"],
        "bitis_puan": guncel_kisi["puan"],
        "kazanc": 0,
    }


def kontrol_ve_raporla(
    liste: list[dict],
    simdi: Optional[datetime] = None,
    db_path: str = DB_PATH,
    mesaj_gonder_fn: Callable[[str], bool] = telegram_mesaj_gonder,
) -> dict:
    """
    Alınan sıralama listesini işler:
    1) Gün (00:00) veya hafta (Pazar 00:00) değişmişse kapanış raporlarını yollar.
    2) 2. sıradaki rakibin puan artışını veya sıra değişimini tespit eder, bildirim yollar.
    3) Hedef kullanıcının (agapro) 1. sırayı kaybetme durumunu denetler.
    4) Güncel baz ve son durumları veritabanına yazar.
    """
    simdi = simdi or simdi_tr()
    bugun_str = gun_anahtari(simdi)
    bu_hafta_str = hafta_anahtari(simdi)

    sonuc = {
        "gonderilen_mesajlar": [],
        "gunluk_rapor_gonderildi": False,
        "haftalik_rapor_gonderildi": False,
    }

    if not liste:
        logger.warning("Boş sıralama listesi geldi, işlem atlandı.")
        return sonuc

    birinci = kullanici_bul(liste, sira=1)
    ikinci = kullanici_bul(liste, sira=TAKIP_SIRA)
    hedef = kullanici_bul(liste, user_id=HEDEF_KULLANICI_ID, kullanici_adi=HEDEF_KULLANICI_AD)
    spesifik_rakip = kullanici_bul(liste, user_id=RAKIP_KULLANICI_ID, kullanici_adi=RAKIP_KULLANICI_AD)

    if not ikinci:
        logger.warning(f"{TAKIP_SIRA}. sıradaki kullanıcı bulunamadı.")
        return sonuc

    def gonder(metin: str):
        ok = mesaj_gonder_fn(metin)
        sonuc["gonderilen_mesajlar"].append({"metin": metin, "ok": ok})

    # ------------------------------------------------------------
    # 1) GÜNLÜK (00:00 -> 00:00) VE HAFTALIK (PAZAR -> PAZAR) KAPANIŞ
    # ------------------------------------------------------------
    aktif_gun = ayar_getir("aktif_gun", db_path=db_path)
    aktif_hafta = ayar_getir("aktif_hafta", db_path=db_path)

    if aktif_gun and aktif_gun != bugun_str:
        eski_gun_bazlari = periyot_bazlarini_getir("gunluk", aktif_gun, db_path=db_path)
        ikinci_ozet = _periyot_ozet_hazirla(
            eski_gun_bazlari.get("ikinci_sira"), ikinci, aktif_gun, bugun_str, db_path
        )
        rakip_ozet = _periyot_ozet_hazirla(
            eski_gun_bazlari.get("spesifik_rakip"), spesifik_rakip, aktif_gun, bugun_str, db_path
        )
        hedef_ozet = _periyot_ozet_hazirla(
            eski_gun_bazlari.get("hedef"), hedef, aktif_gun, bugun_str, db_path
        )
        if ikinci_ozet:
            rapor = gunluk_rapor_mesaji(
                _tarih_tr_formatla(aktif_gun),
                ikinci_ozet,
                rakip_ozet,
                hedef_ozet,
            )
            gonder(rapor)
            sonuc["gunluk_rapor_gonderildi"] = True

    if aktif_hafta and aktif_hafta != bu_hafta_str:
        eski_hafta_bazlari = periyot_bazlarini_getir("haftalik", aktif_hafta, db_path=db_path)
        ikinci_ozet = _periyot_ozet_hazirla(
            eski_hafta_bazlari.get("ikinci_sira"), ikinci, aktif_hafta, bu_hafta_str, db_path
        )
        rakip_ozet = _periyot_ozet_hazirla(
            eski_hafta_bazlari.get("spesifik_rakip"), spesifik_rakip, aktif_hafta, bu_hafta_str, db_path
        )
        hedef_ozet = _periyot_ozet_hazirla(
            eski_hafta_bazlari.get("hedef"), hedef, aktif_hafta, bu_hafta_str, db_path
        )
        if ikinci_ozet:
            rapor = haftalik_rapor_mesaji(
                _tarih_tr_formatla(aktif_hafta),
                _tarih_tr_formatla(bu_hafta_str),
                ikinci_ozet,
                rakip_ozet,
                hedef_ozet,
            )
            gonder(rapor)
            sonuc["haftalik_rapor_gonderildi"] = True

    ayar_kaydet("aktif_gun", bugun_str, db_path=db_path)
    ayar_kaydet("aktif_hafta", bu_hafta_str, db_path=db_path)

    # ------------------------------------------------------------
    # 2) ANLIK PUAN DEĞİŞİMLERİ & SIRA KONTROLÜ
    # ------------------------------------------------------------
    onceki_ikinci = son_durum_getir("ikinci_sira", db_path=db_path)
    onceki_hedef = son_durum_getir("hedef", db_path=db_path)
    onceki_rakip = son_durum_getir("spesifik_rakip", db_path=db_path)

    # Günlük/Haftalık bazları bugünün ve bu haftanın kayıtlarıyla güncelle
    gunluk_ikinci_baz = periyot_bazi_guncelle(
        "gunluk", bugun_str, "ikinci_sira",
        ikinci["user_id"], ikinci["kullanici_adi"], ikinci["puan"],
        dt=simdi, db_path=db_path,
    )
    periyot_bazi_guncelle(
        "haftalik", bu_hafta_str, "ikinci_sira",
        ikinci["user_id"], ikinci["kullanici_adi"], ikinci["puan"],
        dt=simdi, db_path=db_path,
    )

    if hedef:
        periyot_bazi_guncelle(
            "gunluk", bugun_str, "hedef",
            hedef["user_id"], hedef["kullanici_adi"], hedef["puan"],
            dt=simdi, db_path=db_path,
        )
        periyot_bazi_guncelle(
            "haftalik", bu_hafta_str, "hedef",
            hedef["user_id"], hedef["kullanici_adi"], hedef["puan"],
            dt=simdi, db_path=db_path,
        )

    if spesifik_rakip:
        periyot_bazi_guncelle(
            "gunluk", bugun_str, "spesifik_rakip",
            spesifik_rakip["user_id"], spesifik_rakip["kullanici_adi"], spesifik_rakip["puan"],
            dt=simdi, db_path=db_path,
        )
        periyot_bazi_guncelle(
            "haftalik", bu_hafta_str, "spesifik_rakip",
            spesifik_rakip["user_id"], spesifik_rakip["kullanici_adi"], spesifik_rakip["puan"],
            dt=simdi, db_path=db_path,
        )

    # Hedef (agapro) geçmişi ve 1. sıra alarmı
    if hedef:
        if onceki_hedef:
            if hedef["puan"] != onceki_hedef["puan"] and str(hedef["user_id"]) != str(ikinci["user_id"]):
                puan_degisimi_kaydet(
                    "hedef", hedef["user_id"], hedef["kullanici_adi"],
                    onceki_hedef["puan"], hedef["puan"], dt=simdi, db_path=db_path,
                )
            if onceki_hedef["sira"] == 1 and hedef["sira"] > 1 and birinci:
                gonder(birincilik_alarm_mesaji(birinci, hedef))
        elif hedef["sira"] > 1 and birinci:
            gonder(birincilik_alarm_mesaji(birinci, hedef))

        son_durum_kaydet(
            "hedef", hedef["user_id"], hedef["kullanici_adi"],
            hedef["sira"], hedef["puan"], zaman=simdi.isoformat(), db_path=db_path,
        )

    # Spesifik rakip (Kenan) puan geçmişi (2. sıradan düşse bile takip edilsin, aynı kişiyse çift yazma)
    if spesifik_rakip:
        ayni_kisi_mi = str(spesifik_rakip["user_id"]) == str(ikinci["user_id"])
        if onceki_rakip and spesifik_rakip["puan"] != onceki_rakip["puan"] and not ayni_kisi_mi:
            puan_degisimi_kaydet(
                "spesifik_rakip", spesifik_rakip["user_id"], spesifik_rakip["kullanici_adi"],
                onceki_rakip["puan"], spesifik_rakip["puan"], dt=simdi, db_path=db_path,
            )
        son_durum_kaydet(
            "spesifik_rakip", spesifik_rakip["user_id"], spesifik_rakip["kullanici_adi"],
            spesifik_rakip["sira"], spesifik_rakip["puan"], zaman=simdi.isoformat(), db_path=db_path,
        )

    # 2. sıradaki rakip kontrolü (ana bildirim tetikleyicisi)
    if onceki_ikinci:
        if str(onceki_ikinci["user_id"]) != str(ikinci["user_id"]):
            # 2. sıradaki isim değişti!
            gonder(ikinci_sira_degisti_mesaji(onceki_ikinci, ikinci, hedef))
        else:
            fark = ikinci["puan"] - onceki_ikinci["puan"]
            if fark >= MIN_ARTIS_ESIGI:
                puan_degisimi_kaydet(
                    "ikinci_sira", ikinci["user_id"], ikinci["kullanici_adi"],
                    onceki_ikinci["puan"], ikinci["puan"], dt=simdi, db_path=db_path,
                )
                if str(gunluk_ikinci_baz["user_id"]) == str(ikinci["user_id"]):
                    gunluk_toplam = max(0, ikinci["puan"] - gunluk_ikinci_baz["baslangic_puan"])
                else:
                    gunluk_toplam = kullanici_periyot_kazanci(
                        ikinci["user_id"], bugun_str, db_path=db_path
                    )
                gonder(
                    rakip_puan_artis_mesaji(
                        rakip=ikinci,
                        eski_puan=onceki_ikinci["puan"],
                        artis=fark,
                        gunluk_toplam=gunluk_toplam,
                        hedef=hedef,
                    )
                )

    son_durum_kaydet(
        "ikinci_sira", ikinci["user_id"], ikinci["kullanici_adi"],
        ikinci["sira"], ikinci["puan"], zaman=simdi.isoformat(), db_path=db_path,
    )

    return sonuc


def anlik_durum_raporu_hazirla(
    liste: list[dict],
    simdi: Optional[datetime] = None,
    db_path: str = DB_PATH,
) -> str:
    """/durum komutu için anlık özet metnini oluştur."""
    simdi = simdi or simdi_tr()
    bugun_str = gun_anahtari(simdi)
    bu_hafta_str = hafta_anahtari(simdi)

    hedef = kullanici_bul(liste, user_id=HEDEF_KULLANICI_ID, kullanici_adi=HEDEF_KULLANICI_AD)
    ikinci = kullanici_bul(liste, sira=TAKIP_SIRA)

    gun_bazlari = periyot_bazlarini_getir("gunluk", bugun_str, db_path=db_path)
    hafta_bazlari = periyot_bazlarini_getir("haftalik", bu_hafta_str, db_path=db_path)

    g_ikinci = _periyot_ozet_hazirla(gun_bazlari.get("ikinci_sira"), ikinci, bugun_str, None, db_path)
    g_hedef = _periyot_ozet_hazirla(gun_bazlari.get("hedef"), hedef, bugun_str, None, db_path)
    h_ikinci = _periyot_ozet_hazirla(hafta_bazlari.get("ikinci_sira"), ikinci, bu_hafta_str, None, db_path)
    h_hedef = _periyot_ozet_hazirla(hafta_bazlari.get("hedef"), hedef, bu_hafta_str, None, db_path)

    return durum_ozet_mesaji(
        liste=liste,
        hedef=hedef,
        ikinci=ikinci,
        gunluk_ikinci_kazanc=g_ikinci["kazanc"] if g_ikinci else 0,
        gunluk_hedef_kazanc=g_hedef["kazanc"] if g_hedef else 0,
        haftalik_ikinci_kazanc=h_ikinci["kazanc"] if h_ikinci else 0,
        haftalik_hedef_kazanc=h_hedef["kazanc"] if h_hedef else 0,
    )
