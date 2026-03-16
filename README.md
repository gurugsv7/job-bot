# 🤖 Job Scraper & AI Scorer

A lightweight async Python bot that scrapes job listings from **LinkedIn** and **Naukri**, scores them with GPT-4o based on your resume, and exports the best matches with direct application links.

**Perfect for:** Quickly finding relevant job opportunities without manual browsing. Get AI-scored matches delivered to Telegram with clickable links to apply.

---

## ✨ Features

- ✅ **Multi-site scraping** — LinkedIn Jobs + Naukri.com
- ✅ **AI-powered scoring** — Gemini API (FREE TIER!) scores jobs 0–100
- ✅ **Free to use** — Gemini free tier: 1,500 requests/day
- ✅ **JSON export** — Results with job titles, companies, links, and scores
- ✅ **Telegram notifications** — Top 10 matches with clickable apply links
- ✅ **Resume filtering** — Blacklist companies/keywords, set experience thresholds
- ✅ **Stealth browsing** — Randomized user agents, viewports, delays
- ✅ **Persistent sessions** — Login once, cookies survive across runs

---

## 🏗️ How It Works

```
1. Load resume.json & .env config
   ↓
2. Launch headless Chromium browser
   ↓
3. Scrape jobs from LinkedIn & Naukri (configurable)
   ↓
4. Score each job with Google Gemini API (FREE: 1,500 requests/day)
   ↓
5. Filter by blacklist, keywords, experience level
   ↓
6. Save top matches to JSON file
   ↓
7. Send top 10 via Telegram with clickable apply links
```

**Why Gemini?**
- 🆓 Completely free with generous limits
- ⚡ Fast responses (perfect for bulk scoring)
- 📦 Easy to set up (no credit card needed)
- ✅ Production-grade AI quality

---

## 📦 Installation

### 1. Clone repo & install dependencies

```bash
git clone https://github.com/yourusername/job-scraper.git
cd job-scraper
pip install -r requirements.txt
playwright install chromium
```

### 2. Get a FREE Gemini API key

Google Gemini offers a **generous free tier** perfect for this project:
- **60 requests/minute**
- **1,500 requests/day**
- **No credit card required**

Get your free API key here: **https://aistudio.google.com/app/apikey**

### 3. Configure `.env`

Copy the example and fill in your credentials:

```bash
cp .env.example .env
```

Edit `.env`:

```env
# Get your free API key at: https://aistudio.google.com/app/apikey
GEMINI_API_KEY=your-gemini-api-key-here

# LinkedIn credentials (if scraping LinkedIn)
LINKEDIN_EMAIL=your-email@example.com
LINKEDIN_PASSWORD=your-password

# Naukri credentials (if scraping Naukri)
NAUKRI_EMAIL=your-email@example.com
NAUKRI_PASSWORD=your-password

# Telegram notifications (optional)
TELEGRAM_BOT_TOKEN=your-bot-token
TELEGRAM_CHAT_ID=your-chat-id
```

### 4. Fill in your resume

Edit `resume.json` with your personal info, experience, skills, and job preferences:

```json
{
  "personal": {
    "name": "Your Name",
    "email": "your-email@example.com",
    "phone": "+1234567890",
    "location": "City, Country",
    "linkedin_url": "https://linkedin.com/in/yourprofile",
    "portfolio_url": "https://yourportfolio.com"
  },
  "resume_pdf_path": "./public/resume.pdf",
  "summary": "Your professional summary here...",
  "experience": [
    {
      "company": "Company Name",
      "role": "Your Role",
      "start_date": "2023-01",
      "end_date": "2024-12",
      "bullets": ["Achievement 1", "Achievement 2"]
    }
  ],
  "job_preferences": {
    "blacklist_companies": ["Company A", "Company B"],
    "blacklist_keywords": ["Relocation required", "Weekend shifts"],
    "minimum_score": 60,
    "max_experience_years": 10
  }
}
```

---

## 🚀 Usage

### Basic usage (scrape both sites)

```bash
python -m job_bot.main --sites all
```

### Scrape only LinkedIn, max 50 jobs

```bash
python -m job_bot.main --sites linkedin --limit 50
```

### Scrape Naukri only

```bash
python -m job_bot.main --sites naukri --limit 100
```

### Available CLI flags

| Flag | Description | Example |
|------|-------------|---------|
| `--sites` | Which site(s): `linkedin`, `naukri`, or `all` | `--sites linkedin` |
| `--limit` | Max jobs to process per site (default: 100) | `--limit 50` |

---

## 📊 Output

### Results JSON file

After each run, results are saved to `results/jobs_YYYYMMDD_HHMMSS.json`:

```json
{
  "timestamp": "2026-03-16T10:30:00",
  "total_scraped": 150,
  "total_passed": 45,
  "total_failed": 105,
  "best_matches": [
    {
      "source": "linkedin",
      "job_id": "12345",
      "title": "Senior React Developer",
      "company": "Tech Company Inc",
      "location": "Remote",
      "url": "https://linkedin.com/jobs/view/12345",
      "description": "We're looking for...",
      "ai_score": 92,
      "reasoning": "Perfect match: your React experience aligns with their requirements..."
    }
  ]
}
```

### Telegram notification (if configured)

The bot sends top 10 jobs with scores and clickable links to your Telegram chat. Click any job title to open the application page.

### Logs

Detailed logs are saved to `bot.log` for debugging.

---

## 🔐 Security

- **Never commit `.env` to git** — it contains credentials and API keys
- Store `.env` locally only on your machine
- Rotate your API keys periodically

---

## 📁 Project Structure

```
job_bot/
├── main.py                 # Entry point
├── config.py               # .env & path management
├── resume.json             # Your profile
├── notifier.py             # Telegram notifications
├── core/
│   ├── browser.py          # Playwright setup
│   └── ai_helper.py        # GPT-4o scoring
├── scrapers/
│   ├── base_scraper.py     # Base class
│   ├── linkedin.py         # LinkedIn scraper
│   └── naukri.py           # Naukri scraper
├── public/
│   └── resume.pdf          # Your resume
├── results/                # JSON output (auto-created)
└── requirements.txt
```

---

## ⚠️ Troubleshooting

### ModuleNotFoundError: No module named 'job_bot'

Run from the **parent directory** of `job_bot`:

```bash
# ❌ Wrong
cd job_bot
python main.py

# ✅ Correct
python -m job_bot.main
```

### Session expired / Need to login manually

If you see a login prompt:
1. The browser window will stay open
2. Log in manually
3. Press ENTER in the terminal once logged in
4. The scraper will continue

### No jobs scraped

- Verify LinkedIn/Naukri credentials in `.env`
- Check `bot.log` for error details

### GPT-4o scoring fails

- Verify `AZURE_OPENAI_API_KEY` is correct
- Check Azure deployment name
- Ensure API key has sufficient quota

---

## 💡 Tips

- Try a small limit first: `--limit 10`
- Adjust `minimum_score` in `resume.json` to filter results
- Configure Telegram for mobile notifications
- Check `bot.log` for debugging

---

## License

MIT — Open source. Contributions welcome!
