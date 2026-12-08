"""
Katip Online Sıralama Takip Botu - Veritabanı Modülü
SQLite ile anlık durum, günlük (00:00-00:00) ve haftalık (Pazar-Pazar) bazları saklar.
"""

import sqlite3
from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from config import DB_PATH, TIMEZONE

TR_TZ = ZoneInfo(TIMEZONE)


def simdi_tr() -> datetime:
    """Türkiye saatine göre şimdiki zamanı döndür."""
    return datetime.now(TR_TZ)


def gun_anahtari(dt: Optional[datetime] = None) -> str:
    """YYYY-MM-DD formatında gün anahtarı."""
    dt = dt or simdi_tr()
    return dt.strftime("%Y-%m-%d")


def hafta_anahtari(dt: Optional[datetime] = None) -> str:
    """
    Pazardan Pazara hafta anahtarı (en son Pazar gününün YYYY-MM-DD tarihi).
    Python'da Pazar weekday() == 6'dır.
    """
    dt = dt or simdi_tr()
    gun_farki = (dt.weekday() + 1) % 7
    pazar = dt - timedelta(days=gun_farki)
    return pazar.strftime("%Y-%m-%d")


def baglanti_al(db_path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def veritabani_olustur(db_path: str = DB_PATH):
    conn = baglanti_al(db_path)
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS son_durum (
            rol TEXT PRIMARY KEY,
            user_id TEXT,
            kullanici_adi TEXT,
            sira INTEGER,
            puan INTEGER,
            guncelleme_zamani TEXT
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS periyot_bazlari (
            periyot_tipi TEXT NOT NULL,
            periyot_anahtari TEXT NOT NULL,
            rol TEXT NOT NULL,
            user_id TEXT,
            kullanici_adi TEXT,
            baslangic_puan INTEGER NOT NULL,
            guncel_puan INTEGER NOT NULL,
            baslangic_zamani TEXT NOT NULL,
            son_guncelleme TEXT NOT NULL,
            PRIMARY KEY (periyot_tipi, periyot_anahtari, rol)
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS puan_gecmisi (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            zaman TEXT NOT NULL,
            tarih TEXT NOT NULL,
            rol TEXT NOT NULL,
            user_id TEXT,
            kullanici_adi TEXT,
            eski_puan INTEGER NOT NULL,
            yeni_puan INTEGER NOT NULL,
            fark INTEGER NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS ayarlar (
            anahtar TEXT PRIMARY KEY,
            deger TEXT
        )
        """
    )

    conn.commit()
    conn.close()


def ayar_getir(anahtar: str, varsayilan: Optional[str] = None, db_path: str = DB_PATH) -> Optional[str]:
    conn = baglanti_al(db_path)
    cur = conn.cursor()
    cur.execute("SELECT deger FROM ayarlar WHERE anahtar = ?", (anahtar,))
    row = cur.fetchone()
    conn.close()
    return row["deger"] if row else varsayilan


def ayar_kaydet(anahtar: str, deger: str, db_path: str = DB_PATH):
    conn = baglanti_al(db_path)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO ayarlar (anahtar, deger) VALUES (?, ?)
        ON CONFLICT(anahtar) DO UPDATE SET deger = excluded.deger
        """,
        (anahtar, str(deger)),
    )
    conn.commit()
    conn.close()


def son_durum_getir(rol: str, db_path: str = DB_PATH) -> Optional[dict]:
    conn = baglanti_al(db_path)
    cur = conn.cursor()
    cur.execute("SELECT * FROM son_durum WHERE rol = ?", (rol,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def son_durum_kaydet(
    rol: str,
    user_id: str,
    kullanici_adi: str,
    sira: int,
    puan: int,
    zaman: Optional[str] = None,
    db_path: str = DB_PATH,
):
    zaman = zaman or simdi_tr().isoformat()
    conn = baglanti_al(db_path)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO son_durum (rol, user_id, kullanici_adi, sira, puan, guncelleme_zamani)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(rol) DO UPDATE SET
            user_id = excluded.user_id,
            kullanici_adi = excluded.kullanici_adi,
            sira = excluded.sira,
            puan = excluded.puan,
            guncelleme_zamani = excluded.guncelleme_zamani
        """,
        (rol, user_id, kullanici_adi, sira, puan, zaman),
    )
    conn.commit()
    conn.close()


def puan_degisimi_kaydet(
    rol: str,
    user_id: str,
    kullanici_adi: str,
    eski_puan: int,
    yeni_puan: int,
    dt: Optional[datetime] = None,
    db_path: str = DB_PATH,
):
    dt = dt or simdi_tr()
    conn = baglanti_al(db_path)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO puan_gecmisi (zaman, tarih, rol, user_id, kullanici_adi, eski_puan, yeni_puan, fark)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            dt.isoformat(),
            gun_anahtari(dt),
            rol,
            user_id,
            kullanici_adi,
            eski_puan,
            yeni_puan,
            yeni_puan - eski_puan,
        ),
    )
    conn.commit()
    conn.close()


def periyot_bazi_guncelle(
    periyot_tipi: str,
    periyot_anahtari: str,
    rol: str,
    user_id: str,
    kullanici_adi: str,
    puan: int,
    dt: Optional[datetime] = None,
    db_path: str = DB_PATH,
) -> dict:
    """
    Belirtilen periyot için başlangıç puanı yoksa oluştur, varsa güncel puanı güncelle.
    Aynı kullanıcı periyot içinde devam ediyorsa guncel_puan - baslangic_puan doğru net artışı verir.
    """
    dt = dt or simdi_tr()
    zaman_str = dt.isoformat()
    conn = baglanti_al(db_path)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT * FROM periyot_bazlari
        WHERE periyot_tipi = ? AND periyot_anahtari = ? AND rol = ?
        """,
        (periyot_tipi, periyot_anahtari, rol),
    )
    mevcut = cur.fetchone()

    if not mevcut:
        cur.execute(
            """
            INSERT INTO periyot_bazlari (
                periyot_tipi, periyot_anahtari, rol, user_id, kullanici_adi,
                baslangic_puan, guncel_puan, baslangic_zamani, son_guncelleme
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (periyot_tipi, periyot_anahtari, rol, user_id, kullanici_adi, puan, puan, zaman_str, zaman_str),
        )
        conn.commit()
        cur.execute(
            """
            SELECT * FROM periyot_bazlari
            WHERE periyot_tipi = ? AND periyot_anahtari = ? AND rol = ?
            """,
            (periyot_tipi, periyot_anahtari, rol),
        )
        sonuc = dict(cur.fetchone())
        conn.close()
        return sonuc

    cur.execute(
        """
        UPDATE periyot_bazlari
        SET user_id = ?, kullanici_adi = ?, guncel_puan = ?, son_guncelleme = ?
        WHERE periyot_tipi = ? AND periyot_anahtari = ? AND rol = ?
        """,
        (user_id, kullanici_adi, puan, zaman_str, periyot_tipi, periyot_anahtari, rol),
    )
    conn.commit()
    cur.execute(
        """
        SELECT * FROM periyot_bazlari
        WHERE periyot_tipi = ? AND periyot_anahtari = ? AND rol = ?
        """,
        (periyot_tipi, periyot_anahtari, rol),
    )
    sonuc = dict(cur.fetchone())
    conn.close()
    return sonuc


def periyot_bazlarini_getir(periyot_tipi: str, periyot_anahtari: str, db_path: str = DB_PATH) -> dict:
    """Bir periyoda ait tüm rolleri {rol: dict} olarak döndür."""
    conn = baglanti_al(db_path)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT * FROM periyot_bazlari
        WHERE periyot_tipi = ? AND periyot_anahtari = ?
        """,
        (periyot_tipi, periyot_anahtari),
    )
    rows = cur.fetchall()
    conn.close()
    return {row["rol"]: dict(row) for row in rows}


def kullanici_periyot_kazanci(
    user_id: str,
    baslangic_tarih: str,
    bitis_tarih: Optional[str] = None,
    db_path: str = DB_PATH,
) -> int:
    """
    puan_gecmisi tablosundan belirli bir user_id'nin tarih aralığındaki toplam artışını hesapla.
    2. sıradan düşse veya değişse bile o kullanıcının gerçek toplam kazancını verir.
    """
    conn = baglanti_al(db_path)
    cur = conn.cursor()
    if bitis_tarih:
        cur.execute(
            """
            SELECT COALESCE(SUM(fark), 0) AS toplam
            FROM puan_gecmisi
            WHERE user_id = ? AND tarih >= ? AND tarih < ?
            """,
            (user_id, baslangic_tarih, bitis_tarih),
        )
    else:
        cur.execute(
            """
            SELECT COALESCE(SUM(fark), 0) AS toplam
            FROM puan_gecmisi
            WHERE user_id = ? AND tarih = ?
            """,
            (user_id, baslangic_tarih),
        )
    toplam = cur.fetchone()["toplam"]
    conn.close()
    return int(toplam or 0)
