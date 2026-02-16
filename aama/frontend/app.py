"""
Frontend application for AAMA (Atomic Accreditation Monitor Assistant)
Using Gradio for a simple yet effective web interface
"""

import gradio as gr
import requests
import json
from typing import List, Dict, Any
import os
from datetime import datetime

# Configuration
BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")

def get_auth_headers(token: str = None) -> Dict[str, str]:
    """Get authentication headers"""
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers

def login(username: str, password: str) -> str:
    """Login function - placeholder for actual implementation"""
    # In a real implementation, this would call the backend login endpoint
    # For now, we'll just return a dummy token
    if username and password:
        return f"dummy_token_for_{username}"
    return None

def get_dashboard_stats(token: str) -> Dict[str, Any]:
    """Get dashboard statistics from backend"""
    try:
        headers = get_auth_headers(token)
        response = requests.get(f"{BACKEND_URL}/dashboard/stats", headers=headers)
        if response.status_code == 200:
            return response.json()
        else:
            return {"error": f"Failed to fetch stats: {response.status_code}"}
    except Exception as e:
        return {"error": str(e)}

def chat_with_ai(query: str, token: str) -> str:
    """Chat with the AI assistant"""
    try:
        headers = get_auth_headers(token)
        data = {"query": query}
        response = requests.post(f"{BACKEND_URL}/chat", headers=headers, json=data)
        if response.status_code == 200:
            result = response.json()
            return result.get("response", "No response from AI")
        else:
            return f"Error: {response.status_code} - {response.text}"
    except Exception as e:
        return f"Error: {str(e)}"

def upload_document(file, doc_type: str, category: str, token: str) -> str:
    """Upload a document"""
    try:
        headers = get_auth_headers(token)
        files = {"file": file}
        data = {"document_type": doc_type, "category": category}
        
        response = requests.post(f"{BACKEND_URL}/documents/upload/", headers=headers, files=files, data=data)
        if response.status_code == 200:
            return f"Document uploaded successfully: {response.json()}"
        else:
            return f"Error: {response.status_code} - {response.text}"
    except Exception as e:
        return f"Error: {str(e)}"

def get_accredited_persons(token: str) -> List[Dict[str, Any]]:
    """Get list of accredited persons"""
    try:
        headers = get_auth_headers(token)
        response = requests.get(f"{BACKEND_URL}/accredited-persons", headers=headers)
        if response.status_code == 200:
            return response.json()
        else:
            return [{"error": f"Failed to fetch persons: {response.status_code}"}]
    except Exception as e:
        return [{"error": str(e)}]

def create_frontend():
    """Create the Gradio frontend interface"""
    
    with gr.Blocks(title="AAMA - Atomic Accreditation Monitor Assistant") as demo:
        gr.Markdown("# Atomic Accreditation Monitor Assistant (AAMA)")
        gr.Markdown("AI-powered system for monitoring accredited persons in nuclear certification")
        
        # Login section
        with gr.Row():
            username = gr.Textbox(label="Username", placeholder="Enter your username")
            password = gr.Textbox(label="Password", placeholder="Enter your password", type="password")
            login_btn = gr.Button("Login")
        
        token_state = gr.State(value=None)
        
        def handle_login(user, passwd):
            token = login(user, passwd)
            if token:
                return gr.update(visible=False), gr.update(visible=False), gr.update(visible=True), token
            else:
                return gr.Textbox(value="Invalid credentials"), gr.Textbox(value=""), gr.update(), None
        
        login_btn.click(
            handle_login,
            inputs=[username, password],
            outputs=[username, password, gr.Row(visible=True), token_state]
        )
        
        with gr.Tab("Dashboard"):
            with gr.Column():
                stats_btn = gr.Button("Refresh Stats")
                
                stats_output = gr.JSON(label="Statistics")
                
                def refresh_stats(token):
                    if not token:
                        return {"error": "Not logged in"}
                    return get_dashboard_stats(token)
                
                stats_btn.click(refresh_stats, inputs=[token_state], outputs=[stats_output])
        
        with gr.Tab("Chat with AI"):
            with gr.Row():
                with gr.Column(scale=2):
                    chat_input = gr.Textbox(label="Your Question", placeholder="Ask about compliance, regulations, etc.")
                    chat_submit = gr.Button("Send")
                with gr.Column(scale=3):
                    chat_output = gr.Textbox(label="AI Response", interactive=False, lines=10)
            
            def chat(query, token):
                if not token:
                    return "Please log in first"
                return chat_with_ai(query, token)
            
            chat_submit.click(chat, inputs=[chat_input, token_state], outputs=[chat_output])
            chat_input.submit(chat, inputs=[chat_input, token_state], outputs=[chat_output])
        
        with gr.Tab("Document Management"):
            with gr.Row():
                with gr.Column():
                    doc_file = gr.File(label="Upload Document", file_types=['.pdf', '.doc', '.docx', '.xls', '.xlsx', '.txt', '.png', '.jpg', '.jpeg'])
                    doc_type = gr.Dropdown(
                        choices=["report", "normative", "certificate", "license", "protocol", "other"],
                        label="Document Type"
                    )
                    doc_category = gr.Dropdown(
                        choices=["accreditation", "certification", "normative_docs", "nuclear_safety", "general"],
                        label="Category"
                    )
                    upload_btn = gr.Button("Upload Document")
                    
                with gr.Column():
                    upload_output = gr.Textbox(label="Upload Result", interactive=False)
                    
                    def handle_upload(file, dtype, category, token):
                        if not token:
                            return "Please log in first"
                        if not file:
                            return "Please select a file to upload"
                        return upload_document(file.name, dtype, category, token)
                    
                    upload_btn.click(
                        handle_upload,
                        inputs=[doc_file, doc_type, doc_category, token_state],
                        outputs=[upload_output]
                    )
        
        with gr.Tab("Accredited Persons"):
            persons_btn = gr.Button("Load Accredited Persons")
            persons_output = gr.Dataframe(label="Accredited Persons")
            
            def load_persons(token):
                if not token:
                    return [{"name": "Please log in first", "status": ""}]
                persons = get_accredited_persons(token)
                # Convert to a format suitable for gr.Dataframe
                if persons and "error" not in persons[0]:
                    df_data = []
                    for person in persons:
                        df_data.append([
                            person.get("id", ""),
                            person.get("name", ""),
                            person.get("requisites", ""),
                            str(person.get("accreditation_expiry", "")),
                            str(person.get("activity_types", "")),
                            person.get("status", "")
                        ])
                    return gr.Dataframe(value=df_data, headers=["ID", "Name", "Requisites", "Expiry Date", "Activity Types", "Status"])
                else:
                    return gr.Dataframe(value=[[persons[0].get("error", "Unknown error")]], headers=["Error"])
            
            persons_btn.click(load_persons, inputs=[token_state], outputs=[persons_output])
        
        with gr.Tab("Reports Analysis"):
            with gr.Row():
                with gr.Column():
                    report_id = gr.Number(label="Report ID", precision=0)
                    analyze_btn = gr.Button("Analyze Report")
                
                with gr.Column():
                    analysis_output = gr.JSON(label="Analysis Results")
                    
                    def analyze_report(rep_id, token):
                        if not token:
                            return {"error": "Please log in first"}
                        
                        # This would call specific analysis endpoints
                        # For now, returning a mock response
                        return {
                            "report_id": rep_id,
                            "compliance_status": "pending",
                            "anomalies_detected": 0,
                            "completeness_score": 0.0,
                            "next_steps": ["Upload the report to backend for full analysis"]
                        }
                    
                    analyze_btn.click(analyze_report, inputs=[report_id, token_state], outputs=[analysis_output])

    return demo

if __name__ == "__main__":
    app = create_frontend()
    app.launch(server_name="0.0.0.0", server_port=7860, share=False)