import os
import json
import logging
from datetime import datetime
import gradio as gr
import ollama
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import FAISS
from langchain_ollama import OllamaEmbeddings
from langchain_community.document_loaders import PDFPlumberLoader, Docx2txtLoader, TextLoader
import shutil

# === Настройки ===
DEEPSEEK_MODEL = "deepseek-r1:latest"
QWEN_MODEL = "qwen2.5:latest"
EMBEDDING_MODEL = "nomic-embed-text"

UPLOAD_FOLDER = "uploaded_documents"
VECTOR_DB_FOLDER = "vector_dbs"
DOWNLOAD_FOLDER = "downloads"
LOG_FILE = "app.log"

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(VECTOR_DB_FOLDER, exist_ok=True)
os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)

# === Логирование ===
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# === Проверка моделей ===
def ensure_models():
    for model in [DEEPSEEK_MODEL, QWEN_MODEL, EMBEDDING_MODEL]:
        try:
            ollama.show(model)
        except:
            logger.warning(f"Модель {model} не найдена. Загружаю...")
            try:
                ollama.pull(model)
                logger.info(f"Модель {model} успешно загружена.")
            except Exception as e:
                logger.error(f"Ошибка при загрузке модели {model}: {e}")

ensure_models()

class LegalAssistant:
    def __init__(self):
        self.current_language = "ru"
        self.document_db = None
        self.legislation_db = None
        self.embeddings = OllamaEmbeddings(model=EMBEDDING_MODEL)
        self.initialize_knowledge_bases()

    def get_embeddings(self):
        return self.embeddings

    def get_llm_model(self):
        return QWEN_MODEL if self.current_language == "kk" else DEEPSEEK_MODEL

    def set_language(self, lang):
        self.current_language = lang

    def generate(self, prompt, context="", max_tokens=2000, temp=0.3):
        full_prompt = f"{context}\n\n{prompt}" if context else prompt
        system = (
            "Сіз НҰХ «Байтерек» юридиялық көмекшісіз. Заңнамаға сай жауап беріңіз."
            if self.current_language == "kk"
            else "Вы — юридический ассистент НУХ \"Байтерек\", эксперт по законодательству РК."
        )
        try:
            resp = ollama.generate(
                model=self.get_llm_model(),
                prompt=full_prompt,
                system=system,
                options={"temperature": temp, "num_ctx": 4096, "num_predict": max_tokens}
            )
            return resp["response"]
        except Exception as e:
            error_msg = f"Ошибка генерации: {e}"
            logger.error(error_msg)
            return error_msg

    def initialize_knowledge_bases(self):
        company_path = os.path.join(VECTOR_DB_FOLDER, "company_docs")
        legislation_path = os.path.join(VECTOR_DB_FOLDER, "rk_legislation")

        if os.path.exists(company_path):
            try:
                self.document_db = FAISS.load_local(
                    company_path,
                    self.get_embeddings(),
                    allow_dangerous_deserialization=True
                )
                logger.info("База внутренних документов загружена.")
            except Exception as e:
                logger.error(f"Ошибка загрузки company_docs: {e}")

        if os.path.exists(legislation_path):
            try:
                self.legislation_db = FAISS.load_local(
                    legislation_path,
                    self.get_embeddings(),
                    allow_dangerous_deserialization=True
                )
                logger.info("База законодательства загружена.")
            except Exception as e:
                logger.error(f"Ошибка загрузки legislation_db: {e}")

    def _load_and_split(self, file_path):
        try:
            if file_path.endswith(".pdf"):
                loader = PDFPlumberLoader(file_path)
            elif file_path.endswith(".docx"):
                loader = Docx2txtLoader(file_path)
            else:
                loader = TextLoader(file_path, encoding="utf-8")
            docs = loader.load()
            splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
            texts = splitter.split_documents(docs)
            for i, doc in enumerate(texts):
                doc.metadata["source"] = os.path.basename(file_path)
                doc.metadata["doc_id"] = f"{os.path.basename(file_path)}_{i}"
            return texts
        except Exception as e:
            logger.error(f"Ошибка при загрузке файла {file_path}: {e}")
            raise

    def add_to_db(self, texts, db_attr, path_name):
        db = getattr(self, db_attr)
        path = os.path.join(VECTOR_DB_FOLDER, path_name)
        if db is None:
            db = FAISS.from_documents(texts, self.get_embeddings())
        else:
            db.add_documents(texts)
        db.save_local(path)
        setattr(self, db_attr, db)
        return f"Успешно добавлено в {path_name}"

    def upload_document(self, file_path, is_legislation=False):
        try:
            texts = self._load_and_split(file_path)
            result = self.add_to_db(texts, "legislation_db" if is_legislation else "document_db",
                                    "rk_legislation" if is_legislation else "company_docs")
            logger.info(f"Документ загружен: {file_path} (законодательство={is_legislation})")
            return result
        except Exception as e:
            error = f"Ошибка обработки: {str(e)}"
            logger.error(error)
            return error

    def create_internal_doc(self, doc_type, raw_data):
        prompt = (
            f"НҰХ «Байтерек» үшін ішкі құжат дайындаңыз.\n"
            f"Құжат түрі: {doc_type}\n"
            f"Мәліметтер: {raw_data}\n\n"
            "Талаптар: ресми стиль, заңнамаға сай, барлық реквизиттері бар."
            if self.current_language == "kk"
            else
            f"Подготовьте внутренний документ для НУХ \"Байтерек\".\n"
            f"Тип документа: {doc_type}\n"
            f"Данные: {raw_data}\n\n"
            "Требования: официальный стиль, соответствие законодательству, все реквизиты."
        )
        response = self.generate(prompt)
        logger.info(f"Создан внутренний документ: {doc_type}, язык: {self.current_language}")
        return response

    def create_legal_doc(self, doc_type, raw_data):
        prompt = (
            f"Заңдық құжат дайындаңыз: {doc_type}\n"
            f"Мәліметтер: {raw_data}\n\n"
            "Формат — арбитраж, ҚР заңына сілтеме, дәлелдер, өтініш."
            if self.current_language == "kk"
            else
            f"Подготовьте юридический документ: {doc_type}\n"
            f"Данные: {raw_data}\n\n"
            "Формат — арбитраж, ссылки на законодательство РК, доказательства, просительная часть."
        )
        response = self.generate(prompt)
        logger.info(f"Создан юридический документ: {doc_type}, язык: {self.current_language}")
        return response

    def check_collisions(self, text):
        if not self.document_db:
            msg = "База внутренних документов не загружена."
            logger.warning("Попытка проверки коллизий при пустой базе.")
            return msg
        docs = self.document_db.similarity_search(text, k=5)
        context = "\n\n".join([d.page_content for d in docs])
        prompt = (
            f"Ішкі құжаттардағы қайшылықтарды тексеріңіз. Текст: {text[:1500]}... Контекст: {context}"
            if self.current_language == "kk"
            else f"Проверьте коллизии с внутренними документами. Текст: {text[:1500]}... Контекст: {context}"
        )
        response = self.generate(prompt)
        logger.info(f"Проверка коллизий выполнена, язык: {self.current_language}")
        return response

    def check_legislation(self, text):
        if not self.legislation_db:
            msg = "База законодательства РК не загружена."
            logger.warning("Попытка проверки законодательства при пустой базе.")
            return msg
        docs = self.legislation_db.similarity_search(text, k=5)
        context = "\n\n".join([d.page_content for d in docs])
        prompt = (
            f"ҚР заңына сәйкестігін тексеріңіз. Текст: {text[:1500]}... Контекст: {context}"
            if self.current_language == "kk"
            else f"Проверьте соответствие законодательству РК. Текст: {text[:1500]}... Контекст: {context}"
        )
        response = self.generate(prompt)
        logger.info(f"Проверка законодательства выполнена, язык: {self.current_language}")
        return response

    def answer_question(self, question):
        prompt = (
            f"ҚР заңы бойынша жауап беріңіз: {question}. Нормалар, риски, ұсыныстар."
            if self.current_language == "kk"
            else f"Ответьте по законодательству РК: {question}. Нормы, риски, рекомендации."
        )
        response = self.generate(prompt)
        logger.info(f"Ответ на вопрос: '{question[:50]}...', язык: {self.current_language}")
        return response

    def translate(self, text, src, tgt):
        if src == tgt:
            logger.info(f"Перевод не требуется: {src} → {tgt}")
            return text
        instruction = (
            "Казакшага аударыныз, ресми стильде." if src == "ru" else "На русский, официально."
        )
        prompt = f"{instruction}\n\n{text}"
        response = self.generate(prompt)
        logger.info(f"Перевод выполнен: {src} → {tgt}, язык интерфейса: {self.current_language}")
        return response


# === Инициализация ===
legal_assistant = LegalAssistant()

# === Функция сохранения в файл ===
def save_to_file(content, filename="result.txt"):
    if not content or content.strip() == "":
        return None
    path = os.path.join(DOWNLOAD_FOLDER, filename)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return path

# === Функция логирования обратной связи ===
def log_feedback(task_type, response, feedback, language, additional_info=""):
    rating = "Положительная" if feedback == "like" else "Отрицательная"
    logger.info(
        f"Обратная связь | Задача: {task_type} | "
        f"Оценка: {rating} | Язык: {language} | {additional_info}"
    )
    return gr.update()  # Чтобы не было ошибки возвращаем пустое обновление

# === Gradio UI ===
with gr.Blocks(title="Юридический ассистент - НУХ «Байтерек»") as demo:
    gr.Markdown("# 🏢 Юридический ассистент НУХ «Байтерек»")
    lang = gr.Dropdown(["ru", "kk"], value="ru", label="Язык интерфейса")

    with gr.Tabs():
        # --- Создание документов ---
        with gr.TabItem("📝 Создание документов"):
            gr.Markdown("## Создание внутренних документов")
            with gr.Row():
                with gr.Column():
                    doc_type = gr.Dropdown(
                        ["Служебная записка", "Пояснительная записка", "Проект решения"],
                        label="Тип документа"
                    )
                    raw_data = gr.Textbox(
                        label="Данные для документа (текстом)",
                        placeholder="Тема: Отчёт по проекту\nЦель: Представить результаты...",
                        lines=8
                    )
                    btn_create = gr.Button("Создать документ")
                with gr.Column():
                    output_doc = gr.Textbox(label="Результат", lines=15)
                    file_output_doc = gr.File(label="Скачать результат", visible=True)
                    # Скрытые поля для передачи данных в обратную связь
                    hidden_doctype = gr.Textbox(value="", visible=False)
                    with gr.Row():
                        like_doc = gr.Button("👍 Нравится")
                        dislike_doc = gr.Button("👎 Не нравится")
                    # Обновляем скрытое поле при изменении типа
                    doc_type.change(fn=lambda x: x, inputs=doc_type, outputs=hidden_doctype)

                    btn_create.click(
                        fn=lambda t, d, l: legal_assistant.set_language(l) or legal_assistant.create_internal_doc(t, d),
                        inputs=[doc_type, raw_data, lang],
                        outputs=output_doc
                    )
                    gr.Button("📥 Скачать результат").click(
                        fn=lambda res: save_to_file(res, "internal_document.txt"),
                        inputs=output_doc,
                        outputs=file_output_doc
                    )
                    like_doc.click(
                        fn=lambda res, l, dt: log_feedback("Создание документа", res, "like", l, f"Тип: {dt}"),
                        inputs=[output_doc, lang, hidden_doctype],
                        outputs=None
                    )
                    dislike_doc.click(
                        fn=lambda res, l, dt: log_feedback("Создание документа", res, "dislike", l, f"Тип: {dt}"),
                        inputs=[output_doc, lang, hidden_doctype],
                        outputs=None
                    )

        # --- Юридические документы ---
        with gr.TabItem("⚖️ Юридические документы"):
            gr.Markdown("## Создание юридических документов")
            with gr.Row():
                with gr.Column():
                    legal_type = gr.Dropdown(
                        ["Исковое заявление", "Отзыв", "Апелляционная жалоба", "Ходатайство"],
                        label="Тип документа"
                    )
                    case_data = gr.Textbox(
                        label="Данные по делу (текстом)",
                        placeholder="Истец: Иванов\nОтветчик: Петров\nСуть спора: ...",
                        lines=8
                    )
                    btn_legal = gr.Button("Создать")
                with gr.Column():
                    output_legal = gr.Textbox(label="Результат", lines=15)
                    file_output_legal = gr.File(label="Скачать результат", visible=True)
                    hidden_legal_type = gr.Textbox(value="", visible=False)
                    with gr.Row():
                        like_legal = gr.Button("👍 Нравится")
                        dislike_legal = gr.Button("👎 Не нравится")
                    legal_type.change(fn=lambda x: x, inputs=legal_type, outputs=hidden_legal_type)

                    btn_legal.click(
                        fn=lambda t, d, l: legal_assistant.set_language(l) or legal_assistant.create_legal_doc(t, d),
                        inputs=[legal_type, case_data, lang],
                        outputs=output_legal
                    )
                    gr.Button("📥 Скачать результат").click(
                        fn=lambda res: save_to_file(res, "legal_document.txt"),
                        inputs=output_legal,
                        outputs=file_output_legal
                    )
                    like_legal.click(
                        fn=lambda res, l, t: log_feedback("Юридический документ", res, "like", l, f"Тип: {t}"),
                        inputs=[output_legal, lang, hidden_legal_type],
                        outputs=None
                    )
                    dislike_legal.click(
                        fn=lambda res, l, t: log_feedback("Юридический документ", res, "dislike", l, f"Тип: {t}"),
                        inputs=[output_legal, lang, hidden_legal_type],
                        outputs=None
                    )

        # --- Проверка коллизий ---
        with gr.TabItem("🔍 Проверка коллизий"):
            txt = gr.Textbox(label="Текст документа", lines=6)
            btn = gr.Button("Проверить")
            out = gr.Textbox(label="Отчёт", lines=10)
            file_out = gr.File(label="Скачать результат", visible=True)
            with gr.Row():
                like = gr.Button("👍 Нравится")
                dislike = gr.Button("👎 Не нравится")
            btn.click(
                fn=lambda t, l: legal_assistant.set_language(l) or legal_assistant.check_collisions(t),
                inputs=[txt, lang],
                outputs=out
            )
            gr.Button("📥 Скачать результат").click(
                fn=lambda res: save_to_file(res, "collisions_report.txt"),
                inputs=out,
                outputs=file_out
            )
            like.click(
                fn=lambda res, l: log_feedback("Проверка коллизий", res, "like", l, ""),
                inputs=[out, lang],
                outputs=None
            )
            dislike.click(
                fn=lambda res, l: log_feedback("Проверка коллизий", res, "dislike", l, ""),
                inputs=[out, lang],
                outputs=None
            )

        # --- Проверка закона ---
        with gr.TabItem("📚 Проверка закона"):
            txt = gr.Textbox(label="Текст документа", lines=6)
            btn = gr.Button("Проверить")
            out = gr.Textbox(label="Отчёт", lines=10)
            file_out = gr.File(label="Скачать результат", visible=True)
            with gr.Row():
                like = gr.Button("👍 Нравится")
                dislike = gr.Button("👎 Не нравится")
            btn.click(
                fn=lambda t, l: legal_assistant.set_language(l) or legal_assistant.check_legislation(t),
                inputs=[txt, lang],
                outputs=out
            )
            gr.Button("📥 Скачать результат").click(
                fn=lambda res: save_to_file(res, "legislation_check.txt"),
                inputs=out,
                outputs=file_out
            )
            like.click(
                fn=lambda res, l: log_feedback("Проверка законодательства", res, "like", l, ""),
                inputs=[out, lang],
                outputs=None
            )
            dislike.click(
                fn=lambda res, l: log_feedback("Проверка законодательства", res, "dislike", l, ""),
                inputs=[out, lang],
                outputs=None
            )

        # --- Консультации ---
        with gr.TabItem("💬 Консультация"):
            q = gr.Textbox(label="Вопрос", lines=4)
            btn = gr.Button("Ответить")
            out = gr.Textbox(label="Ответ", lines=10)
            file_out = gr.File(label="Скачать результат", visible=True)
            hidden_question = gr.Textbox(visible=False)
            q.change(fn=lambda x: x, inputs=q, outputs=hidden_question)
            with gr.Row():
                like = gr.Button("👍 Нравится")
                dislike = gr.Button("👎 Не нравится")
            btn.click(
                fn=lambda q_val, l: legal_assistant.set_language(l) or legal_assistant.answer_question(q_val),
                inputs=[q, lang],
                outputs=out
            )
            gr.Button("📥 Скачать результат").click(
                fn=lambda res: save_to_file(res, "answer.txt"),
                inputs=out,
                outputs=file_out
            )
            like.click(
                fn=lambda res, l, q_val: log_feedback("Консультация", res, "like", l, f"Вопрос: {q_val[:50]}..."),
                inputs=[out, lang, hidden_question],
                outputs=None
            )
            dislike.click(
                fn=lambda res, l, q_val: log_feedback("Консультация", res, "dislike", l, f"Вопрос: {q_val[:50]}..."),
                inputs=[out, lang, hidden_question],
                outputs=None
            )

        # --- Перевод ---
        with gr.TabItem("<translation> Перевод"):
            src_text = gr.Textbox(label="Текст для перевода", lines=6)
            with gr.Row():
                src_lang = gr.Dropdown(["ru", "kk"], value="ru", label="Из")
                tgt_lang = gr.Dropdown(["ru", "kk"], value="kk", label="В")
            btn = gr.Button("Перевести")
            out = gr.Textbox(label="Результат", lines=6)
            file_out = gr.File(label="Скачать результат", visible=True)
            hidden_src_tgt = gr.Textbox(visible=False)
            src_lang.change(fn=lambda s, t: f"{s}->{t}", inputs=[src_lang, tgt_lang], outputs=hidden_src_tgt)
            tgt_lang.change(fn=lambda s, t: f"{s}->{t}", inputs=[src_lang, tgt_lang], outputs=hidden_src_tgt)
            with gr.Row():
                like = gr.Button("👍 Нравится")
                dislike = gr.Button("👎 Не нравится")
            btn.click(
                fn=lambda t, s, t2, l: legal_assistant.set_language(l) or legal_assistant.translate(t, s, t2),
                inputs=[src_text, src_lang, tgt_lang, lang],
                outputs=out
            )
            gr.Button("📥 Скачать результат").click(
                fn=lambda res: save_to_file(res, "translation.txt"),
                inputs=out,
                outputs=file_out
            )
            like.click(
                fn=lambda res, l, st: log_feedback("Перевод", res, "like", l, f"Направление: {st}"),
                inputs=[out, lang, hidden_src_tgt],
                outputs=None
            )
            dislike.click(
                fn=lambda res, l, st: log_feedback("Перевод", res, "dislike", l, f"Направление: {st}"),
                inputs=[out, lang, hidden_src_tgt],
                outputs=None
            )

        # --- Загрузка документов ---
        with gr.TabItem("📁 Загрузка документов"):
            gr.Markdown("### Внутренние документы")
            up1 = gr.File(label="Выберите документ")
            btn1 = gr.Button("Загрузить")
            res1 = gr.Textbox(label="Результат загрузки")
            file1 = gr.File(label="Скачать отчёт", visible=True)
            btn1.click(
                fn=lambda f: legal_assistant.upload_document(f.name, False),
                inputs=up1,
                outputs=res1
            )
            gr.Button("📥 Скачать отчёт").click(
                fn=lambda res: save_to_file(res, "upload_company_report.txt"),
                inputs=res1,
                outputs=file1
            )

            gr.Markdown("### Законодательные акты")
            up2 = gr.File(label="Выберите законодательный акт")
            btn2 = gr.Button("Загрузить")
            res2 = gr.Textbox(label="Результат загрузки")
            file2 = gr.File(label="Скачать отчёт", visible=True)
            btn2.click(
                fn=lambda f: legal_assistant.upload_document(f.name, True),
                inputs=up2,
                outputs=res2
            )
            gr.Button("📥 Скачать отчёт").click(
                fn=lambda res: save_to_file(res, "upload_legislation_report.txt"),
                inputs=res2,
                outputs=file2
            )

    gr.Markdown("""
    ---
    **Юридический ассистент НУХ "Байтерек"**  
    *Версия 1.4 | Обратная связь и логирование работают корректно*
    """)

if __name__ == "__main__":
    demo.launch(server_name="0.0.0.0", server_port=7860, share=False, debug=True)