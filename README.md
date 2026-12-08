# 🏆 Katip Online Sıralama Takip Botu

Katip Online (`katiponline.com/siralamalar`) sıralama tablosunda 2. sıradaki rakibi (ve değişirse yeni 2.'yi) takip eden, puan kastığında anında Telegram'a bildirim atan, her gece 00:00'da günlük ve her Pazar 00:00'da haftalık rapor gönderen bot.

> Mevcut Telegram Bot Token ve Chat ID'yi kullanır, sıfırdan @BotFather ile bot açmanıza gerek yoktur. KPSS botu (`kpss-telegram-bot`) ayrı klasörde olduğu gibi korunmuştur.

## Özellikler

- ⚡ **Anlık Takip (1-2 dk aralık):** 2. sıradaki rakip (şu an Kenan Akdemir) puan kastığı an `+kaç puan` kastığını, güncel puanını, o günkü toplamını ve aranızdaki farkı Telegram'a atar.
- 🔄 **Sıra Değişimi Uyarısı:** 2. sırayı başka biri alırsa yeni rakibi bildirir.
- 🆘 **1. Sıra Alarmı:** Eğer 1. sırayı kaybederseniz acil alarm gönderir.
- 📊 **Günlük Rapor (00:00 - 00:00 TR saati):** Her gece 00:00'da senin ve 2. sıradaki rakibin o gün toplam kaç puan kastığını raporlar.
- 🗓 **Haftalık Rapor (Pazardan Pazara):** Her Pazar 00:00'da son 7 günlük toplam kazançları ve farkın nasıl değiştiğini özetler.
- 💬 **Anlık Komutlar:** Telegram'da bota `/durum` yazarak ilk 5 sıralamayı ve gün/hafta özetini istediğin an görebilirsin.

## Kurulum (Render + UptimeRobot)

1. `agaproyaziyor` GitHub hesabında `katip-rank-bot` adında **Private** bir yeni repo oluştur.
2. Bu klasörü o repoya push et:
   ```powershell
   cd C:\Users\mert\.gemini\antigravity\scratch\katip-rank-bot
   git init
   git add .
   git commit -m "Katip rank takip botu"
   git branch -M main
   git remote add origin https://github.com/agaproyaziyor/katip-rank-bot.git
   git push -u origin main
   ```
3. Render.com'da mevcut KPSS botunu (çalışmıyorsa) **Suspend** edip yeni bir Web Service oluştur (`Docker` runtime, **Free** plan) veya mevcut servisin **Settings -> Repository** kısmından bu yeni repoyu bağla.
4. UptimeRobot'ta yeni URL'nin `/health` adresine 5 dakikalık ping tanımla (`https://SENIN-SERVIS.onrender.com/health`).

## Yerel Test

```powershell
python -m unittest test_tracker.py -v
python bot.py
```
