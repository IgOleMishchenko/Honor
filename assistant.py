import ollama
from local_vector_db import LocalVectorDB
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class LocalAIAssistant:
    def __init__(self):
        self.vector_db = LocalVectorDB()
        self.prompt_template = """
        Ответь на вопрос на основе предоставленного контекста.
        Если ответа нет в контексте, скажи что не знаешь.
        
        Контекст: {context}
        
        Вопрос: {question}
        
        Ответ:
        """
    
    def ask(self, question):
        # Поиск релевантных документов
        results = self.vector_db.search(question)
        
        if not results or not results['documents']:
            return "Не найдено相关信息 в документах."
        
        # Форматирование контекста
        context = "\n\n".join([
            f"Источник: {meta['source']}\nТекст: {doc}"
            for doc, meta in zip(results['documents'][0], results['metadatas'][0])
        ])
        
        # Формирование промпта
        prompt = self.prompt_template.format(context=context, question=question)
        
        # Запрос к локальной модели через Ollama
        try:
            response = ollama.chat(model='qwen2:14b', messages=[
                {'role': 'user', 'content': prompt}
            ])
            return response['message']['content']
        except Exception as e:
            return f"Ошибка запроса к модели: {str(e)}"

def main():
    assistant = LocalAIAssistant()
    
    print("Локальный ИИ-ассистент запущен. Для выхода введите 'exit'")
    
    while True:
        try:
            question = input("\nВаш вопрос: ").strip()
            if question.lower() in ['exit', 'quit']:
                break
                
            if question:
                answer = assistant.ask(question)
                print(f"\nОтвет: {answer}")
                
        except KeyboardInterrupt:
            break
        except Exception as e:
            print(f"Произошла ошибка: {str(e)}")

if __name__ == "__main__":
    main()