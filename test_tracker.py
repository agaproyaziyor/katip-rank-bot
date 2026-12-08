"""
Katip Online Sıralama Takip Botu - Birim Testleri
Puan ayrıştırma, anlık artış bildirimi, günlük (00:00) ve haftalık (Pazar-Pazar) raporları doğrular.
"""

import os
import tempfile
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from katip_api import KatipClient, puan_ayristir, puan_formatla
from tracker import kontrol_ve_raporla
from veritabani import hafta_anahtari, veritabani_olustur

TR = ZoneInfo("Europe/Istanbul")


def ornek_liste(agapro_puan=544495, kenan_puan=478505, leylim_puan=410504):
    ham = [
        {"sira": 1, "user_id": "73059", "kullanici_adi": "agapro", "puan": agapro_puan, "puan_str": puan_formatla(agapro_puan), "rutbe": "Klavyeparatör"},
        {"sira": 2, "user_id": "18282", "kullanici_adi": "Kenan Akdemir", "puan": kenan_puan, "puan_str": puan_formatla(kenan_puan), "rutbe": "Klavyeşör"},
        {"sira": 3, "user_id": "62445", "kullanici_adi": "leylim leylim", "puan": leylim_puan, "puan_str": puan_formatla(leylim_puan), "rutbe": "Klavyeşör"},
    ]
    ham.sort(key=lambda x: x["puan"], reverse=True)
    for idx, item in enumerate(ham, start=1):
        item["sira"] = idx
    return ham


class TestKatipTracker(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
        self.tmp.close()
        self.db_path = self.tmp.name
        veritabani_olustur(self.db_path)

    def tearDown(self):
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def test_puan_ayristir_ve_formatla(self):
        self.assertEqual(puan_ayristir("544.495"), 544495)
        self.assertEqual(puan_ayristir("478.505 puan"), 478505)
        self.assertEqual(puan_formatla(544495), "544.495")
        self.assertEqual(puan_formatla(415), "415")

    def test_hafta_anahtari_pazardan_pazara(self):
        # 2026-12-08 Salı -> haftası 2026-12-06 Pazar başlamalı
        sali = datetime(2026, 12, 8, 17, 0, tzinfo=TR)
        self.assertEqual(hafta_anahtari(sali), "2026-12-06")

        # 2026-12-12 Cumartesi 23:59 -> hâlâ 2026-12-06 Pazar haftası
        ctesi_gece = datetime(2026, 12, 12, 23, 59, tzinfo=TR)
        self.assertEqual(hafta_anahtari(ctesi_gece), "2026-12-06")

        # 2026-12-13 Pazar 00:00 -> yeni hafta 2026-12-13 Pazar!
        pazar_gece_yarisi = datetime(2026, 12, 13, 0, 0, tzinfo=TR)
        self.assertEqual(hafta_anahtari(pazar_gece_yarisi), "2026-12-13")

    def test_anlik_artis_gunluk_ve_haftalik_rapor(self):
        gonderilen = []

        def fake_send(msg):
            gonderilen.append(msg)
            return True

        # 1) Salı 17:00 ilk kontrol (bildirim atmaz, baz kaydeder)
        t1 = datetime(2026, 12, 8, 17, 0, tzinfo=TR)
        kontrol_ve_raporla(ornek_liste(544495, 478505), simdi=t1, db_path=self.db_path, mesaj_gonder_fn=fake_send)
        self.assertEqual(len(gonderilen), 0)

        # 2) Salı 17:02 Kenan +400 puan kasıyor
        t2 = datetime(2026, 12, 8, 17, 2, tzinfo=TR)
        kontrol_ve_raporla(ornek_liste(544495, 478905), simdi=t2, db_path=self.db_path, mesaj_gonder_fn=fake_send)
        self.assertEqual(len(gonderilen), 1)
        self.assertIn("+400 puan", gonderilen[0])
        self.assertIn("478.905", gonderilen[0])
        self.assertIn("65.590", gonderilen[0])  # 544495 - 478905

        # 3) Salı 18:00 Kenan +600 puan daha kasıyor (bugün toplam +1.000)
        t3 = datetime(2026, 12, 8, 18, 0, tzinfo=TR)
        kontrol_ve_raporla(ornek_liste(545000, 479505), simdi=t3, db_path=self.db_path, mesaj_gonder_fn=fake_send)
        self.assertEqual(len(gonderilen), 2)
        self.assertIn("+600 puan", gonderilen[1])
        self.assertIn("+1.000 puan", gonderilen[1])

        # 4) Çarşamba 00:00 -> Günlük rapor gelmeli (08.12.2026)
        gonderilen.clear()
        t4 = datetime(2026, 12, 9, 0, 0, tzinfo=TR)
        r4 = kontrol_ve_raporla(ornek_liste(545000, 479505), simdi=t4, db_path=self.db_path, mesaj_gonder_fn=fake_send)
        self.assertTrue(r4["gunluk_rapor_gonderildi"])
        self.assertFalse(r4["haftalik_rapor_gonderildi"])
        self.assertEqual(len(gonderilen), 1)
        self.assertIn("GÜNLÜK RAPOR", gonderilen[0])
        self.assertIn("+1.000 puan", gonderilen[0])
        self.assertIn("+505 puan", gonderilen[0])  # agapro 544495 -> 545000

        # 5) Pazar 00:00 -> Hem günlük rapor (Cumartesi) hem haftalık rapor (06.12 -> 13.12) gelmeli
        gonderilen.clear()
        t5 = datetime(2026, 12, 13, 0, 0, tzinfo=TR)
        r5 = kontrol_ve_raporla(ornek_liste(546000, 480505), simdi=t5, db_path=self.db_path, mesaj_gonder_fn=fake_send)
        self.assertTrue(r5["gunluk_rapor_gonderildi"])
        self.assertTrue(r5["haftalik_rapor_gonderildi"])
        self.assertEqual(len(gonderilen), 3)  # günlük + haftalık + (+1000 artış bildirimi)
        haftalik_msj = [m for m in gonderilen if "HAFTALIK RAPOR" in m][0]
        self.assertIn("06.12.2026 → 13.12.2026", haftalik_msj)
        self.assertIn("+2.000 puan", haftalik_msj)  # Kenan 478505 -> 480505
        self.assertIn("+1.505 puan", haftalik_msj)  # agapro 544495 -> 546000

    def test_ikinci_sira_degisimi_ve_birincilik_alarmi(self):
        gonderilen = []

        def fake_send(msg):
            gonderilen.append(msg)
            return True

        t1 = datetime(2026, 12, 8, 17, 0, tzinfo=TR)
        kontrol_ve_raporla(ornek_liste(544495, 478505, 410504), simdi=t1, db_path=self.db_path, mesaj_gonder_fn=fake_send)

        # leylim leylim 490.000 ile 2. sıraya geçiyor
        t2 = datetime(2026, 12, 8, 17, 5, tzinfo=TR)
        kontrol_ve_raporla(ornek_liste(544495, 478505, 490000), simdi=t2, db_path=self.db_path, mesaj_gonder_fn=fake_send)
        self.assertTrue(any("2. SIRA DEĞİŞTİ" in m and "leylim leylim" in m for m in gonderilen))

        # Kenan 550.000 ile 1. sırayı alıyor -> kritik alarm!
        gonderilen.clear()
        t3 = datetime(2026, 12, 8, 17, 10, tzinfo=TR)
        kontrol_ve_raporla(ornek_liste(544495, 550000, 490000), simdi=t3, db_path=self.db_path, mesaj_gonder_fn=fake_send)
        self.assertTrue(any("1. SIRAYI KAYBETTİN" in m for m in gonderilen))

    def test_canli_api_cekimi(self):
        client = KatipClient()
        liste = client.siralamalari_getir(adet=5)
        self.assertGreaterEqual(len(liste), 2)
        self.assertEqual(liste[0]["sira"], 1)
        self.assertEqual(liste[1]["sira"], 2)
        self.assertIsInstance(liste[0]["puan"], int)


if __name__ == "__main__":
    unittest.main(verbosity=2)
