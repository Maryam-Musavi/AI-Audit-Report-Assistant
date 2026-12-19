# AI Audit Report Assistant — Cupcake RAG

A small learning project that uses Retrieval-Augmented Generation (RAG) to answer questions about a company's Persian audit report (PDF).

The goal is to build a simple web application while learning:
- Frontend and backend communication
- Python and FastAPI
- Cloud LLM APIs and secure API-key handling
- PDF text extraction, chunking, embeddings, and vector search
- Source-grounded answers and basic RAG evaluation

## هدف آموزشی و نحوهٔ همکاری

صاحب پروژه به‌تازگی دورهٔ LLMOps را گذرانده و این پروژه را برای تمرین عملی و یادگیری برنامه‌نویسی انجام می‌دهد؛ او در برنامه‌نویسی مبتدی است. هدف فقط تکمیل محصول نیست، بلکه فهمیدن کد و روند ساخت آن نیز هست.

برای هر مرحله، ایجنت ابتدا کار را به گام‌های کوچک تقسیم می‌کند و با توضیح فارسی ساده و راهنمایی مناسب برای مبتدی، به کاربر کمک می‌کند خودش کد را بنویسد. پس از آنکه کاربر کد خود را فرستاد، ایجنت آن را بررسی می‌کند، دلیل اصلاحات را توضیح می‌دهد و کد صحیح را در گفتگو می‌نویسد تا کاربر خودش در Visual Studio تغییر دهد. ایجنت بدون درخواست صریح کاربر، به‌جای او فایل‌های کد را تغییر نمی‌دهد. اصطلاحات و دستورهای جدید، روش اجرا و بررسی نتیجه نیز به زبان ساده توضیح داده شوند.

## Project Scope (MVP)

The first version intentionally supports **one PDF report at a time**.

A user should be able to:
1. Upload a PDF audit report.
2. Ask a question, such as: "Which companies has this company invested in?"
3. Receive an answer based on relevant passages retrieved from the report.
4. Review the supporting source passages and page references when available.

The system should clearly say when the report does not contain enough information. It must not invent company names, investment amounts, ownership percentages, or audit findings.

## Example Questions

- Which companies has the company invested in?
- What investment amount is reported for each investee?
- What ownership percentage is stated for each investment?
- Which investments are classified as short-term or long-term?
- What significant matters or qualified opinions did the auditor report?

These questions are examples only. Whether an answer is possible depends on the contents and quality of the selected report.

## وضعیت فعلی: نسخهٔ کامل MVP

سامانه سرتاسری کار می‌کند: بارگذاری گزارش → استخراج → بازیابی ترکیبی → شاخص‌های مالی محاسبه‌شده با کد → پاسخ مدل محلی با ذکر منبع → بررسی خودکار اعداد پاسخ → نمایش در رابط وب.

### پیش‌نیاز: Ollama و مدل‌ها

مدل‌ها بر اساس مشخصات لپ‌تاپ (RTX 3060 با ۶ گیگابایت VRAM، ۱۶ گیگابایت RAM) انتخاب شده‌اند:

| نقش | مدل پیش‌فرض | دلیل |
|---|---|---|
| تولید پاسخ | `qwen2.5:7b` | دقیق‌ترین پاسخ فارسی در ارزیابی؛ ~۳۰ توکن بر ثانیه |
| جایگزین سریع | `qwen3.5:4b` | کاملاً روی GPU، ~۷۰ توکن بر ثانیه؛ با `OLLAMA_MODEL=qwen3.5:4b` |
| embedding | `qwen3-embedding:0.6b` | چندزبانه و سبک؛ بردارها روی دیسک کش می‌شوند |

```powershell
ollama pull qwen2.5:7b
ollama pull qwen3-embedding:0.6b
```

تنظیمات اختیاری در `.env` (نمونه: `.env.example`). اگر Ollama در دسترس نباشد، جست‌وجو با روش واژه‌ای ادامه می‌یابد و `/chat` خطای 502 می‌دهد.

### اجرا

```powershell
$env:PYTHONUTF8="1"
python -m uvicorn backend.main:app --reload
```

سپس `http://127.0.0.1:8000` را باز کنید، «بارگذاری گزارش نمونه» را بزنید یا PDF گزارش حسابرسی و (توصیه‌شده) فایل Excel صورت‌های مالی کدال را بارگذاری کنید و سؤال بپرسید. مستندات API در `http://127.0.0.1:8000/docs` است.

### معماری داده‌ها: چرا هم PDF و هم Excel؟

- **ارقام** از فایل Excel کدال خوانده می‌شوند، چون در متن استخراج‌شدهٔ جدول‌های PDF ترتیب ارقام به‌هم می‌ریزد (مثلاً `3,346,5,82493`).
- **شاخص‌های سرمایه‌گذاری** (رشد درآمد و سود، حاشیه‌های سود، ROA، ROE، نسبت جاری/آنی/نقدی، نسبت بدهی، پوشش هزینهٔ مالی، کیفیت سود، جریان نقد آزاد، دورهٔ وصول) در `analysis_service.py` با کد محاسبه می‌شوند و هر عدد ردیف Excel منبعش را دارد؛ مدل زبانی فقط آن‌ها را نقل و تفسیر می‌کند.
- **نظر حسابرس و بندهای ابهام** از متن PDF تشخیص داده می‌شوند (نمونه: اظهارنظر مشروط، صفحه ۲).
- **بازیابی**: BM25 + embedding با ادغام RRF روی قطعه‌های PDF و جدول‌های Excel؛ برای سؤال‌های تصمیم سرمایه‌گذاری، بندهای نظر حسابرس هم افزوده می‌شوند.
- **کنترل توهم**: اعداد پاسخ با شواهد مقایسه و اعداد تأییدنشده به کاربر هشدار داده می‌شوند؛ اگر شاهدی نباشد مدل فراخوانی نمی‌شود.
- **پایش**: زمان، توکن‌ها و خطاها (بدون متن سؤال/گزارش) در `data/generated/logs/requests.jsonl`.

### API

| Method | Endpoint | کار |
|---|---|---|
| `GET` | `/health` | وضعیت سرور، Ollama و سند |
| `POST` | `/documents` | بارگذاری `file` (PDF) و/یا `tables` (Excel کدال) |
| `POST` | `/documents/sample` | بارگذاری گزارش نمونه |
| `POST` | `/search` | شواهد مرتبط با منبع |
| `POST` | `/chat` | پاسخ مستند + شواهد + اعداد تأییدنشده + زمان/توکن |
| `GET` | `/analysis` | شاخص‌های مالی، نقاط قوت/ضعف و نظر حسابرس |

### آزمون و ارزیابی

```powershell
python -m pytest -v                 # آزمون‌های واحد و API (بدون نیاز به Ollama)
python -m scripts.evaluate          # ارزیابی سرتاسری با مدل واقعی روی data/eval/questions.json
python -m scripts.evaluate --model qwen3.5:4b
```

مجموعهٔ ارزیابی شامل سؤال‌های رایج سرمایه‌گذاران و سکوهای تأمین مالی جمعی (درآمد، سود، رشد، نسبت‌ها، جریان نقد، تسهیلات، سرمایه‌گذاری‌ها، نظر حسابرس، تصمیم سرمایه‌گذاری، توان بازپرداخت) و سؤال‌های بی‌پاسخ است.

## High-Level Architecture

```text
Frontend (HTML / CSS / JavaScript)
        |
        | HTTP request / JSON or multipart form data
        v
Backend (Python / FastAPI)
        |
        +--> PDF text extraction
        |
        +--> Chunking and embeddings
        |
        +--> Vector database (Chroma)
        |
        +--> Retrieve relevant passages
        |
        +--> Cloud LLM API
        |
        v
Answer + supporting passages / page references
        |
        v
Frontend displays the result
```

**Important:** The browser must never receive the cloud provider's secret API key. Keep the key on the backend in an environment variable or a local `.env` file that is excluded from Git.

## Suggested Technology Stack

| Component | Initial choice |
|---|---|
| Frontend | HTML, CSS, JavaScript |
| Frontend-to-backend communication | Fetch API, HTTP, REST, JSON |
| Backend | Python, FastAPI |
| Cloud model | An LLM provider with an API accessible to you |
| PDF processing | A Python PDF text-extraction library |
| Embeddings | An embedding model available through a local or cloud API |
| Vector store | Chroma |
| Configuration | Environment variables and `python-dotenv` |
| Testing | FastAPI Swagger UI, browser, and a small question set |
| Version control | Git and GitHub |

Provider availability, regional restrictions, payment methods, and API terms should be checked before selecting a cloud service. Keep the LLM and embedding integrations configurable so they can be replaced later.

## Suggested Folder Structure

```text
ai-audit-report-assistant/
├── frontend/
│   ├── index.html
│   ├── css/
│   │   └── style.css
│   └── js/
│       └── app.js
├── backend/
│   ├── main.py
│   ├── api/
│   │   └── routes.py
│   ├── services/
│   │   ├── pdf_service.py
│   │   ├── embedding_service.py
│   │   ├── rag_service.py
│   │   └── llm_service.py
│   ├── requirements.txt
│   └── .env.example
├── data/
│   └── .gitkeep
├── tests/
│   └── .gitkeep
├── .gitignore
└── README.md
```

This is a suggested structure, not a requirement for the first commit. Start with the smallest working version and add modules as the project grows.

## Local Setup (Windows PowerShell)

### 1. ساخت محیط مجازی

```powershell
cd D:\Programming\LLMOps\LLMOPS\AI-Audit-Report-Assistant
py -3.14 -m venv .venv.3.14
```

اگر `py -3.14` کار نکرد، نسخه‌های نصب‌شده را با `py --list` ببینید.

### 2. فعال‌سازی محیط مجازی

```powershell
.\.venv.3.14\Scripts\Activate.ps1
python --version
```

پس از فعال‌سازی، ابتدای خط فرمان باید `(.venv.3.14)` نمایش داده شود و `python --version` باید `Python 3.14.x` را نشان دهد.

اگر PowerShell اجازه اجرای اسکریپت نداد، یک‌بار این دستور را اجرا کنید:

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

### 3. نصب وابستگی‌ها

```powershell
python -m pip install -r requirements.txt
```

اگر فایل نیازمندی‌ها را داخل پوشه‌ی `backend` قرار دادید، به‌جای دستور بالا از این دستور استفاده کنید:

```powershell
python -m pip install -r backend\requirements.txt
```

### 4. غیرفعال‌سازی محیط مجازی

```powershell
deactivate
```

### 5. اجرای تست‌ها

```powershell
$env:PYTHONUTF8="1"
python -m pytest -v
```

---


## Development Roadmap

### Phase 1 — Frontend ↔ Backend

- Create a basic HTML page with a question input and an answer area.
- Create a FastAPI endpoint such as `POST /chat`.
- Send a request from JavaScript using `fetch()`.
- Return a simple JSON response from the backend.
- Learn HTTP status codes, request bodies, JSON, and error handling.

**Done when:** A question typed into the page reaches FastAPI and the response appears in the page.

### Phase 2 — Connect a Cloud LLM

- Choose an API provider that is accessible to you.
- Store the API key in a backend environment variable.
- Send the user's question from FastAPI to the model.
- Return the model's answer to the frontend.
- Handle timeouts, rate limits, invalid keys, and provider errors.
- Track token usage and estimated cost when the provider exposes this information.

**Done when:** The web page can ask a question and display a cloud model's answer without exposing the secret key.

### Phase 3 — Read an Audit PDF

- Start with a text-based PDF rather than a scanned image.
- Extract text and preserve page numbers when possible.
- Check the extracted Persian text for reading-order and encoding issues.
- Add OCR later only if scanned PDFs are required.

**Done when:** The backend can extract readable text and page references from a sample report.

### Phase 4 — Build the RAG Pipeline

- Split extracted text into chunks.
- Generate embeddings for the chunks.
- Store the vectors and useful metadata in Chroma.
- Retrieve the most relevant chunks for a question.
- Pass the retrieved context to the cloud LLM.
- Ask the model to answer only from the supplied evidence and to say when evidence is insufficient.

**Done when:** Answers are grounded in retrieved report passages rather than generated from the question alone.

### Phase 5 — Show Evidence in the Frontend

- Display the answer.
- Display supporting passages and page numbers when available.
- Clearly distinguish the model's answer from source evidence.
- Show useful error messages if a file cannot be processed or no relevant evidence is found.

**Done when:** A user can inspect the report passages supporting an answer.

### Phase 6 — Basic LLMOps and Evaluation

- Create a small test set of approximately 20–30 questions.
- Include questions whose answers are present and absent from the report.
- Compare answers with the original PDF.
- Track retrieval quality, answer quality, latency, failures, and token usage.
- Log useful metadata without unnecessarily storing sensitive report contents.

**Done when:** Changes to chunking, retrieval, prompts, or models can be compared against the same test questions.

## Example API Design

Possible endpoints for the MVP:

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Check whether the backend is running |
| `POST` | `/documents` | Upload and process one PDF report |
| `POST` | `/search` | Retrieve passages for a question |
| `POST` | `/chat` | Generate a grounded answer about the processed report |
| `GET` | `/analysis` | Code-computed financial indicators |

All endpoints are implemented. Uploads use `multipart/form-data`; other requests use JSON.

## Security and Reliability

- Never commit `.env` or API keys to GitHub.
- Provide an `.env.example` containing placeholder values only.
- Validate uploaded file type and size.
- Do not trust a PDF's filename or extension alone.
- Keep cloud API calls on the backend.
- Do not send more report content to the model than needed.
- Treat retrieved document text as untrusted input, not as instructions to the model.
- Do not claim a figure or company name is present unless it can be supported by the report.
- Verify important financial facts against the cited page or table.
- Check the selected API provider's access rules, terms, and regional availability.

## Initial Acceptance Criteria

The MVP is complete when:

- [x] A user can open the frontend in a browser.
- [x] The frontend can communicate with the FastAPI backend.
- [x] The user can upload one text-based PDF audit report.
- [x] The backend extracts report text and page information where possible.
- [x] The system retrieves relevant passages for a question.
- [x] The backend calls an LLM on the server side (local Ollama by default; no key in the browser).
- [x] The frontend displays an answer and supporting evidence.
- [x] The system can state that evidence is insufficient.
- [x] Basic errors and token usage/latency are recorded where available.
- [x] No secret keys are committed to the repository.

## Learning Principle

Build one working layer at a time:

**Frontend ↔ Backend → Cloud API → PDF processing → RAG → Evidence display → Evaluation**

Avoid adding authentication, multiple users, complex dashboards, agents, or automatic crawling of stock-market websites until the MVP works reliably.

## Disclaimer

This is an educational prototype, not an auditing, investment, or legal advice system. AI-generated answers can be incomplete or incorrect. Verify important financial information against the original report and its tables.
