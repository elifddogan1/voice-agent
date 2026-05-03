from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from database import SessionLocal, init_db, Musteri, Etkilesim, etkilesim_ekle, musteri_gecmisi_getir
from pydantic import BaseModel
from ai_agent import crm_durumu_degerlendir
import asyncio
import azure.cognitiveservices.speech as speechsdk
from fastapi import WebSocket, WebSocketDisconnect
from groq import Groq
import os

# --- Pydantic Şemaları ---
class MusteriOlustur(BaseModel):
    ad_soyad: str
    telefon: str

class StatusGuncelle(BaseModel):
    status: str

class MusteriYanit(BaseModel):
    id: int
    ad_soyad: str
    telefon: str
    status: str
    class Config:
        orm_mode = True

app = FastAPI(title="AI CRM Pipeline")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@app.on_event("startup")
def on_startup():
    init_db()

@app.get("/api/musteriler", response_model=list[MusteriYanit])
def musterileri_getir(db: Session = Depends(get_db)):
    return db.query(Musteri).all()

@app.post("/api/musteriler", response_model=MusteriYanit)
def musteri_ekle(musteri: MusteriOlustur, db: Session = Depends(get_db)):
    yeni_musteri = Musteri(ad_soyad=musteri.ad_soyad, telefon=musteri.telefon)
    db.add(yeni_musteri)
    db.commit()
    db.refresh(yeni_musteri)
    return yeni_musteri

@app.get("/api/musteriler/{musteri_id}/etkilesimler")
def musteri_detay_getir(musteri_id: int, db: Session = Depends(get_db)):
    return db.query(Etkilesim).filter(Etkilesim.musteri_id == musteri_id).order_by(Etkilesim.tarih.desc()).all()

@app.patch("/api/musteriler/{musteri_id}/status", response_model=MusteriYanit)
def musteri_durum_guncelle_api(musteri_id: int, veri: StatusGuncelle, db: Session = Depends(get_db)):
    musteri = db.query(Musteri).filter(Musteri.id == musteri_id).first()
    if not musteri:
        raise HTTPException(status_code=404, detail="Müşteri bulunamadı")
    musteri.status = veri.status
    db.commit()
    db.refresh(musteri)
    return musteri

@app.post("/api/test-degerlendirme/{musteri_id}")
def test_ai_degerlendirme(musteri_id: int):
    sonuc = crm_durumu_degerlendir(musteri_id)
    if not sonuc:
         raise HTTPException(status_code=400, detail="Değerlendirme yapılamadı")
    return sonuc

# --- WebSocket ---
AZURE_KEY = os.getenv('AZURE_SPEECH_KEY')
AZURE_REGION = os.getenv('AZURE_SPEECH_REGION')
GROQ_KEY = os.getenv('GROQ_API_KEY')
groq_client = Groq(api_key=GROQ_KEY)

@app.websocket("/ws/ses/{musteri_id}")
async def ses_akisi(websocket: WebSocket, musteri_id: int):
    await websocket.accept()
    db = SessionLocal()
    print(f"[BAĞLANTI] Müşteri {musteri_id} için WebSocket açıldı.")
    
    gecmis_kayitlar = musteri_gecmisi_getir(db, musteri_id)
    mesaj_gecmisi = [
        {"role": "system", "content": "Sen yardımsever, kısa ve öz cevaplar veren bir satış ve destek asistanısın. Türkçe konuş."}
    ]
    for kayit in gecmis_kayitlar:
        role = "user" if kayit.yon == "GELEN" else "assistant"
        mesaj_gecmisi.append({"role": role, "content": kayit.icerik})

    speech_config = speechsdk.SpeechConfig(subscription=AZURE_KEY, region=AZURE_REGION)
    speech_config.speech_recognition_language = "tr-TR"
    speech_config.set_speech_synthesis_output_format(speechsdk.SpeechSynthesisOutputFormat.Riff16Khz16BitMonoPcm)
    
    stream_format = speechsdk.audio.AudioStreamFormat(samples_per_second=16000, bits_per_sample=16, channels=1)
    push_stream = speechsdk.audio.PushAudioInputStream(stream_format)
    audio_config = speechsdk.audio.AudioConfig(stream=push_stream)
    recognizer = speechsdk.SpeechRecognizer(speech_config=speech_config, audio_config=audio_config)

    mesaj_kuyrugu = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def cümle_anlasildi(evt):
        metin = evt.result.text.strip()
        if metin:
            print(f"[MÜŞTERİ]: {metin}")
            # Barge-in: Kullanıcı konuşmaya başladığında AI'ı sustur
            loop.call_soon_threadsafe(lambda: asyncio.create_task(websocket.send_text("CONTROL:STOP_AUDIO")))
            
            # Eski mesajları temizle (isteğe bağlı, konuşma sırası karışmasın diye)
            while not mesaj_kuyrugu.empty():
                try:
                    mesaj_kuyrugu.get_nowait()
                except:
                    break
            
            loop.call_soon_threadsafe(lambda: mesaj_kuyrugu.put_nowait(metin))
            loop.call_soon_threadsafe(lambda: asyncio.create_task(websocket.send_text(f"USER:{metin}")))

    recognizer.recognized.connect(cümle_anlasildi)
    recognizer.start_continuous_recognition()

    try:
        async def ai_cevap_dongusu():
            try:
                print("[AI-SİSTEM] Cevap döngüsü başladı.")
                while True:
                    musteri_sorusu = await mesaj_kuyrugu.get()
                    print(f"[AI-SİSTEM] İşleniyor: {musteri_sorusu}")
                    
                    etkilesim_ekle(db, musteri_id, "SESLI_ARAMA", "GELEN", musteri_sorusu)
                    mesaj_gecmisi.append({"role": "user", "content": musteri_sorusu})
                    
                    try:
                        completion = await asyncio.to_thread(
                            groq_client.chat.completions.create,
                            model="llama-3.3-70b-versatile",
                            messages=mesaj_gecmisi
                        )
                        ai_cevabi = completion.choices[0].message.content
                    except Exception as ge:
                        print(f"[HATA] Groq: {ge}")
                        ai_cevabi = "Üzgünüm, bir hata oluştu."
                        
                    mesaj_gecmisi.append({"role": "assistant", "content": ai_cevabi})
                    etkilesim_ekle(db, musteri_id, "SESLI_ARAMA", "GIDEN", ai_cevabi)
                    
                    # TTS
                    synthesizer = speechsdk.SpeechSynthesizer(speech_config=speech_config, audio_config=None)
                    result = await asyncio.to_thread(synthesizer.speak_text, ai_cevabi)
                    
                    if result.reason == speechsdk.ResultReason.SynthesizingAudioCompleted:
                        await websocket.send_bytes(result.audio_data)
                        print(f"[AI-SES] {len(result.audio_data)} byte gönderildi.")
                    
                    await websocket.send_text(f"AI:{ai_cevabi}")
            except Exception as e:
                print(f"[KRİTİK HATA] AI Döngüsü: {e}")

        ai_task = asyncio.create_task(ai_cevap_dongusu())

        while True:
            data = await websocket.receive_bytes()
            push_stream.write(data)

    except WebSocketDisconnect:
        print(f"[KAPANMA] WebSocket koptu.")
    except Exception as e:
        print(f"[HATA] {e}")
    finally:
        recognizer.stop_continuous_recognition()
        push_stream.close()
        ai_task.cancel()
        crm_durumu_degerlendir(musteri_id)
        db.close()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)