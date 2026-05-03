import os
from dotenv import load_dotenv
from groq import Groq

# .env dosyasındaki değişkenleri yükle
load_dotenv()

client = Groq(api_key=os.environ.get("GROQ_API_KEY"))

def chat_test():
    chat_completion = client.chat.completions.create(
        messages=[
            {
                "role": "user",
                "content": "Merhaba, teknik bir asistan olarak sesli asistan projemiz hakkında kısa bir selamlama yapabilir misin?",
            }
        ],
        model="llama-3.3-70b-versatile",
    )
    print("Groq Yanıtı:", chat_completion.choices[0].message.content)

if __name__ == "__main__":
    chat_test()