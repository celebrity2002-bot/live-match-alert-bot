# V7 araştırma sürümü

ZIP içeriği V6 deposunun kök dizinine göre düzenlendi. Python 3.12 ile kök dizinde çalıştırın.

    python -m pip install -r v7/requirements.txt
    python -m unittest discover -s v7
    python v7/research.py --football signal_history_v2.csv
    python v7/research.py --download nba-01.json
    python v7/research.py --nba nba-*.json

Her indirmede yeni bir dosya adı kullanın. ESPN güncel NBA skor tablosunu sağlar, erişim ve güncellik garantisi yoktur. Birden fazla dosyada maç kimliği başına son tamamlanmış geçerli kayıt kullanılır. Uzatmalar hariçtir. İlk yarı toplamı ikinci yarı için basit bir referans tahminidir.

GitHub Actions, research-v7 dalında V7 kodu veya iş akışı gönderildiğinde otomatik çalışır. Varsayılan dala eklendiğinde ayrıca Actions ekranından elle çalışır. Futbol geçmişini okur, NBA anlık görüntüsünü indirir ve artifact olarak saklar. Telegram gönderimi, zamanlama ve V6 dosyalarına yazma yoktur.

Futbolda V6 kayıpları korunur. 15 dakikadan geç gözlenen goller belirsizdir. Gerçek gol zamanı bilinmiyor. Aynı maçın pencereleri örtüşebilir. Sonuç günlerinin ilk yarısı eğitim, ikinci yarısı test içindir. Testteki lig ve maç adı çiftleri eğitimden çıkarılır. Brier skoru tahmin edilen olasılıkla 0 veya 1 sonucunun ortalama karesel farkıdır. Sabit tahmin eğitimdeki gol sıklığıdır. Bu karşılaştırma tüm uygun gözlemleri kapsar. Gerçek zamanlı doğrulama ve getiri hesabı içermez.

rapor.txt tek çalıştırmanın sonucudur. Kaynak kayıtlar değiştikçe sonuçlar değişir. Ham veriler pakete dahil değildir.
