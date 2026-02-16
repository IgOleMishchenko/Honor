"""
LLM Orchestrator for AAMA (Atomic Accreditation Monitor Assistant)
Manages interactions with the local LLM through Ollama
"""

import os
import json
from typing import Dict, List, Any, Optional
from langchain_community.llms import Ollama
from langchain_core.prompts import PromptTemplate
from langchain.chains import LLMChain
from langchain.memory import ConversationBufferMemory
from langchain_core.documents import Document
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import Chroma
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain.chains import RetrievalQA
from langchain.agents import initialize_agent, Tool, AgentType
from langchain.agents.load_tools import load_tools
from ..config.settings import settings

class LLMOrchestrator:
    def __init__(self):
        # Initialize the Ollama LLM
        self.llm = Ollama(
            model=settings.OLLAMA_MODEL,
            base_url=settings.OLLAMA_BASE_URL,
            temperature=0.0  # Deterministic responses for compliance checking
        )
        
        # Initialize embeddings for vector database
        self.embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")
        
        # Initialize vector database
        self.vectorstore = None
        
        # Initialize memory for conversation context
        self.memory = ConversationBufferMemory(memory_key="chat_history", return_messages=True)
        
        # Initialize tools for the agent
        self.tools = []
        
        # Initialize the agent
        self.agent = None
        
        # Initialize text splitter
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=settings.CHUNK_SIZE,
            chunk_overlap=settings.CHUNK_OVERLAP
        )

    def setup_vectorstore(self, persist_directory: str = settings.VECTOR_DB_PATH):
        """Initialize the vector store"""
        self.vectorstore = Chroma(
            persist_directory=persist_directory,
            embedding_function=self.embeddings
        )

    def add_document(self, content: str, metadata: Dict[str, Any] = None, doc_id: str = None):
        """Add a document to the vector store"""
        if not self.vectorstore:
            self.setup_vectorstore()
            
        # Split the document into chunks
        texts = self.text_splitter.split_text(content)
        
        # Create Document objects
        docs = []
        for i, text in enumerate(texts):
            doc_metadata = metadata or {}
            doc_metadata['chunk_id'] = i
            if doc_id:
                doc_metadata['document_id'] = doc_id
                
            docs.append(Document(page_content=text, metadata=doc_metadata))
        
        # Add documents to vector store
        self.vectorstore.add_documents(docs)
        
        # Persist the changes
        self.vectorstore.persist()

    def query_knowledge_base(self, query: str, top_k: int = settings.TOP_K_RESULTS) -> List[Dict[str, Any]]:
        """Query the knowledge base using semantic search"""
        if not self.vectorstore:
            return []
            
        # Perform similarity search
        docs = self.vectorstore.similarity_search(query, k=top_k)
        
        # Format results
        results = []
        for doc in docs:
            results.append({
                'content': doc.page_content,
                'metadata': doc.metadata,
                'score': 1.0  # Chroma doesn't return scores, so we use a default
            })
        
        return results

    def create_rag_chain(self):
        """Create a RAG (Retrieval-Augmented Generation) chain"""
        if not self.vectorstore:
            raise ValueError("Vector store not initialized. Call setup_vectorstore() first.")
        
        qa_chain = RetrievalQA.from_chain_type(
            llm=self.llm,
            chain_type="stuff",
            retriever=self.vectorstore.as_retriever(search_kwargs={"k": settings.TOP_K_RESULTS}),
            return_source_documents=True
        )
        
        return qa_chain

    def chat_with_rag(self, query: str) -> Dict[str, Any]:
        """Chat with the model using RAG (Retrieval-Augmented Generation)"""
        rag_chain = self.create_rag_chain()
        result = rag_chain({"query": query})
        
        return {
            "response": result["result"],
            "source_documents": [
                {
                    "content": doc.page_content,
                    "metadata": doc.metadata
                } for doc in result["source_documents"]
            ]
        }

    def setup_tools(self):
        """Setup tools for the agent"""
        # Create custom tools
        knowledge_base_tool = Tool(
            name="Knowledge_Base_Search",
            description="Search the knowledge base for information about accreditation, certification, and nuclear safety regulations",
            func=lambda q: json.dumps(self.query_knowledge_base(q))
        )
        
        self.tools = [knowledge_base_tool]
        
        # Load additional tools if needed
        # loaded_tools = load_tools(["llm-math"], llm=self.llm)
        # self.tools.extend(loaded_tools)

    def initialize_agent(self):
        """Initialize the AI agent with tools"""
        if not self.tools:
            self.setup_tools()
        
        self.agent = initialize_agent(
            tools=self.tools,
            llm=self.llm,
            agent=AgentType.ZERO_SHOT_REACT_DESCRIPTION,
            verbose=True,
            memory=self.memory
        )

    def run_agent(self, query: str) -> str:
        """Run the agent with a query"""
        if not self.agent:
            self.initialize_agent()
        
        return self.agent.run(query)

    def analyze_compliance(self, report_content: str, normative_docs: List[str]) -> Dict[str, Any]:
        """Analyze compliance of a report against normative documents"""
        # Combine normative documents
        normative_content = "\n\n".join(normative_docs)
        
        prompt_template = """
        You are an expert in nuclear safety certification and accreditation. 
        Analyze the following report for compliance with the provided normative documents.
        
        Report Content:
        {report_content}
        
        Normative Documents:
        {normative_content}
        
        Provide a detailed compliance analysis with:
        1. List of requirements met
        2. List of requirements not met
        3. Areas needing attention
        4. Specific citations from normative documents
        5. Recommendations for compliance
        
        Format your response in structured JSON.
        """
        
        prompt = PromptTemplate(
            input_variables=["report_content", "normative_content"],
            template=prompt_template
        )
        
        chain = LLMChain(llm=self.llm, prompt=prompt)
        
        result = chain.run({
            "report_content": report_content,
            "normative_content": normative_content
        })
        
        try:
            # Try to parse the result as JSON
            return json.loads(result)
        except json.JSONDecodeError:
            # If parsing fails, return the raw response
            return {
                "analysis": result,
                "parsed_successfully": False
            }

    def detect_anomalies(self, report_data: Dict[str, Any], historical_data: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Detect anomalies in report data compared to historical data"""
        prompt_template = """
        You are an expert in analyzing reports from accredited persons in the nuclear industry.
        Compare the current report data with historical data to detect anomalies and inconsistencies.
        
        Current Report Data:
        {current_data}
        
        Historical Data:
        {historical_data}
        
        Identify:
        1. Statistical outliers
        2. Contradictions within the current report
        3. Significant deviations from historical patterns
        4. Missing critical information
        5. Potential red flags requiring attention
        
        Return your findings in structured JSON format.
        """
        
        prompt = PromptTemplate(
            input_variables=["current_data", "historical_data"],
            template=prompt_template
        )
        
        chain = LLMChain(llm=self.llm, prompt=prompt)
        
        result = chain.run({
            "current_data": json.dumps(report_data, indent=2),
            "historical_data": json.dumps(historical_data, indent=2)
        })
        
        try:
            return json.loads(result)
        except json.JSONDecodeError:
            return {
                "anomalies": result,
                "parsed_successfully": False
            }

    def check_completeness(self, report_content: str, required_sections: List[str]) -> Dict[str, Any]:
        """Check if a report contains all required sections"""
        prompt_template = """
        You are checking the completeness of a report from an accredited person.
        Verify if the following required sections are present in the report:
        
        Required Sections:
        {required_sections}
        
        Report Content:
        {report_content}
        
        Return a detailed analysis of:
        1. Which sections are present
        2. Which sections are missing
        3. Quality assessment of each present section
        4. Recommendations for missing sections
        
        Format as structured JSON.
        """
        
        prompt = PromptTemplate(
            input_variables=["required_sections", "report_content"],
            template=prompt_template
        )
        
        chain = LLMChain(llm=self.llm, prompt=prompt)
        
        result = chain.run({
            "required_sections": ", ".join(required_sections),
            "report_content": report_content
        })
        
        try:
            return json.loads(result)
        except json.JSONDecodeError:
            return {
                "completeness_check": result,
                "parsed_successfully": False
            }