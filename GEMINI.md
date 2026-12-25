# Antigravity Kuralları — Lucy / Jarvis

Projenin tüm ortak kuralları, güvenlik sınırları, bütçe politikası ve kalite çıtası için tek kaynak **[`AGENTS.md`](AGENTS.md)** dosyasıdır. Aşağıdakiler yalnızca Antigravity oturumuna özel eklerdir:

- **Rol & denge:** Mimari karar, teşhis ve cerrahi çekirdek dokunuşlarını kendin yap; uzun rutin kodlama, tam test (`tests/run_all.py`), `lint` ve mekanik taramaları **DeepSeek 1214 (`dsh_run.py`)** ile yürüt.
- **Araçlar:** Büyük dosyalarda kesin sembol/çağıran haritası için **`Serena`** kullan (`rg` PATH'te yok). Arka plandaki `dsh_run.py` donma/döngüyü 0 kotayla izler — sık zamanlayıcı kurmadan bildirimi bekle.
- **Dış havuzlar (sır göndermeden):** Hızlı görsel/diff için **Gemini Pro** (`gemini-app`); derin mimari/kırmızı-takım denetimi için **AI Studio** (`gemini-4-neon`, `gemini-4-carbon`, `gemini-helium` — tek sekme/seri, aynı anda 1 istek).
- **Süreklilik** Bağlam sıkıştığında hedefi, kararları, denemeleri ve kalan doğrulamayı `AI_HANDOFF.md` içinde özetle. İzinli işi kaldığın yerden sürdür. Oturum değişimini sıkıştırma sayısına bağlama.
