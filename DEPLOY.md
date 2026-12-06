# ApexAlpha AI — Indian Stock & Gold Screener

## 1. Run Locally (PC + Phone on same Wi-Fi)
```powershell
cd C:\Users\HP\.gemini\antigravity\scratch\ai-stock-screener
.venv\Scripts\python.exe -m uvicorn backend.app:app --host 0.0.0.0 --port 8000
```
Open `http://localhost:8000` on your PC, click **📱 Phone Link** in the top bar, and scan the QR code with your phone camera (on the same Wi-Fi) to open it directly on mobile! You can also tap **Add to Home Screen** on iOS Safari / Android Chrome to install it as an app.

## 2. Get a Permanent 24/7 Cloud Phone Link (Free on Render)
1. Push this folder to a GitHub repository.
2. Go to [render.com](https://render.com) -> **New +** -> **Blueprint** (or **Web Service**) and select your repo.
3. Render automatically reads `render.yaml` and deploys on the free tier, giving you a permanent `https://<your-app>.onrender.com` link usable on 4G/5G anywhere.
4. (Optional) Add `GEMINI_API_KEY` in Render Environment Variables (or inside the **⚙️ AI Keys** button in the app) to enable Gemini 4 deep news price-impact analysis.
