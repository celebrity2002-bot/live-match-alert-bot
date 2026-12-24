# V11 gözlem paneli

[GitHub Actions](https://github.com/celebrity2002-bot/live-match-alert-bot/actions/workflows/v8-observe.yml) sayfasından son başarılı çalışmanın Summary bölümünü açın. Panel GitHub'dadır. Telegram'da V7'nin günlük özeti devam eder.

- V6 son veri alımı, uygun maç sayısından bağımsızdır. Başarılı istek ve sıfır uygun maç birlikte görülebilir. Son alım en az 10 dakika önceyse V8 sessiz modda tekrar kontrol edip yedek tarama yapabilir.
- V8 tarama planı saatte altı kezdir. GitHub gecikme ve atlamaları mümkündür. Zamanlama raporunda tam gün sayısı yalnızca referanstır.
- V11, V9 defterini kullanır. Maç kimliği başına tek tahmin tutulur. Dosyada ilk gözlem saati, takım adları, ham model, referans, geçmiş örnek sayısı ve sonuç doğrulama saati yer alır. Sonuç bulunamazsa tahmin açık kalır. Geçmiş sorguları yalnızca açık kayıtları kapatır. 50 dakika ile 48 saat arasındaki kayıtlar için tur başına en çok dört tarih ve kaynak sorgusu yapılır.
- Futbolda 10–29 veya 46–70 arasında ilk geçerli tam dakikadan sonraki 15 dakikada gol olasılığı değerlendirilir. Maç sonu gol listesi mevcut skorla tutarlı olmalıdır. Olasılık referansı 0,39. Gözlemler maç süresine göre hesaplanır. Veri sağlayıcının gecikmesi bilinmiyor.
- Basketbolda ikinci çeyrekte ilk çeyrek toplamının iki katı, devre arasında ilk yarı toplamı girdi olur. NBA için kasım regresyonu ve 110 sayı referansı kullanılır. Diğer dört ligde başlangıçta tahmin referansa eşittir. Hedef yalnızca üçüncü ve dördüncü çeyreklerin toplamıdır.
- Her branş veya basketbol ligi için önceki turlarda sonuçlanan tahminlerin ortalama hatası 30 sıfır hata ağırlığıyla düzeltilir. Bu işlem yeni tahminlere uygulanır. Kalibrasyon tablosu sonuçlanmış futbol kayıtlarını içerir. Küçük örnekler veya yüksek açık kayıt sayısı yanıltabilir.
- V6 sinyal özeti ve V11 ölçümleri ayrı tutulur. Bilyoner oranı, para işlemi ve kârlılık hesabı yoktur.
- Defter her çalışmada son 30 günü taşır. İş akışı durunca son GitHub artifact saklama süresi dolarsa devamlılık kaybolabilir. Kayıtların erişimi depo izinlerine bağlıdır.

Yerel test için kök dizinde `python -m unittest discover -s v11` çalıştırın.
