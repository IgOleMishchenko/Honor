# `README.md` — Protocol Compliance Analyzer

## Overview

This Python application provides an **AI-powered expert analysis** of certification test protocols against accreditation scopes and mandatory standards (specifically **GOST R 50.08.03-2017**). Built with Gradio for an intuitive web interface, it leverages the **multimodal LLM `qwen2.5vl:7b`** to handle both **text-based and scanned (image-based) PDFs**, as well as DOC/DOCX files.

The tool is designed for **accreditation experts, testing laboratories, and certification bodies** to automatically verify:
- Compliance of test protocols with **15 key requirements of GOST R 50.08.03-2017**  
- Consistency between **test methods, measurement ranges, and product descriptions** in the protocol vs. the lab’s **official accreditation scope**

> ✅ **Strict, factual, and regulation-focused output** — no fluff, no assumptions.

---

## Key Features

- 📄 **Supports multiple input formats**:  
  `.pdf` (text or scanned), `.doc`, `.docx`
- 🖼️ **Multimodal analysis**:  
  Extracts and interprets **scanned PDFs** using OCR-free vision via `qwen2.5vl`
- 📊 **Batch processing**:  
  Analyze **up to 5 protocols** against **up to 5 accreditation documents**
- 📝 **Structured output**:  
  Clear, bullet-point report aligned with GOST requirements
- 💬 **User feedback loop**:  
  Collects 👍/👎 ratings with optional comments for model improvement
- 🧾 **Downloadable report**:  
  Full analysis saved as `.txt` for audit or documentation
- 🛠️ **Robust logging**:  
  Rotating log files (`app.log`) for debugging and monitoring

---

## Technical Stack

| Component | Technology |
|--------|------------|
| Core Framework | Python 3.10+ |
| Web UI | Gradio |
| LLM Backend | Ollama (`qwen2.5vl:7b`) |
| PDF Processing | `PyPDF2`, `pdf2image`, `Pillow` |
| DOCX Handling | `python-docx` |
| Logging | `logging` with `RotatingFileHandler` |
| Dependencies | See `requirements.txt` (not included here) |

---

## Requirements

### 1. **Ollama Server**
- Install [Ollama](https://ollama.com/)
- Pull the model:  
  ```bash
  ollama pull qwen2.5vl:7b
  ```
- Ensure Ollama is running on `http://localhost:11434`

### 2. **Poppler (for scanned PDFs)**
Required for converting PDF pages to images on Windows.

- **Option A (Recommended)**: Add `pdftoppm` to your system **PATH**
- **Option B**: Install Poppler to the default path:  
  `C:\popler\poppler-25.07.0\Library\bin\pdftoppm.exe`

> ⚠️ If Poppler is missing, **scanned PDFs will not be processed** (text-based PDFs still work).

### 3. **Python Dependencies**
Install via:
```bash
pip install gradio PyPDF2 python-docx pdf2image Pillow requests
```

---

## Usage

1. **Start the Ollama server** (ensure `qwen2.5vl:7b` is available)
2. **Run the app**:
   ```bash
   python app.py
   ```
3. Open your browser to: `http://localhost:7860`
4. Upload:
   - **Test protocols** (1–5 files)
   - **Accreditation scope documents** (1–5 files)
   - (Optional) **Additional context**
5. Click **"Запустить анализ"** (Run Analysis)
6. Review the structured compliance report
7. Download the full result or provide feedback

---

## Output Format

The AI generates a strict, regulation-compliant report with two sections:

### 1. **GOST R 50.08.03-2017 Compliance**
- Each of the 15 GOST clauses is evaluated as:
  - ✅ **Соответствует** (Complies)
  - ❌ **Не соответствует** (Does not comply)
  - ⚠️ **Информация отсутствует** (Information missing)

> Example:  
> `• П.5 (условия проведения испытаний): Не соответствует → В протоколе не указаны температура и влажность.`

### 2. **Accreditation Scope Alignment**
- **Methods**: Lists methods from both documents and flags unaccredited ones  
- **Ranges**: Detects measurements outside accredited limits  
- **Product**: Verifies if tested product is covered by accreditation

### Final Verdict:
- ✅ *Протокол полностью соответствует...*  
- ❌ *Обнаружены несоответствия: [list]*

---

## Feedback & Logging

- All user feedback (👍/👎 + comments) is saved as timestamped JSON in the `feedback/` directory.
- Application logs (INFO/ERROR) are written to `app.log` (max 10 MB, 5 backups).

---

## Limitations

- PDF text extraction limited to **80,000 characters** per document (to fit model context)
- Scanned PDF resolution: **150 DPI** (balance of quality and performance)
- Model temperature = 0.0 → **deterministic, non-creative output**

---

## Author & License

- **Author**: Accreditation Engineering Tools Team  
- **Purpose**: Internal compliance verification in nuclear & industrial certification  
- **License**: For internal use only (proprietary logic based on GOST R 50.08.03-2017)

> 🔒 **Confidentiality**: The app processes documents locally. No data is sent to external servers (except Ollama on `localhost`).

---

*Ensure your environment meets all dependencies before use. For production, consider containerization (Docker) and secure Ollama deployment.*
