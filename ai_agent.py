import os
import json
from groq import Groq
from dotenv import load_dotenv
from database import SessionLocal, musteri_gecmisi_getir, musteri_durum_guncelle, etkilesim_ekle

load_dotenv()
GROQ_KEY = os.getenv('GROQ_API_KEY')
groq_client = Groq(api_key=GROQ_KEY)

def crm_durumu_degerlendir(musteri_id: int):
    """
    Müşterinin tüm konuşma geçmişini Groq'a verir ve yeni statüyü belirlemesini ister.
    """
    db = SessionLocal()
    
    # 1. Müşterinin tüm etkileşim geçmişini çek
    gecmis = musteri_gecmisi_getir(db, musteri_id)
    if not gecmis:
        db.close()
        return None

    # 2. Geçmişi Groq'un okuyabileceği bir diyalog metnine çevir
    konusma_metni = ""
    for etkilesim in gecmis:
        kim = "Müşteri" if etkilesim.yon == "GELEN" else "AI Asistan"
        konusma_metni += f"{kim} ({etkilesim.iletisim_tipi}): {etkilesim.icerik}\n"

    # 3. AI için kesin kuralları (System Prompt) belirle
    system_prompt = """Sen uzman bir CRM analiz asistanısın. Görevin, müşteri ve AI arasındaki konuşma geçmişini okuyup müşterinin satış boru hattındaki yeni durumunu belirlemektir.

    Geçerli Durumlar:
    - BEKLEMEDE (Müşteri şu an müsait değil, sonra aranmak istiyor veya meşgul)
    - ALIM_SURECINDE (Müşteri ürünle ilgileniyor, fiyat/detay soruyor veya almayı düşünüyor)
    - SATIN_ALDI (Müşteri ürünü aldığını veya alımı onayladığını belirtti)
    - IPTAL (Müşteri ilgilenmediğini veya aranmak istemediğini açıkça belirtti)
    - ARANIYOR (Henüz net bir karara varılamadıysa bu durumda bırak)

    SADECE VE SADECE aşağıdaki formatta geçerli bir JSON döndür. Başka hiçbir açıklama veya selamlama yazma:
    {
        "yeni_durum": "DURUM_ADI",
        "ozet": "Müşterinin durumunu özetleyen 1-2 cümlelik analiz."
    }"""

    try:
        # 4. Groq'a istek at (JSON formatını zorlayarak)
        completion = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Konuşma Geçmişi:\n{konusma_metni}"}
            ],
            response_format={"type": "json_object"} # Hayat kurtaran parametre!
        )

        cevap_str = completion.choices[0].message.content
        karar = json.loads(cevap_str)

        yeni_durum = karar.get("yeni_durum")
        ozet = karar.get("ozet")

        # 5. Veritabanını güncelle
        if yeni_durum:
            musteri_durum_guncelle(db, musteri_id, yeni_durum)
            # Sistemin bu kararı neden aldığını da loglayalım (Frontend'de göstermek çok şık durur)
            etkilesim_ekle(
                db=db, 
                musteri_id=musteri_id, 
                iletisim_tipi="SISTEM_NOTU", 
                yon="SISTEM", 
                icerik=f"Durum '{yeni_durum}' olarak güncellendi.",
                ai_ozeti=ozet
            )
            
        db.close()
        return karar

    except Exception as e:
        print(f"[HATA] Groq Analiz Hatası: {e}")
        db.close()
        return None

# Test Etmek İçin
if __name__ == "__main__":
    db = SessionLocal()
    # Örnek bir veri ekleyelim
    from database import yeni_musteri_ekle
    test_musteri = yeni_musteri_ekle(db, "Elif", "5551234567")
    
    # Örnek bir diyalog simüle edelim
    etkilesim_ekle(db, test_musteri.id, "SESLI_ARAMA", "GIDEN", "Merhaba Elif, kampanyamızla ilgileniyor musunuz?")
    etkilesim_ekle(db, test_musteri.id, "SESLI_ARAMA", "GELEN", "Şu an dersteyim, daha sonra arar mısınız?")
    
    print("AI Durumu Değerlendiriyor...")
    sonuc = crm_durumu_degerlendir(test_musteri.id)
    print(f"Groq'un Kararı: {sonuc}")