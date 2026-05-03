from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import declarative_base, relationship, sessionmaker
from datetime import datetime

# SQLite veritabanı bağlantısı (Local demo için ideal)
DATABASE_URL = "sqlite:///crm_demo.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# --- MODELLER (Tablolar) ---

class Musteri(Base):
    __tablename__ = "musteriler"

    id = Column(Integer, primary_key=True, index=True)
    ad_soyad = Column(String, index=True)
    telefon = Column(String, unique=True, index=True)
    # Varsayılan durum: Sisteme girdiği an REKLAM_GORDU
    status = Column(String, default="REKLAM_GORDU") 
    olusturulma_tarihi = Column(DateTime, default=datetime.utcnow)
    son_guncelleme = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # 1:N İlişki (Bir müşterinin birden fazla etkileşimi olabilir)
    etkilesimler = relationship("Etkilesim", back_populates="musteri", cascade="all, delete-orphan")

class Etkilesim(Base):
    __tablename__ = "etkilesimler"

    id = Column(Integer, primary_key=True, index=True)
    musteri_id = Column(Integer, ForeignKey("musteriler.id"))
    iletisim_tipi = Column(String) # SMS, WHATSAPP, SESLI_ARAMA, SISTEM_NOTU
    yon = Column(String)           # GELEN (Müşteri), GIDEN (AI)
    icerik = Column(Text)          # Mesaj metni veya STT dökümü
    ai_ozeti = Column(String, nullable=True) # Groq'un çıkardığı özet
    tarih = Column(DateTime, default=datetime.utcnow)

    musteri = relationship("Musteri", back_populates="etkilesimler")


# --- CRUD İŞLEMLERİ (Veritabanı Fonksiyonları) ---

def init_db():
    """Tabloları oluşturur."""
    Base.metadata.create_all(bind=engine)
    print("Veritabanı ve tablolar oluşturuldu.")

def yeni_musteri_ekle(db, ad_soyad: str, telefon: str):
    """Yeni müşteri kaydı açar."""
    yeni_musteri = Musteri(ad_soyad=ad_soyad, telefon=telefon)
    db.add(yeni_musteri)
    db.commit()
    db.refresh(yeni_musteri)
    return yeni_musteri

def musteri_durum_guncelle(db, musteri_id: int, yeni_durum: str):
    """Müşterinin boru hattındaki statüsünü günceller."""
    musteri = db.query(Musteri).filter(Musteri.id == musteri_id).first()
    if musteri:
        musteri.status = yeni_durum
        db.commit()
        db.refresh(musteri)
    return musteri

def etkilesim_ekle(db, musteri_id: int, iletisim_tipi: str, yon: str, icerik: str, ai_ozeti: str = None):
    """Müşteriyle yapılan bir konuşmayı veya mesajı kaydeder."""
    yeni_etkilesim = Etkilesim(
        musteri_id=musteri_id,
        iletisim_tipi=iletisim_tipi,
        yon=yon,
        icerik=icerik,
        ai_ozeti=ai_ozeti
    )
    db.add(yeni_etkilesim)
    db.commit()
    db.refresh(yeni_etkilesim)
    return yeni_etkilesim

def musteri_gecmisi_getir(db, musteri_id: int):
    """Groq'a bağlam (context) sağlamak için müşterinin tüm geçmişini çeker."""
    return db.query(Etkilesim).filter(Etkilesim.musteri_id == musteri_id).order_by(Etkilesim.tarih.asc()).all()

# Doğrudan çalıştırılırsa tabloları kursun
if __name__ == "__main__":
    init_db()